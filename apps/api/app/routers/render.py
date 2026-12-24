from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import guard, jobs, mediatools, ratelimit, thumbnail, usage
from ..db import get_db
from ..deps import current_user, require_role
from ..plans import DEFAULT_PLANS
from ..models import Asset, Job, Plan, Project, UsageEvent, User, Workspace
from ..renderer import LOUDNESS, PRESETS
from ..timeline import Timeline

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["render"])


class RenderIn(BaseModel):
    preset: str | None = Field(default=None, description="Overrides timeline size, e.g. 720p, vertical-1080")
    hardware: bool = True
    format: Literal["mp4", "mp3", "wav"] = Field(default="mp4", description="mp4 = video; mp3 / wav = sound only (the timeline's mixed audio)")
    start: float | None = Field(default=None, ge=0, le=3600, description="Export only from this second of the timeline (needs end)")
    end: float | None = Field(default=None, ge=0, le=3600, description="... up to this second")
    chapters: bool = Field(default=True, description="MP4 only: write the timeline's markers into the file as chapters")
    loudness: Literal["", "podcast", "youtube", "broadcast"] = Field(
        default="", description="Level the whole export to a loudness target: podcast -16 LUFS, youtube -14, broadcast -23; empty = as mixed")
    cover_asset_id: str | None = Field(default=None, max_length=32, description="MP3 only: an image from the library as the cover art")
    artist: str = Field(default="", max_length=120, description="Artist / show name written into the file's tags")
    album: str = Field(default="", max_length=120, description="Album / series name written into the file's tags")


class JobOut(BaseModel):
    id: str
    kind: str
    status: str
    progress: float
    error: str
    result_asset_id: str | None
    ahead: int = 0          # exports that will run before this one while it is queued
    model_config = {"from_attributes": True}


@router.get("/presets")
def presets():
    return PRESETS


@router.get("/loudness-targets")
def loudness_targets():
    """The loudness targets an export can be levelled to."""
    return [{"key": k, "lufs": v[0], "true_peak": v[1], "label": v[2]} for k, v in LOUDNESS.items()]


@router.get("/fonts")
def text_fonts(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Fonts a text clip can use (those installed on this server), grouped by kind, with the styles each family has."""
    from .. import fonts
    require_role(db, user, workspace_id, "viewer")
    return {"categories": list(fonts.CATEGORIES), "fonts": fonts.available()}


@router.post("/projects/{project_id}/render", response_model=JobOut, status_code=202)
def render(workspace_id: str, project_id: str, body: RenderIn, user: User = Depends(current_user),
           idempotency_key: str | None = Header(default=None, max_length=64),
           db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    if not mediatools.available():
        raise HTTPException(503, "FFmpeg is not installed on the server")
    p = db.get(Project, project_id)
    if not p or p.workspace_id != workspace_id or p.deleted_at is not None:
        raise HTTPException(404, "Project not found")
    if idempotency_key:
        dup = db.scalar(select(Job).where(Job.workspace_id == workspace_id,
                                          Job.idempotency_key == idempotency_key))
        if dup:
            return dup
    if db.get(Workspace, workspace_id).require_approval and not (p.review_status == "approved" and p.review_revision == p.revision):
        raise HTTPException(409, "This workspace exports approved projects only. " + (
            "It was edited after it was approved: ask for review again." if p.review_status == "approved"
            else "Ask for review and export once it's approved."))
    try:
        tl = Timeline.model_validate(p.document or {})
    except Exception as e:
        raise HTTPException(422, f"Invalid timeline: {e}")
    if body.preset:
        if body.preset not in PRESETS:
            raise HTTPException(422, f"Unknown preset; choose from {sorted(PRESETS)}")
        tl = tl.model_copy(update=PRESETS[body.preset])
    if tl.total_duration() <= 0:
        raise HTTPException(422, "Timeline is empty")
    if (body.start is None) != (body.end is None):
        raise HTTPException(422, "Give both start and end to export a range")
    if body.start is not None and (body.end - body.start < 0.05 or body.start >= tl.total_duration()):
        raise HTTPException(422, "The chosen range is empty or outside the timeline")

    ids = {c.asset_id for t in tl.tracks if t.kind != "text" and not t.hidden for c in t.clips}
    if body.format == "mp4" and any(t.kind == "text" and not t.hidden for t in tl.tracks) and not mediatools.find_font():
        raise HTTPException(503, "No font available on the server for text clips (set DY_FONT_FILE)")
    found = set(db.scalars(select(Asset.id).where(Asset.workspace_id == workspace_id, Asset.id.in_(ids))))
    if ids - found:
        raise HTTPException(422, f"Unknown assets in timeline: {sorted(ids - found)}")

    if body.cover_asset_id:
        if body.format != "mp3":
            raise HTTPException(422, "Cover art is for MP3 exports")
        cov = db.get(Asset, body.cover_asset_id)
        if not cov or cov.workspace_id != workspace_id:
            raise HTTPException(422, "Cover image not found")
        if cov.media_type != "image":
            raise HTTPException(422, "The cover must be an image")

    limits = db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits
    # Plan limit applies to the short edge so 1080x1920 (9:16) counts as "1080p".
    if body.format == "mp4" and min(tl.width, tl.height) > limits.get("max_export_height", 1080):
        raise HTTPException(402, "Resolution exceeds your plan's limit")
    length = (body.end - body.start) if body.start is not None else tl.total_duration()
    cap = limits.get("max_export_minutes", DEFAULT_PLANS["free"][1]["max_export_minutes"])
    if length > cap * 60:
        raise HTTPException(402, f"This export is {length / 60:.1f} min long; your plan allows up to {cap} min per export. "
                                 "Export a shorter range or ask an administrator for a larger plan")
    if usage.exports_used(db, workspace_id) + usage.exports_active(db, workspace_id) >= limits.get("exports", 10):
        raise HTTPException(402, "Monthly export limit reached")

    guard.check(db, "export")
    job = Job(workspace_id=workspace_id, user_id=user.id, project_id=p.id, kind="render",
              idempotency_key=idempotency_key,
              params={"timeline": tl.model_dump(), "hardware": body.hardware, "format": body.format, "chapters": body.chapters, "loudness": body.loudness,
                      "cover_asset_id": body.cover_asset_id, "artist": body.artist, "album": body.album,
                      "title": p.name,
                              **({"start": body.start, "end": body.end} if body.start is not None else {})})
    db.add(job)
    db.commit()
    jobs.submit(job.id)
    return job


def _job(db, user, workspace_id, job_id) -> Job:
    require_role(db, user, workspace_id, "viewer")
    j = db.get(Job, job_id)
    if not j or j.workspace_id != workspace_id:
        raise HTTPException(404, "Job not found")
    return j


@router.get("/jobs/{job_id}", response_model=JobOut)
def job_status(workspace_id: str, job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.expire_all()
    j = _job(db, user, workspace_id, job_id)
    return {**JobOut.model_validate(j).model_dump(), "ahead": jobs.ahead(db, j)}


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel(workspace_id: str, job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = _job(db, user, workspace_id, job_id)
    require_role(db, user, workspace_id, "editor")
    if j.status in ("queued", "running"):
        jobs.request_cancel(j.id)
    db.expire_all()
    return db.get(Job, job_id)


class ThumbIn(BaseModel):
    at: float = Field(ge=0, le=3600, description="Seconds into the timeline")
    title: str = Field(default="", max_length=120)
    subtitle: str = Field(default="", max_length=160)
    position: Literal["top", "center", "bottom"] = "bottom"
    side: Literal["center", "left", "right"] = Field(default="center", description="Which side the text lines up against")
    look: Literal["box", "outline", "shadow"] = Field(default="box", description="How the text stands out: on a dark box, with a thick outline, or with a soft shadow")
    edge_color: str = Field(default="#000000", pattern=r"^#[0-9a-fA-F]{6}$", description="The outline's or shadow's colour")
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")  # validated: goes into a filtergraph
    subtitle_color: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$", description="The subtitle's colour (empty: the title's)")
    preset: str | None = Field(default=None, description="Picture size, e.g. 720p or vertical-1080. Default: the project's own shape, scaled so the short side is at most 720 px")
    font: str = Field(default="", max_length=40, pattern=r"^((gf|up)-[a-z0-9_-]+|[a-z0-9]*)$", description="The title's font, as a title's font (GET /fonts, the font library or an uploaded font); empty: the default font")
    bold: bool = False
    zoom: float = Field(default=1.0, ge=1, le=4, description="Close in on the picture (not the title): 1 = the whole frame, 2 = half of it, scaled up")
    zoom_x: float = Field(default=0.5, ge=0, le=1, description="With zoom: which part stays, left (0) to right (1)")
    zoom_y: float = Field(default=0.5, ge=0, le=1, description="With zoom: which part stays, top (0) to bottom (1)")

    @model_validator(mode="after")
    def _known_font(self):
        from ..fonts import FAMILIES
        if self.font and not self.font.startswith(("gf-", "up-")) and self.font not in FAMILIES:
            raise ValueError(f"Unknown font: {self.font}")
        return self


@router.post("/projects/{project_id}/thumbnail", status_code=201)
async def make_thumbnail(workspace_id: str, project_id: str, body: ThumbIn, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """A JPEG of the composed timeline at `at` seconds (optionally with a title), saved into the media library."""
    import hashlib, shutil, uuid
    from ..config import settings
    from ..jobs import AssetRef
    from ..mediatools import find_bin, find_font, pick_encoder, probe
    from ..storage import storage
    require_role(db, user, workspace_id, "editor")
    if not mediatools.available():
        raise HTTPException(503, "FFmpeg is not installed on the server")
    ratelimit.hit(f"thumb:{user.id}", 20, 60, "Too many thumbnails; wait a moment")
    p = db.get(Project, project_id)
    if not p or p.workspace_id != workspace_id or p.deleted_at is not None:
        raise HTTPException(404, "Project not found")
    if body.preset is not None and body.preset not in PRESETS:
        raise HTTPException(422, f"Unknown preset; choose from {sorted(PRESETS)}")
    try:
        tl = Timeline.model_validate(p.document or {})
    except Exception as e:
        raise HTTPException(422, f"Invalid timeline: {e}")
    if body.preset is not None:
        tl = tl.model_copy(update=PRESETS[body.preset])
    elif min(tl.width, tl.height) > 720:  # same shape as the project (vertical stays vertical), kept small and even-sized for the encoder
        k = 720 / min(tl.width, tl.height)
        tl = tl.model_copy(update={"width": round(tl.width * k / 2) * 2, "height": round(tl.height * k / 2) * 2})
    if min(tl.width, tl.height) > db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits.get("max_export_height", 1080):
        raise HTTPException(402, "Resolution exceeds your plan's limit")
    font = find_font()
    needs_font = body.title.strip() or body.subtitle.strip() or any(t.kind == "text" and not t.hidden for t in tl.tracks)
    if needs_font and not font:
        raise HTTPException(503, "No font available on the server for text (set DY_FONT_FILE)")
    ids = {c.asset_id for t in tl.tracks if t.kind != "text" and not t.hidden for c in t.clips}
    refs = {a.id: AssetRef(str(storage.path(a.storage_key)), a.media_type, bool(a.meta.get("has_audio")))
            for a in db.scalars(select(Asset).where(Asset.workspace_id == workspace_id, Asset.id.in_(ids)))}
    if ids - refs.keys():
        raise HTTPException(422, f"Unknown assets in timeline: {sorted(ids - refs.keys())}")
    used = db.scalar(select(func.coalesce(func.sum(Asset.size), 0)).where(Asset.workspace_id == workspace_id))
    quota = db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits["storage_mb"] * 1048576
    if used >= quota:
        raise HTTPException(402, "Storage quota exceeded")

    from .. import fonts as _fonts
    _fonts.WORKSPACE.set(workspace_id)   # this workspace's uploaded fonts can be drawn (the thread pool copies the context)
    workdir = settings.render_dir / f"thumb-{uuid.uuid4().hex}"
    workdir.mkdir(parents=True, exist_ok=True)
    out = workdir / "thumb.jpg"
    try:
        enc, enc_args = pick_encoder(False)  # software encoder: this is a quarter of a second of video
        try:
            await run_in_threadpool(thumbnail.make_still, tl, refs, body.at, out, workdir, find_bin("ffmpeg"), font, enc, enc_args, body.title,
                                    subtitle=body.subtitle, position=body.position, color=body.color,
                                    font_key=body.font, bold=body.bold, subtitle_color=body.subtitle_color, side=body.side, look=body.look, edge_color=body.edge_color,
                                    zoom=body.zoom, zoom_x=body.zoom_x, zoom_y=body.zoom_y)
        except RuntimeError as e:
            raise HTTPException(500, str(e)[:300])
        digest = hashlib.sha256(out.read_bytes()).hexdigest()
        asset = db.scalar(select(Asset).where(Asset.workspace_id == workspace_id, Asset.sha256 == digest))
        if not asset:
            key = f"{uuid.uuid4().hex}.jpg"
            shutil.move(str(out), storage.path(key))
            asset = Asset(workspace_id=workspace_id, uploader_id=user.id, filename=f"thumbnail-{body.at:.1f}s.jpg", media_type="image",
                          mime="image/jpeg", size=storage.path(key).stat().st_size, sha256=digest, storage_key=key,
                          meta=probe(storage.path(key)), source="thumbnail")
            db.add(asset)
            db.add(UsageEvent(workspace_id=workspace_id, user_id=user.id, kind="storage.thumbnail", quantity=asset.size))
            db.commit()
        return {"id": asset.id, "filename": asset.filename, "width": asset.meta.get("width"), "height": asset.meta.get("height"), "size": asset.size}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
