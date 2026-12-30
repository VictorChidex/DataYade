from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import mailer, mfa, qr, ratelimit, secretbox
from ..db import get_db
from ..deps import current_user
from ..models import AuditLog, User
from ..schemas import TokenOut
from ..security import aware, read_claims, verify_password
from .auth import _ip, _issue, _now, check_native

router = APIRouter(prefix="/auth", tags=["two-factor"], dependencies=[Depends(check_native)])


class PasswordIn(BaseModel):
    password: str = Field(max_length=200)


class CodeIn(BaseModel):
    code: str = Field(max_length=64)


class PasswordCodeIn(PasswordIn):
    code: str = Field(default="", max_length=64)


def _reauth(user: User, password: str) -> None:
    if not verify_password(password, user.password_hash):
        raise HTTPException(403, "Password is incorrect")


@router.get("/2fa/status")
def status(user: User = Depends(current_user)):
    return {"enabled": mfa.enabled(user), "recovery_left": len(user.recovery_hashes or []) if mfa.enabled(user) else 0}


@router.post("/2fa/setup")
def setup(body: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Start enrolment: a fresh secret is stored (encrypted) but does nothing until a code from the app confirms it."""
    ratelimit.hit(f"mfa-setup:{user.id}", 10, 3600)
    _reauth(user, body.password)
    if mfa.enabled(user):
        raise HTTPException(409, "Two-step verification is already on")
    secret = mfa.new_secret()
    user.totp_secret = secretbox.seal(secret)
    db.commit()
    uri = mfa.otpauth_uri(user.email, secret)
    return {"secret": secret, "uri": uri, "qr": qr.data_url(uri)}


@router.post("/2fa/enable")
def enable(body: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.hit(f"mfa-enable:{user.id}", 10, 600)
    secret = mfa.secret_of(user)
    if not secret or mfa.enabled(user):
        raise HTTPException(409, "Start setup first")
    step = mfa.match(secret, body.code, 0)
    if step is None:
        raise HTTPException(401, "That code is not right. Check the time on your phone and try the next code.")
    shown, hashed = mfa.new_recovery_codes()
    user.totp_enabled_at, user.totp_last_step, user.recovery_hashes = _now(), step, hashed
    db.add(AuditLog(actor_id=user.id, action="auth.2fa_enabled"))
    db.commit()
    return {"recovery_codes": shown}


@router.post("/2fa/disable", status_code=204)
def disable(body: PasswordCodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.hit(f"mfa-off:{user.id}", 10, 3600)
    _reauth(user, body.password)
    if not mfa.enabled(user):
        raise HTTPException(409, "Two-step verification is not on")
    if not body.code.strip():
        raise HTTPException(403, "Enter the code from your authenticator app")
    mfa.check(db, user, body.code)
    user.totp_secret, user.totp_enabled_at, user.totp_last_step, user.recovery_hashes = None, None, 0, []
    db.add(AuditLog(actor_id=user.id, action="auth.2fa_disabled"))
    db.commit()


@router.post("/2fa/recovery-codes")
def new_codes(body: PasswordCodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.hit(f"mfa-rc:{user.id}", 10, 3600)
    _reauth(user, body.password)
    if not mfa.enabled(user):
        raise HTTPException(409, "Two-step verification is not on")
    mfa.require_second_factor(db, user, body.code)
    shown, hashed = mfa.new_recovery_codes()
    user.recovery_hashes = hashed
    db.add(AuditLog(actor_id=user.id, action="auth.2fa_recovery_regenerated"))
    db.commit()
    return {"recovery_codes": shown}


class Login2In(BaseModel):
    mfa_token: str = Field(max_length=2000)
    code: str = Field(max_length=64)


@router.post("/login/2fa", response_model=TokenOut, response_model_exclude_none=True)
def login_second_step(body: Login2In, request: Request, response: Response, background: BackgroundTasks, db: Session = Depends(get_db)):
    ratelimit.hit(f"mfa-login:{_ip(request)}", 20, 60)
    claims = read_claims(body.mfa_token, "mfa")
    user = db.get(User, claims["sub"]) if claims else None
    if not user or not mfa.enabled(user):
        raise HTTPException(401, "Sign in again")
    ratelimit.hit(f"mfa-user:{user.id}", 15, 600)
    if user.password_changed_at and claims["iat"] < aware(user.password_changed_at).timestamp():   # SQLite: naive UTC
        raise HTTPException(401, "Sign in again")
    kind = mfa.check(db, user, body.code)
    db.add(AuditLog(actor_id=user.id, action="auth.login", detail={"second_factor": kind}))
    low = kind == "recovery" and len(user.recovery_hashes or []) <= 2
    db.commit()
    if kind == "recovery":
        background.add_task(mailer.send, user.email, "A recovery code was used on your DataYade account",
                            f"A one-time recovery code was just used to sign in. {len(user.recovery_hashes or [])} remain."
                            "\nIf this wasn't you, change your password and regenerate your recovery codes right away."
                            + ("\n\nYou are almost out of recovery codes; generate new ones from Account." if low else ""))
    return _issue(db, request, response, user)
