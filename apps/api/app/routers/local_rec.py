"""Local recording: every participant's browser records its own camera and microphone at full quality and uploads the
file in chunks, so a bad connection lowers the live picture but never the recording.

The host (or a co-host) opens a *take*; browsers in the room ask whether one is open and, while it is, record and upload.
Participants prove who they are with the room pass (LiveKit access token) they joined with: it is signed with the
LiveKit secret, names the room and their identity, so guests need no account."""
import hashlib
import logging
import math
import threading
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .. import quota
from ..config import settings
from ..db import get_db
from ..mediatools import find_bin
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, LocalTake, LocalTrack, Project, Studio, User
from ..timeline import Timeline
from ..sniff import sniff
from ..storage import storage
from ..studio_access import Actor, aware, studio_actor
from .media import register_asset

log = logging.getLogger("dy.localrec")
router = APIRouter(prefix="/workspaces/{workspace_id}/studios/{studio_id}/local-takes", tags=["local recording"])

MAX_CHUNK = 16 * 1024 * 1024
MAX_TRACKS = 24             # per take: people rejoining get a new track each time
UPLOAD_GRACE = timedelta(hours=2)   # after the take ends, browsers may still be sending what they recorded
PASS_LEEWAY = 6 * 3600      # room passes last an hour; someone in a long session still uploads with theirs


class RoomMember:
    def __init__(self, studio: Studio, identity: str, name: str):
        self.studio, self.identity, self.name = studio, identity, name


def room_member(workspace_id: str, studio_id: str, x_room_token: str = Header(default=""), db: Session = Depends(get_db)) -> RoomMember:
    if not x_room_token or not settings.livekit_secret:
        raise HTTPException(401, "Join the studio first")
    try:
        c = jwt.decode(x_room_token, settings.livekit_secret, algorithms=["HS256"], options={"verify_exp": False})
    except jwt.PyJWTError:
        raise HTTPException(401, "Join the studio first") from None
    s = db.get(Studio, studio_id)
    if (not s or s.workspace_id != workspace_id or c.get("iss") != settings.livekit_key
            or (c.get("video") or {}).get("room") != s.room_name or not c.get("sub")):
        raise HTTPException(404, "Studio not found")
    if int(c.get("exp", 0)) + PASS_LEEWAY < time.time():
        raise HTTPException(401, "Your room pass has expired; rejoin the studio")
    return RoomMember(s, str(c["sub"])[:64], str(c.get("name") or "")[:80])


def _open(db: Session, studio_id: str) -> LocalTake | None:
    return db.scalar(select(LocalTake).where(LocalTake.studio_id == studio_id, LocalTake.ended_at.is_(None)))


def _take(db: Session, studio_id: str, take_id: str) -> LocalTake:
    t = db.get(LocalTake, take_id)
    if not t or t.studio_id != studio_id:
        raise HTTPException(404, "Local recording not found")
    return t


def _out(db: Session, t: LocalTake) -> dict:
    tracks = db.scalars(select(LocalTrack).where(LocalTrack.take_id == t.id).order_by(LocalTrack.created_at)).all()
    return {"id": t.id, "started_at": t.started_at, "ended_at": t.ended_at,
            "tracks": [{"id": x.id, "name": x.name or x.identity, "identity": x.identity, "status": x.status,
                        "received": x.received, "asset_id": x.asset_id, "error": x.error} for x in tracks]}


# ---- host / co-host
@router.get("")
def list_takes(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    takes = db.scalars(select(LocalTake).where(LocalTake.studio_id == studio_id).order_by(LocalTake.started_at.desc()).limit(5)).all()
    return [_out(db, t) for t in takes]


@router.post("", status_code=201)
def start(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    if _open(db, studio_id):
        raise HTTPException(409, "Local recording is already on")
    t = LocalTake(studio_id=studio_id, workspace_id=workspace_id, started_by=a.user_id or a.studio.created_by)
    db.add(t)
    db.add(AuditLog(actor_id=a.user_id, action="local_recording.started", detail={"studio": studio_id, **a.audit()}))
    db.commit()
    return _out(db, t)


@router.post("/{take_id}/stop")
def stop(workspace_id: str, studio_id: str, take_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    t = _take(db, studio_id, take_id)
    if t.ended_at is None:
        t.ended_at = datetime.now(timezone.utc)
        db.add(AuditLog(actor_id=a.user_id, action="local_recording.stopped", detail={"studio": studio_id, **a.audit()}))
        db.commit()
    return _out(db, t)


# ---- every participant (room pass)
@router.get("/active")
def active(workspace_id: str, studio_id: str, m: RoomMember = Depends(room_member), db: Session = Depends(get_db)):
    t = _open(db, studio_id)
    return {"take_id": t.id if t else None}


class TrackIn(BaseModel):
    name: str = Field(default="", max_length=80)


@router.post("/{take_id}/tracks", status_code=201)
def new_track(workspace_id: str, studio_id: str, take_id: str, body: TrackIn, m: RoomMember = Depends(room_member),
              db: Session = Depends(get_db)):
    t = _take(db, studio_id, take_id)
    if t.ended_at is not None:
        raise HTTPException(409, "Local recording has stopped")
    if len(db.scalars(select(LocalTrack.id).where(LocalTrack.take_id == t.id)).all()) >= MAX_TRACKS:
        raise HTTPException(409, "Too many recordings in this take")
    tr = LocalTrack(take_id=t.id, workspace_id=workspace_id, identity=m.identity, name=(body.name.strip() or m.name)[:80])
    db.add(tr)
    db.commit()
    return {"id": tr.id, "received": 0}


def _track(db: Session, m: RoomMember, take_id: str, track_id: str) -> tuple[LocalTake, LocalTrack]:
    t = _take(db, m.studio.id, take_id)
    tr = db.get(LocalTrack, track_id)
    if not tr or tr.take_id != t.id or tr.identity != m.identity:
        raise HTTPException(404, "Recording not found")
    if t.ended_at is not None and aware(t.ended_at) + UPLOAD_GRACE < datetime.now(timezone.utc):
        raise HTTPException(410, "This local recording closed too long ago")
    return t, tr


@router.put("/{take_id}/tracks/{track_id}")
async def chunk(workspace_id: str, studio_id: str, take_id: str, track_id: str, offset: int, request: Request,
                m: RoomMember = Depends(room_member), db: Session = Depends(get_db)):
    """Append bytes at `offset`. A repeated chunk (offset already received) is a no-op; a gap is refused with the offset
    the server has, so the browser can resend from there."""
    _, tr = _track(db, m, take_id, track_id)
    if tr.status != "uploading":
        raise HTTPException(409, "This recording is already finished")
    data = await request.body()
    if len(data) > MAX_CHUNK:
        raise HTTPException(413, "Chunk too large")
    if offset + len(data) <= tr.received:
        return {"received": tr.received}
    if offset != tr.received:
        raise HTTPException(409, f"Expected offset {tr.received}")
    with quota.lock(workspace_id):
        quota.check(db, workspace_id, len(data))
        path = storage.path(tr.part_key)
        with open(path, "ab") as f:
            f.write(data)
        tr.received += len(data)
        db.commit()
    return {"received": tr.received}


def _fix_duration(src, dst) -> bool:
    """Browser recordings (WebM from MediaRecorder) carry no duration; a stream copy with FFmpeg writes one."""
    ff = find_bin("ffmpeg")
    if not ff:
        return False
    r = subprocess.run([ff, "-v", "error", "-y", "-i", str(src), "-c", "copy", str(dst)], capture_output=True, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode == 0 and dst.exists() and dst.stat().st_size > 0


def save_track(db: Session, track_id: str) -> str | None:
    """Turn a track's uploaded bytes into a library file. Claims the track first (uploading -> saving), so the browser's
    'complete' and the server's abandoned-upload check never both save it. Returns the asset id, or None if another
    caller has it. Raises HTTPException when the bytes aren't a recording or don't fit the quota (the track is failed)."""
    if db.execute(update(LocalTrack).where(LocalTrack.id == track_id, LocalTrack.status == "uploading", LocalTrack.received > 0)
                  .values(status="saving")).rowcount != 1:  # "saving" no longer counts as bytes in flight: the file itself is counted
        db.commit()
        return None
    db.commit()
    tr = db.get(LocalTrack, track_id)
    t = db.get(LocalTake, tr.take_id)
    studio = db.get(Studio, t.studio_id)

    def fail(code: int, msg: str):
        db.rollback()
        x = db.get(LocalTrack, track_id)
        x.status, x.error = "failed", msg[:200]
        db.commit()
        raise HTTPException(code, msg)

    part = storage.path(tr.part_key)
    with open(part, "rb") as f:
        kind = sniff(f.read(32))
    if not kind or kind[0] not in ("video", "audio"):
        storage.delete(tr.part_key)
        fail(415, "Not a video or audio recording")
    media_type, mime, ext = kind
    key = f"{uuid.uuid4().hex}.{ext}"
    dst = storage.path(key)
    if not _fix_duration(part, dst):
        part.rename(dst)
    else:
        part.unlink(missing_ok=True)
    h = hashlib.sha256()
    with open(dst, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    stamp = aware(t.started_at).strftime("%Y-%m-%d %H-%M")
    name = f"{studio.name[:60]} - {tr.name or tr.identity} - local {stamp}.{ext}"

    def link(s: Session, asset) -> None:  # same commit as the new library file
        x = s.get(LocalTrack, track_id)
        x.status, x.asset_id = "ready", asset.id

    try:
        asset = register_asset(db, t.workspace_id, db.get(User, t.started_by), key, name, media_type, mime, dst.stat().st_size,
                               h.hexdigest(), None, "local-recording", link)
    except HTTPException as e:
        fail(e.status_code, str(e.detail))
    return asset.id


@router.post("/{take_id}/tracks/{track_id}/complete")
async def complete(workspace_id: str, studio_id: str, take_id: str, track_id: str, m: RoomMember = Depends(room_member),
                   db: Session = Depends(get_db)):
    t, tr = _track(db, m, take_id, track_id)
    if tr.status == "ready":
        return {"status": "ready", "asset_id": tr.asset_id}
    if tr.status == "saving":
        return {"status": "saving", "asset_id": None}
    if tr.status != "uploading" or tr.received == 0:
        raise HTTPException(409, "Nothing was recorded")
    aid = await run_in_threadpool(save_track, db, track_id)
    if aid is None:
        return {"status": "saving", "asset_id": None}
    return {"status": "ready", "asset_id": aid}


# ---- uploads nobody will finish: a reload, a closed tab, a crash. What arrived is a playable start of the file.
IDLE_REPLACED = timedelta(seconds=90)    # the same person has started a new file in the take (they reloaded)
IDLE_ENDED = timedelta(minutes=5)        # the take is over and nothing more has come
IDLE_ANY = timedelta(minutes=30)


def save_abandoned(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    n = 0
    for tr in db.scalars(select(LocalTrack).where(LocalTrack.status == "uploading", LocalTrack.updated_at < now - IDLE_REPLACED)).all():
        t = db.get(LocalTake, tr.take_id)
        idle = now - aware(tr.updated_at)
        replaced = db.scalar(select(LocalTrack.id).where(LocalTrack.take_id == tr.take_id, LocalTrack.id != tr.id,
                                                         LocalTrack.created_at > tr.created_at,
                                                         or_(LocalTrack.identity == tr.identity, LocalTrack.name == tr.name)).limit(1))
        if not (replaced or (t.ended_at and idle > IDLE_ENDED) or idle > IDLE_ANY):
            continue
        if tr.received == 0:
            tr.status, tr.error = "failed", "Nothing was recorded"
            db.commit()
            continue
        try:
            if save_track(db, tr.id):
                n += 1
                log.info("saved abandoned local recording %s (%s bytes)", tr.id, tr.received)
        except HTTPException as e:
            log.warning("abandoned local recording %s not saved: %s", tr.id, e.detail)
    return n


def start_watch(every: int = 30) -> threading.Event:
    from ..db import SessionLocal
    stop = threading.Event()

    def run():
        while not stop.wait(every):
            try:
                with SessionLocal() as db:
                    save_abandoned(db)
            except Exception:  # noqa: BLE001
                log.exception("local recording check failed")
    threading.Thread(target=run, name="local-rec-watch", daemon=True).start()
    return stop


# ---- one click from a take to an editor project with everyone lined up
def grid_place(i: int, n: int) -> dict:
    """Where person i of n sits: a grid filling the frame (1: full frame, 2: side by side, 3-4: 2x2, ...)."""
    if n <= 1:
        return {"t": 0, "scale": 1.0, "x": 0.0, "y": 0.0}
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    r, c = divmod(i, cols)
    in_row = min(cols, n - r * cols)          # a short last row is centred
    shift = (cols - in_row) / (2 * cols)
    return {"t": 0, "scale": round(1 / max(cols, rows), 4), "x": round((c + 0.5) / cols - 0.5 + shift, 4),
            "y": round((r + 0.5) / rows - 0.5, 4)}


@router.post("/{take_id}/project", status_code=201)
def take_project(workspace_id: str, studio_id: str, take_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A new editor project with every saved file of the take, each starting when that person started recording."""
    require_role(db, user, workspace_id, "editor")
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    t = _take(db, studio_id, take_id)
    rows = []
    for tr in db.scalars(select(LocalTrack).where(LocalTrack.take_id == t.id, LocalTrack.status == "ready").order_by(LocalTrack.created_at)):
        a = db.get(Asset, tr.asset_id) if tr.asset_id else None
        dur = float((a.meta or {}).get("duration") or 0) if a else 0
        if a and a.workspace_id == workspace_id and dur > 0:
            rows.append((tr, a, dur))
    if not rows:
        raise HTTPException(409, "No saved files in this take yet")
    t0 = min(aware(tr.created_at) for tr, _, _ in rows)
    video = [r for r in rows if r[1].media_type == "video" and (r[1].meta or {}).get("width")]
    audio = [r for r in rows if r not in video]
    # one place per person: someone who reloaded mid-take has several files, which go one after another on their track
    people: dict[str, list] = {}
    for r in video:
        people.setdefault(r[0].name or r[0].identity, []).append(r)
    tracks, n = [], len(people)
    # the first person ends up on top; each gets their own track so they can be trimmed or moved separately
    for i, files in reversed(list(enumerate(people.values()))):
        clips, end = [], 0.0
        for j, (tr, a, dur) in enumerate(files):
            start = max(end, round((aware(tr.created_at) - t0).total_seconds(), 3))  # never overlap on the same track
            clips.append({"id": f"p{i + 1}-{j + 1}", "asset_id": a.id, "start": start, "duration": dur,
                          "in_point": 0, "speed": 1, "volume": 1, "muted": False, "keys": [grid_place(i, n)]})
            end = start + dur
        tracks.append({"id": f"V{i + 1}", "kind": "video", "clips": clips})
    tracks.append({"id": "A1", "kind": "audio", "clips": [{
        "id": f"a{i + 1}", "asset_id": a.id, "start": round((aware(tr.created_at) - t0).total_seconds(), 3), "duration": dur,
        "in_point": 0, "speed": 1, "volume": 1, "muted": False} for i, (tr, a, dur) in enumerate(audio)]})
    doc = {"version": 1, "width": 1920 if n > 1 else (video[0][1].meta.get("width") if video else 1280),
           "height": 1080 if n > 1 else (video[0][1].meta.get("height") if video else 720), "fps": 30, "tracks": tracks}
    Timeline.model_validate(doc)
    stamp = aware(t.started_at).strftime("%Y-%m-%d %H-%M")
    p = Project(workspace_id=workspace_id, name=f"{s.name[:100]} - local recording {stamp}", kind="video", document=doc)
    db.add(p)
    db.commit()
    return {"id": p.id, "name": p.name, "people": n + len(audio), "files": len(rows)}
