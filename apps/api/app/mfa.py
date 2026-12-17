"""Authenticator-app two-step sign-in (TOTP, RFC 6238) and one-time recovery codes. Standard library only."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import secretbox
from .models import LoginThrottle, User
from .security import aware

_now = time.time  # indirection so tests can move the clock
STEP, DIGITS, WINDOW = 30, 6, 1  # accept the previous/next 30 s code for clock drift
RECOVERY_COUNT = 10
LOCK_AFTER, LOCK_MINUTES = 5, 15


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def code_at(secret: str, step: int, digits: int = DIGITS) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    h = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits).zfill(digits)


def match(secret: str, code: str, last_step: int = 0, now: float | None = None) -> int | None:
    """The 30 s step this code is valid for, or None. Steps at or before last_step are refused (no replay)."""
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    cur = int((now if now is not None else _now()) // STEP)
    found = None
    for st in range(cur - WINDOW, cur + WINDOW + 1):  # check every step: no early exit, so timing doesn't leak which matched
        if hmac.compare_digest(code_at(secret, st), code) and st > last_step:
            found = st
    return found


def otpauth_uri(email: str, secret: str) -> str:
    return f"otpauth://totp/DataYade:{quote(email)}?secret={secret}&issuer=DataYade&digits={DIGITS}&period={STEP}"


def new_recovery_codes() -> tuple[list[str], list[str]]:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alike characters
    codes = ["".join(secrets.choice(alphabet) for _ in range(10)) for _ in range(RECOVERY_COUNT)]
    shown = [f"{c[:5]}-{c[5:]}" for c in codes]
    return shown, [_h(c) for c in codes]


def _h(code: str) -> str:
    return hashlib.sha256("".join(code.lower().split()).replace("-", "").encode()).hexdigest()


def secret_of(user: User) -> str | None:
    try:
        return secretbox.unseal(user.totp_secret) if user.totp_secret else None
    except ValueError:
        return None


def enabled(user: User) -> bool:
    return bool(user.totp_enabled_at and user.totp_secret)


def _throttle(db: Session, user: User) -> LoginThrottle:
    key = f"mfa:{user.id}"
    th = db.get(LoginThrottle, key)
    if not th:
        th = LoginThrottle(key=key, failures=0)
        db.add(th)
    return th


def check(db: Session, user: User, code: str) -> str:
    """Verify an authenticator code or a recovery code. Locks the account's second step after repeated failures.
    Returns "totp" or "recovery"; raises 401/429 otherwise. Caller commits."""
    now = datetime.now(timezone.utc)
    th = _throttle(db, user)
    if th.locked_until and aware(th.locked_until) > now:
        db.commit()
        raise HTTPException(429, "Too many wrong codes. Try again in a few minutes.", headers={"Retry-After": str(LOCK_MINUTES * 60)})
    secret = secret_of(user)
    if secret and (step := match(secret, code, user.totp_last_step)) is not None:
        user.totp_last_step = step
        th.failures, th.locked_until = 0, None
        return "totp"
    h = _h(code)
    if h in (user.recovery_hashes or []):
        user.recovery_hashes = [x for x in user.recovery_hashes if x != h]  # single use
        th.failures, th.locked_until = 0, None
        return "recovery"
    th.failures += 1
    th.updated_at = now
    if th.failures >= LOCK_AFTER:
        th.locked_until, th.failures = now + timedelta(minutes=LOCK_MINUTES), 0
    db.commit()
    raise HTTPException(401, "That code is not right")


def require_second_factor(db: Session, user: User, code: str) -> None:
    """For sensitive actions (delete account, change password/email, turn 2FA off): if 2FA is on, a valid code is needed too."""
    if enabled(user):
        if not code.strip():
            raise HTTPException(403, "Enter the code from your authenticator app")
        check(db, user, code)
