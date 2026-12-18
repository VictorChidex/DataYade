"""Resumable chunked uploads: init -> PUT chunks at an offset (retry/resume freely) -> complete.

Why: one big POST dies with the connection and shows no progress. Here each chunk is small, a dropped connection costs one
chunk, and a page reload can ask how much arrived and carry on."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import quota
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Plan, UploadSession, User, Workspace
from ..schemas import AssetOut
from ..sniff import sniff
from ..storage import storage
from .media import register_asset

router = APIRouter(prefix="/workspaces/{workspace_id}/uploads", tags=["uploads"])
CHUNK_SIZE = 4 * 1024 * 1024          # what the client is told to send
MAX_CHUNK = 16 * 1024 * 1024          # what the server accepts in one request
MAX_OPEN = 5                          # unfinished uploads per user
STALE_HOURS = 24


class InitIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)


def out(u: UploadSession) -> dict:
    return {"id": u.id, "filename": u.filename, "size": u.size, "received": u.received, "chunk_size": CHUNK_SIZE}


def drop(db: Session, u: UploadSession) -> None:
    storage.delete(u.part_key)
    db.delete(u)


def drop_stale(db: Session, hours: int = STALE_HOURS, user_id: str | None = None) -> int:
    q = select(UploadSession).where(UploadSession.updated_at < datetime.now(timezone.utc) - timedelta(hours=hours))
    if user_id:
        q = q.where(UploadSession.user_id == user_id)
    rows = db.scalars(q).all()
    for u in rows:
        drop(db, u)
    db.commit()
    return len(rows)


def _mine(db: Session, user: User, workspace_id: str, upload_id: str) -> UploadSession:
    require_role(db, user, workspace_id, "editor")
    u = db.get(UploadSession, upload_id)
    if not u or u.workspace_id != workspace_id or u.user_id != user.id:
        raise HTTPException(404, "Upload not found")
    return u


@router.post("", status_code=201)
def start(workspace_id: str, body: InitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    limits = db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits
    if body.size > min(limits.get("max_upload_mb", 500), settings.max_upload_mb) * 1048576:
        raise HTTPException(413, "File exceeds the per-upload size limit")
    drop_stale(db, user_id=user.id)
    if db.scalar(select(func.count()).select_from(UploadSession).where(UploadSession.user_id == user.id)) >= MAX_OPEN:
        raise HTTPException(429, "Too many unfinished uploads: finish or cancel one first")
    with quota.lock(workspace_id):  # the whole size is reserved now, so uploads running side by side cannot overbook the quota
        quota.check(db, workspace_id, body.size)
        u = UploadSession(id=uuid.uuid4().hex, workspace_id=workspace_id, user_id=user.id, filename=body.filename, size=body.size)
        storage.path(u.part_key).write_bytes(b"")
        db.add(u)
        db.commit()
    return out(u)


@router.get("/{upload_id}")
def status(workspace_id: str, upload_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return out(_mine(db, user, workspace_id, upload_id))


@router.put("/{upload_id}")
async def chunk(workspace_id: str, upload_id: str, offset: int, request: Request, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    u = _mine(db, user, workspace_id, upload_id)
    if offset != u.received:  # the client is out of step (a retry whose first attempt actually landed, or a stale tab): tell it where we are
        raise HTTPException(409, f"Expected offset {u.received}")
    path = storage.path(u.part_key)
    got, head = 0, b""
    # write after the bytes we already have; if this request dies half way we truncate back, so a retry starts clean
    with open(path, "r+b") as f:
        f.seek(u.received)
        try:
            async for piece in request.stream():
                got += len(piece)
                if got > MAX_CHUNK or u.received + got > u.size:
                    raise HTTPException(413, "Chunk too large")
                if u.received == 0 and len(head) < 32:
                    head += piece[: 32 - len(head)]
                    if len(head) >= 32 or got == len(piece):
                        if not sniff(head) and len(head) >= 12:
                            raise HTTPException(415, "Unsupported or unrecognized file type")
                f.write(piece)
        except BaseException:
            f.truncate(u.received)
            raise
    if got == 0:
        raise HTTPException(400, "Empty chunk")
    u.received += got
    db.commit()
    return out(u)


@router.post("/{upload_id}/complete", response_model=AssetOut, status_code=201)
async def complete(workspace_id: str, upload_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    u = _mine(db, user, workspace_id, upload_id)
    if u.received != u.size:
        raise HTTPException(409, f"Only {u.received} of {u.size} bytes arrived")
    path = storage.path(u.part_key)

    def check() -> tuple[tuple[str, str, str] | None, str]:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            head = f.read(32)
            h.update(head)
            while block := f.read(1 << 20):
                h.update(block)
        return sniff(head), h.hexdigest()

    kind, digest = await run_in_threadpool(check)
    if not kind:
        drop(db, u)
        db.commit()
        raise HTTPException(415, "Unsupported or unrecognized file type")
    media_type, mime, ext = kind
    key = f"{uuid.uuid4().hex}.{ext}"
    path.rename(storage.path(key))
    name, size = u.filename, u.size
    # the session (and its reserved space) goes away in the same commit that records the file
    return await run_in_threadpool(register_asset, db, workspace_id, user, key, name, media_type, mime, size, digest, u)


@router.delete("/{upload_id}", status_code=204)
def cancel(workspace_id: str, upload_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    drop(db, _mine(db, user, workspace_id, upload_id))
    db.commit()
