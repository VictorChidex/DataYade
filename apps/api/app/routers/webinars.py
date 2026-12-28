"""Webinars: a scheduled event in a studio with a public page, registration, a live watch view and a replay.

Hosts manage events under the workspace. The public side (/events/{slug}) needs no account: people register with a
name and email and get a personal link (its secret is shown once and emailed; only a hash is kept). While the event is
live, the link gives a watch-only, hidden LiveKit token, so viewers see the composed stage and never appear on it.
After it ends, the link plays the replay the host picked from the library.
"""
import csv
import hashlib
import io
import logging
import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import threading
from datetime import timedelta

from .. import livekit, mailer, notify, ratelimit, secretbox
from ..storage import storage
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, Studio, User, Webinar, WebinarChat, WebinarPoll, WebinarQuestion, WebinarReaction, WebinarRegistration, Workspace

log = logging.getLogger("dy.webinars")
router = APIRouter(prefix="/workspaces/{workspace_id}/webinars", tags=["webinars"])
public = APIRouter(prefix="/events", tags=["webinars"])
STATUSES = ("scheduled", "live", "ended")


TZ_LABEL = re.compile(r"^[A-Za-z][A-Za-z0-9+:\- ]{0,15}$")


def local_time(dt: datetime, offset: int | None, label: str = "", year: bool = True) -> str:
    """dt in the reader's own time: offset is minutes east of UTC (from their browser), label its short name
    ("EST", "GMT+1"). Without an offset, UTC."""
    dt = _aware(dt)
    if offset is None:
        return dt.strftime("%A %d %B %Y, %H:%M UTC" if year else "%A %d %B, %H:%M UTC")
    t = dt + timedelta(minutes=offset)
    sign, m = ("+" if offset >= 0 else "-"), abs(offset)
    name = label if label and TZ_LABEL.match(label) else f"UTC{sign}{m // 60:02d}:{m % 60:02d}"
    return t.strftime("%A %d %B %Y, %H:%M " if year else "%A %d %B, %H:%M ") + name


def _google_calendar(w: Webinar) -> str:
    """A Google Calendar "add event" link with the public event page (not the personal link)."""
    from urllib.parse import urlencode
    start = _aware(w.starts_at)
    end = start + timedelta(minutes=w.duration_minutes)
    f = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
    page = f"{settings.app_url}/e/{w.slug}"
    return "https://calendar.google.com/calendar/render?" + urlencode(
        {"action": "TEMPLATE", "text": w.title, "dates": f"{f(start)}/{f(end)}", "details": f"Watch: {page}", "location": page})


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


class WebinarIn(BaseModel):
    studio_id: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=140)
    description: str = Field(default="", max_length=2000)
    starts_at: datetime
    duration_minutes: int = Field(default=60, ge=5, le=600)
    max_attendees: int = Field(default=500, ge=1, le=5000)


class WebinarPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=140)
    description: str | None = Field(default=None, max_length=2000)
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=600)
    max_attendees: int | None = Field(default=None, ge=1, le=5000)
    status: str | None = Field(default=None, pattern="^(scheduled|live|ended)$")
    registration_open: bool | None = None
    reminders: bool | None = None
    replay_email: bool | None = None
    replay_asset_id: str | None = Field(default=None, max_length=32, description="Library video or audio to replay; empty = none")
    chat_words: list[str] | None = Field(default=None, max_length=200, description="Words and phrases masked with asterisks in the chat (up to 100, 40 characters each)")


def _count(db, w: Webinar, waitlisted: bool = False) -> int:
    """Seats taken (or, with waitlisted, people waiting)."""
    return db.scalar(select(func.count()).select_from(WebinarRegistration).where(
        WebinarRegistration.webinar_id == w.id, WebinarRegistration.waitlisted.is_(waitlisted))) or 0


def _promote(db, w: Webinar) -> int:
    """Give free seats to the waiting list, oldest sign-up first, and email them. Returns how many moved up."""
    if w.status == "ended":
        return 0
    free = w.max_attendees - _count(db, w)
    if free <= 0:
        return 0
    rows = db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id, WebinarRegistration.waitlisted.is_(True))
                      .order_by(WebinarRegistration.created_at).limit(free)).all()
    for r in rows:
        r.waitlisted = False
    db.commit()
    for r in rows:
        mailer.send(r.email, f"You're in: {w.title}",
                    f"Hi {r.name},\n\nA seat opened up, so you've moved off the waiting list for \"{w.title}\" on "
                    f"{local_time(w.starts_at, r.tz_offset, r.tz_label)}.\n\nYour personal link:\n{_link(w, r)}\n")
    return len(rows)


BEAT_S = 30            # the event page reports every 30 s while someone watches
BEAT_MAX = 45         # a beat adds the time since the last one; a longer gap (asleep, away, came back later) adds nothing
WATCHING_S = 75       # "watching now": a live heartbeat this recent


def stats(db, w: Webinar) -> dict:
    """Attendance: who came live, who watched the replay, how long on average, and how many are watching right now."""
    R = WebinarRegistration
    live_n, live_s, replay_n, replay_s = db.execute(select(
        func.count(R.watched_live_at), func.coalesce(func.sum(R.live_seconds), 0),
        func.count(R.watched_replay_at), func.coalesce(func.sum(R.replay_seconds), 0)).where(R.webinar_id == w.id)).one()
    now = 0
    if w.status == "live":   # compared here: SQLite keeps these times as text, with or without a zone
        cut = _now() - timedelta(seconds=WATCHING_S)
        now = sum(1 for t in db.scalars(select(R.seen_at).where(R.webinar_id == w.id, R.seen_mode == "live", R.seen_at.is_not(None)))
                  if _aware(t) >= cut)
    return {"attended_live": live_n, "avg_live_minutes": round(live_s / live_n / 60, 1) if live_n else 0,
            "watched_replay": replay_n, "avg_replay_minutes": round(replay_s / replay_n / 60, 1) if replay_n else 0,
            "watching_now": now, "reactions": reaction_totals(db, w.id)}


def out(db, w: Webinar) -> dict:
    return {"stats": stats(db, w), "id": w.id, "studio_id": w.studio_id, "slug": w.slug, "title": w.title, "description": w.description,
            "starts_at": _aware(w.starts_at).isoformat(), "duration_minutes": w.duration_minutes, "status": w.status,
            "registration_open": w.registration_open, "reminders": w.reminders, "replay_email": w.replay_email, "max_attendees": w.max_attendees, "replay_asset_id": w.replay_asset_id,
            "chat_words": list(w.chat_words or []),
            "registrations": _count(db, w), "waitlisted": _count(db, w, True), "cancelled": w.cancelled or 0, "path": f"/e/{w.slug}",
            "quizzes": sum(1 for c in db.scalars(select(WebinarPoll.correct).where(WebinarPoll.webinar_id == w.id, WebinarPoll.status == "closed")) if c),
            "chats": db.scalar(select(func.count()).select_from(WebinarChat).where(WebinarChat.webinar_id == w.id)) or 0,
            "questions": db.scalar(select(func.count()).select_from(WebinarQuestion).where(WebinarQuestion.webinar_id == w.id)) or 0,
            "polls": db.scalar(select(func.count()).select_from(WebinarPoll).where(WebinarPoll.webinar_id == w.id, WebinarPoll.status != "draft")) or 0}


def _get(db, user, workspace_id, webinar_id, role) -> Webinar:
    require_role(db, user, workspace_id, role)
    w = db.get(Webinar, webinar_id)
    if not w or w.workspace_id != workspace_id:
        raise HTTPException(404, "Webinar not found")
    return w


def _replay(db, w: Webinar) -> Asset | None:
    a = db.get(Asset, w.replay_asset_id) if w.replay_asset_id else None
    return a if a and a.workspace_id == w.workspace_id and a.media_type in ("video", "audio") else None


@router.get("")
def list_webinars(workspace_id: str, studio_id: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    q = select(Webinar).where(Webinar.workspace_id == workspace_id)
    if studio_id:
        q = q.where(Webinar.studio_id == studio_id)
    rows = db.scalars(q.order_by(Webinar.starts_at.desc())).all()
    return [out(db, w) for w in rows]


@router.post("", status_code=201)
def create_webinar(workspace_id: str, body: WebinarIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    s = db.get(Studio, body.studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    w = Webinar(workspace_id=workspace_id, studio_id=s.id, slug=secrets.token_urlsafe(9), title=body.title.strip(),
                description=body.description.strip(), starts_at=_aware(body.starts_at), duration_minutes=body.duration_minutes,
                max_attendees=body.max_attendees, created_by=user.id)
    db.add(w)
    db.add(AuditLog(actor_id=user.id, action="webinar.create", detail={"studio": s.id}))
    db.commit()
    return out(db, w)


@router.patch("/{webinar_id}")
def update_webinar(workspace_id: str, webinar_id: str, body: WebinarPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    data = body.model_dump(exclude_unset=True)
    if "replay_asset_id" in data:
        rid = data.pop("replay_asset_id") or None
        if rid:
            a = db.get(Asset, rid)
            if not a or a.workspace_id != workspace_id or a.media_type not in ("video", "audio"):
                raise HTTPException(422, "Pick a video or audio file from this workspace's library for the replay")
        w.replay_asset_id = rid
    if "chat_words" in data:
        words = data.pop("chat_words")
        if words is not None:
            w.chat_words = clean_words(words)
    was_live = w.status == "live"
    moved = data.get("starts_at") is not None and _aware(data["starts_at"]) != _aware(w.starts_at)
    for k, v in data.items():
        if v is None:
            continue
        setattr(w, k, _aware(v) if k == "starts_at" else v.strip() if isinstance(v, str) and k != "status" else v)
    if moved:   # a new time: reminders go out again for it
        for r in db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id)):
            r.reminded_day_at = r.reminded_soon_at = None
    db.commit()
    if w.status == "ended" and not w.ended_at:
        w.ended_at = _now()
        db.commit()
    elif w.status != "ended" and w.ended_at:   # reopened: it ends again later
        w.ended_at = None
        db.commit()
    if was_live and w.status != "live":
        _send_viewers_out(db, w)
    _promote(db, w)   # more seats (or fewer people): the waiting list moves up
    return out(db, w)


def _send_viewers_out(db, w: Webinar) -> int:
    """Ending the event closes the doors for people already watching too (their room tokens would last hours)."""
    s = db.get(Studio, w.studio_id)
    gone = 0
    try:
        for p in livekit.list_participants(s.room_name):
            if str(p.get("identity", "")).startswith("viewer-"):
                livekit.remove_participant(s.room_name, p["identity"])
                gone += 1
    except Exception:  # noqa: BLE001 - best effort: the live server may be down; new viewers are refused anyway
        log.warning("could not remove webinar viewers from studio %s", s.id)
    return gone


@router.delete("/{webinar_id}", status_code=204)
def delete_webinar(workspace_id: str, webinar_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    db.execute(delete(WebinarQuestion).where(WebinarQuestion.webinar_id == w.id))
    db.execute(delete(WebinarPoll).where(WebinarPoll.webinar_id == w.id))
    db.execute(delete(WebinarChat).where(WebinarChat.webinar_id == w.id))
    db.execute(delete(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id))
    db.delete(w)
    db.commit()
    db.execute(delete(WebinarReaction).where(WebinarReaction.webinar_id == w.id))
    db.commit()
    with _react_lock:
        _reactions.pop(w.id, None)


@router.get("/{webinar_id}/registrations")
def registrations(workspace_id: str, webinar_id: str, format: str = "json", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Who signed up (names and emails: editors only). format=csv for a spreadsheet."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    rows = db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id).order_by(WebinarRegistration.created_at)).all()
    items = [{"name": r.name, "email": r.email, "registered_at": _aware(r.created_at).isoformat(), "waitlisted": r.waitlisted,
              "watched_live": r.watched_live_at is not None, "watched_replay": r.watched_replay_at is not None,
              "live_minutes": round(r.live_seconds / 60, 1), "replay_minutes": round(r.replay_seconds / 60, 1)} for r in rows]
    if format == "csv":
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(["name", "email", "registered_at", "waitlisted", "watched_live", "watched_replay", "live_minutes", "replay_minutes"])
        for i in items:  # a leading = + - @ would run as a formula in a spreadsheet
            wr.writerow([_cell(str(v)) if isinstance(v, str) else v for v in i.values()])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="registrations-{w.slug}.csv"'})
    return {"registrations": items}


# ---------------------------------------------------------------- public side
def _event(db, slug: str) -> Webinar:
    w = db.scalar(select(Webinar).where(Webinar.slug == slug))
    if not w:
        raise HTTPException(404, "Event not found")
    return w


def _can_register(db, w: Webinar) -> str:
    """Empty when registration is possible, else why not."""
    if w.status == "ended":
        return "This event has ended."
    if not w.registration_open:
        return "Registration is closed."
    if _count(db, w) >= w.max_attendees and _count(db, w, True) >= w.max_attendees:
        return "This event and its waiting list are full."
    return ""


def _full(db, w: Webinar) -> bool:
    return _count(db, w) >= w.max_attendees


@public.get("/{slug}")
def event_page(slug: str, db: Session = Depends(get_db)):
    w = _event(db, slug)
    ws = db.get(Workspace, w.workspace_id)
    why = _can_register(db, w)
    return {"title": w.title, "description": w.description, "starts_at": _aware(w.starts_at).isoformat(),
            "duration_minutes": w.duration_minutes, "status": w.status, "host": ws.name if ws else "",
            "can_register": not why, "registration_note": why, "waitlist": not why and _full(db, w), "has_replay": w.status == "ended" and _replay(db, w) is not None}


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tz_offset: int | None = Field(default=None, ge=-840, le=840, description="Minutes east of UTC at the event's start (the browser knows; for email times)")
    tz_label: str = Field(default="", max_length=16)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)


@public.post("/{slug}/register", status_code=201)
def register(slug: str, body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    ratelimit.hit(f"webinar-register:{ip}", 20, 3600, "Too many sign-ups from this network; try later")
    w = _event(db, slug)
    email = str(body.email).strip().lower()
    secret = secrets.token_urlsafe(24)
    r = db.scalar(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id, WebinarRegistration.email == email))
    if r:   # signing up again sends a fresh link (the old one stops working); the answer is the same as for a new sign-up
        if w.status == "ended" and not _replay(db, w):
            raise HTTPException(409, "This event has ended.")
        r.name, r.token_hash, r.token_sealed = body.name.strip(), _hash(secret), secretbox.seal(secret)
        r.tz_offset, r.tz_label = body.tz_offset, body.tz_label.strip()
    else:
        why = _can_register(db, w)
        if why:
            raise HTTPException(409, why)
        r = WebinarRegistration(webinar_id=w.id, name=body.name.strip(), email=email, token_hash=_hash(secret), token_sealed=secretbox.seal(secret),
                                tz_offset=body.tz_offset, tz_label=body.tz_label.strip(), waitlisted=_full(db, w))
        db.add(r)
        db.commit()
        notify.add(db, w.created_by, w.workspace_id, "webinar.registration",
                   f"{r.name} {'joined the waiting list for' if r.waitlisted else 'registered for'} “{w.title}”", "/dashboard")
    db.commit()
    link = f"{settings.app_url}/e/{w.slug}?t={secret}"
    when = local_time(w.starts_at, r.tz_offset, r.tz_label)
    if r.waitlisted:
        mailer.send(email, f"You're on the waiting list: {w.title}",
                    f"Hi {r.name},\n\n\"{w.title}\" on {when} is full, so you're on the waiting list. If a seat opens up you'll get "
                    f"an email and this link will let you watch:\n{link}\n\nNo longer interested? Open the link and choose \"Cancel my registration\".\n")
        return {"token": secret, "name": r.name, "waitlisted": True}
    mailer.send(email, f"You're registered: {w.title}",
                f"Hi {r.name},\n\nYou're registered for \"{w.title}\" on {when}.\n\nYour personal link (keep it to yourself):\n{link}\n\n"
                "Open it at the start time to watch live, or later for the replay if the host shares one.\n"
                f"Add it to Google Calendar: {_google_calendar(w)}\n\n"
                "Can't make it? Open the link and choose \"Cancel my registration\".\n")
    return {"token": secret, "name": r.name, "waitlisted": False}


class WatchIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)


def _registration(db, w: Webinar, token: str) -> WebinarRegistration:
    r = db.scalar(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id, WebinarRegistration.token_hash == _hash(token)))
    if not r:
        raise HTTPException(403, "This link isn't valid for this event. Register to get your own link.")
    return r


@public.post("/{slug}/watch")
def watch(slug: str, body: WatchIn, request: Request, db: Session = Depends(get_db)):
    """What a registered person can see now: the live stage, the replay, or nothing yet."""
    ip = request.client.host if request.client else "?"
    ratelimit.hit(f"webinar-watch:{ip}", 120, 3600)
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    if r.waitlisted and w.status != "ended":
        ahead = db.scalar(select(func.count()).select_from(WebinarRegistration).where(
            WebinarRegistration.webinar_id == w.id, WebinarRegistration.waitlisted.is_(True), WebinarRegistration.created_at < r.created_at)) or 0
        return {"mode": "waitlist", "status": w.status, "name": r.name, "position": ahead + 1}
    if w.status == "live":
        s = db.get(Studio, w.studio_id)
        try:
            tok = livekit.access_token(f"viewer-{r.id[:12]}", r.name, s.room_name, can_publish=False, can_publish_data=False,
                                       hidden=True, ttl=4 * 3600, metadata={"role": "viewer"})
        except livekit.LiveKitNotConfigured as e:
            raise HTTPException(503, str(e))
        r.watched_live_at = r.watched_live_at or _now()
        db.commit()
        return {"mode": "live", "url": settings.livekit_url, "token": tok, "name": r.name}
    if w.status == "ended" and _replay(db, w):
        r.watched_replay_at = r.watched_replay_at or _now()
        db.commit()
        return {"mode": "replay", "src": f"/api/v1/events/{w.slug}/replay?t={body.token}", "name": r.name}
    return {"mode": "wait", "status": w.status, "name": r.name}


class BeatIn(WatchIn):
    mode: str = Field(pattern="^(live|replay)$")
    left: bool = False   # the last beat, sent when they stop watching: counts the time, then they're no longer "watching now"


@public.post("/{slug}/heartbeat", status_code=204)
def heartbeat(slug: str, body: BeatIn, db: Session = Depends(get_db)):
    """The event page says "still watching" every 30 s. Counts toward attendance time; a beat for something that isn't
    on (live after the end, a replay before there is one) is ignored."""
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    ratelimit.hit(f"webinar-beat:{r.id}", 6, 60)
    if (body.mode == "live") != (w.status == "live") or (body.mode == "replay" and not _replay(db, w)):
        return Response(status_code=204)
    now = _now()
    if r.seen_at is not None and r.seen_mode == body.mode:
        gap = (now - _aware(r.seen_at)).total_seconds()
        if 0 < gap <= BEAT_MAX:
            add = int(gap)
            if body.mode == "live":
                r.live_seconds += add
            else:
                r.replay_seconds += add
    r.seen_at, r.seen_mode = now, ("" if body.left else body.mode)
    db.commit()
    return Response(status_code=204)


@public.post("/{slug}/cancel", status_code=204)
def cancel(slug: str, body: WatchIn, db: Session = Depends(get_db)):
    """Someone takes back their registration: their name, email, link, questions and votes are deleted (their place
    frees up). Signing up again later is a fresh registration."""
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    db.execute(delete(WebinarQuestion).where(WebinarQuestion.webinar_id == w.id, WebinarQuestion.registration_id == r.id))
    for q in db.scalars(select(WebinarQuestion).where(WebinarQuestion.webinar_id == w.id)):
        if r.id in (q.votes or []):
            q.votes = [x for x in q.votes if x != r.id]
    for p in db.scalars(select(WebinarPoll).where(WebinarPoll.webinar_id == w.id)):
        if r.id in (p.votes or {}):
            p.votes = {k: v for k, v in p.votes.items() if k != r.id}
    db.execute(delete(WebinarChat).where(WebinarChat.webinar_id == w.id, WebinarChat.registration_id == r.id))
    email, name, when = r.email, _first(r.name), local_time(w.starts_at, r.tz_offset, r.tz_label)
    was_waiting = bool(r.waitlisted)
    w.cancelled = (w.cancelled or 0) + 1
    db.delete(r)
    db.commit()
    _promote(db, w)
    again = (f"Changed your mind? Register again (if there's still room): {settings.app_url}/e/{w.slug}\n\n"
             if w.status != "ended" else "")
    mailer.send(email, f"Cancelled: {w.title}",
                f"Hi {name},\n\nYou've cancelled your {'place on the waiting list' if was_waiting else 'registration'} for \"{w.title}\" "
                f"({when}).\n\nYour personal link no longer works, and your name, email, questions and votes for this "
                f"event have been deleted.\n\n{again}"
                "If you didn't do this, someone with your link did; you can register again from the event page.\n")
    return Response(status_code=204)


@public.get("/{slug}/replay")
def replay(slug: str, t: str, db: Session = Depends(get_db)):
    w = _event(db, slug)
    _registration(db, w, t)
    a = _replay(db, w) if w.status == "ended" else None
    if not a:
        raise HTTPException(404, "No replay")
    return FileResponse(storage.path(a.storage_key), media_type=a.mime, headers={"Cache-Control": "private, no-store"})


# ---------------------------------------------------------------- audience questions
MAX_QUESTIONS = 1000


def _first(name: str) -> str:
    return (name.split() or [""])[0][:40]


def _q_out(q: WebinarQuestion, names: dict, me: str = "", host: bool = False, words: list[str] | None = None) -> dict:
    """`words`: the webinar's blocked words, masked here as in the chat (the host's list too, so a question put on
    screen from the host's panel shows them masked)."""
    o = {"id": q.id, "text": mask_words(q.text, words or []), "status": q.status, "votes": len(q.votes or []), "created_at": _aware(q.created_at).isoformat(),
         "name": names.get(q.registration_id, "") if host else _first(names.get(q.registration_id, ""))}
    if me:
        o["mine"], o["voted"] = q.registration_id == me, me in (q.votes or [])
    return o


def _questions(db, w: Webinar, with_hidden: bool):
    q = select(WebinarQuestion).where(WebinarQuestion.webinar_id == w.id)
    if not with_hidden:
        q = q.where(WebinarQuestion.status != "hidden")
    rows = db.scalars(q).all()
    names = dict(db.execute(select(WebinarRegistration.id, WebinarRegistration.name).where(WebinarRegistration.webinar_id == w.id)).all())
    # open first, most votes first, then oldest; answered after
    rows.sort(key=lambda r: (r.status != "open", -len(r.votes or []), _aware(r.created_at)))
    return rows, names


class AskIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)
    text: str = Field(min_length=1, max_length=500)


@public.get("/{slug}/questions")
def public_questions(slug: str, t: str, db: Session = Depends(get_db)):
    """Questions everyone registered can see (hidden ones left out), with first names only."""
    w = _event(db, slug)
    r = _registration(db, w, t)
    rows, names = _questions(db, w, with_hidden=False)
    return {"questions": [_q_out(q, names, r.id, words=w.chat_words) for q in rows], "can_ask": w.status != "ended"}


@public.post("/{slug}/questions", status_code=201)
def ask(slug: str, body: AskIn, db: Session = Depends(get_db)):
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    if w.status == "ended":
        raise HTTPException(409, "This event has ended.")
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(422, "Write a question first")
    ratelimit.hit(f"webinar-ask:{r.id}", 5, 600, "You've sent several questions in a row; wait a few minutes")
    n = db.scalar(select(func.count()).select_from(WebinarQuestion).where(WebinarQuestion.webinar_id == w.id)) or 0
    if n >= MAX_QUESTIONS:
        raise HTTPException(409, "This event isn't taking more questions.")
    q = WebinarQuestion(webinar_id=w.id, registration_id=r.id, text=text[:500], votes=[])
    db.add(q)
    db.commit()
    return _q_out(q, {r.id: r.name}, r.id, words=w.chat_words)


class VoteIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)


@public.post("/{slug}/questions/{question_id}/vote")
def vote(slug: str, question_id: str, body: VoteIn, db: Session = Depends(get_db)):
    """Upvote, or take the upvote back."""
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    q = db.get(WebinarQuestion, question_id)
    if not q or q.webinar_id != w.id or q.status == "hidden":
        raise HTTPException(404, "Question not found")
    v = list(q.votes or [])
    q.votes = [x for x in v if x != r.id] if r.id in v else v + [r.id]
    db.commit()
    return {"votes": len(q.votes), "voted": r.id in q.votes}


@router.get("/{webinar_id}/questions")
def host_questions(workspace_id: str, webinar_id: str, format: str = "json", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every question, hidden ones too, with full names: for the host and co-workers in the workspace.
    format=csv: a spreadsheet, oldest first (asked_at, name, question, status, upvotes), with the word filter applied."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    rows, names = _questions(db, w, with_hidden=True)
    if format == "csv":
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(["asked_at", "name", "question", "status", "upvotes"])
        for q in sorted(rows, key=lambda q: _aware(q.created_at)):
            o = _q_out(q, names, host=True, words=w.chat_words)
            wr.writerow([_cell(x) for x in (o["created_at"], o["name"], o["text"], o["status"], o["votes"])])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="questions-{w.slug}.csv"'})
    return {"questions": [_q_out(q, names, host=True, words=w.chat_words) for q in rows]}


class QuestionPatch(BaseModel):
    status: str = Field(pattern="^(open|answered|hidden)$")


@router.patch("/{webinar_id}/questions/{question_id}")
def set_question(workspace_id: str, webinar_id: str, question_id: str, body: QuestionPatch, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    q = db.get(WebinarQuestion, question_id)
    if not q or q.webinar_id != w.id:
        raise HTTPException(404, "Question not found")
    q.status = body.status
    db.commit()
    return {"id": q.id, "status": q.status}


# ---------------------------------------------------------------- polls
MAX_POLLS = 50


def _picks(v) -> list[int]:
    """A stored vote as a list of answer indexes (a single-answer poll stores one index)."""
    return [i for i in (v if isinstance(v, list) else [v]) if isinstance(i, int) and not isinstance(i, bool)]


def _tally(p: WebinarPoll) -> list[int]:
    n = [0] * len(p.options)
    for v in (p.votes or {}).values():
        for i in _picks(v):
            if 0 <= i < len(n):
                n[i] += 1
    return n


def _p_out(p: WebinarPoll, me: str | None = None) -> dict:
    """me None: the host's view (always the counts). A viewer sees the counts once they've voted or the poll is closed."""
    o = {"id": p.id, "question": p.question, "options": list(p.options), "status": p.status, "total": len(p.votes or {}),
         "multi": bool(p.multi), "quiz": bool(p.correct), "created_at": _aware(p.created_at).isoformat()}
    mine = (p.votes or {}).get(me) if me else None
    if p.correct and (me is None or p.status == "closed"):   # viewers learn the right answers once it's closed
        o["correct"] = sorted(p.correct)
        if me is not None:
            o["got_it"] = None if mine is None else sorted(_picks(mine)) == sorted(p.correct)
        else:
            o["right"] = sum(1 for v in (p.votes or {}).values() if sorted(_picks(v)) == sorted(p.correct))
    if me is not None:   # total counts voters; with multi, the counts can add up to more
        o["my_votes"] = _picks(mine) if mine is not None else []
        o["my_vote"] = None if mine is None else (o["my_votes"][0] if o["my_votes"] and not p.multi else None)
    if me is None or mine is not None or p.status == "closed":
        o["counts"] = _tally(p)
    return o


def _polls(db, w: Webinar, drafts: bool) -> list[WebinarPoll]:
    q = select(WebinarPoll).where(WebinarPoll.webinar_id == w.id)
    if not drafts:
        q = q.where(WebinarPoll.status != "draft")
    rows = db.scalars(q).all()
    order = {"open": 0, "draft": 1, "closed": 2}
    return sorted(rows, key=lambda p: (order.get(p.status, 3), -_aware(p.created_at).timestamp()))


def _scores(polls: list[WebinarPoll]) -> tuple[dict[str, int], int]:
    """Right answers per registration across the closed quizzes, and how many closed quizzes there are."""
    quizzes = [p for p in polls if p.correct and p.status == "closed"]
    right: dict[str, int] = {}
    for p in quizzes:
        want = sorted(p.correct)
        for who, v in (p.votes or {}).items():
            if sorted(_picks(v)) == want:
                right[who] = right.get(who, 0) + 1
    return right, len(quizzes)


class PollIn(BaseModel):
    question: str = Field(min_length=1, max_length=200)
    options: list[str] = Field(min_length=2, max_length=6)
    multi: bool = Field(default=False, description="Viewers may pick more than one answer")
    correct: list[int] = Field(default=[], max_length=6, description="Quiz: the right answers (one unless multi); shown to viewers once the poll closes")


class PollPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(draft|open|closed)$")
    correct: list[int] | None = Field(default=None, max_length=6, description="Quiz answers; [] makes it an ordinary poll")


def _correct(picks: list[int], n: int, multi: bool) -> list[int]:
    c = sorted(set(picks))
    if any(i < 0 or i >= n for i in c) or (len(c) > 1 and not multi):
        raise HTTPException(422, "Mark one right answer (or several when viewers can pick more than one), from the answers given")
    return c


@router.get("/{webinar_id}/polls")
def host_polls(workspace_id: str, webinar_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    return {"polls": [_p_out(p) for p in _polls(db, w, drafts=True)]}


def _cell(v):
    """A CSV cell: text starting with = + - @ would run as a formula in a spreadsheet, so it gets a leading '."""
    return ("'" + v) if isinstance(v, str) and v and v[0] in "=+-@" else v


@router.get("/{webinar_id}/poll-results")
def poll_results(workspace_id: str, webinar_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every poll and quiz that was put to the audience (drafts left out), oldest first, as a CSV for a spreadsheet:
    one row per answer with its votes and share of the voters, and for quizzes which answers were right.
    Counts only: who voted for what is not in it."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    rows = sorted(_polls(db, w, drafts=False), key=lambda p: _aware(p.created_at))
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["poll", "question", "kind", "status", "voters", "answer", "votes", "share_of_voters", "right_answer", "got_it_right"])
    for n, p in enumerate(rows, 1):
        counts, voters = _tally(p), len(p.votes or {})
        kind = ("quiz" if p.correct else "poll") + (", several answers" if p.multi else "")
        right = sum(1 for v in (p.votes or {}).values() if sorted(_picks(v)) == sorted(p.correct)) if p.correct else ""
        for i, ans in enumerate(p.options):
            wr.writerow([_cell(x) for x in (n, p.question, kind, p.status, voters, ans, counts[i],
                         f"{round(100 * counts[i] / voters)}%" if voters else "0%",
                         ("yes" if i in p.correct else "no") if p.correct else "", right if i == 0 else "")])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="poll-results-{w.slug}.csv"'})


@router.get("/{webinar_id}/quiz-scores")
def quiz_scores(workspace_id: str, webinar_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The leaderboard over the closed quizzes: the 10 people with the most right answers (ties by who joined first),
    full names, for the host's side."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    right, n = _scores(_polls(db, w, drafts=False))
    regs = {r.id: r for r in db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id, WebinarRegistration.id.in_(list(right))))} if right else {}
    rows = sorted((r for r in regs.values()), key=lambda r: (-right[r.id], _aware(r.created_at)))[:10]
    return {"quizzes": n, "players": len(regs), "top": [{"name": r.name, "right": right[r.id]} for r in rows]}


@router.post("/{webinar_id}/polls", status_code=201)
def create_poll(workspace_id: str, webinar_id: str, body: PollIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    opts = [" ".join(o.split())[:80] for o in body.options]
    opts = [o for o in opts if o]
    question = " ".join(body.question.split())
    if not question or len(opts) < 2 or len({o.lower() for o in opts}) != len(opts):
        raise HTTPException(422, "A poll needs a question and at least two different answers")
    if (db.scalar(select(func.count()).select_from(WebinarPoll).where(WebinarPoll.webinar_id == w.id)) or 0) >= MAX_POLLS:
        raise HTTPException(409, f"A webinar can have up to {MAX_POLLS} polls")
    p = WebinarPoll(webinar_id=w.id, question=question, options=opts, votes={}, multi=body.multi, correct=_correct(body.correct, len(opts), body.multi))
    db.add(p)
    db.commit()
    return _p_out(p)


@router.patch("/{webinar_id}/polls/{poll_id}")
def set_poll(workspace_id: str, webinar_id: str, poll_id: str, body: PollPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Open it (viewers can vote), close it (everyone sees the results), or take it back to a draft (hidden again)."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    p = db.get(WebinarPoll, poll_id)
    if not p or p.webinar_id != w.id:
        raise HTTPException(404, "Poll not found")
    if body.status is not None:
        p.status = body.status
    if body.correct is not None:
        p.correct = _correct(body.correct, len(p.options), p.multi)
    db.commit()
    return _p_out(p)


@router.delete("/{webinar_id}/polls/{poll_id}", status_code=204)
def delete_poll(workspace_id: str, webinar_id: str, poll_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    p = db.get(WebinarPoll, poll_id)
    if not p or p.webinar_id != w.id:
        raise HTTPException(404, "Poll not found")
    db.delete(p)
    db.commit()
    return Response(status_code=204)


@public.get("/{slug}/polls")
def public_polls(slug: str, t: str, db: Session = Depends(get_db)):
    """Open and closed polls (not drafts) for someone registered."""
    w = _event(db, slug)
    r = _registration(db, w, t)
    polls = _polls(db, w, drafts=False)
    right, n = _scores(polls)
    return {"polls": [_p_out(p, r.id) for p in polls], "score": {"right": right.get(r.id, 0), "of": n}}


class PollVoteIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)
    option: int | None = Field(default=None, ge=0, le=5, description="The answer, for a single-answer poll")
    options: list[int] | None = Field(default=None, max_length=6, description="The answers picked, for a poll that allows several (at least one)")


@public.post("/{slug}/polls/{poll_id}/vote")
def poll_vote(slug: str, poll_id: str, body: PollVoteIn, db: Session = Depends(get_db)):
    """One vote per person (on a multi poll, one set of answers); voting again changes it. Only while the poll is open."""
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    ratelimit.hit(f"webinar-poll:{r.id}", 20, 60)
    p = db.get(WebinarPoll, poll_id)
    if not p or p.webinar_id != w.id or p.status == "draft":
        raise HTTPException(404, "Poll not found")
    if p.status != "open":
        raise HTTPException(409, "This poll is closed")
    picks = body.options if body.options is not None else ([body.option] if body.option is not None else [])
    if not picks:
        raise HTTPException(422, "Pick an answer")
    if any(i < 0 or i >= len(p.options) for i in picks):
        raise HTTPException(422, "No such answer")
    if not p.multi and len(picks) > 1:
        raise HTTPException(422, "This poll takes one answer")
    p.votes = {**(p.votes or {}), r.id: sorted(set(picks)) if p.multi else picks[0]}
    db.commit()
    return _p_out(p, r.id)


# ---------------------------------------------------------------- chat
MAX_CHAT = 5000      # messages per webinar
CHAT_PAGE = 100      # newest messages sent to a page that just opened; later it asks for what came after


MAX_WORDS = 100


def clean_words(words: list[str]) -> list[str]:
    """The host's blocked words as kept: trimmed, spaces collapsed, lower-case, 40 characters at most, no repeats, up to
    MAX_WORDS (the same rules as the studio chat's list, lib/chat.ts cleanWords)."""
    out: list[str] = []
    for w in words:
        x = " ".join(str(w).split()).lower()[:40].strip()
        if x and x not in out:
            out.append(x)
        if len(out) >= MAX_WORDS:
            break
    return out


def mask_words(text: str, words: list[str]) -> str:
    """Each blocked word or phrase, as a whole word in any letter case, becomes asterisks of the same length ("class"
    leaves "classic" alone). Done as messages are sent out, so a word added later hides it in earlier messages too."""
    if not words:
        return text
    alts = "|".join(re.escape(w).replace(r"\ ", r"\s+").replace(" ", r"\s+") for w in sorted(words, key=len, reverse=True))
    return re.sub(rf"(?<![^\W_])(?:{alts})(?![^\W_])", lambda m: "*" * len(m.group(0)), text, flags=re.IGNORECASE)


QUOTE = 80   # characters of the answered message shown with a reply


def _quotes(db, msgs: list[WebinarChat]) -> dict[int, WebinarChat]:
    """The messages these replies answer, in one query."""
    ids = {m.reply_to for m in msgs if m.reply_to}
    return {q.id: q for q in db.scalars(select(WebinarChat).where(WebinarChat.id.in_(ids)))} if ids else {}


CHAT_EMOJI = ("👍", "❤️", "😂", "🎉", "👀")
REACTED_SCAN = 200   # each chat poll carries the current reactions of the newest this many messages


def _likes(m: WebinarChat, voter: str) -> dict:
    """{"counts": {emoji: n}, "mine": [emoji]} for a message (counts in CHAT_EMOJI order, empty ones left out)."""
    r = m.reactions or {}
    return {"counts": {e: len(r[e]) for e in CHAT_EMOJI if r.get(e)}, "mine": [e for e in CHAT_EMOJI if voter and voter in r.get(e, [])]}


def _reacted(db, w: Webinar, voter: str, with_hidden: bool) -> dict[str, dict]:
    """The reactions of recent messages that have any, by message id: pages only fetch new messages, so the counts
    of older ones come along with every poll."""
    q = select(WebinarChat).where(WebinarChat.webinar_id == w.id)
    if not with_hidden:
        q = q.where(WebinarChat.hidden.is_(False))
    return {str(m.id): _likes(m, voter) for m in db.scalars(q.order_by(WebinarChat.id.desc()).limit(REACTED_SCAN)) if m.reactions}


def _c_out(m: WebinarChat, me: str = "", host: bool = False, words: list[str] | None = None,
           quotes: dict[int, WebinarChat] | None = None, voter: str = "") -> dict:
    o = {"id": m.id, "name": m.name, "text": mask_words(m.text, words or []), "host": bool(m.user_id), "created_at": _aware(m.created_at).isoformat()}
    if m.reactions:
        o["reactions"] = _likes(m, voter or me)
    if m.reply_to:   # a short quote of what it answers; one the host hid shows only that it's gone
        q = (quotes or {}).get(m.reply_to)
        o["reply_to"] = ({"id": m.reply_to, "gone": True} if not q or (q.hidden and not host)
                         else {"id": q.id, "name": q.name, "host": bool(q.user_id), "text": mask_words(q.text, words or [])[:QUOTE]})
    if host:
        o["hidden"] = m.hidden
    elif me:
        o["mine"] = m.registration_id == me
    return o


def _chat(db, w: Webinar, after: int, with_hidden: bool) -> list[WebinarChat]:
    q = select(WebinarChat).where(WebinarChat.webinar_id == w.id, WebinarChat.id > after)
    if not with_hidden:
        q = q.where(WebinarChat.hidden.is_(False))
    return list(reversed(db.scalars(q.order_by(WebinarChat.id.desc()).limit(CHAT_PAGE)).all()))


def _post(db, w: Webinar, name: str, text: str, registration_id: str = "", user_id: str = "", reply_to: int | None = None) -> WebinarChat:
    text = " ".join(text.split())[:300]
    if not text:
        raise HTTPException(422, "Write a message first")
    if reply_to is not None:
        q = db.get(WebinarChat, reply_to)
        if not q or q.webinar_id != w.id or q.hidden:
            raise HTTPException(422, "That message is no longer in the chat")
    if (db.scalar(select(func.count()).select_from(WebinarChat).where(WebinarChat.webinar_id == w.id)) or 0) >= MAX_CHAT:
        raise HTTPException(409, "The chat is full for this event")
    m = WebinarChat(webinar_id=w.id, registration_id=registration_id, user_id=user_id, name=name[:80], text=text, reply_to=reply_to)
    db.add(m)
    db.commit()
    return m


class ChatIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)
    text: str = Field(min_length=1, max_length=300)
    reply_to: int | None = Field(default=None, ge=1, description="The id of the message this answers")


@public.get("/{slug}/chat")
def public_chat(slug: str, t: str, after: int = 0, db: Session = Depends(get_db)):
    """Messages after `after` (the newest 100 when 0), first names only; open while the event is live."""
    w = _event(db, slug)
    r = _registration(db, w, t)
    removed = db.scalars(select(WebinarChat.id).where(WebinarChat.webinar_id == w.id, WebinarChat.hidden.is_(True))
                         .order_by(WebinarChat.id.desc()).limit(200)).all()
    msgs = _chat(db, w, after, False)
    quotes = _quotes(db, msgs)
    return {"messages": [_c_out(m, r.id, words=w.chat_words, quotes=quotes) for m in msgs], "removed": list(removed),
            "open": w.status == "live" and not r.waitlisted, "reactions": _reacted(db, w, r.id, False)}


@public.post("/{slug}/chat", status_code=201)
def send_chat(slug: str, body: ChatIn, db: Session = Depends(get_db)):
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    if w.status != "live":
        raise HTTPException(409, "The chat is open while the event is live")
    if r.waitlisted:
        raise HTTPException(403, "You're on the waiting list")
    ratelimit.hit(f"webinar-chat:{r.id}", 8, 30, "You're sending messages quickly; wait a moment")
    m = _post(db, w, _first(r.name), body.text, registration_id=r.id, reply_to=body.reply_to)
    return _c_out(m, r.id, words=w.chat_words, quotes=_quotes(db, [m]))


@router.get("/{webinar_id}/chat")
def host_chat(workspace_id: str, webinar_id: str, after: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    msgs = _chat(db, w, after, True)
    quotes = _quotes(db, msgs)
    me = "u:" + user.id
    return {"messages": [_c_out(m, host=True, words=w.chat_words, quotes=quotes, voter=me) for m in msgs], "reactions": _reacted(db, w, me, True)}


@router.get("/{webinar_id}/chat-transcript")
def chat_transcript(workspace_id: str, webinar_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The whole chat as a CSV, in order: removed messages too (marked), viewers with their full registered names,
    blocked words masked as in the event, the message each one answered, and how many reactions it got."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    msgs = db.scalars(select(WebinarChat).where(WebinarChat.webinar_id == w.id).order_by(WebinarChat.id)).all()
    ids = {m.registration_id for m in msgs if m.registration_id}
    full = {r.id: r.name for r in db.scalars(select(WebinarRegistration).where(WebinarRegistration.id.in_(list(ids))))} if ids else {}
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["message", "sent_at", "from", "name", "text", "reply_to", "reactions", "removed"])
    for m in msgs:
        name = m.name if m.user_id else full.get(m.registration_id, m.name)
        wr.writerow([_cell(x) for x in (m.id, _aware(m.created_at).isoformat(), "host" if m.user_id else "viewer", name,
                     mask_words(m.text, w.chat_words or []), m.reply_to or "", sum(len(v) for v in (m.reactions or {}).values()),
                     "yes" if m.hidden else "no")])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="chat-{w.slug}.csv"'})


class HostChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    reply_to: int | None = Field(default=None, ge=1, description="The id of the message this answers")


@router.post("/{webinar_id}/chat", status_code=201)
def host_send_chat(workspace_id: str, webinar_id: str, body: HostChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    ratelimit.hit(f"webinar-chat-host:{user.id}", 20, 30)
    m = _post(db, w, (user.name or "Host").strip() or "Host", body.text, user_id=user.id, reply_to=body.reply_to)
    return _c_out(m, host=True, words=w.chat_words, quotes=_quotes(db, [m]))


class ChatPatch(BaseModel):
    hidden: bool


@router.patch("/{webinar_id}/chat/{message_id}")
def moderate_chat(workspace_id: str, webinar_id: str, message_id: int, body: ChatPatch, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Hide a message from viewers (or bring it back). Open pages drop it at their next refresh (the public list
    carries the ids of removed messages); one brought back reappears when a page reloads."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    m = db.get(WebinarChat, message_id)
    if not m or m.webinar_id != w.id:
        raise HTTPException(404, "Message not found")
    m.hidden = body.hidden
    db.commit()
    return _c_out(m, host=True, words=w.chat_words, quotes=_quotes(db, [m]))


def _toggle(db, w: Webinar, message_id: int, emoji: str, voter: str) -> WebinarChat:
    """Add this person's emoji to a message, or take it off again."""
    if emoji not in CHAT_EMOJI:
        raise HTTPException(422, f"React with one of {' '.join(CHAT_EMOJI)}")
    m = db.get(WebinarChat, message_id)
    if not m or m.webinar_id != w.id or (m.hidden and not voter.startswith("u:")):
        raise HTTPException(404, "That message is no longer in the chat")
    r = {k: list(v) for k, v in (m.reactions or {}).items()}
    who = r.setdefault(emoji, [])
    who.remove(voter) if voter in who else who.append(voter)
    m.reactions = {k: v for k, v in r.items() if v}
    db.commit()
    return m


class ChatReactIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)
    emoji: str = Field(max_length=8)


@public.post("/{slug}/chat/{message_id}/react")
def react_chat(slug: str, message_id: int, body: ChatReactIn, db: Session = Depends(get_db)):
    """A viewer's emoji on a message (sending the same one again takes it off); open while the event is live."""
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    if w.status != "live" or r.waitlisted:
        raise HTTPException(409, "The chat is open while the event is live")
    ratelimit.hit(f"webinar-chat-react:{r.id}", 20, 30, "You're reacting quickly; wait a moment")
    return _likes(_toggle(db, w, message_id, body.emoji, r.id), r.id)


class HostReactIn(BaseModel):
    emoji: str = Field(max_length=8)


@router.post("/{webinar_id}/chat/{message_id}/react")
def host_react_chat(workspace_id: str, webinar_id: str, message_id: int, body: HostReactIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    w = _get(db, user, workspace_id, webinar_id, "editor")
    ratelimit.hit(f"webinar-chat-react-host:{user.id}", 40, 30)
    return _likes(_toggle(db, w, message_id, body.emoji, "u:" + user.id), "u:" + user.id)


# ---------------------------------------------------------------- reactions
# The last few seconds' taps are kept in this process's memory (like the rate limiter): each webinar keeps the last
# REACT_KEEP taps as (sequence number, emoji); pages ask for what came after the number they last saw. The totals are in
# the database (webinar_reactions), so they survive a restart and appear in the attendance stats.
REACTIONS = ("👏", "❤️", "😂", "🎉", "🔥", "👍")
REACT_KEEP = 500
_reactions: dict[str, list[tuple[int, str]]] = {}
_react_seq = [0]
_react_lock = threading.Lock()


class ReactIn(BaseModel):
    token: str = Field(min_length=10, max_length=80)
    emoji: str = Field(max_length=8)


@public.post("/{slug}/react", status_code=204)
def react(slug: str, body: ReactIn, db: Session = Depends(get_db)):
    w = _event(db, slug)
    r = _registration(db, w, body.token)
    if w.status != "live" or r.waitlisted:
        raise HTTPException(409, "Reactions are open while the event is live")
    if body.emoji not in REACTIONS:
        raise HTTPException(422, "Pick one of the reactions")
    ratelimit.hit(f"webinar-react:{r.id}", 10, 10, "That's a lot of reactions; give it a second")
    with _react_lock:
        _react_seq[0] += 1
        lst = _reactions.setdefault(w.id, [])
        lst.append((_react_seq[0], body.emoji))
        del lst[:-REACT_KEEP]
    R = WebinarReaction   # one atomic +1 in the database
    if not db.execute(update(R).where(R.webinar_id == w.id, R.emoji == body.emoji).values(count=R.count + 1)).rowcount:
        try:
            db.add(R(webinar_id=w.id, emoji=body.emoji, count=1)); db.commit()
        except IntegrityError:   # someone else's first tap of this emoji got there first
            db.rollback()
            db.execute(update(R).where(R.webinar_id == w.id, R.emoji == body.emoji).values(count=R.count + 1))
    db.commit()
    return Response(status_code=204)


def reaction_totals(db, webinar_id: str) -> dict[str, int]:
    rows = db.execute(select(WebinarReaction.emoji, WebinarReaction.count).where(WebinarReaction.webinar_id == webinar_id)).all()
    return {e: n for e, n in sorted(rows, key=lambda r: REACTIONS.index(r[0]) if r[0] in REACTIONS else 99) if n}


@public.get("/{slug}/reactions")
def reactions(slug: str, t: str, after: int = -1, db: Session = Depends(get_db)):
    """Counts of each reaction since `after` (a page that just opened sends -1 and gets none, only where to start)."""
    w = _event(db, slug)
    _registration(db, w, t)
    with _react_lock:
        lst = list(_reactions.get(w.id, []))
        seq = _react_seq[0]
    counts: dict[str, int] = {}
    if after >= 0:
        for n, e in lst:
            if n > after:
                counts[e] = counts.get(e, 0) + 1
    return {"counts": counts, "seq": seq, "choices": list(REACTIONS), "open": w.status == "live"}


def _since(db, w_id: str, after: int) -> tuple[dict[str, int], dict[str, int], int]:
    with _react_lock:
        lst = list(_reactions.get(w_id, []))
        seq = _react_seq[0]
    totals = reaction_totals(db, w_id)
    counts: dict[str, int] = {}
    if after >= 0:
        for n, e in lst:
            if n > after:
                counts[e] = counts.get(e, 0) + 1
    return counts, totals, seq


@router.get("/{webinar_id}/reactions")
def host_reactions(workspace_id: str, webinar_id: str, after: int = -1, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """For the studio: how the audience is reacting. `counts` are the taps since `after`, `totals` every tap so far."""
    w = _get(db, user, workspace_id, webinar_id, "editor")
    counts, totals, seq = _since(db, w.id, after)
    return {"counts": counts, "totals": totals, "seq": seq, "choices": list(REACTIONS)}


# ---------------------------------------------------------------- reminder emails
DAY_BEFORE = timedelta(hours=24)     # the "tomorrow" reminder goes out once less than this is left...
DAY_MIN_LEFT = timedelta(hours=2)    # ...but not this close to the start (the "soon" one covers that)
SOON = timedelta(minutes=15)         # the "starting soon" reminder
SOON_LATE = timedelta(minutes=10)    # still worth sending this long after the start time (doors often open late)
FRESH = timedelta(hours=1)           # people who signed up within this window don't get the day-before reminder
MAX_PER_RUN = 300


def _link(w: Webinar, r: WebinarRegistration) -> str:
    try:
        secret = secretbox.unseal(r.token_sealed) if r.token_sealed else ""
    except ValueError:   # the server's secret key changed: send the plain page (signing up again gives a new link)
        secret = ""
    return f"{settings.app_url}/e/{w.slug}" + (f"?t={secret}" if secret else "")


def send_reminders(db, now: datetime | None = None) -> int:
    """Email registrants a day before and ~15 minutes before each webinar that has reminders on. Each reminder goes
    to each person once per start time (moving the start sends them again). Returns how many went out."""
    now = now or _now()
    sent = 0
    rows = db.scalars(select(Webinar).where(Webinar.status != "ended", Webinar.reminders.is_(True),
                                            Webinar.starts_at > now - SOON_LATE, Webinar.starts_at <= now + DAY_BEFORE)).all()
    for w in rows:
        start = _aware(w.starts_at)
        left = start - now
        soon = left <= SOON
        if not soon and left <= DAY_MIN_LEFT:
            continue
        col = WebinarRegistration.reminded_soon_at if soon else WebinarRegistration.reminded_day_at
        regs = db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id, col.is_(None),
                                                            WebinarRegistration.waitlisted.is_(False))).all()
        for r in regs:
            when = local_time(start, r.tz_offset, r.tz_label, year=False)
            if sent >= MAX_PER_RUN:
                db.commit()
                return sent
            if soon:
                r.reminded_soon_at = now
                r.reminded_day_at = r.reminded_day_at or now   # never a "tomorrow" email after the "soon" one
                subject = f"Starting soon: {w.title}"
                body = (f"Hi {r.name},\n\n\"{w.title}\" starts {'now' if left <= timedelta(0) else 'in a few minutes'} ({when}).\n\n"
                        f"Watch here (your personal link):\n{_link(w, r)}\n")
            else:
                if _aware(r.created_at) > now - FRESH:
                    continue   # they only just signed up
                r.reminded_day_at = now
                subject = f"Tomorrow: {w.title}" if left > timedelta(hours=12) else f"Later today: {w.title}"
                body = (f"Hi {r.name},\n\nA reminder that \"{w.title}\" is on {when}.\n\n"
                        f"Your personal link:\n{_link(w, r)}\n\nYou'll get another email just before it starts.\n")
            db.commit()   # marked first: a crash mid-send never emails the same person twice
            mailer.send(r.email, subject, body)
            sent += 1
    return sent + send_replay_emails(db, now, MAX_PER_RUN - sent)


REPLAY_WINDOW = timedelta(days=7)   # a replay added later than this after the end goes out without an email


def send_replay_emails(db, now: datetime, budget: int) -> int:
    """Once a webinar has ended and has a replay, email each registrant once: thanks to those who came live, a "sorry we
    missed you" to the rest, both with their personal link to the replay."""
    sent = 0
    rows = db.scalars(select(Webinar).where(Webinar.status == "ended", Webinar.replay_email.is_(True), Webinar.replay_asset_id.is_not(None),
                                            Webinar.ended_at.is_not(None))).all()
    for w in rows:
        if _aware(w.ended_at) < now - REPLAY_WINDOW or not _replay(db, w):
            continue
        for r in db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == w.id, WebinarRegistration.replay_sent_at.is_(None))).all():
            if sent >= budget:
                db.commit()
                return sent
            r.replay_sent_at = now
            came = r.watched_live_at is not None
            subject = f"Replay: {w.title}" if came else f"You missed it, but the replay of \"{w.title}\" is ready"
            body = (f"Hi {r.name},\n\n" + (f"Thanks for joining \"{w.title}\". The replay is ready if you'd like to watch it again"
                                            if came else f"Sorry we missed you at \"{w.title}\". The replay is ready")
                    + f":\n{_link(w, r)}\n\nThat link is personal to you.\n")
            db.commit()
            mailer.send(r.email, subject, body)
            sent += 1
    return sent


def start_watch(every: int = 60) -> threading.Event:
    from ..db import SessionLocal
    stop = threading.Event()

    def run():
        while not stop.wait(every):
            try:
                with SessionLocal() as db:
                    n = send_reminders(db)
                    if n:
                        log.info("sent %d webinar reminders", n)
            except Exception:  # noqa: BLE001
                log.exception("webinar reminder run failed")
    threading.Thread(target=run, name="webinar-reminders", daemon=True).start()
    return stop
