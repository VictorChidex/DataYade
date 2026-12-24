import hashlib
import uuid

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, Plan, Transcript, UsageEvent, User, Workspace
from pydantic import BaseModel, Field

from ..schemas import AssetOut, clean_folder, moved_folder
from .. import mediatools, privacy, proxies, transcribe
from .. import peaks as peaks_mod
from .. import quota as quota_mod
from ..mediatools import probe
from ..security import read_token
from ..sniff import sniff
from ..storage import storage

router = APIRouter(prefix="/workspaces/{workspace_id}/assets", tags=["media"])
CHUNK = 1024 * 1024


@router.get("", response_model=list[AssetOut])
def list_assets(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    assets = db.scalars(select(Asset).where(Asset.workspace_id == workspace_id).order_by(Asset.created_at.desc())).all()
    rows = db.execute(select(Transcript.asset_id, Transcript.status, Transcript.progress, Transcript.segments)
                      .where(Transcript.workspace_id == workspace_id)).all()
    caps = {r.asset_id: {"status": r.status, "progress": round(r.progress or 0, 2), "count": len(r.segments or [])} for r in rows}
    return [AssetOut.model_validate(a).model_copy(update={"captions": caps.get(a.id)}) for a in assets]


@router.post("", response_model=AssetOut, status_code=201)
async def upload(workspace_id: str, file: UploadFile, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    ws = db.get(Workspace, workspace_id)
    limits = db.get(Plan, ws.plan_key).limits
    max_bytes = min(limits.get("max_upload_mb", 500), settings.max_upload_mb) * 1048576

    head = await file.read(32)
    kind = sniff(head)
    if not kind:
        raise HTTPException(415, "Unsupported or unrecognized file type")
    media_type, mime, ext = kind

    key = f"{uuid.uuid4().hex}.{ext}"
    path = storage.path(key)
    h, size = hashlib.sha256(head), len(head)
    try:
        with open(path, "wb") as out:
            out.write(head)
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:  # bounds what a refused upload can write; the quota itself is checked after de-duplication
                    raise HTTPException(413, "File exceeds the per-upload size limit")
                h.update(chunk)
                out.write(chunk)
    except BaseException:
        storage.delete(key)
        raise
    return register_asset(db, workspace_id, user, key, file.filename or "upload", media_type, mime, size, h.hexdigest())


def register_asset(db: Session, workspace_id: str, user: User, key: str, filename: str, media_type: str, mime: str,
                   size: int, digest: str, upload=None, source: str = "upload", link=None) -> Asset:
    """The file is already stored under `key`: de-duplicate, check the quota, record, and kick off proxies / waveform /
    auto-captions. The duplicate check, quota check and save happen together under the workspace's quota lock.
    `upload` is the finished chunked-upload session: its reserved space is handed over to the new file in the same commit.
    `link(db, asset)` runs inside that same commit, so whatever points at the new file can never be left half-saved."""
    meta = probe(storage.path(key))  # slow-ish: done before taking the lock
    with quota_mod.lock(workspace_id):
        existing = db.scalar(select(Asset).where(Asset.workspace_id == workspace_id, Asset.sha256 == digest))
        if existing:  # duplicate detection
            storage.delete(key)
            if upload is not None:
                db.delete(upload)
            if link is not None:
                link(db, existing)
            db.commit()
            return existing
        try:
            quota_mod.check(db, workspace_id, size, exclude_upload=upload.id if upload is not None else None)
        except HTTPException:
            storage.delete(key)
            if upload is not None:
                db.delete(upload)
                db.commit()
            raise
        if upload is not None:
            db.delete(upload)
        asset = Asset(workspace_id=workspace_id, uploader_id=user.id,
                      filename=filename[:255], media_type=media_type,
                      mime=mime, size=size, sha256=digest, storage_key=key, meta=meta, source=source)
        db.add(asset)
        if link is not None:
            db.flush()
            link(db, asset)
        db.add(UsageEvent(workspace_id=workspace_id, user_id=user.id, kind="storage.upload", quantity=size))
        if source == "upload":   # for the activity history (files made by recordings or AI have their own entries)
            db.add(AuditLog(actor_id=user.id, action="asset.uploaded", detail={"workspace": workspace_id, "name": asset.filename}))
        db.commit()
    proxies.request(db, asset)
    peaks_mod.schedule(asset)
    transcribe.auto_enqueue(asset.id)
    return asset


def _viewer(db, t, authorization, workspace_id, asset_id) -> Asset:
    """Authorize via Bearer header or a media-scope token (?t=) so <img>/<video> tags work."""
    if t:
        uid = read_token(t, "media")
        user = db.get(User, uid) if uid else None
        if not user:
            raise HTTPException(401, "Invalid media token")
    else:
        user = current_user(authorization, db)
    require_role(db, user, workspace_id, "viewer")
    a = db.get(Asset, asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "Asset not found")
    return a


@router.get("/{asset_id}/content")
def content(workspace_id: str, asset_id: str, t: str | None = None, authorization: str = Header(default=""),
            db: Session = Depends(get_db)):
    a = _viewer(db, t, authorization, workspace_id, asset_id)
    return FileResponse(storage.path(a.storage_key), media_type=a.mime, filename=a.filename)


@router.get("/{asset_id}/thumb")
def thumb(workspace_id: str, asset_id: str, t: str | None = None, authorization: str = Header(default=""),
          db: Session = Depends(get_db)):
    a = _viewer(db, t, authorization, workspace_id, asset_id)
    if a.media_type == "audio":
        raise HTTPException(404, "No thumbnail for audio")
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    dst = settings.cache_dir / f"{a.storage_key.split('.')[0]}.thumb.jpg"
    if not dst.exists() and not mediatools.thumbnail(storage.path(a.storage_key), dst, a.media_type,
                                                    a.meta.get("duration")):
        raise HTTPException(503, "Thumbnail unavailable")
    return FileResponse(dst, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{asset_id}/proxy")
def proxy(workspace_id: str, asset_id: str, t: str | None = None, authorization: str = Header(default=""),
          db: Session = Depends(get_db)):
    a = _viewer(db, t, authorization, workspace_id, asset_id)
    p = proxies.proxy_path(a.storage_key)
    if not p.exists():
        raise HTTPException(404, "Proxy not ready")
    return FileResponse(p, media_type="video/mp4")


def _peaks(a: Asset) -> list[int]:
    if not (a.media_type == "audio" or a.meta.get("has_audio")):
        raise HTTPException(404, "Asset has no audio")
    got = peaks_mod.build(a)  # needed right now: build inline (shares the lock with any background build)
    if got is None:
        raise HTTPException(503, "Waveform unavailable")
    return got


@router.get("/{asset_id}/waveform")
def waveform(workspace_id: str, asset_id: str, response: Response, t: str | None = None, authorization: str = Header(default=""),
             db: Session = Depends(get_db)):
    """The file's peaks, or 202 {"status": "pending"} while they are still being built in the background."""
    a = _viewer(db, t, authorization, workspace_id, asset_id)
    if not peaks_mod.has_audio(a):
        raise HTTPException(404, "Asset has no audio")
    got = peaks_mod.cached(a)
    if got is not None:
        return {"peaks_per_second": mediatools.PEAKS_PER_SEC, "peaks": got}
    if peaks_mod.recently_failed(a):
        raise HTTPException(503, "Waveform unavailable")
    peaks_mod.schedule(a)
    response.status_code = 202
    response.headers["Retry-After"] = "1"
    return {"status": "pending"}


@router.get("/{asset_id}/silences")
def silences(workspace_id: str, asset_id: str, threshold_db: float = Query(-35, ge=-80, le=0), min_seconds: float = Query(0.6, ge=0.2, le=10),
             pad_seconds: float = Query(0.12, ge=0, le=1), t: str | None = None, authorization: str = Header(default=""),
             db: Session = Depends(get_db)):
    """Quiet stretches of an asset's audio, in source seconds: the input for 'Remove silences' in the editor."""
    a = _viewer(db, t, authorization, workspace_id, asset_id)
    ranges = mediatools.find_silences(_peaks(a), mediatools.PEAKS_PER_SEC, threshold_db, min_seconds, pad_seconds)
    return {"silences": ranges, "removable_seconds": round(sum(b - a_ for a_, b in ranges), 2)}


MAX_TAGS = 20
_TAG = re.compile(r"^[\w][\w \-]{0,31}$")


def clean_tags(raw: list[str]) -> list[str]:
    """Trim, lower-case and collapse spaces; drop empties and duplicates (first spelling wins). Raises ValueError on a bad tag."""
    out: list[str] = []
    for t in raw:
        t = " ".join(str(t).split()).lower()
        if not t:
            continue
        if not _TAG.match(t):
            raise ValueError(f"Tag {t[:40]!r}: use up to 32 letters, digits, spaces, '-' or '_'")
        if t not in out:
            out.append(t)
    if len(out) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags per file")
    return out


class TagsIn(BaseModel):
    tags: list[str] = Field(max_length=100)


class TagRenameIn(BaseModel):
    old: str = Field(min_length=1, max_length=64)
    new: str = Field(default="", max_length=64)  # empty removes the tag


@router.post("/tags/rename")
def rename_tag(workspace_id: str, body: TagRenameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rename a tag on every file in the workspace (merging into an existing tag), or remove it when `new` is empty."""
    require_role(db, user, workspace_id, "editor")
    old = " ".join(body.old.split()).lower()
    try:
        new = clean_tags([body.new])
    except ValueError as e:
        raise HTTPException(422, str(e))
    changed = 0
    for a in db.scalars(select(Asset).where(Asset.workspace_id == workspace_id)):
        tags = list(a.tags or [])
        if old not in tags:
            continue
        out: list[str] = []
        for t in tags:
            for x in (new if t == old else [t]):
                if x not in out:
                    out.append(x)
        a.tags = out
        changed += 1
    if changed:
        db.add(AuditLog(actor_id=user.id, action="assets.tag_rename", detail={"workspace": workspace_id, "files": changed}))
    db.commit()
    return {"files": changed, "tag": new[0] if new else None}


class FolderIn(BaseModel):
    folder: str = Field(max_length=80)


class FolderRenameIn(BaseModel):
    old: str = Field(max_length=80)
    new: str = Field(max_length=80)


@router.post("/folders/rename")
def rename_folder(workspace_id: str, body: FolderRenameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rename a media folder for every file in it and its subfolders, which move along (merges into a folder of that name;
    "" takes the files out of any folder and lifts its subfolders up a level)."""
    require_role(db, user, workspace_id, "editor")
    old = clean_folder(body.old)
    if not old:
        raise HTTPException(422, "Choose a folder to rename")
    new = clean_folder(body.new)
    files = [a for a in db.scalars(select(Asset).where(Asset.workspace_id == workspace_id, Asset.folder != "")) if moved_folder(a.folder, old, new) is not None]
    for a in files:
        a.folder = moved_folder(a.folder, old, new)
    db.commit()
    return {"moved": len(files)}


@router.put("/{asset_id}/folder", response_model=AssetOut)
def set_folder(workspace_id: str, asset_id: str, body: FolderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """File a media file in a folder ("" = no folder)."""
    require_role(db, user, workspace_id, "editor")
    a = db.get(Asset, asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "Asset not found")
    a.folder = clean_folder(body.folder)
    db.commit()
    return a


@router.put("/{asset_id}/tags", response_model=AssetOut)
def set_tags(workspace_id: str, asset_id: str, body: TagsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Replace a file's tags (send the whole list)."""
    require_role(db, user, workspace_id, "editor")
    a = db.get(Asset, asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "Asset not found")
    try:
        a.tags = clean_tags(body.tags)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return a


@router.post("/{asset_id}/proxy/retry", response_model=AssetOut)
def retry_proxy(workspace_id: str, asset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Try again to make the light preview copy of a large video (after it failed)."""
    require_role(db, user, workspace_id, "editor")
    a = db.get(Asset, asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "Asset not found")
    if not proxies.needs_proxy(a):
        raise HTTPException(422, "This file is small enough to preview directly")
    if a.meta.get("proxy") in ("pending", "ready"):
        raise HTTPException(409, "The preview copy is already " + ("being made" if a.meta.get("proxy") == "pending" else "ready"))
    proxies.request(db, a, reset=True)
    db.add(AuditLog(actor_id=user.id, action="asset.proxy_retry", detail={"asset": a.id}))
    db.commit()
    return a


@router.delete("/{asset_id}", status_code=204)
def delete_asset(workspace_id: str, asset_id: str, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    a = db.get(Asset, asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "Asset not found")
    privacy.delete_asset_files(a)
    db.execute(delete(Transcript).where(Transcript.asset_id == a.id))
    db.add(AuditLog(actor_id=user.id, action="asset.deleted", detail={"workspace": workspace_id, "name": a.filename}))
    db.delete(a)
    db.commit()
