from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import guard, livekit, recorder
from . import stage as stage_router
from .broadcast import PRESETS, _studio
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role, verified_user
from ..models import Asset, AuditLog, Plan, Project, Recording, Workspace, User

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["recordings"])


class RecOut(BaseModel):
    id: str
    status: str
    quality: str
    asset_id: str | None = None
    error: str = ""
    started_at: datetime
    ended_at: datetime | None = None
    parts: int = 1
    paused_at: datetime | None = None
    paused_s: float = 0.0
    model_config = {"from_attributes": True}


class RecIn(BaseModel):
    quality: str = "720p"


def _open(db, studio_id) -> Recording | None:
    return db.scalar(select(Recording).where(Recording.studio_id == studio_id, Recording.status.in_(recorder.OPEN))
                     .order_by(Recording.started_at.desc()))


@router.post("/studios/{studio_id}/recordings/start", response_model=RecOut, status_code=201)
def start(workspace_id: str, studio_id: str, body: RecIn, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    if body.quality not in PRESETS:
        raise HTTPException(422, "Unknown quality")
    cur = _open(db, s.id)
    if cur and recorder.sync(db, cur, s).status in recorder.OPEN:
        raise HTTPException(409, "This studio is already being recorded")
    guard.check(db, "recording")
    plan = db.get(Plan, db.get(Workspace, workspace_id).plan_key)
    used = db.scalar(select(func.coalesce(func.sum(Asset.size), 0)).where(Asset.workspace_id == workspace_id))
    if used >= plan.limits.get("storage_mb", 0) * 1048576:
        raise HTTPException(402, "Storage quota is full; delete some media before recording")
    settings.recordings_dir.mkdir(parents=True, exist_ok=True)
    rec = Recording(studio_id=s.id, workspace_id=workspace_id, quality=body.quality, started_by=user.id)
    db.add(rec)
    db.commit()
    try:
        if settings.egress_layout_url:
            stage_router.push(s)
        res = livekit.start_recording(s.room_name, recorder.container_path(rec.id), PRESETS[body.quality],
                                      custom_base_url=settings.egress_layout_url)
        rec.egress_id = res.get("egress_id", "")
    except livekit.LiveKitNotConfigured as e:
        rec.status, rec.error = "failed", str(e)[:200]
    except livekit.EgressError:
        rec.status, rec.error = "failed", "Recording service refused the request (is the room empty or egress down?)"
    except Exception:  # noqa: BLE001
        rec.status, rec.error = "failed", ("Recording service unreachable: the Egress service isn't running. On this computer, start it with "
                                           "docker compose --env-file .env -f infra/docker-compose.yml --profile output up -d")
    db.add(AuditLog(actor_id=user.id, action="recording.start", detail={"studio": s.id, "recording": rec.id, "status": rec.status}))
    db.commit()
    if rec.status == "failed":
        raise HTTPException(502, rec.error)
    return rec


@router.post("/studios/{studio_id}/recordings/stop", response_model=RecOut)
def stop(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    rec = _open(db, s.id)
    if not rec:
        raise HTTPException(409, "Not recording")
    if rec.status == "paused":   # the last piece already ended at Pause
        _unpause(rec)
    else:
        _stop_egress(s, rec)
    rec.status, rec.ended_at = "processing", datetime.now(timezone.utc)
    db.add(AuditLog(actor_id=user.id, action="recording.stop", detail={"studio": s.id, "recording": rec.id, "parts": rec.parts}))
    db.commit()
    recorder.sync(db, rec, s)          # usually finishes within a moment...
    if rec.status in recorder.OPEN:
        recorder.finalize_later(rec.id)  # ...otherwise a background thread imports it when Egress is done
    return rec


def _unpause(rec: Recording) -> None:
    p = rec.paused_at if rec.paused_at.tzinfo else rec.paused_at.replace(tzinfo=timezone.utc)
    rec.paused_s = (rec.paused_s or 0) + max(0.0, (datetime.now(timezone.utc) - p).total_seconds())
    rec.paused_at = None


def _stop_egress(s, rec: Recording) -> None:
    try:
        if rec.egress_id:
            livekit.stop_stream(s.room_name, rec.egress_id)
    except livekit.EgressError as e:
        if e.code not in (404, 412):
            raise HTTPException(502, "Recording service refused to stop; try again")
    except Exception:  # noqa: BLE001
        raise HTTPException(502, "Could not reach the recording service; try again")


MAX_PARTS = 50


@router.post("/studios/{studio_id}/recordings/pause", response_model=RecOut)
def pause(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pause: the current piece ends (nothing is recorded or charged while paused); Resume starts the next piece.
    Stop joins the pieces into one file in the library."""
    s = _studio(db, user, workspace_id, studio_id)
    rec = _open(db, s.id)
    if rec:
        recorder.sync(db, rec, s)
    if not rec or rec.status != "recording":
        raise HTTPException(409, "Recording is starting; pause once it has started" if rec and rec.status == "starting" else "Not recording")
    _stop_egress(s, rec)
    rec.status, rec.paused_at = "paused", datetime.now(timezone.utc)
    db.add(AuditLog(actor_id=user.id, action="recording.pause", detail={"studio": s.id, "recording": rec.id, "part": rec.parts}))
    db.commit()
    return rec


@router.post("/studios/{studio_id}/recordings/resume", response_model=RecOut)
def resume(workspace_id: str, studio_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    rec = _open(db, s.id)
    if not rec or rec.status != "paused":
        raise HTTPException(409, "The recording isn't paused")
    if rec.parts >= MAX_PARTS:
        raise HTTPException(409, f"At most {MAX_PARTS} pauses in one recording; stop it and start a new one")
    guard.check(db, "recording")
    try:
        if settings.egress_layout_url:
            stage_router.push(s)
        res = livekit.start_recording(s.room_name, recorder.container_path(rec.id, rec.parts), PRESETS[rec.quality],
                                      custom_base_url=settings.egress_layout_url)
    except livekit.LiveKitNotConfigured as e:
        raise HTTPException(502, str(e)[:200])
    except livekit.EgressError:
        raise HTTPException(502, "Recording service refused to resume (is the room empty?). The recording is still paused.")
    except Exception:  # noqa: BLE001
        raise HTTPException(502, "Recording service unreachable. The recording is still paused.")
    _unpause(rec)
    rec.egress_id, rec.parts, rec.status = res.get("egress_id", ""), rec.parts + 1, "starting"
    db.add(AuditLog(actor_id=user.id, action="recording.resume", detail={"studio": s.id, "recording": rec.id, "part": rec.parts}))
    db.commit()
    return rec


@router.get("/studios/{studio_id}/recordings", response_model=list[RecOut])
def list_recordings(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    for rec in db.scalars(select(Recording).where(Recording.studio_id == s.id, Recording.status.in_(recorder.OPEN))).all():
        recorder.sync(db, rec, s)
    return db.scalars(select(Recording).where(Recording.studio_id == s.id).order_by(Recording.started_at.desc()).limit(10)).all()


@router.post("/recordings/{recording_id}/project", status_code=201)
def make_project(workspace_id: str, recording_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """One click from a finished recording to an editor project with the recording on the timeline."""
    require_role(db, user, workspace_id, "editor")
    rec = db.get(Recording, recording_id)
    a = db.get(Asset, rec.asset_id) if rec and rec.asset_id else None
    if not rec or rec.workspace_id != workspace_id or rec.status != "ready" or not a:
        raise HTTPException(404, "Recording not ready")
    dur = float(a.meta.get("duration") or 0)
    if dur <= 0:
        raise HTTPException(422, "Could not read the recording's length")
    doc = {"version": 1, "width": a.meta.get("width") or 1280, "height": a.meta.get("height") or 720, "fps": 30,
           "tracks": [{"id": "V1", "kind": "video", "clips": [{"id": "rec1", "asset_id": a.id, "start": 0, "duration": dur,
                                                                "in_point": 0, "speed": 1, "volume": 1, "muted": False}]},
                      {"id": "A1", "kind": "audio", "clips": []}]}
    p = Project(workspace_id=workspace_id, name=a.filename.rsplit(".", 1)[0][:160], kind="video", document=doc)
    db.add(p)
    db.commit()
    return {"id": p.id, "name": p.name}
