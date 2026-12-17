from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import jobs, mediatools
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, Job, Plan, Project, UsageEvent, User, Workspace
from ..renderer import PRESETS
from ..timeline import Timeline

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["render"])


class RenderIn(BaseModel):
    preset: str | None = Field(default=None, description="Overrides timeline size, e.g. 720p, vertical-1080")
    hardware: bool = True


class JobOut(BaseModel):
    id: str
    kind: str
    status: str
    progress: float
    error: str
    result_asset_id: str | None
    model_config = {"from_attributes": True}


@router.get("/presets")
def presets():
    return PRESETS


@router.post("/projects/{project_id}/render", response_model=JobOut, status_code=202)
def render(workspace_id: str, project_id: str, body: RenderIn, user: User = Depends(current_user),
           idempotency_key: str | None = Header(default=None, max_length=64),
           db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    if not mediatools.available():
        raise HTTPException(503, "FFmpeg is not installed on the server")
    p = db.get(Project, project_id)
    if not p or p.workspace_id != workspace_id:
        raise HTTPException(404, "Project not found")
    if idempotency_key:
        dup = db.scalar(select(Job).where(Job.workspace_id == workspace_id,
                                          Job.idempotency_key == idempotency_key))
        if dup:
            return dup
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

    ids = {c.asset_id for t in tl.tracks if t.kind != "text" and not t.hidden for c in t.clips}
    if any(t.kind == "text" and not t.hidden for t in tl.tracks) and not mediatools.find_font():
        raise HTTPException(503, "No font available on the server for text clips (set DY_FONT_FILE)")
    found = set(db.scalars(select(Asset.id).where(Asset.workspace_id == workspace_id, Asset.id.in_(ids))))
    if ids - found:
        raise HTTPException(422, f"Unknown assets in timeline: {sorted(ids - found)}")

    limits = db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits
    # Plan limit applies to the short edge so 1080x1920 (9:16) counts as "1080p".
    if min(tl.width, tl.height) > limits.get("max_export_height", 1080):
        raise HTTPException(402, "Resolution exceeds your plan's limit")
    month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = db.scalar(select(func.count()).select_from(UsageEvent).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.kind == "export", UsageEvent.created_at >= month))
    active = db.scalar(select(func.count()).select_from(Job).where(
        Job.workspace_id == workspace_id, Job.status.in_(["queued", "running"])))
    if used + active >= limits.get("exports", 10):
        raise HTTPException(402, "Monthly export limit reached")

    job = Job(workspace_id=workspace_id, user_id=user.id, project_id=p.id, kind="render",
              idempotency_key=idempotency_key,
              params={"timeline": tl.model_dump(), "hardware": body.hardware})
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
    return _job(db, user, workspace_id, job_id)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel(workspace_id: str, job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = _job(db, user, workspace_id, job_id)
    require_role(db, user, workspace_id, "editor")
    if j.status in ("queued", "running"):
        jobs.request_cancel(j.id)
    db.expire_all()
    return db.get(Job, job_id)
