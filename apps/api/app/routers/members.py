from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import mailer, ratelimit
from ..config import settings
from ..db import get_db
from ..deps import ROLE_RANK, current_user, require_role, verified_user
from ..models import AuditLog, Membership, User, Workspace, WorkspaceInvite
from ..security import aware, hash_secret, new_secret

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["members"])
public = APIRouter(prefix="/invitations", tags=["invitations"])
INVITABLE = ("viewer", "editor", "admin")
MAX_PENDING = 50
_now = lambda: datetime.now(timezone.utc)


def _can_manage(actor: str, target: str, new: str | None = None) -> bool:
    """Owners manage everyone. Admins manage only viewers/editors and may only hand out those roles."""
    if actor == "owner":
        return True
    if actor != "admin":
        return False
    return target in ("viewer", "editor") and (new is None or new in ("viewer", "editor"))


class InviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    role: str = Field(default="editor", pattern="^(viewer|editor|admin)$")


@router.post("/invitations", status_code=201)
def invite(workspace_id: str, body: InviteIn, background: BackgroundTasks, user: User = Depends(verified_user),
           db: Session = Depends(get_db)):
    me = require_role(db, user, workspace_id, "admin")
    if not _can_manage(me.role, "viewer", body.role):
        raise HTTPException(403, "Only an owner can invite admins")
    email = body.email.lower()
    ws = db.get(Workspace, workspace_id)
    if ws.kind == "personal":
        raise HTTPException(409, "Create a team workspace to invite people")
    if db.scalar(select(Membership).join(User, User.id == Membership.user_id)
                 .where(Membership.workspace_id == workspace_id, func.lower(User.email) == email)):
        raise HTTPException(409, "That person is already a member")
    pending = db.scalar(select(func.count()).select_from(WorkspaceInvite).where(
        WorkspaceInvite.workspace_id == workspace_id, WorkspaceInvite.accepted_at.is_(None), WorkspaceInvite.revoked.is_(False),
        WorkspaceInvite.expires_at > _now()))
    if pending >= MAX_PENDING:
        raise HTTPException(409, "Too many pending invitations; revoke some first")
    ratelimit.hit(f"invite:{user.id}", 20, 3600, "Invitation limit reached; try again later")
    raw, h = new_secret()
    inv = WorkspaceInvite(workspace_id=workspace_id, email=email, role=body.role, token_hash=h, invited_by=user.id,
                          expires_at=_now() + timedelta(days=7))
    db.add(inv)
    db.add(AuditLog(actor_id=user.id, action="workspace.invited", detail={"workspace": workspace_id, "invite": inv.id, "role": body.role}))
    db.commit()
    link = f"{settings.app_url}/invite/{raw}"
    background.add_task(mailer.send, email, f"{user.name or user.email} invited you to {ws.name} on DataYade",
                        f"You have been invited to join \"{ws.name}\" as {body.role}.\n\nAccept (sign in with this email address first):\n{link}\n\nThe link expires in 7 days.")
    # The link is also returned once so an admin can share it directly where email isn't set up.
    return {"id": inv.id, "email": email, "role": body.role, "path": f"/invite/{raw}", "expires_at": inv.expires_at.isoformat()}


@router.get("/invitations")
def list_invites(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "admin")
    rows = db.scalars(select(WorkspaceInvite).where(WorkspaceInvite.workspace_id == workspace_id, WorkspaceInvite.accepted_at.is_(None),
                                                    WorkspaceInvite.revoked.is_(False), WorkspaceInvite.expires_at > _now())
                      .order_by(WorkspaceInvite.created_at.desc())).all()
    return [{"id": i.id, "email": i.email, "role": i.role, "expires_at": aware(i.expires_at).isoformat()} for i in rows]


@router.delete("/invitations/{invite_id}", status_code=204)
def revoke(workspace_id: str, invite_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    me = require_role(db, user, workspace_id, "admin")
    inv = db.get(WorkspaceInvite, invite_id)
    if not inv or inv.workspace_id != workspace_id:
        raise HTTPException(404, "Invitation not found")
    if not _can_manage(me.role, "viewer", inv.role):
        raise HTTPException(403, "Only an owner can revoke an admin invitation")
    inv.revoked = True
    db.add(AuditLog(actor_id=user.id, action="workspace.invite_revoked", detail={"invite": inv.id}))
    db.commit()


class AcceptIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


@public.post("/accept")
def accept(body: AcceptIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.hit(f"accept:{request.client.host if request.client else '?'}", settings.auth_rate_per_min, 60)
    bad = HTTPException(404, "This invitation is invalid, expired, or was sent to a different email address")
    inv = db.scalar(select(WorkspaceInvite).where(WorkspaceInvite.token_hash == hash_secret(body.token)))
    if not inv or inv.revoked or inv.accepted_at or aware(inv.expires_at) < _now() or inv.email != user.email.lower():
        raise bad  # one message for every failure: no oracle for who was invited where
    m = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.workspace_id == inv.workspace_id))
    if not m:
        db.add(Membership(user_id=user.id, workspace_id=inv.workspace_id, role=inv.role))
    inv.accepted_at = _now()
    db.add(AuditLog(actor_id=user.id, action="workspace.invite_accepted", detail={"workspace": inv.workspace_id, "invite": inv.id}))
    db.commit()
    ws = db.get(Workspace, inv.workspace_id)
    return {"workspace_id": ws.id, "name": ws.name, "role": (m.role if m else inv.role)}


@router.get("/members")
def members(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    rows = db.execute(select(User, Membership.role).join(Membership, Membership.user_id == User.id)
                      .where(Membership.workspace_id == workspace_id)).all()
    return sorted([{"user_id": u.id, "name": u.name, "email": u.email, "role": r} for u, r in rows],
                  key=lambda x: (-ROLE_RANK[x["role"]], x["email"]))


class RoleIn(BaseModel):
    role: str = Field(pattern="^(viewer|editor|admin|owner)$")


def _owners(db, workspace_id) -> int:
    return db.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id == workspace_id, Membership.role == "owner"))


@router.patch("/members/{user_id}")
def set_role(workspace_id: str, user_id: str, body: RoleIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    me = require_role(db, user, workspace_id, "admin")
    tgt = db.scalar(select(Membership).where(Membership.user_id == user_id, Membership.workspace_id == workspace_id))
    if not tgt:
        raise HTTPException(404, "Member not found")
    if user_id == user.id and me.role != "owner":
        raise HTTPException(403, "You cannot change your own role")
    if not _can_manage(me.role, tgt.role, body.role):
        raise HTTPException(403, "You are not allowed to make that change")  # permission first: no state leaks to the unauthorised
    if tgt.role == "owner" and body.role != "owner" and _owners(db, workspace_id) <= 1:
        raise HTTPException(409, "A workspace needs at least one owner")
    old, tgt.role = tgt.role, body.role
    db.add(AuditLog(actor_id=user.id, action="workspace.role_changed", detail={"workspace": workspace_id, "user": user_id, "from": old, "to": body.role}))
    db.commit()
    return {"user_id": user_id, "role": tgt.role}


@router.delete("/members/{user_id}", status_code=204)
def remove(workspace_id: str, user_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    me = require_role(db, user, workspace_id, "viewer")
    tgt = db.scalar(select(Membership).where(Membership.user_id == user_id, Membership.workspace_id == workspace_id))
    if not tgt:
        raise HTTPException(404, "Member not found")
    if user_id != user.id and not _can_manage(me.role, tgt.role):
        raise HTTPException(403, "You are not allowed to remove that member")
    if tgt.role == "owner" and _owners(db, workspace_id) <= 1:
        raise HTTPException(409, "A workspace needs at least one owner")
    db.delete(tgt)
    db.add(AuditLog(actor_id=user.id, action="workspace.member_removed" if user_id != user.id else "workspace.left",
                    detail={"workspace": workspace_id, "user": user_id}))
    db.commit()
