"""The 'stage': what the live stream looks like. Validated server-side because the stream page renders it verbatim."""
import hashlib
import hmac
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .config import settings

HEX = r"^#[0-9a-fA-F]{6}$"
OVERLAY_MIMES = {"image/png", "image/jpeg", "image/webp"}  # never SVG (scriptable) or GIF (animation load)


class Logo(BaseModel):
    asset_id: str | None = Field(default=None, max_length=32)
    url: str | None = Field(default=None, max_length=120)  # server-filled, ignored on input
    pos: Literal["tl", "tr", "bl", "br"] = "tr"
    size: int = Field(default=12, ge=4, le=40)  # % of stream width
    visible: bool = True


class LowerThird(BaseModel):
    visible: bool = False
    title: str = Field(default="", max_length=80)
    subtitle: str = Field(default="", max_length=120)
    color: str = Field(default="#e5484d", pattern=HEX)


class Banner(BaseModel):
    visible: bool = False
    text: str = Field(default="", max_length=200)
    color: str = Field(default="#111318", pattern=HEX)


class Picture(BaseModel):
    """A full-frame image from the workspace's library: the background behind everyone, or an overlay on top."""
    asset_id: str | None = Field(default=None, max_length=32)
    url: str | None = Field(default=None, max_length=120)  # server-filled, ignored on input
    visible: bool = True


class Countdown(BaseModel):
    """A "starting soon" card over the whole picture, counting down to ends_at (then it says the show is starting)."""
    visible: bool = False
    title: str = Field(default="Starting soon", max_length=60)
    ends_at: datetime | None = None


class Qr(BaseModel):
    """A QR code in a corner of the stream, so viewers can open a link (the event page, a sign-up form) on their phone."""
    visible: bool = False
    link: str = Field(default="", max_length=300)
    label: str = Field(default="", max_length=40)   # e.g. "Scan to register"
    pos: Literal["tl", "tr", "bl", "br"] = "br"
    size: int = Field(default=16, ge=8, le=30)      # % of stream width
    url: str | None = Field(default=None, max_length=1000)  # server-filled, ignored on input


class Stage(BaseModel):
    layout: Literal["grid", "speaker", "side", "solo", "screen"] = "grid"
    focus: str | None = Field(default=None, max_length=64)       # participant identity for speaker/solo/screen
    offstage: list[str] = Field(default_factory=list, max_length=50)  # backstage: not shown, not heard on the stream
    background: str = Field(default="#0b0c0f", pattern=HEX)
    names: bool = True
    logo: Logo = Field(default_factory=Logo)
    lower_third: LowerThird = Field(default_factory=LowerThird)
    banner: Banner = Field(default_factory=Banner)
    bg_image: Picture = Field(default_factory=Picture)
    overlay: Picture = Field(default_factory=Picture)
    countdown: Countdown = Field(default_factory=Countdown)
    qr: Qr = Field(default_factory=Qr)


def sign(asset_id: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"overlay:{asset_id}".encode(), hashlib.sha256).hexdigest()[:32]


def check_sig(asset_id: str, sig: str) -> bool:
    return hmac.compare_digest(sign(asset_id), sig)
