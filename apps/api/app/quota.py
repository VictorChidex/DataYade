"""Storage quota, checked atomically per workspace.

"Used" is the media already stored plus the full size of every chunked upload still in flight (those bytes are
reserved when the upload starts). The final check and the save happen together under a per-workspace lock, so two
uploads finishing at the same moment cannot both squeeze into the last bit of space. The lock is per process, which
matches the single-process deployment (see KNOWN_ISSUES.md)."""
import threading
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Asset, Plan, UploadSession, Workspace

_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)
_guard = threading.Lock()


def lock(workspace_id: str) -> threading.Lock:
    with _guard:
        return _locks[workspace_id]


def limit_bytes(db: Session, workspace_id: str) -> int:
    return db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits["storage_mb"] * 1048576


def used_bytes(db: Session, workspace_id: str, exclude_upload: str | None = None) -> int:
    stored = db.scalar(select(func.coalesce(func.sum(Asset.size), 0)).where(Asset.workspace_id == workspace_id)) or 0
    q = select(func.coalesce(func.sum(UploadSession.size), 0)).where(UploadSession.workspace_id == workspace_id)
    if exclude_upload:
        q = q.where(UploadSession.id != exclude_upload)
    from .models import LocalTrack
    local = db.scalar(select(func.coalesce(func.sum(LocalTrack.received), 0)).where(LocalTrack.workspace_id == workspace_id,
                                                                                LocalTrack.status == "uploading")) or 0
    return stored + (db.scalar(q) or 0) + local


def check(db: Session, workspace_id: str, extra: int, exclude_upload: str | None = None) -> None:
    """402 if `extra` more bytes do not fit. Call while holding lock(workspace_id) when the bytes are about to be recorded."""
    if used_bytes(db, workspace_id, exclude_upload) + extra > limit_bytes(db, workspace_id):
        raise HTTPException(402, "Storage quota exceeded")
