"""AI audio (see app/aiaudio.py): a voiceover from text, and voice clean-up of a library file. Editors and up.
Voiceovers count against the plan's monthly ai_voice_minutes; clean-up is limited by length and the storage quota."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import aiaudio, guard, usage
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, AudioJob, UsageEvent, User

router = APIRouter(prefix="/workspaces/{workspace_id}/ai-audio", tags=["ai-audio"])
MAX_WAITING = 5
CHARS_PER_SECOND = 15.0   # rough speaking rate at speed 1, to check the allowance before a voiceover is made


class VoiceIn(BaseModel):
    text: str = Field(min_length=2, max_length=aiaudio.MAX_TEXT)
    voice: str = Field(default="af_heart", max_length=20)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class CleanIn(BaseModel):
    asset_id: str = Field(min_length=1, max_length=32)


def estimate_seconds(text: str, speed: float) -> float:
    return len(" ".join(text.split())) / CHARS_PER_SECOND / speed


def voice_seconds_used(db: Session, workspace_id: str) -> int:
    return db.scalar(select(func.coalesce(func.sum(UsageEvent.quantity), 0)).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.kind == "voice", UsageEvent.created_at >= usage.month_start())) or 0


def _waiting(db: Session, workspace_id: str) -> int:
    return db.scalar(select(func.count()).select_from(AudioJob).where(
        AudioJob.workspace_id == workspace_id, AudioJob.status.in_(("queued", "running")))) or 0


def _out(j: AudioJob) -> dict:
    return {"id": j.id, "kind": j.kind, "text": j.text, "voice": j.voice, "speed": j.speed, "source_id": j.source_id,
            "status": j.status, "error": j.error, "asset_id": j.asset_id, "seconds": j.seconds, "result_seconds": j.result_seconds,
            "created_at": j.created_at.isoformat()}


@router.get("")
def status(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    v_ok, v_why = aiaudio.get_voice().status()
    c_ok, c_why = aiaudio.get_clean().status()
    jobs = db.scalars(select(AudioJob).where(AudioJob.workspace_id == workspace_id).order_by(AudioJob.created_at.desc()).limit(20)).all()
    return {"voice": {"ready": v_ok, "reason": v_why, "licence": aiaudio.VOICE_LICENCE,
                      "voices": [{"id": k, "label": v, **{f: aiaudio.VOICE_INFO.get(k, {}).get(f) for f in ("accent", "gender", "licence", "noncommercial", "about", "good_for")}}
                                 for k, v in aiaudio.VOICES.items() if k in aiaudio.get_voice().voices()],
                      "used_seconds": voice_seconds_used(db, workspace_id),
                      "limit_minutes": usage.limits(db, workspace_id).get("ai_voice_minutes", 0), "max_text": aiaudio.MAX_TEXT},
            "clean": {"ready": c_ok, "reason": c_why, "max_minutes": aiaudio.MAX_CLEAN_MINUTES},
            "jobs": [_out(j) for j in jobs]}


def _common(db: Session, workspace_id: str) -> None:
    guard.check(db, "ai_audio")
    if _waiting(db, workspace_id) >= MAX_WAITING:
        raise HTTPException(429, f"{MAX_WAITING} AI audio jobs are already waiting; try again when one is done")


@router.post("/voice", status_code=202)
def make_voice(workspace_id: str, body: VoiceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    if body.voice not in aiaudio.VOICES:
        raise HTTPException(422, "Unknown voice")
    if body.voice not in aiaudio.get_voice().voices():
        raise HTTPException(422, "That voice isn't available on this server")
    ok, why = aiaudio.get_voice().status()
    if not ok:
        raise HTTPException(503, why)
    _common(db, workspace_id)
    limit = usage.limits(db, workspace_id).get("ai_voice_minutes", 0) * 60
    need = estimate_seconds(body.text, body.speed)
    used = voice_seconds_used(db, workspace_id)
    if used + need > limit:
        raise HTTPException(402, f"Monthly AI voice limit reached: this needs about {need / 60:.1f} min and "
                                 f"{max(0, limit - used) / 60:.1f} of your {limit // 60} minutes are left this month")
    j = AudioJob(workspace_id=workspace_id, user_id=user.id, kind="voice", text=" ".join(body.text.split()), voice=body.voice, speed=round(body.speed, 2))
    db.add(j)
    db.add(AuditLog(actor_id=user.id, action="ai.voice", detail={"workspace": workspace_id, "job": j.id}))
    db.commit()
    aiaudio.enqueue(j.id)
    return _out(j)


@router.post("/clean", status_code=202)
def clean(workspace_id: str, body: CleanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    a = db.get(Asset, body.asset_id)
    if not a or a.workspace_id != workspace_id:
        raise HTTPException(404, "File not found")
    if not (a.media_type == "audio" or (a.media_type == "video" and a.meta.get("has_audio"))):
        raise HTTPException(422, "This file has no sound to clean up")
    if float(a.meta.get("duration") or 0) > aiaudio.MAX_CLEAN_MINUTES * 60:
        raise HTTPException(422, f"Too long: up to {aiaudio.MAX_CLEAN_MINUTES} minutes can be cleaned at a time")
    ok, why = aiaudio.get_clean().status()
    if not ok:
        raise HTTPException(503, why)
    _common(db, workspace_id)
    j = AudioJob(workspace_id=workspace_id, user_id=user.id, kind="clean", source_id=a.id, text=a.filename[:500])
    db.add(j)
    db.add(AuditLog(actor_id=user.id, action="ai.clean", detail={"workspace": workspace_id, "job": j.id, "asset": a.id}))
    db.commit()
    aiaudio.enqueue(j.id)
    return _out(j)


@router.get("/{job_id}")
def get_job(workspace_id: str, job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    j = db.get(AudioJob, job_id)
    if not j or j.workspace_id != workspace_id:
        raise HTTPException(404, "Job not found")
    return _out(j)
