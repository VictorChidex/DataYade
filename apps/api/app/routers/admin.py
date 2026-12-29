"""Admin pages' API: every workspace with its plan and this month's usage, moving a workspace to another plan, and
editing a plan's limits. Only accounts with users.is_admin (set with `python -m app.admin grant EMAIL`); every change
is written to the audit log."""
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import costs, guard, mfa, ratelimit, usage as usage_mod
from ..db import get_db
from ..deps import current_user
from ..models import Asset, AuditLog, Membership, Plan, User, Workspace
from ..security import make_token, read_claims, verify_password
from ..plans import DEFAULT_PLANS, UNLIMITED

router = APIRouter(prefix="/admin", tags=["admin"])

LIMIT_KEYS = list(DEFAULT_PLANS["free"][1])   # the limits every plan has
LIMIT_MAX = UNLIMITED


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Admins only")
    return user


CONFIRM_MINUTES = 10
CONFIRM_NEEDED = "Confirm it's you to make admin changes"   # the admin page asks for the password when it sees this


def confirmed_admin(admin: User = Depends(admin_user), x_admin_confirm: str = Header(default="")) -> User:
    """Changes (plans, limits, the spending guard) need a recent password check (and 2FA code), not just a session:
    a stolen session token alone can look but not change anything."""
    claims = read_claims(x_admin_confirm, scope="admin-confirm") if x_admin_confirm else None
    if not claims or claims.get("sub") != admin.id:
        raise HTTPException(403, CONFIRM_NEEDED)
    return admin


class ConfirmIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(default="", max_length=32)


@router.post("/confirm")
def confirm(body: ConfirmIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Password (and the 2FA code when it's on) again: gives a token for admin changes, valid CONFIRM_MINUTES."""
    ratelimit.hit(f"admin-confirm:{admin.id}", 10, 600, "Too many tries; wait a few minutes")
    if not verify_password(body.password, admin.password_hash):
        raise HTTPException(401, "That password is not right")
    mfa.require_second_factor(db, admin, body.code)
    db.add(AuditLog(actor_id=admin.id, action="admin.confirmed"))
    db.commit()
    return {"token": make_token(admin.id, CONFIRM_MINUTES, scope="admin-confirm"), "expires_in": CONFIRM_MINUTES * 60}


@router.get("/plans")
def list_plans(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Workspace.plan_key, func.count()).group_by(Workspace.plan_key)).all())
    order = {k: i for i, k in enumerate(DEFAULT_PLANS)}
    plans = sorted(db.scalars(select(Plan)).all(), key=lambda p: order.get(p.key, 99))
    return [{"key": p.key, "name": p.name, "limits": {k: p.limits.get(k, 0) for k in LIMIT_KEYS}, "workspaces": counts.get(p.key, 0)}
            for p in plans]


class PlanEdit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    limits: dict[str, int] = Field(default_factory=dict)


@router.put("/plans/{key}")
def edit_plan(key: str, body: PlanEdit, admin: User = Depends(confirmed_admin), db: Session = Depends(get_db)):
    p = db.get(Plan, key)
    if not p:
        raise HTTPException(404, "No such plan")
    bad = [k for k in body.limits if k not in LIMIT_KEYS]
    if bad:
        raise HTTPException(422, f"Unknown limit: {', '.join(bad)}")
    if any(v < 0 or v > LIMIT_MAX for v in body.limits.values()):
        raise HTTPException(422, f"Limits must be between 0 and {LIMIT_MAX}")
    if "max_export_height" in body.limits and body.limits["max_export_height"] < 240:
        raise HTTPException(422, "The export height limit must be at least 240")
    if "max_export_minutes" in body.limits and body.limits["max_export_minutes"] < 1:
        raise HTTPException(422, "The longest export must be at least 1 minute")
    before = {"name": p.name, "limits": dict(p.limits)}
    p.limits = {**p.limits, **body.limits}       # a new dict, so the JSON column is saved
    if body.name:
        p.name = body.name
    changed = {k: [before["limits"].get(k), v] for k, v in body.limits.items() if before["limits"].get(k) != v}
    if body.name and body.name != before["name"]:
        changed["name"] = [before["name"], body.name]
    if changed:
        db.add(AuditLog(actor_id=admin.id, action="admin.plan_edited", detail={"plan": key, "changed": changed}))
    db.commit()
    return {"key": p.key, "name": p.name, "limits": {k: p.limits.get(k, 0) for k in LIMIT_KEYS}, "changed": sorted(changed)}


@router.get("/workspaces")
def list_workspaces(q: str = "", admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Every workspace with its owner, plan, member count and this month's usage (newest first, at most 500)."""
    owners = dict(db.execute(select(Membership.workspace_id, User.email).join(User, User.id == Membership.user_id)
                             .where(Membership.role == "owner")).all())
    members = dict(db.execute(select(Membership.workspace_id, func.count()).group_by(Membership.workspace_id)).all())
    storage = dict(db.execute(select(Asset.workspace_id, func.coalesce(func.sum(Asset.size), 0)).group_by(Asset.workspace_id)).all())
    needle = q.strip().lower()
    from datetime import datetime, timezone
    cost = {x["id"]: x["cost"] for x in costs.workspace_costs(db, costs.rates(), datetime.now(timezone.utc))}
    out = []
    for w in db.scalars(select(Workspace).order_by(Workspace.created_at.desc())):
        owner = owners.get(w.id, "")
        if needle and needle not in w.name.lower() and needle not in owner.lower():
            continue
        out.append({"id": w.id, "name": w.name, "kind": w.kind, "plan_key": w.plan_key, "owner": owner,
                    "members": members.get(w.id, 0), "created_at": w.created_at.isoformat(),
                    "storage_mb": round(storage.get(w.id, 0) / 1048576, 1),
                    "exports": usage_mod.exports_used(db, w.id),
                    "transcription_minutes": round(usage_mod.transcription_seconds(db, w.id) / 60, 1),
                    "broadcast_minutes": round(usage_mod.broadcast_seconds(db, w.id) / 60, 1),
                    "cost_usd": cost.get(w.id, 0.0)})
        if len(out) >= 500:
            break
    return out


class PlanChange(BaseModel):
    plan_key: str = Field(min_length=1, max_length=32)


@router.put("/workspaces/{workspace_id}/plan")
def change_plan(workspace_id: str, body: PlanChange, admin: User = Depends(confirmed_admin), db: Session = Depends(get_db)):
    w = db.get(Workspace, workspace_id)
    if not w:
        raise HTTPException(404, "No such workspace")
    if not db.get(Plan, body.plan_key):
        raise HTTPException(422, "No such plan")
    if w.plan_key != body.plan_key:
        db.add(AuditLog(actor_id=admin.id, action="admin.workspace_plan_changed",
                        detail={"workspace": w.id, "from": w.plan_key, "to": body.plan_key}))
        w.plan_key = body.plan_key
        db.commit()
    return {"id": w.id, "plan_key": w.plan_key}


@router.get("/costs")
def cost_report(months: int = 6, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Platform-wide use by month (newest first) and its cost at the configured rates, against the monthly budget."""
    return costs.report(db, months)


# ---------- spending guard ----------
class SpendLimitIn(BaseModel):
    on: bool


class EmergencyIn(BaseModel):
    on: bool
    reason: str = Field(default="", max_length=200)


@router.get("/guard")
def guard_status(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return guard.status(db)


@router.post("/guard/alerts/check")
def guard_check_alerts(admin: User = Depends(confirmed_admin), db: Session = Depends(get_db)):
    """Run the spending alert check now (it also runs every few minutes). Returns the status with the thresholds just sent."""
    sent = guard.check_alerts(db)
    return {**guard.status(db), "just_sent": sent}


@router.put("/guard/spend-limit")
def guard_spend_limit(body: SpendLimitIn, admin: User = Depends(confirmed_admin), db: Session = Depends(get_db)):
    guard.set_spend_limit(db, body.on, admin.id)
    return guard.status(db)


@router.post("/guard/emergency")
def guard_emergency(body: EmergencyIn, admin: User = Depends(confirmed_admin), db: Session = Depends(get_db)):
    """on=true: stop exports, broadcasts, recordings and queued transcriptions now, and refuse new ones.
    on=false: resume. Both are audit-logged."""
    stopped = None
    if body.on:
        if not body.reason.strip():
            raise HTTPException(422, "Say why (it is shown to people whose work is refused)")
        stopped = guard.stop_everything(db, admin.id, body.reason.strip())
    else:
        guard.resume(db, admin.id)
    return {**guard.status(db), "stopped": stopped}
