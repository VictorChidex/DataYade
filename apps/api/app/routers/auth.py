import hashlib
import math
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import mailer, mfa, ratelimit
from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..models import AuditLog, EmailToken, LoginThrottle, Membership, RefreshToken, SignupRequest, User, Workspace, uid
from ..schemas import LoginIn, MfaRequired, RegisterIn, TokenOut, UserOut
from ..security import aware, hash_password, hash_secret, make_token, new_secret, password_problem, verify_password

COOKIE = "dy_refresh"
_DUMMY = hash_password("dummy-password-for-timing")  # constant-ish work for unknown emails
_now = lambda: datetime.now(timezone.utc)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _guard(request: Request) -> None:
    """CSRF defence for cookie-authenticated endpoints: a browser Origin, if sent, must be one of ours.
    (SameSite=Lax plus a JSON-only body already stops cross-site form posts; this closes the rest.)"""
    origin = request.headers.get("origin")
    if origin and origin not in settings.cors_origins.split(","):
        raise HTTPException(403, "Bad origin")


# ---------- sessions (rotating refresh tokens in an httpOnly cookie) ----------
def _set_cookie(resp: Response, raw: str) -> None:
    resp.set_cookie(COOKIE, raw, max_age=settings.refresh_days * 86400, httponly=True, samesite="lax",
                    secure=settings.env != "dev", path="/api/v1/auth")


def _clear_cookie(resp: Response) -> None:
    resp.delete_cookie(COOKIE, path="/api/v1/auth", httponly=True, samesite="lax", secure=settings.env != "dev")


NATIVE_HEADER = "x-dy-client"     # "native": the mobile/desktop app keeps its refresh token in the OS keychain
REFRESH_HEADER = "x-dy-refresh"   # where a native app sends that token back


def _native(request: Request) -> bool:
    """A native app asks for its refresh token in the response body. Browsers never get that: every browser POST
    carries an Origin header and native HTTP clients send none, so a script on a page (XSS) cannot opt out of the
    httpOnly cookie."""
    if request.headers.get(NATIVE_HEADER, "").lower() != "native":
        return False
    if request.headers.get("origin"):
        raise HTTPException(400, "Native sign-in is not available from a browser")
    return True


def check_native(request: Request) -> None:
    """Route guard: refuse a browser's native-mode request before anything is created or changed."""
    _native(request)


router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(check_native)])


def _raw_refresh(request: Request) -> str | None:
    return request.cookies.get(COOKIE) or (request.headers.get(REFRESH_HEADER) if _native(request) else None)


def _issue(db: Session, request: Request, resp: Response, user: User, family: str | None = None,
           family_started: datetime | None = None) -> TokenOut:
    native = _native(request)
    raw, h = new_secret()
    t = _now()
    db.add(RefreshToken(user_id=user.id, family_id=family or uid(), token_hash=h, family_started_at=family_started or t,
                        expires_at=t + timedelta(days=settings.refresh_days),
                        user_agent=(request.headers.get("user-agent") or "")[:200], ip=_ip(request)))
    db.commit()
    if native:
        return TokenOut(access_token=make_token(user.id), refresh_token=raw)
    _set_cookie(resp, raw)
    return TokenOut(access_token=make_token(user.id))


def _revoke_family(db: Session, family: str) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.family_id == family, RefreshToken.revoked_at.is_(None))
               .values(revoked_at=_now()))


def revoke_all_sessions(db: Session, user_id: str) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
               .values(revoked_at=_now()))


def _verification_mail(db: Session, user: User, background: BackgroundTasks) -> None:
    raw, h = new_secret()
    db.add(EmailToken(user_id=user.id, purpose="verify", token_hash=h, expires_at=_now() + timedelta(hours=48)))
    db.commit()
    background.add_task(mailer.send, user.email, "Confirm your DataYade email",
                        f"Confirm your email address:\n{settings.app_url}/verify-email/{raw}\n\nThis link works once and expires in 48 hours.")


def _user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, name=u.name, email_verified=bool(u.email_verified_at), two_factor=mfa.enabled(u), is_admin=bool(u.is_admin))


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


SIGNUP_HOURS = 24
CHECK_EMAIL = "Check your email: we sent a link to finish signing up. It expires in 24 hours."


@router.post("/register", status_code=202)
def register(body: RegisterIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Always the same answer, whether or not the address already has an account: the difference only
    reaches the inbox. New address: a link that creates the account. Taken: a "was this you?" note."""
    ratelimit.hit(f"register:{_ip(request)}", settings.register_rate_per_hour, 3600, "Too many sign-ups from this network; try later")
    email = body.email.strip().lower()
    if (p := password_problem(body.password, email, body.name)):
        raise HTTPException(422, p)
    ratelimit.hit(f"register-email:{_throttle_key(email)}", 5, 3600, "We already sent a few emails to that address; check its inbox")
    pw_hash = hash_password(body.password)  # hashed on both paths, so the reply takes about as long either way
    t = _now()
    db.execute(SignupRequest.__table__.delete().where(SignupRequest.expires_at < t))
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        db.commit()
        background.add_task(mailer.send, email, "Someone tried to sign up with your email",
                            "Someone (maybe you) tried to create a DataYade account with this email address, "
                            "but it already has one. Nothing was changed.\n\n"
                            f"Sign in: {settings.app_url}/\nForgot your password? {settings.app_url}/forgot-password\n\n"
                            "If it wasn't you, you can ignore this email.")
        return {"status": "check_email", "message": CHECK_EMAIL}
    raw, h = new_secret()
    db.add(SignupRequest(email=email, name=body.name, password_hash=pw_hash, token_hash=h, expires_at=t + timedelta(hours=SIGNUP_HOURS)))
    db.commit()
    background.add_task(mailer.send, email, "Finish signing up to DataYade",
                        f"Open this link to create your account and sign in:\n{settings.app_url}/signup/{raw}\n\n"
                        f"It works once and expires in {SIGNUP_HOURS} hours. If you didn't sign up, ignore this email: no account is made.")
    return {"status": "check_email", "message": CHECK_EMAIL}


@router.post("/register/complete", response_model=TokenOut, status_code=201, response_model_exclude_none=True)
def register_complete(body: TokenIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """The emailed link: creates the account (its email already proven) and signs in, once."""
    ratelimit.hit(f"signup:{_ip(request)}", settings.auth_rate_per_min, 60)
    req = db.scalar(select(SignupRequest).where(SignupRequest.token_hash == hash_secret(body.token)))
    bad = HTTPException(400, "This sign-up link is invalid, used or expired. Sign up again, or sign in if you already have an account.")
    if not req or aware(req.expires_at) < _now():
        raise bad
    email = req.email
    db.execute(SignupRequest.__table__.delete().where(SignupRequest.email == email))  # every pending link for the address dies
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        db.commit()
        raise bad
    user = User(email=email, name=req.name, password_hash=req.password_hash, email_verified_at=_now())
    db.add(user)
    db.flush()
    ws = Workspace(name=f"{req.name or email.split('@')[0]}'s workspace", kind="personal")
    db.add(ws)
    db.flush()
    db.add(Membership(user_id=user.id, workspace_id=ws.id, role="owner"))
    db.add(AuditLog(actor_id=user.id, action="auth.register"))
    db.commit()
    return _issue(db, request, response, user)


def _throttle_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


@router.post("/login", response_model=TokenOut | MfaRequired, response_model_exclude_none=True)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.hit(f"login:{_ip(request)}", settings.auth_rate_per_min, 60)
    key = _throttle_key(body.email)
    th = db.get(LoginThrottle, key)
    t = _now()
    if th and th.locked_until and aware(th.locked_until) > t:
        mins = max(1, int((aware(th.locked_until) - t).total_seconds() // 60) + 1)
        raise HTTPException(429, f"Too many failed attempts. Try again in about {mins} minutes.",
                            headers={"Retry-After": str(mins * 60)})
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY)
    if not user or not ok:
        if not th:
            th = LoginThrottle(key=key, failures=0)
            db.add(th)
        elif aware(th.updated_at) < t - timedelta(minutes=settings.lockout_minutes):
            th.failures = 0  # old failures expire
        th.failures += 1
        th.updated_at = t
        if th.failures >= settings.lockout_threshold:
            th.locked_until, th.failures = t + timedelta(minutes=settings.lockout_minutes), 0
        db.add(AuditLog(actor_id=user.id if user else None, action="auth.login_failed"))
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    if th:
        db.delete(th)
    if mfa.enabled(user):  # password was right; the session is only issued after the second step
        db.commit()
        return MfaRequired(mfa_token=make_token(user.id, minutes=5, scope="mfa"))
    db.add(AuditLog(actor_id=user.id, action="auth.login"))
    db.commit()
    return _issue(db, request, response, user)


@router.post("/refresh", response_model=TokenOut, response_model_exclude_none=True)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    _guard(request)
    ratelimit.hit(f"refresh:{_ip(request)}", settings.auth_rate_per_min * 3, 60)
    fail = HTTPException(401, "Session expired")
    raw = _raw_refresh(request)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_secret(raw))) if raw else None
    if not row:
        _clear_cookie(response)
        raise fail
    t = _now()
    if row.revoked_at or aware(row.expires_at) < t or aware(row.family_started_at) < t - timedelta(days=settings.session_max_days):
        _clear_cookie(response)
        raise fail
    if row.rotated_at and (t - aware(row.rotated_at)).total_seconds() > settings.refresh_grace_seconds:
        # A token that was already exchanged is being replayed: assume theft and end the whole session.
        _revoke_family(db, row.family_id)
        db.add(AuditLog(actor_id=row.user_id, action="auth.refresh_reuse", detail={"family": row.family_id}))
        db.commit()
        _clear_cookie(response)
        raise fail
    user = db.get(User, row.user_id)
    if not user:
        raise fail
    row.rotated_at = row.rotated_at or t
    db.commit()
    return _issue(db, request, response, user, row.family_id, aware(row.family_started_at))


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    _guard(request)
    raw = _raw_refresh(request)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_secret(raw))) if raw else None
    if row:
        _revoke_family(db, row.family_id)
        db.commit()
    _clear_cookie(response)


@router.post("/logout-all", status_code=204)
def logout_all(response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    revoke_all_sessions(db, user.id)
    db.add(AuditLog(actor_id=user.id, action="auth.logout_all"))
    db.commit()
    _clear_cookie(response)


@router.get("/sessions")
def sessions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = _now()
    rows = db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None),
                                                 RefreshToken.rotated_at.is_(None), RefreshToken.expires_at > t)
                      .order_by(RefreshToken.created_at.desc())).all()
    return [{"id": r.id, "started": aware(r.family_started_at).isoformat(), "last_active": aware(r.created_at).isoformat(),
             "ip": r.ip, "device": r.user_agent[:80]} for r in rows]


# ---------- account ----------
@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return _user_out(user)


# The editor's preferences: a small flat object of plain values. The editor checks each one when it reads them (as it does
# for its local copy); the server only keeps the shape and size sane.
PREFS_MAX_KEYS, PREFS_MAX_TEXT = 40, 200


def _clean_prefs(raw) -> dict:
    if not isinstance(raw, dict) or len(raw) > PREFS_MAX_KEYS:
        raise HTTPException(422, f"Preferences must be an object of at most {PREFS_MAX_KEYS} settings")
    out = {}
    for k, v in raw.items():
        if not (isinstance(k, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", k)):
            raise HTTPException(422, "A preference name must be letters, digits or _ (up to 40)")
        if isinstance(v, bool) or (isinstance(v, (int, float)) and math.isfinite(v)):
            out[k] = v
        elif isinstance(v, str) and len(v) <= PREFS_MAX_TEXT:
            out[k] = v
        else:
            raise HTTPException(422, f"Preference {k} must be true/false, a number or text of at most {PREFS_MAX_TEXT} characters")
    return out


@router.get("/me/editor-prefs")
def get_editor_prefs(user: User = Depends(current_user)):
    """The editor's saved preferences ({} if never saved): they follow the account between browsers."""
    return user.editor_prefs or {}


@router.put("/me/editor-prefs")
def put_editor_prefs(body: dict = Body(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.editor_prefs = _clean_prefs(body)
    db.commit()
    return user.editor_prefs


@router.get("/media-token", response_model=TokenOut)
def media_token(user: User = Depends(current_user)):
    """Short-lived, media-read-only token so <video>/<img> tags can stream without the API token."""
    return TokenOut(access_token=make_token(user.id, minutes=30, scope="media"))


def _consume(db: Session, raw: str, purpose: str) -> EmailToken | None:
    row = db.scalar(select(EmailToken).where(EmailToken.token_hash == hash_secret(raw), EmailToken.purpose == purpose))
    if not row or row.used_at or aware(row.expires_at) < _now():
        return None
    return row


@router.post("/verify-email", status_code=204)
def verify_email(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.hit(f"verify:{_ip(request)}", settings.auth_rate_per_min, 60)
    row = _consume(db, body.token, "verify")
    if not row:
        raise HTTPException(400, "This link is invalid or has expired")
    row.used_at = _now()
    user = db.get(User, row.user_id)
    user.email_verified_at = user.email_verified_at or _now()
    db.add(AuditLog(actor_id=user.id, action="auth.email_verified"))
    db.commit()


@router.post("/resend-verification", status_code=202)
def resend_verification(background: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.email_verified_at:
        return {"status": "already_verified"}
    ratelimit.hit(f"resend:{user.id}", 3, 3600, "Verification email was sent recently; check your inbox")
    _verification_mail(db, user, background)
    return {"status": "sent"}


class ForgotIn(BaseModel):
    email: str = Field(max_length=255)


@router.post("/forgot-password", status_code=202)
def forgot_password(body: ForgotIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    ratelimit.hit(f"forgot:{_ip(request)}", settings.auth_rate_per_min, 60)
    email = body.email.strip().lower()
    ratelimit.hit(f"forgot-email:{email}", 3, 3600, "A reset email was sent recently; check your inbox")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user:
        raw, h = new_secret()
        db.add(EmailToken(user_id=user.id, purpose="reset", token_hash=h, expires_at=_now() + timedelta(hours=1)))
        db.add(AuditLog(actor_id=user.id, action="auth.reset_requested"))
        db.commit()
        background.add_task(mailer.send, user.email, "Reset your DataYade password",
                            f"Choose a new password:\n{settings.app_url}/reset-password/{raw}\n\nThis link works once and expires in 1 hour. "
                            "If you did not ask for this, ignore this email; your password has not changed.")
    return {"status": "ok"}  # identical whether or not the account exists


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=200)


@router.post("/reset-password", status_code=204)
def reset_password(body: ResetIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.hit(f"reset:{_ip(request)}", settings.auth_rate_per_min, 60)
    row = _consume(db, body.token, "reset")
    if not row:
        raise HTTPException(400, "This link is invalid or has expired")
    user = db.get(User, row.user_id)
    if (p := password_problem(body.password, user.email, user.name)):
        raise HTTPException(422, p)
    t = _now()
    user.password_hash, user.password_changed_at = hash_password(body.password), t
    user.email_verified_at = user.email_verified_at or t  # the link reached their inbox
    db.execute(update(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == "reset", EmailToken.used_at.is_(None))
               .values(used_at=t))
    revoke_all_sessions(db, user.id)
    th = db.get(LoginThrottle, _throttle_key(user.email))
    if th:
        db.delete(th)
    db.add(AuditLog(actor_id=user.id, action="auth.password_reset"))
    db.commit()
    _clear_cookie(response)


class ChangeIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=10, max_length=200)
    code: str = Field(default="", max_length=64)


@router.post("/change-password", response_model=TokenOut, response_model_exclude_none=True)
def change_password(body: ChangeIn, request: Request, response: Response, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    ratelimit.hit(f"chpw:{user.id}", 10, 3600)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Current password is incorrect")
    mfa.require_second_factor(db, user, body.code)
    if (p := password_problem(body.new_password, user.email, user.name)):
        raise HTTPException(422, p)
    user.password_hash, user.password_changed_at = hash_password(body.new_password), _now()
    revoke_all_sessions(db, user.id)  # every other device is signed out
    db.add(AuditLog(actor_id=user.id, action="auth.password_changed"))
    db.commit()
    return _issue(db, request, response, user)


class ConfirmIn(BaseModel):
    token: str = Field(max_length=200)


@router.post("/confirm-email-change", status_code=204)
def confirm_email_change(body: ConfirmIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    ratelimit.hit(f"confirm-email:{_ip(request)}", 20, 60)
    tok = _consume(db, body.token, "email_change")
    if not tok:
        raise HTTPException(400, "This link is invalid or has expired")
    user = db.get(User, tok.user_id)
    new = tok.data.lower()
    if not user or db.scalar(select(User.id).where(func.lower(User.email) == new, User.id != user.id)):
        raise HTTPException(409, "That address can no longer be used")
    old = user.email
    user.email, user.email_verified_at = new, _now()
    # every other pending email link (including a password reset for the old address) dies, and all devices sign out
    db.execute(update(EmailToken).where(EmailToken.user_id == user.id, EmailToken.used_at.is_(None)).values(used_at=_now()))
    revoke_all_sessions(db, user.id)
    db.add(AuditLog(actor_id=user.id, action="account.email_changed"))
    db.commit()
    background.add_task(mailer.send, old, "Your DataYade email was changed",
                        "Your account email was just changed. If this wasn't you, contact the administrator immediately.")
