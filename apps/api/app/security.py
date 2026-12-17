import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .config import settings

_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except VerifyMismatchError:
        return False


def make_token(user_id: str, minutes: int | None = None, scope: str = "api") -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=minutes or settings.token_minutes)
    return jwt.encode({"sub": user_id, "iat": now.timestamp(), "exp": exp, "scp": scope}, settings.secret_key, algorithm="HS256")


def read_claims(token: str, scope: str = "api") -> dict | None:
    """A token is only valid for the scope it was minted for (media tokens can't call the API)."""
    try:
        data = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return data if data.get("scp", "api") == scope else None


def read_token(token: str, scope: str = "api") -> str | None:
    c = read_claims(token, scope)
    return c["sub"] if c else None


def new_secret() -> tuple[str, str]:
    """(raw, sha256-hex). Only the hash is ever stored; the raw value goes to the user once."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_secret(raw)


def hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


_COMMON = set("""password passw0rd password1 password12 password123 password1234 1234567890 12345678910 qwertyuiop qwerty12345
qwertyuiop123 1q2w3e4r5t iloveyou123 letmein123 welcome123 administrator changeme123 abc1234567 0123456789 9876543210
1111111111 0000000000 football123 baseball123 dragon12345 monkey12345 master12345 sunshine123 princess123 superman123
trustno1234 whatever123 shadow12345 michael1234 jennifer123 starwars123 123456789a a123456789 passwordpassword
datayade123 datayadestudio""".split())


def password_problem(pw: str, email: str = "", name: str = "") -> str | None:
    low = pw.lower()
    if low in _COMMON or len(set(pw)) < 4:
        return "That password is too easy to guess"
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in low:
        return "Password must not contain your email name"
    if len(name) >= 4 and name.lower() in low:
        return "Password must not contain your name"
    return None


def aware(dt: datetime) -> datetime:
    """SQLite hands back naive datetimes; everything we store is UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
