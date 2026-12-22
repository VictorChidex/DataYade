"""QR codes for links (studio guest links, webinar pages, a code on the live stream), made with segno.

Only http(s) links are encoded. The stream page has no login, so it gets a signed URL for exactly one link (like the
logo image): nobody can use this server to make QR codes for anything else."""
import hashlib
import hmac
import io
from urllib.parse import quote

import segno

from .config import settings

MAX_LEN = 300


def valid(text: str) -> bool:
    t = text.strip()
    return 0 < len(t) <= MAX_LEN and t.lower().startswith(("http://", "https://")) and not any(c.isspace() for c in t)


def _code(text: str) -> segno.QRCode:
    return segno.make(text.strip(), error="m", micro=False)   # medium error correction: survives a little blur on a stream


def png(text: str, scale: int = 10, border: int = 2) -> bytes:
    b = io.BytesIO()
    _code(text).save(b, kind="png", scale=scale, border=border)
    return b.getvalue()


def svg(text: str, border: int = 2) -> bytes:
    b = io.BytesIO()
    _code(text).save(b, kind="svg", scale=10, border=border, xmldecl=True, svgns=True)
    return b.getvalue()


def data_url(text: str) -> str:
    """A PNG data URL for text this server made itself (the 2FA setup's otpauth:// link). Never fed from a request:
    the secret it carries stays in this one signed-in reply, not in a URL, a log or a cache."""
    import base64
    return "data:image/png;base64," + base64.b64encode(png(text, scale=6, border=4)).decode()


def sign(text: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"qr:{text.strip()}".encode(), hashlib.sha256).hexdigest()[:32]


def check(text: str, sig: str) -> bool:
    return hmac.compare_digest(sign(text), sig)


def public_url(text: str) -> str:
    """Path (under /api/v1) of the stream-page image for this link."""
    return f"/qr/{sign(text)}.png?d={quote(text.strip(), safe='')}"
