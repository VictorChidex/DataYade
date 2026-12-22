"""Pictures from a text prompt (see app/imagegen.py). Editors and up; counted against the plan's monthly
ai_generations allowance; results land in the media library tagged "ai"."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import guard, imagegen, usage
from ..db import get_db
from ..deps import current_user, require_role
from ..models import AuditLog, ImageJob, UsageEvent, User

router = APIRouter(prefix="/workspaces/{workspace_id}/images", tags=["images"])
MAX_WAITING = 5   # per workspace, queued or running


class ImageIn(BaseModel):
    prompt: str = Field(min_length=3, max_length=500)
    negative: str = Field(default="", max_length=300)
    size: str = Field(default="square")
    steps: int = Field(default=25, ge=10, le=40)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


def _used(db: Session, workspace_id: str) -> int:
    """Pictures made this month, plus those still waiting (so a burst can't pass the allowance)."""
    done = db.scalar(select(func.count()).select_from(UsageEvent).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.kind == "image.generate", UsageEvent.created_at >= usage.month_start())) or 0
    return done + _waiting(db, workspace_id)


def _waiting(db: Session, workspace_id: str) -> int:
    return db.scalar(select(func.count()).select_from(ImageJob).where(
        ImageJob.workspace_id == workspace_id, ImageJob.status.in_(("queued", "running")))) or 0


def _out(j: ImageJob) -> dict:
    return {"id": j.id, "prompt": j.prompt, "negative": j.negative, "width": j.width, "height": j.height, "steps": j.steps,
            "seed": j.seed, "status": j.status, "error": j.error, "asset_id": j.asset_id, "seconds": j.seconds,
            "created_at": j.created_at.isoformat()}


@router.get("")
def status(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Whether this server can make pictures (and why not), this month's count and the latest jobs."""
    require_role(db, user, workspace_id, "editor")
    ready, why = imagegen.get_engine().status()
    jobs = db.scalars(select(ImageJob).where(ImageJob.workspace_id == workspace_id).order_by(ImageJob.created_at.desc()).limit(20)).all()
    return {"ready": ready, "reason": why, "licence": imagegen.LICENCE, "sizes": imagegen.SIZES,
            "used": _used(db, workspace_id), "limit": usage.limits(db, workspace_id).get("ai_generations", 0),
            "jobs": [_out(j) for j in jobs]}


@router.post("", status_code=202)
def create(workspace_id: str, body: ImageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    if body.size not in imagegen.SIZES:
        raise HTTPException(422, "Size must be square, landscape or portrait")
    ready, why = imagegen.get_engine().status()
    if not ready:
        raise HTTPException(503, why)
    guard.check(db, "image")
    limit = usage.limits(db, workspace_id).get("ai_generations", 0)
    if _used(db, workspace_id) >= limit:
        raise HTTPException(402, f"Monthly picture limit reached: your plan allows {limit} this month")
    if _waiting(db, workspace_id) >= MAX_WAITING:
        raise HTTPException(429, f"{MAX_WAITING} pictures are already waiting; try again when one is done")
    w, h = imagegen.SIZES[body.size]
    j = ImageJob(workspace_id=workspace_id, user_id=user.id, prompt=" ".join(body.prompt.split()), negative=" ".join(body.negative.split()),
                 width=w, height=h, steps=body.steps, seed=body.seed if body.seed is not None else imagegen.new_seed())
    db.add(j)
    db.add(AuditLog(actor_id=user.id, action="image.generate", detail={"workspace": workspace_id, "job": j.id}))
    db.commit()
    imagegen.enqueue(j.id)
    return _out(j)


@router.get("/{job_id}")
def get_job(workspace_id: str, job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    j = db.get(ImageJob, job_id)
    if not j or j.workspace_id != workspace_id:
        raise HTTPException(404, "Picture not found")
    return _out(j)
