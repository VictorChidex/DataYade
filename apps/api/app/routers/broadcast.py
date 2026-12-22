import ipaddress
import logging
import socket
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, cast, func, or_, select, update
from sqlalchemy.orm import Session

from .. import guard, livekit, notify, secretbox, usage
from . import stage as stage_router
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role, verified_user
from ..models import AuditLog, Broadcast, Studio, StreamDestination, User

log = logging.getLogger("datayade.broadcast")
router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["broadcast"])

PLATFORM_URLS = {"youtube": "rtmp://a.rtmp.youtube.com/live2", "twitch": "rtmp://live.twitch.tv/app",
                 "facebook": "rtmps://live-api-s.facebook.com:443/rtmp/"}
PRESETS = {"720p": "H264_720P_30", "1080p": "H264_1080P_30"}
LAYOUTS = {"grid", "speaker"}
MAX_RESTARTS = 3  # a stream that drops is started again this many times before we give up
RETRY_DELAYS = (0, 10, 30)  # seconds to wait before attempt 1, 2, 3: a destination that is down briefly gets time to come back


def _aware(t: datetime | None) -> datetime | None:
    return t.replace(tzinfo=timezone.utc) if t is not None and t.tzinfo is None else t


class DestIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    platform: str = Field(pattern="^(youtube|twitch|facebook|custom)$")
    rtmp_url: str = Field(default="", max_length=300)  # required for custom, ignored otherwise
    stream_key: str = Field(min_length=1, max_length=400)


class DestOut(BaseModel):
    id: str
    name: str
    platform: str
    rtmp_url: str
    key_hint: str  # last 4 characters only; the key itself is never returned again
    model_config = {"from_attributes": True}


def _check_url(url: str) -> str:
    """RTMP(S) only. Unless in dev, refuse private/loopback targets so a destination can't be used to probe the host's network."""
    u = urlparse(url)
    if u.scheme not in ("rtmp", "rtmps") or not u.hostname or u.username or u.password:
        raise HTTPException(422, "Destination URL must look like rtmp://host/app (no credentials in the URL)")
    if settings.env != "dev":
        try:
            for fam, *_, sa in socket.getaddrinfo(u.hostname, u.port or 1935, proto=socket.IPPROTO_TCP):
                ip = ipaddress.ip_address(sa[0])
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise HTTPException(422, "Destination host is not allowed")
        except socket.gaierror:
            raise HTTPException(422, "Destination host cannot be resolved")
    return url.rstrip("/")


@router.post("/destinations", response_model=DestOut, status_code=201)
def add_destination(workspace_id: str, body: DestIn, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    url = PLATFORM_URLS.get(body.platform) or body.rtmp_url
    key = body.stream_key.strip()
    if not key or any(ch.isspace() for ch in key):
        raise HTTPException(422, "Stream key must not contain spaces")
    d = StreamDestination(workspace_id=workspace_id, name=body.name, platform=body.platform, rtmp_url=_check_url(url),
                          key_encrypted=secretbox.seal(key), key_hint=key[-4:], created_by=user.id)
    db.add(d)
    db.add(AuditLog(actor_id=user.id, action="destination.created", detail={"destination": d.id, "platform": d.platform}))
    db.commit()
    return d


@router.get("/destinations", response_model=list[DestOut])
def list_destinations(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")  # viewers must not even learn where we stream to
    return db.scalars(select(StreamDestination).where(StreamDestination.workspace_id == workspace_id)
                      .order_by(StreamDestination.created_at.desc())).all()


@router.delete("/destinations/{dest_id}", status_code=204)
def delete_destination(workspace_id: str, dest_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    d = db.get(StreamDestination, dest_id)
    if not d or d.workspace_id != workspace_id:
        raise HTTPException(404, "Destination not found")
    db.delete(d)
    db.add(AuditLog(actor_id=user.id, action="destination.deleted", detail={"destination": dest_id}))
    db.commit()


class StartIn(BaseModel):
    destination_ids: list[str] = Field(min_length=1, max_length=3)
    layout: str = "grid"
    quality: str = "720p"


class BroadcastOut(BaseModel):
    id: str
    status: str
    layout: str
    error: str = ""
    restarts: int = 0
    retry_in: int = 0  # seconds until the next reconnect attempt (0 = none waiting)
    started_at: datetime

    @classmethod
    def of(cls, b: "Broadcast") -> "BroadcastOut":
        o = cls.model_validate(b)
        if b.retry_at is not None and not b.egress_id:
            o.retry_in = max(0, int(round((_aware(b.retry_at) - datetime.now(timezone.utc)).total_seconds())))
        return o
    model_config = {"from_attributes": True}


OUTPUT_DOWN = ("Live output service unreachable: the Egress service isn't running. On this computer, start it with "
               "docker compose --env-file .env -f infra/docker-compose.yml --profile output up -d")


CPU_OUT = ("The live output service ran out of processing power on this computer and stopped the stream. A stream and a "
           "recording at the same time can be too much for one PC: try one at a time, or 720p.")


def _studio(db, user, workspace_id, studio_id) -> Studio:
    require_role(db, user, workspace_id, "editor")
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    return s


def _active(db, studio_id) -> Broadcast | None:
    return db.scalar(select(Broadcast).where(Broadcast.studio_id == studio_id, Broadcast.status.in_(("starting", "live")))
                     .order_by(Broadcast.started_at.desc()))


def _sync(db: Session, studio: Studio, b: Broadcast) -> Broadcast:
    """Reconcile our row with what Egress says, and tell whoever started it when a running stream stops on its own
    (it failed for good, or this month's minutes ran out): they may not be watching the studio."""
    was = b.status
    _sync_state(db, studio, b)
    if was in ("starting", "live") and (b.status == "failed" or (b.status == "ended" and b.error.startswith("Stopped:"))):
        kind = "broadcast.failed" if b.status == "failed" else "broadcast.limit"
        notify.add(db, b.started_by, studio.workspace_id, kind, f"The broadcast from “{studio.name}” stopped: {b.error or 'it ended unexpectedly'}",
                   f"/studio/{studio.workspace_id}/{studio.id}")
    return b


def _sync_state(db: Session, studio: Studio, b: Broadcast) -> Broadcast:
    """Reconcile our row with what Egress says (a stream can end on its own: platform dropped, room empty)."""
    if b.status == "starting" and not b.egress_id and b.retry_at is not None:
        _retry_due(db, studio, b)   # waiting to reconnect after a drop
        return b
    if b.status not in ("starting", "live") or not b.egress_id:
        return b
    try:
        items = livekit.list_egress(studio.room_name, b.egress_id)
    except Exception:
        return b  # keep last known state if LiveKit is briefly unreachable
    st = (items[0].get("status") if items else "EGRESS_COMPLETE") or ""
    if st in ("EGRESS_ACTIVE", "EGRESS_STARTING") and _partly_broken(items[0]):
        # some destinations failed but others are still receiving: stay on air for them and say which ones dropped,
        # rather than restarting everything (which would cut off the working ones too)
        msg = _not_reaching(db, b, items[0])
        if b.error != msg:
            b.error = msg
            db.add(AuditLog(actor_id=b.started_by, action="broadcast.partial", detail={"studio": studio.id, "broadcast": b.id, "error": msg}))
    elif st in ("EGRESS_ACTIVE", "EGRESS_STARTING") and _output_broken(items[0]):
        # Egress lost the connection to a destination: it retries once on its own, then keeps reporting the stream as
        # active while nothing reaches the platform (seen with a receiver that went away and came back). End it and
        # start a fresh one, with our own waiting between attempts.
        try:
            livekit.stop_stream(studio.room_name, b.egress_id)
        except Exception:  # noqa: BLE001  already gone is fine; the new one replaces it either way
            pass
        st = "EGRESS_FAILED"
    if st in ("EGRESS_ACTIVE", "EGRESS_STARTING") and usage.broadcast_left(db, studio.workspace_id) <= 0:
        try:  # the month's broadcast minutes ran out while on air: end the stream (checked whenever the studio polls)
            livekit.stop_stream(studio.room_name, b.egress_id)
        except Exception:
            return b  # try again on the next check rather than marking a stream ended that is still running
        b.status, b.ended_at = "ended", datetime.now(timezone.utc)
        b.error = "Stopped: this month's broadcast minutes are used up"
        db.add(AuditLog(actor_id=b.started_by, action="broadcast.limit", detail={"studio": studio.id, "broadcast": b.id}))
        db.commit()
        return b
    cpu = "cpu exhausted" in str((items[0].get("details") or items[0].get("error") or "") if items else "").lower()
    if st == "EGRESS_ACTIVE" and b.status != "live":
        b.status = "live"
    elif cpu and st in ("EGRESS_COMPLETE", "EGRESS_FAILED", "EGRESS_ABORTED"):
        # Egress stops a job itself when the machine runs out of CPU; restarting would only hit the same wall
        b.status, b.ended_at, b.error = "failed", datetime.now(timezone.utc), CPU_OUT
        db.add(AuditLog(actor_id=b.started_by, action="broadcast.failed", detail={"studio": studio.id, "broadcast": b.id, "reason": "cpu"}))
    elif st == "EGRESS_COMPLETE":
        b.status, b.ended_at = "ended", datetime.now(timezone.utc)
        if b.error.startswith(PARTIAL):
            b.error = ""   # a warning about one destination isn't why the stream ended
    elif st in ("EGRESS_FAILED", "EGRESS_ABORTED"):
        _reconnect(db, studio, b)
    elif st == "EGRESS_LIMIT_REACHED":
        b.status, b.ended_at = "failed", datetime.now(timezone.utc)
        b.error = "The stream ended unexpectedly (check the destination and your stream key)"
    db.commit()
    return b


def _bad(r: dict) -> bool:
    try:
        retries = int(r.get("retries") or 0)
    except (TypeError, ValueError):
        retries = 0
    return r.get("status") == "FAILED" or retries > 0


def _output_broken(item: dict) -> bool:
    """Whether Egress says a destination connection failed or had to be retried (see _sync)."""
    return any(_bad(r) for r in item.get("stream_results") or [])


def _partly_broken(item: dict) -> bool:
    """Some destinations failed while at least one is still streaming normally."""
    res = item.get("stream_results") or []
    return any(_bad(r) for r in res) and any(not _bad(r) and r.get("status") == "ACTIVE" for r in res)


PARTIAL = "Not reaching: "


def _not_reaching(db: Session, b: Broadcast, item: dict) -> str:
    """Names the destinations that failed. Egress hides the stream key in its urls, so match on the server address
    (falling back to the order the destinations were sent in)."""
    dests = [db.get(StreamDestination, i) for i in b.destination_ids]
    names = []
    for i, r in enumerate(item.get("stream_results") or []):
        if not _bad(r):
            continue
        url = str(r.get("url") or "")
        d = next((d for d in dests if d and url.startswith(d.rtmp_url.rstrip("/") + "/")), None) or (dests[i] if i < len(dests) else None)
        names.append(d.name if d else "a destination")
    return (PARTIAL + ", ".join(names) + ". Still live on the others; check that destination's address and stream key.")[:300]


def _launch(studio: Studio, urls: list[str], layout: str, quality: str) -> str:
    """Start Egress for the room; returns its id. Raises like livekit.start_stream."""
    if settings.egress_layout_url:
        stage_router.push(studio)  # make sure the stream page boots with the current scene
        res = livekit.start_stream(studio.room_name, urls, "scene", PRESETS[quality], custom_base_url=settings.egress_layout_url)
    else:  # no custom page configured: fall back to LiveKit's built-in grid/speaker layouts
        res = livekit.start_stream(studio.room_name, urls, layout, PRESETS[quality])
    return res.get("egress_id", "")


def _reconnect(db: Session, studio: Studio, b: Broadcast) -> None:
    """The stream dropped (the platform closed the connection, a network blip, the output service restarted): start it
    again to the same destinations, up to MAX_RESTARTS times. The stream key is read again from the sealed store."""
    now = datetime.now(timezone.utc)
    gave_up = "The stream dropped and could not be restarted (check the destination and your stream key)"
    if b.restarts >= MAX_RESTARTS or usage.broadcast_left(db, studio.workspace_id) < 60:
        b.status, b.ended_at = "failed", now
        b.error = f"The stream dropped {b.restarts + 1} times; stopped trying (check the destination and your stream key)" if b.restarts else gave_up
        db.add(AuditLog(actor_id=b.started_by, action="broadcast.failed", detail={"studio": studio.id, "broadcast": b.id, "restarts": b.restarts}))
        return
    # claim this restart: the studio's status poll and the background check can both notice the same drop
    delay = RETRY_DELAYS[min(b.restarts, len(RETRY_DELAYS) - 1)]
    claimed = db.execute(update(Broadcast).where(Broadcast.id == b.id, Broadcast.restarts == b.restarts, Broadcast.egress_id == b.egress_id)
                         .values(restarts=b.restarts + 1, egress_id="", status="starting", retry_at=now + timedelta(seconds=delay),
                                 error=f"Reconnecting after a drop (attempt {b.restarts + 1} of {MAX_RESTARTS})")).rowcount
    db.commit()
    db.refresh(b)
    if claimed != 1:
        return  # the other one is restarting it
    _retry_due(db, studio, b)


def _retry_due(db: Session, studio: Studio, b: Broadcast) -> None:
    """Start the waiting reconnect attempt once its time has come (claimed, so only one checker starts it)."""
    now = datetime.now(timezone.utc)
    gave_up = "The stream dropped and could not be restarted (check the destination and your stream key)"
    if _aware(b.retry_at) > now:
        return
    claimed = db.execute(update(Broadcast).where(Broadcast.id == b.id, Broadcast.retry_at == b.retry_at, Broadcast.egress_id == "")
                         .values(retry_at=None)).rowcount
    db.commit()
    db.refresh(b)
    if claimed != 1:
        return
    try:
        dests = [db.get(StreamDestination, i) for i in b.destination_ids]
        urls = [f"{d.rtmp_url}/{secretbox.unseal(d.key_encrypted)}" for d in dests if d is not None]
        if not urls:
            raise ValueError("no destinations left")
        b.egress_id = _launch(studio, urls, b.layout, b.quality if b.quality in PRESETS else "720p")
    except Exception:  # noqa: BLE001  any refusal ends it: the reason goes to the log, never the key
        log.exception("broadcast %s: restart failed", b.id)
        b.status, b.ended_at, b.error = "failed", now, gave_up
    db.add(AuditLog(actor_id=b.started_by, action="broadcast.reconnect",
                    detail={"studio": studio.id, "broadcast": b.id, "attempt": b.restarts, "status": b.status}))
    db.commit()


@router.post("/studios/{studio_id}/broadcast/start", response_model=BroadcastOut, status_code=201)
def start(workspace_id: str, studio_id: str, body: StartIn, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    if body.layout not in LAYOUTS or body.quality not in PRESETS:
        raise HTTPException(422, "Unknown layout or quality")
    cur = _active(db, s.id)
    if cur and _sync(db, s, cur).status in ("starting", "live"):
        raise HTTPException(409, "This studio is already broadcasting")
    guard.check(db, "broadcast")
    if usage.broadcast_left(db, workspace_id) < 60:
        lim = usage.limits(db, workspace_id).get("broadcast_minutes", 0)
        raise HTTPException(402, f"Monthly broadcast limit reached: less than a minute of your {lim} minutes is left this month")
    dests = [db.get(StreamDestination, i) for i in dict.fromkeys(body.destination_ids)]
    if any(d is None or d.workspace_id != workspace_id for d in dests):
        raise HTTPException(404, "Destination not found")
    try:
        urls = [f"{d.rtmp_url}/{secretbox.unseal(d.key_encrypted)}" for d in dests]
    except ValueError:
        raise HTTPException(409, "A stored stream key can no longer be read; re-add that destination")
    b = Broadcast(studio_id=s.id, layout=body.layout, quality=body.quality, destination_ids=[d.id for d in dests], started_by=user.id)
    db.add(b)
    db.commit()
    try:
        b.egress_id = _launch(s, urls, body.layout, body.quality)
    except livekit.LiveKitNotConfigured as e:
        b.status, b.error = "failed", str(e)[:200]
    except livekit.EgressError as e:
        b.status, b.error = "failed", "Live output service refused the request (is the room empty or egress down?)"
    except Exception:
        b.status, b.error = "failed", OUTPUT_DOWN
    db.add(AuditLog(actor_id=user.id, action="broadcast.start", detail={"studio": s.id, "broadcast": b.id, "status": b.status,
                                                                         "destinations": b.destination_ids}))
    db.commit()
    if b.status == "failed":
        raise HTTPException(502, b.error)
    return b


@router.get("/studios/{studio_id}/broadcast", response_model=BroadcastOut | None)
def status(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    b = db.scalar(select(Broadcast).where(Broadcast.studio_id == s.id).order_by(Broadcast.started_at.desc()))
    return BroadcastOut.of(_sync(db, s, b)) if b else None


@router.post("/studios/{studio_id}/broadcast/stop", response_model=BroadcastOut)
def stop(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    b = _active(db, s.id)
    if not b:
        raise HTTPException(409, "Not broadcasting")
    try:
        if b.egress_id:
            livekit.stop_stream(s.room_name, b.egress_id)
    except livekit.EgressError as e:
        if e.code not in (404, 412):  # already gone / already ending: that is the state we wanted
            raise HTTPException(502, "Live output service refused to stop the stream; try again")
    except Exception:
        raise HTTPException(502, "Could not reach the live output service; try again")
    b.status, b.ended_at = "ended", datetime.now(timezone.utc)
    b.error, b.retry_at = "", None  # stopped on purpose: a "reconnecting" note or a waiting attempt no longer applies
    db.add(AuditLog(actor_id=user.id, action="broadcast.stop", detail={"studio": s.id, "broadcast": b.id}))
    db.commit()
    return b


def check_all(db: Session) -> dict:
    """Check every stream that is on air: end the ones whose workspace has used up its broadcast minutes and
    record the ones that stopped by themselves. Returns how many were checked and how many are no longer on air."""
    active = db.scalars(select(Broadcast).where(Broadcast.status.in_(("starting", "live")),
                                                (Broadcast.egress_id != "") | Broadcast.retry_at.is_not(None))).all()
    ended = 0
    for b in active:
        s = db.get(Studio, b.studio_id)
        if not s:
            continue
        try:
            if _sync(db, s, b).status not in ("starting", "live"):
                ended += 1
        except Exception:  # noqa: BLE001  one bad row must not stop the others being checked
            db.rollback()
            log.exception("broadcast check failed for %s", b.id)
    return {"checked": len(active), "ended": ended}


def start_watch() -> threading.Event | None:
    """Run check_all every few seconds in a daemon thread (single-process deployment, like the retention purge)."""
    from ..db import SessionLocal
    if settings.broadcast_check_seconds <= 0:
        return None
    stop = threading.Event()

    def run():
        while not stop.wait(settings.broadcast_check_seconds):
            try:
                with SessionLocal() as db:
                    r = check_all(db)
                    if r["ended"]:
                        log.info("broadcast check: %s", r)
            except Exception:  # noqa: BLE001
                log.exception("broadcast check failed")
    threading.Thread(target=run, name="broadcast-watch", daemon=True).start()
    return stop


def _utc(t: datetime) -> datetime:
    return t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- history
@router.get("/broadcasts")
def history(workspace_id: str, limit: int = 50, before: str | None = None, studio: str | None = None, failed: bool = False,
            q: str = Query(default="", max_length=80), start: datetime | None = None, end: datetime | None = None,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Past and current broadcasts of this workspace's studios, newest first: when, how long, where to, by whom and
    how each ended (errors are shown as stored: they never contain stream keys). Editors and up.
    Paging: `before` is the id of the last broadcast already shown; `more` says whether older ones exist.
    Filters: one studio (`studio`), only the broadcasts that failed (`failed`), words (`q`: matched in the studio's name,
    a destination's name or platform, who started it and the error), and a time range (`start` <= started_at < `end`).
    `matching` counts every broadcast the filters let through, and their minutes, not only this page."""
    require_role(db, user, workspace_id, "editor")
    limit = max(1, min(limit, 200))
    studios = dict(db.execute(select(Studio.id, Studio.name).where(Studio.workspace_id == workspace_id)).all())
    if studio and studio not in studios:
        raise HTTPException(404, "Studio not found")
    conds = [Broadcast.studio_id.in_([studio] if studio else list(studios))]
    if failed:
        conds.append(Broadcast.status == "failed")
    if start and end and end <= start:
        raise HTTPException(422, "The end of the range must be after its start")
    if start:
        conds.append(Broadcast.started_at >= _utc(start))
    if end:
        conds.append(Broadcast.started_at < _utc(end))
    words = q.split()
    for wd in words[:5]:  # every word must match somewhere
        like = f"%{wd.lower()}%"
        sids = [k for k, v in studios.items() if wd.lower() in v.lower()]
        dids = list(db.scalars(select(StreamDestination.id).where(
            StreamDestination.workspace_id == workspace_id,
            or_(func.lower(StreamDestination.name).like(like), func.lower(StreamDestination.platform).like(like)))))
        uids = list(db.scalars(select(User.id).where(or_(func.lower(User.name).like(like), func.lower(User.email).like(f"{wd.lower()}%@%")))))
        conds.append(or_(Broadcast.studio_id.in_(sids), Broadcast.started_by.in_(uids), func.lower(Broadcast.error).like(like),
                         *[cast(Broadcast.destination_ids, String).like(f'%"{d}"%') for d in dids]))
    q = select(Broadcast).where(*conds)
    if before:
        last = db.get(Broadcast, before)
        if not last or last.studio_id not in studios:
            raise HTTPException(422, "Unknown place in the list")
        q = q.where(or_(Broadcast.started_at < last.started_at, and_(Broadcast.started_at == last.started_at, Broadcast.id < last.id)))
    rows = db.scalars(q.order_by(Broadcast.started_at.desc(), Broadcast.id.desc()).limit(limit + 1)).all() if studios else []
    more = len(rows) > limit
    rows = rows[:limit]
    dests = {d.id: d for d in db.scalars(select(StreamDestination).where(StreamDestination.workspace_id == workspace_id))}
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_({b.started_by for b in rows})))}
    now = datetime.now(timezone.utc)
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def mins(b: Broadcast, since: datetime | None = None) -> float:
        start = b.started_at if b.started_at.tzinfo else b.started_at.replace(tzinfo=timezone.utc)
        end = b.ended_at or (now if b.status in ("starting", "live") else start)
        end = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
        if since and start < since:
            start = since
        return max(0.0, (end - start).total_seconds() / 60)

    items = []
    for b in rows:
        u = people.get(b.started_by)
        items.append({
            "id": b.id, "studio": studios.get(b.studio_id, ""), "status": b.status, "quality": b.quality, "restarts": b.restarts,
            "error": b.error, "started_by": (u.name or u.email.split("@")[0]) if u else "",
            "started_at": (b.started_at if b.started_at.tzinfo else b.started_at.replace(tzinfo=timezone.utc)).isoformat(),
            "ended_at": (b.ended_at if not b.ended_at or b.ended_at.tzinfo else b.ended_at.replace(tzinfo=timezone.utc)).isoformat() if b.ended_at else None,
            "minutes": round(mins(b), 1),
            "destinations": [{"name": dests[i].name, "platform": dests[i].platform} if i in dests else {"name": "a removed destination", "platform": ""}
                             for i in (b.destination_ids or [])],
        })
    matching = db.scalars(select(Broadcast).where(*conds)).all() if studios and (failed or studio or words or start or end) else None
    this_month = db.scalars(select(Broadcast).where(Broadcast.studio_id.in_(studios),
                                                    Broadcast.started_at >= month - timedelta(days=1))).all() if studios else []
    total = sum(mins(b, month) for b in this_month)
    return {"items": items, "more": more, "studios": [{"id": k, "name": v} for k, v in sorted(studios.items(), key=lambda kv: kv[1].lower())],
            "this_month": {"count": sum(1 for b in this_month if (b.started_at if b.started_at.tzinfo else b.started_at.replace(tzinfo=timezone.utc)) >= month),
                                           "minutes": round(total, 1)},
            "matching": {"count": len(matching), "minutes": round(sum(mins(b) for b in matching), 1)} if matching is not None else None}
