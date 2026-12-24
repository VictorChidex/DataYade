from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=10, max_length=200)
    name: str = Field(default="", max_length=120)


class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: str | None = None  # native apps only (X-DY-Client: native); browsers get an httpOnly cookie instead


class MfaRequired(BaseModel):
    mfa_required: bool = True
    mfa_token: str


class UserOut(ORM):
    id: str
    email: str
    name: str
    email_verified: bool = False
    two_factor: bool = False
    is_admin: bool = False


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceOut(ORM):
    id: str
    name: str
    kind: str
    plan_key: str
    role: str | None = None
    auto_captions: bool = False
    recording_retention_days: int = 0
    require_approval: bool = False


FOLDER_SEP = " / "
FOLDER_DEPTH = 4


def clean_folder(v: str) -> str:
    """Folder names: spaces collapsed and trimmed; "" means no folder. A "/" puts a folder inside another ("Clients / Acme",
    up to 4 levels deep; empty levels are dropped)."""
    parts = [" ".join(p.split()) for p in v.split("/")]
    return FOLDER_SEP.join([p for p in parts if p][:FOLDER_DEPTH])[:80].strip(" /")


def moved_folder(folder: str, old: str, new: str) -> str | None:
    """Where something filed in `folder` goes when the folder `old` is renamed to `new` (its subfolders move with it, and
    with new = "" they move up a level), or None when it isn't in `old` or below it."""
    if folder == old:
        return new
    if folder.startswith(old + FOLDER_SEP):
        return clean_folder(new + FOLDER_SEP + folder[len(old) + len(FOLDER_SEP):])
    return None


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: str = Field(default="video", pattern=r"^(video|audio)$", description="video or audio; ignored when a starter is given (the starter decides)")
    folder: str = Field(default="", max_length=80)
    starter: str = Field(default="", max_length=32, description="Key of a built-in starter template (GET /starters); empty = a blank project")


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    document: dict[str, Any] | None = None
    base_revision: int  # required: optimistic concurrency


class ProjectOut(ORM):
    id: str
    workspace_id: str
    name: str
    kind: str
    revision: int
    folder: str = ""
    is_template: bool = False
    review_status: str = ""
    review_note: str = ""
    review_revision: int | None = None
    review_at: datetime | None = None
    document: dict[str, Any]


class AssetOut(ORM):
    id: str
    workspace_id: str
    filename: str
    media_type: str
    mime: str
    size: int
    sha256: str
    meta: dict[str, Any] = {}
    source: str = "upload"
    tags: list[str] = []
    folder: str = ""
    captions: dict[str, Any] | None = None  # {"status", "progress", "count"} when the file has a transcript (lists only)

    @field_validator("tags", mode="before")
    @classmethod
    def _tags(cls, v):
        return v or []


class UsageOut(BaseModel):
    plan: str
    storage_used_mb: float
    storage_limit_mb: int
    limits: dict[str, Any]
    period_start: str = ""   # this month's counts start here (UTC)
    resets_on: str = ""
    exports_used: int = 0
    exports_limit: int = 0
    transcription_minutes_used: float = 0
    transcription_minutes_limit: int = 0
    broadcast_minutes_used: float = 0
    broadcast_minutes_limit: int = 0
