"""Local recording: every participant's browser records its own camera and microphone at full quality and uploads the
file in chunks, so a bad connection lowers the live picture but never the recording.

The host (or a co-host) opens a *take*; browsers in the room ask whether one is open and, while it is, record and upload.
Participants prove who they are with the room pass (LiveKit access token) they joined with: it is signed with the
LiveKit secret, names the room and their identity, so guests need no account."""
import hashlib
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import quota
from ..config import settings
from ..db import get_db
from ..mediatools import find_bin
from ..models import AuditLog, LocalTake, LocalTrack, Studio, User
from ..sniff import sniff
from ..storage import storage
from ..studio_access import Actor, aware, studio_actor
from .media import register_asset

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


@router.post("/{take_id}/tracks/{track_id}/complete")
async def complete(workspace_id: str, studio_id: str, take_id: str, track_id: str, m: RoomMember = Depends(room_member),
                   db: Session = Depends(get_db)):
    t, tr = _track(db, m, take_id, track_id)
    if tr.status == "ready":
        return {"status": "ready", "asset_id": tr.asset_id}
    if tr.status != "uploading" or tr.received == 0:
        raise HTTPException(409, "Nothing was recorded")
    part = storage.path(tr.part_key)
    with open(part, "rb") as f:
        kind = sniff(f.read(32))
    if not kind or kind[0] not in ("video", "audio"):
        storage.delete(tr.part_key)
        tr.status, tr.error = "failed", "Not a video or audio recording"
        db.commit()
        raise HTTPException(415, tr.error)
    media_type, mime, ext = kind
    key = f"{uuid.uuid4().hex}.{ext}"
    dst = storage.path(key)

    def finish() -> str:
        if not _fix_duration(part, dst):
            part.rename(dst)
        else:
            part.unlink(missing_ok=True)
        h = hashlib.sha256()
        with open(dst, "rb") as f:
            while block := f.read(1 << 20):
                h.update(block)
        return h.hexdigest()

    digest = await run_in_threadpool(finish)
    stamp = aware(t.started_at).strftime("%Y-%m-%d %H-%M")
    name = f"{m.studio.name[:60]} - {tr.name or tr.identity} - local {stamp}.{ext}"
    owner = db.get(User, t.started_by)
    tr.status = "ready"  # stops it counting as an upload in progress before the file is counted as an asset
    db.flush()
    try:
        asset = await run_in_threadpool(register_asset, db, workspace_id, owner, key, name, media_type, mime, dst.stat().st_size, digest)
    except HTTPException as e:
        tr = db.get(LocalTrack, track_id)
        tr.status, tr.error = "failed", str(e.detail)[:200]
        db.commit()
        raise
    tr = db.get(LocalTrack, track_id)
    tr.asset_id = asset.id
    asset.source = asset.source if asset.source not in (None, "", "upload") else "local-recording"
    db.commit()
    return {"status": "ready", "asset_id": asset.id}
