"""Self-service privacy: profile, data export, account deletion, team deletion."""
from pathlib import Path

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import mailer, mfa, privacy, ratelimit
from ..db import get_db
from ..deps import current_user, require_role
from ..config import settings
from ..models import AuditLog, EmailToken, Membership, User, Workspace
from ..schemas import UserOut
from ..security import new_secret, verify_password
from .auth import _clear_cookie, _user_out

router = APIRouter(prefix="/account", tags=["account"])


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.patch("/profile", response_model=UserOut)
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.name = body.name.strip()
    db.add(AuditLog(actor_id=user.id, action="account.profile_updated"))
    db.commit()
    return _user_out(user)


@router.get("/export")
def export(request: Request, media: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.hit(f"export:{user.id}", 5, 3600, "Too many exports; try again later")
    path = privacy.build_export(db, user, include_media=media)
    db.add(AuditLog(actor_id=user.id, action="account.exported", detail={"media": media}))
    db.commit()
    return FileResponse(path, media_type="application/zip", filename="dataYade-export.zip",
                        headers={"Cache-Control": "no-store"}, background=BackgroundTask(lambda: Path(path).unlink(missing_ok=True)))


@router.get("/deletion-check")
def deletion_check(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What deleting the account would do, so the UI can say it in plain words before asking for a password."""
    erase, leave = [], []
    for m in db.scalars(select(Membership).where(Membership.user_id == user.id)):
        ws = db.get(Workspace, m.workspace_id)
        others = db.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id == ws.id, Membership.user_id != user.id))
        (erase if ws.kind == "personal" or not others else leave).append({"id": ws.id, "name": ws.name})
    return {"erase": erase, "leave": leave, "blockers": privacy.deletion_blockers(db, user)}


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=200)
    confirm: str = Field(max_length=255)  # the account's email, typed
    code: str = Field(default="", max_length=64)  # authenticator code, if two-step is on


@router.post("/delete", status_code=204)
def delete_account(body: DeleteAccountIn, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.hit(f"delacct:{user.id}", 5, 3600)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    mfa.require_second_factor(db, user, body.code)
    if body.confirm.strip().lower() != user.email.lower():
        raise HTTPException(422, "Type your account email to confirm")
    if (b := privacy.deletion_blockers(db, user)):
        raise HTTPException(409, "You are the only owner of a team that has other members: "
                            + ", ".join(x["name"] for x in b) + ". Make someone else an owner or delete the team first.")
    privacy.delete_user_data(db, user)
    db.commit()
    _clear_cookie(response)


class DeleteTeamIn(BaseModel):
    password: str = Field(max_length=200)
    confirm: str = Field(max_length=120)  # the team's name, typed
    code: str = Field(default="", max_length=64)


@router.post("/workspaces/{workspace_id}/delete", status_code=204)
def delete_team(workspace_id: str, body: DeleteTeamIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "owner")
    ws = db.get(Workspace, workspace_id)
    if ws.kind != "team":
        raise HTTPException(422, "Your personal workspace is removed by deleting your account")
    ratelimit.hit(f"delws:{user.id}", 5, 3600)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    mfa.require_second_factor(db, user, body.code)
    if body.confirm.strip() != ws.name:
        raise HTTPException(422, "Type the team name to confirm")
    privacy.delete_workspace_data(db, ws.id)
    db.add(AuditLog(actor_id=user.id, action="workspace.deleted", detail={"workspace": workspace_id}))
    db.commit()


class EmailChangeIn(BaseModel):
    new_email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(max_length=200)
    code: str = Field(default="", max_length=64)


def mask(email: str) -> str:
    local, _, dom = email.partition("@")
    return f"{local[:1]}***@{dom}"


@router.post("/email", status_code=202)
def request_email_change(body: EmailChangeIn, request: Request, background: BackgroundTasks, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """Ask to move the account to a new address. The change only happens when the link sent to the NEW address is opened,
    and the answer is the same whether or not that address is already taken (so this can't be used to probe for accounts)."""
    ratelimit.hit(f"email-change:{user.id}", 5, 3600)
    ratelimit.hit(f"email-change-ip:{request.client.host if request.client else '?'}", 20, 3600)
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password is incorrect")
    mfa.require_second_factor(db, user, body.code)
    new = body.new_email.strip().lower()
    if new == user.email.lower():
        raise HTTPException(422, "That is already your email address")
    db.query(EmailToken).filter(EmailToken.user_id == user.id, EmailToken.purpose == "email_change", EmailToken.used_at.is_(None)).delete()
    taken = db.scalar(select(User.id).where(func.lower(User.email) == new))
    if not taken:
        raw, h = new_secret()
        db.add(EmailToken(user_id=user.id, purpose="email_change", token_hash=h, data=new, expires_at=datetime.now(timezone.utc) + timedelta(hours=2)))
        background.add_task(mailer.send, new, "Confirm your new DataYade email",
                            f"Confirm this as your new DataYade email address:\n{settings.app_url}/confirm-email/{raw}\n\n"
                            "The link works once and expires in 2 hours. If you didn't ask for this, ignore this message.")
        background.add_task(mailer.send, user.email, "Someone asked to change your DataYade email",
                            f"A change of your account email to {mask(new)} was requested.\nNothing changes until that address confirms. "
                            "If this wasn't you, change your password now.")
    db.add(AuditLog(actor_id=user.id, action="account.email_change_requested"))
    db.commit()
    return {"detail": "If that address can be used, a confirmation link is on its way. Your email changes when you open it."}
