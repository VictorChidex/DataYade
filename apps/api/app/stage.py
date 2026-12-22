"""The 'stage': what the live stream looks like. Validated server-side because the stream page renders it verbatim."""
import hashlib
import hmac
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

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


CLIP_MAX_SECONDS = 600


class StageClip(BaseModel):
    """A video (full picture, with its sound) or audio file from the library played on the stream from started_at:
    an intro, an outro, a trailer. Every screen works out where it is from the clock, and it ends by itself."""
    asset_id: str | None = Field(default=None, max_length=32)
    visible: bool = False
    started_at: datetime | None = None
    url: str | None = Field(default=None, max_length=120)      # server-filled, ignored on input
    kind: Literal["video", "audio"] | None = None              # server-filled
    duration: float | None = None                              # server-filled (seconds)
    name: str = Field(default="", max_length=120)              # server-filled: the file name, for the host


MAX_SLOTS = 9


class Slot(BaseModel):
    """One box of a custom layout, in percent of the picture (so it fits any size). People fill the person boxes in
    order (the featured person first); a screen box shows a shared screen. Later boxes sit on top of earlier ones."""
    x: float = Field(ge=0, le=95)
    y: float = Field(ge=0, le=95)
    w: float = Field(ge=5, le=100)
    h: float = Field(ge=5, le=100)
    kind: Literal["person", "screen"] = "person"

    @model_validator(mode="after")
    def _inside(self):
        if self.x + self.w > 100.001 or self.y + self.h > 100.001:
            raise ValueError("A box must stay inside the picture")
        self.x, self.y, self.w, self.h = (round(v, 2) for v in (self.x, self.y, self.w, self.h))
        return self


class Stage(BaseModel):
    layout: Literal["grid", "speaker", "side", "solo", "screen", "custom"] = "grid"
    custom: list[Slot] = Field(default_factory=list, max_length=MAX_SLOTS)   # the boxes of the "custom" layout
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
    clip: StageClip = Field(default_factory=StageClip)

    @model_validator(mode="after")
    def _custom_needs_boxes(self):
        if self.layout == "custom" and not self.custom:
            self.layout = "grid"   # nothing designed yet: everyone in a grid rather than nobody on screen
        return self


def sign(asset_id: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"overlay:{asset_id}".encode(), hashlib.sha256).hexdigest()[:32]


def check_sig(asset_id: str, sig: str) -> bool:
    return hmac.compare_digest(sign(asset_id), sig)


def sign_media(asset_id: str) -> str:
    """A different key purpose from images: an image link never opens a video, and the reverse."""
    return hmac.new(settings.secret_key.encode(), f"stage-media:{asset_id}".encode(), hashlib.sha256).hexdigest()[:32]


def check_media_sig(asset_id: str, sig: str) -> bool:
    return hmac.compare_digest(sign_media(asset_id), sig)
