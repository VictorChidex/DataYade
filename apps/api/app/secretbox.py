"""Encrypt small secrets (stream keys) at rest. Key is derived from DY_SECRET_KEY, so rotating it invalidates stored keys."""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from .config import settings


def _f() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"dy-secretbox:" + settings.secret_key.encode()).digest()))


def seal(plain: str) -> str:
    return _f().encrypt(plain.encode()).decode()


def unseal(token: str) -> str:
    try:
        return _f().decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError("stored secret cannot be decrypted (secret key changed?)")
