from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import usage as usage_mod
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, Membership, Plan, User, Workspace
from ..schemas import UsageOut, WorkspaceIn, WorkspaceOut
from sqlalchemy import func

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Workspace, Membership.role).join(Membership)
                      .where(Membership.user_id == user.id)).all()
    return [WorkspaceOut(id=w.id, name=w.name, kind=w.kind, plan_key=w.plan_key, role=r, auto_captions=w.auto_captions, recording_retention_days=w.recording_retention_days) for w, r in rows]


@router.post("", response_model=WorkspaceOut, status_code=201)
def create_team(body: WorkspaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ws = Workspace(name=body.name, kind="team")
    db.add(ws)
    db.flush()
    db.add(Membership(user_id=user.id, workspace_id=ws.id, role="owner"))
    db.commit()
    return WorkspaceOut(id=ws.id, name=ws.name, kind=ws.kind, plan_key=ws.plan_key, role="owner")


@router.get("/{workspace_id}/usage", response_model=UsageOut)
def usage(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    ws = db.get(Workspace, workspace_id)
    plan = db.get(Plan, ws.plan_key)
    used = db.scalar(select(func.coalesce(func.sum(Asset.size), 0)).where(Asset.workspace_id == workspace_id))
    return UsageOut(plan=plan.key, storage_used_mb=round(used / 1048576, 2),
                    storage_limit_mb=plan.limits["storage_mb"], limits=plan.limits,
                    period_start=usage_mod.month_start().date().isoformat(), resets_on=usage_mod.next_month().date().isoformat(),
                    exports_used=usage_mod.exports_used(db, workspace_id), exports_limit=plan.limits.get("exports", 0),
                    transcription_minutes_used=round(usage_mod.transcription_seconds(db, workspace_id) / 60, 1),
                    transcription_minutes_limit=plan.limits.get("transcription_minutes", 0),
                    broadcast_minutes_used=round(usage_mod.broadcast_seconds(db, workspace_id) / 60, 1),
                    broadcast_minutes_limit=plan.limits.get("broadcast_minutes", 0))


def _row(r: dict) -> dict:
    return {"exports": r["exports"], "transcription_minutes": round(r["transcription_seconds"] / 60, 1),
            "broadcast_minutes": round(r["broadcast_seconds"] / 60, 1), "uploaded_mb": round(r["uploaded_bytes"] / 1048576, 1)}


@router.get("/{workspace_id}/usage/history")
def usage_history(workspace_id: str, months: int = 6, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Month-by-month totals (newest first), and for owners/admins who used what this month."""
    m = require_role(db, user, workspace_id, "viewer")
    months = max(1, min(12, months))
    periods = usage_mod.months(months)
    out = {"months": [{"month": a.strftime("%Y-%m"), **_row(usage_mod.total(usage_mod.breakdown(db, workspace_id, a, b)))} for a, b in periods],
           "members": None}
    if m.role in ("owner", "admin"):
        a, b = periods[0]
        rows = usage_mod.breakdown(db, workspace_id, a, b)
        people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(rows)))).all()}
        out["members"] = sorted(({"user_id": uid, "name": (people[uid].name or people[uid].email) if uid in people else "Former member",
                                  "email": people[uid].email if uid in people else "", **_row(r)} for uid, r in rows.items()),
                                key=lambda x: (-x["exports"], -x["transcription_minutes"], -x["broadcast_minutes"], -x["uploaded_mb"], x["name"]))
    return out


RETENTION_CHOICES = (0, 7, 14, 30, 60, 90, 180, 365)


class SettingsIn(BaseModel):
    """Only the settings sent are changed."""
    auto_captions: bool | None = None
    recording_retention_days: int | None = None


@router.patch("/{workspace_id}/settings", response_model=WorkspaceOut)
def update_settings(workspace_id: str, body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = require_role(db, user, workspace_id, "admin")
    ws = db.get(Workspace, workspace_id)
    changed = body.model_dump(exclude_none=True)
    if "recording_retention_days" in changed and changed["recording_retention_days"] not in RETENTION_CHOICES:
        raise HTTPException(422, f"Keep recordings for one of: {', '.join(str(d) for d in RETENTION_CHOICES if d)} days, or 0 to keep them")
    for k, v in changed.items():
        setattr(ws, k, v)
    db.add(AuditLog(actor_id=user.id, action="workspace.settings", detail={"workspace": workspace_id, **changed}))
    db.commit()
    return WorkspaceOut(id=ws.id, name=ws.name, kind=ws.kind, plan_key=ws.plan_key, role=m.role, auto_captions=ws.auto_captions,
                        recording_retention_days=ws.recording_retention_days)
