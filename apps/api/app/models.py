import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, UniqueConstraint, false as sa_false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc)


class Plan(Base):
    """Config-driven tier. No prices hardcoded; limits editable by admin."""
    __tablename__ = "plans"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    limits: Mapped[dict] = mapped_column(JSON, default=dict)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(default=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    totp_secret: Mapped[str | None] = mapped_column(String(400), nullable=True)  # encrypted; pending until totp_enabled_at is set
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    totp_last_step: Mapped[int] = mapped_column(BigInteger, default=0)  # last accepted 30 s step: a code can't be used twice
    editor_prefs: Mapped[dict] = mapped_column(JSON, default=dict)  # the editor's preferences (snap, zoom, caption style...), so they follow the account
    recovery_hashes: Mapped[list] = mapped_column(JSON, default=list)   # SHA-256 of unused recovery codes
    notify_off: Mapped[list] = mapped_column(JSON, default=list)   # kinds of notification this person turned off (notify.GROUPS keys)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16), default="personal")  # personal | team
    plan_key: Mapped[str] = mapped_column(ForeignKey("plans.key"), default="free")
    auto_captions: Mapped[bool] = mapped_column(default=False)  # transcribe new uploads/recordings automatically (opt-in: CPU heavy)
    require_approval: Mapped[bool] = mapped_column(default=False, server_default=sa_false())  # projects export only once approved (as they are now)
    recording_retention_days: Mapped[int] = mapped_column(default=0)
    bookends: Mapped[dict] = mapped_column(JSON, default=dict)  # {"intro": asset_id, "outro": asset_id}: added to projects by one click
    studio_templates: Mapped[list] = mapped_column(JSON, default=list)  # a show to reuse: [{id, name, scenes, steps, custom, saved_at}]
    brand_kits: Mapped[list] = mapped_column(JSON, default=list)  # saved looks any studio here can apply: [{id, name, look}]  # delete studio recordings this old (0 = keep; opt-in)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    members: Mapped[list["Membership"]] = relationship(back_populates="workspace")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "workspace_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="viewer")  # owner|admin|editor|viewer
    workspace: Mapped[Workspace] = relationship(back_populates="members")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(24), default="video")  # video | audio (what it is for: sets the default export)
    revision: Mapped[int] = mapped_column(Integer, default=1)  # optimistic concurrency
    folder: Mapped[str] = mapped_column(String(80), default="", server_default="")  # one level; "" = no folder
    is_template: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())  # a starting point for new projects
    document: Mapped[dict] = mapped_column(JSON, default=dict)  # timeline JSON (Phase 2)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)  # set = in the trash
    trash_warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)  # "deleted soon" email sent
    # approval stage: "" (none) | review (asked for) | approved | changes (changes asked for)
    review_status: Mapped[str] = mapped_column(String(16), default="", server_default="")
    review_note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    review_requested_by: Mapped[str] = mapped_column(String(32), default="", server_default="")
    reviewed_by: Mapped[str] = mapped_column(String(32), default="", server_default="")
    review_revision: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)  # the revision asked about / approved
    review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("workspace_id", "sha256"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    uploader_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(16))  # video|audio|image
    mime: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(128))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # ffprobe: duration,width,height,fps,has_audio
    source: Mapped[str] = mapped_column(String(16), default="upload")  # upload|render|ai
    tags: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")  # lower-case labels for finding media
    folder: Mapped[str] = mapped_column(String(80), default="", server_default="")  # one level; "" = no folder
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class UsageEvent(Base):
    """Cost/usage ledger (X-01)."""
    __tablename__ = "usage_events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[int] = mapped_column(BigInteger, default=0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    actor_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)  # filled in on save (app/audit.py)
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PlatformState(Base):
    """Platform-wide switches set by admins (spending guard). One row per key; value is small JSON."""
    __tablename__ = "platform_state"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Job(Base):
    """Background job (render now; transcription/AI later)."""
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    project_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kind: Mapped[str] = mapped_column(String(24), default="render")
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|failed|cancelled
    progress: Mapped[float] = mapped_column(default=0.0)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    result_asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error: Mapped[str] = mapped_column(String(2000), default="")
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Studio(Base):
    """A reusable live-broadcast room."""
    __tablename__ = "studios"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    room_name: Mapped[str] = mapped_column(String(64), unique=True)  # unguessable LiveKit room id
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    stage: Mapped[dict] = mapped_column(JSON, default=dict)      # what the stream shows right now (layout, overlays, backstage)
    scenes: Mapped[list] = mapped_column(JSON, default=list)     # saved presets: [{id, name, state}]
    rundown: Mapped[dict] = mapped_column(JSON, default=dict)    # the show's steps: {"steps": [{id, label, command}], "at": index of the last one run (-1: none)}
    waiting_room: Mapped[bool] = mapped_column(default=False)    # guests wait until a host or co-host admits them


class Webinar(Base):
    """A scheduled live event in a studio: a public page people register on, watch live and then replay."""
    __tablename__ = "webinars"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    studio_id: Mapped[str] = mapped_column(ForeignKey("studios.id"), index=True)
    slug: Mapped[str] = mapped_column(String(24), unique=True)        # public, unguessable part of the event link
    title: Mapped[str] = mapped_column(String(140))
    description: Mapped[str] = mapped_column(String(2000), default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_minutes: Mapped[int] = mapped_column(default=60)
    status: Mapped[str] = mapped_column(String(12), default="scheduled")  # scheduled|live|ended
    registration_open: Mapped[bool] = mapped_column(default=True)
    max_attendees: Mapped[int] = mapped_column(default=500)
    replay_asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reminders: Mapped[bool] = mapped_column(default=True)   # email registrants a day before and just before the start
    replay_email: Mapped[bool] = mapped_column(default=True)   # email registrants once the replay is ready after it ends
    chat_words: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")   # words and phrases masked in its chat
    cancelled: Mapped[int] = mapped_column(Integer, default=0, server_default="0")   # registrations taken back (only the count: their details are deleted)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WebinarRegistration(Base):
    """Someone signed up for a webinar. Their personal watch link carries a secret; only its hash is kept."""
    __tablename__ = "webinar_registrations"
    __table_args__ = (UniqueConstraint("webinar_id", "email"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    webinar_id: Mapped[str] = mapped_column(ForeignKey("webinars.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254))
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    token_sealed: Mapped[str] = mapped_column(String(400), default="")  # the link secret, encrypted (secretbox), for reminder emails
    tz_offset: Mapped[int | None] = mapped_column(nullable=True)   # minutes east of UTC at the event's start, from their browser
    tz_label: Mapped[str] = mapped_column(String(16), default="")  # e.g. "EST", "GMT+1": shown next to times in emails
    reminded_day_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminded_soon_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replay_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    waitlisted: Mapped[bool] = mapped_column(default=False)   # signed up when it was full: moves up (oldest first) when a seat frees
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    watched_live_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    watched_replay_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    live_seconds: Mapped[int] = mapped_column(default=0)     # time spent watching live (from the page's heartbeats)
    replay_seconds: Mapped[int] = mapped_column(default=0)   # time the replay was playing
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # last heartbeat
    seen_mode: Mapped[str] = mapped_column(String(8), default="")  # live | replay: what that heartbeat was for


class WebinarQuestion(Base):
    """A question someone registered for a webinar sent in. The host answers, hides or puts it on screen."""
    __tablename__ = "webinar_questions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    webinar_id: Mapped[str] = mapped_column(ForeignKey("webinars.id"), index=True)
    registration_id: Mapped[str] = mapped_column(String(32), index=True)
    text: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), default="open")  # open|answered|hidden
    votes: Mapped[list] = mapped_column(JSON, default=list)          # registration ids that upvoted
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WebinarPoll(Base):
    """A multiple-choice question the host puts to a webinar's audience. Draft until opened; viewers vote while it's
    open (one vote each, changeable; with `multi`, any number of the answers) and see the results once they've voted or it's closed."""
    __tablename__ = "webinar_polls"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    webinar_id: Mapped[str] = mapped_column(ForeignKey("webinars.id"), index=True)
    question: Mapped[str] = mapped_column(String(200))
    options: Mapped[list] = mapped_column(JSON, default=list)   # 2 to 6 answers
    status: Mapped[str] = mapped_column(String(8), default="draft")  # draft|open|closed
    multi: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())   # viewers may pick several answers
    votes: Mapped[dict] = mapped_column(JSON, default=dict)     # registration id -> answer index (multi: a sorted list of them)
    correct: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")   # quiz: the right answers' indexes (empty: an ordinary poll)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WebinarReaction(Base):
    """How many times each reaction was tapped during a webinar (totals only: who tapped is not kept)."""
    __tablename__ = "webinar_reactions"
    webinar_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    emoji: Mapped[str] = mapped_column(String(8), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class WebinarChat(Base):
    """A chat message during a live webinar: from a registered viewer (registration_id) or the host's side (user_id).
    Numbered in order so pages can ask for "everything after N"."""
    __tablename__ = "webinar_chat"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    webinar_id: Mapped[str] = mapped_column(ForeignKey("webinars.id"), index=True)
    registration_id: Mapped[str] = mapped_column(String(32), default="", index=True)
    user_id: Mapped[str] = mapped_column(String(32), default="")
    name: Mapped[str] = mapped_column(String(80))   # as shown (viewers: first name; host: their name)
    text: Mapped[str] = mapped_column(String(300))
    hidden: Mapped[bool] = mapped_column(default=False)   # removed by the host
    reply_to: Mapped[int | None] = mapped_column(Integer, nullable=True)   # the message of the same webinar it answers
    reactions: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")   # emoji -> who reacted (registration id, or "u:" + user id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class StudioRequest(Base):
    """A guest waiting to be let into a studio (waiting room). The guest polls with a secret; only its hash is kept."""
    __tablename__ = "studio_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    studio_id: Mapped[str] = mapped_column(ForeignKey("studios.id"), index=True)
    invite_id: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(60))
    poll_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="waiting")  # waiting|admitted|denied
    identity: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StudioInvite(Base):
    """Guest link. Only a SHA-256 of the secret is stored; the link itself is shown once."""
    __tablename__ = "studio_invites"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    studio_id: Mapped[str] = mapped_column(ForeignKey("studios.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    allow_video: Mapped[bool] = mapped_column(default=True)
    allow_audio: Mapped[bool] = mapped_column(default=True)
    allow_screen: Mapped[bool] = mapped_column(default=False)
    cohost: Mapped[bool] = mapped_column(default=False)  # joins as co-host: skips the waiting room, can admit guests and run the stage
    max_uses: Mapped[int] = mapped_column(Integer, default=5)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class StreamDestination(Base):
    """Where a studio can broadcast (YouTube/Twitch/custom RTMP). The stream key is encrypted at rest."""
    __tablename__ = "stream_destinations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    platform: Mapped[str] = mapped_column(String(20))  # youtube | twitch | facebook | custom
    rtmp_url: Mapped[str] = mapped_column(String(300))
    key_encrypted: Mapped[str] = mapped_column(String(600))
    key_hint: Mapped[str] = mapped_column(String(8), default="")
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Broadcast(Base):
    __tablename__ = "broadcasts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    studio_id: Mapped[str] = mapped_column(ForeignKey("studios.id"), index=True)
    egress_id: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="starting")  # starting|live|ended|failed
    layout: Mapped[str] = mapped_column(String(16), default="grid")
    quality: Mapped[str] = mapped_column(String(16), default="720p", server_default="720p")
    restarts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # automatic reconnects after a drop
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # next reconnect attempt is due
    destination_ids: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str] = mapped_column(String(300), default="")
    started_by: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UploadSession(Base):
    """A resumable upload in progress: bytes arrive in chunks into a .part file and become an asset on complete."""
    __tablename__ = "upload_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(BigInteger)
    received: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    @property
    def part_key(self) -> str:  # the session id is 32 hex chars, so it is also a valid storage key stem
        return f"{self.id}.part"


class Transcript(Base):
    """Speech-to-text for one asset. Segments are user-editable: [{id, start, end, text}] (seconds into the source)."""
    __tablename__ = "transcripts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    asset_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|ready|failed
    progress: Mapped[float] = mapped_column(default=0.0)
    language: Mapped[str] = mapped_column(String(8), default="")
    engine: Mapped[str] = mapped_column(String(40), default="")
    duration: Mapped[float] = mapped_column(default=0.0)
    segments: Mapped[list] = mapped_column(JSON, default=list)
    words: Mapped[list] = mapped_column(JSON, default=list)  # raw recognition [[start, end, word], ...]; unaffected by caption edits
    edited: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str] = mapped_column(String(300), default="")
    requested_by: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ImageJob(Base):
    """A picture made from a text prompt on this machine's GPU; the result goes into the media library."""
    __tablename__ = "image_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    prompt: Mapped[str] = mapped_column(String(500))
    negative: Mapped[str] = mapped_column(String(300), default="")
    width: Mapped[int] = mapped_column(Integer, default=512)
    height: Mapped[int] = mapped_column(Integer, default=512)
    steps: Mapped[int] = mapped_column(Integer, default=25)
    seed: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|ready|failed
    error: Mapped[str] = mapped_column(String(300), default="")
    asset_id: Mapped[str] = mapped_column(String(32), default="")
    engine: Mapped[str] = mapped_column(String(80), default="")
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AudioJob(Base):
    """AI audio: a voiceover made from text (kind "voice") or a cleaned-up copy of a library file (kind "clean")."""
    __tablename__ = "audio_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))   # voice|clean
    text: Mapped[str] = mapped_column(String(3000), default="")   # the script (voice) or the source file name (clean)
    voice: Mapped[str] = mapped_column(String(20), default="")
    speed: Mapped[float] = mapped_column(Float, default=1.0)
    source_id: Mapped[str] = mapped_column(String(32), default="")
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|ready|failed
    error: Mapped[str] = mapped_column(String(300), default="")
    asset_id: Mapped[str] = mapped_column(String(32), default="")
    engine: Mapped[str] = mapped_column(String(40), default="")
    seconds: Mapped[float] = mapped_column(Float, default=0.0)          # time it took
    result_seconds: Mapped[float] = mapped_column(Float, default=0.0)   # length of the result
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Recording(Base):
    """A recording of what the stream shows (the composed scene), saved into the media library when it finishes."""
    __tablename__ = "recordings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    studio_id: Mapped[str] = mapped_column(ForeignKey("studios.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    egress_id: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="starting")  # starting|recording|paused|processing|ingesting|ready|failed
    quality: Mapped[str] = mapped_column(String(8), default="720p")
    parts: Mapped[int] = mapped_column(Integer, default=1)               # pieces recorded (Pause ends one, Resume starts the next); joined on import
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_s: Mapped[float] = mapped_column(Float, default=0.0)         # time spent paused, left out of length and cost
    asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error: Mapped[str] = mapped_column(String(300), default="")
    started_by: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LocalTake(Base):
    """A 'record everyone locally' session: while it is open each participant's browser records its own camera and
    microphone at full quality and uploads the file, so the result does not depend on anyone's connection."""
    __tablename__ = "local_takes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    studio_id: Mapped[str] = mapped_column(ForeignKey("studios.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    started_by: Mapped[str] = mapped_column(String(32))  # the account the files are filed under
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LocalTrack(Base):
    """One participant's file in a local take, arriving in chunks into a .part file."""
    __tablename__ = "local_tracks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    take_id: Mapped[str] = mapped_column(ForeignKey("local_takes.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    identity: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(80), default="")
    received: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(12), default="uploading")  # uploading|ready|failed
    asset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    @property
    def part_key(self) -> str:
        return f"{self.id}.part"


class RefreshToken(Base):
    """One row per issued refresh token. Tokens rotate on every use; a family is one login session."""
    __tablename__ = "refresh_tokens"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    family_id: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    family_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")


class LoginThrottle(Base):
    """Failed-login counter keyed by a hash of the email (so unknown emails throttle identically to real ones)."""
    __tablename__ = "login_throttle"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SignupRequest(Base):
    """A sign-up waiting for its emailed link. No account exists until the inbox owner clicks it, so
    nobody can claim someone else's address, and sign-up never says whether an address is taken."""
    __tablename__ = "signup_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(255), index=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class EmailToken(Base):
    """Single-use emailed secrets: email verification and password reset. Only a hash is stored."""
    __tablename__ = "email_tokens"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))  # verify | reset | email_change
    data: Mapped[str] = mapped_column(String(255), default="")  # email_change: the new address
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WorkspaceInvite(Base):
    __tablename__ = "workspace_invites"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    role: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[str] = mapped_column(String(32))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Notification(Base):
    """Something for one person to see in the app: an export, recording or transcript finished, a webinar registration."""
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(String(300))
    link: Mapped[str] = mapped_column(String(200), default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class FontFamily(Base):
    """A font family in the font library (app/fontlib.py): its licence, styles and files, and the classes it's in."""
    __tablename__ = "font_families"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)          # "gf-lobster"
    source: Mapped[str] = mapped_column(String(16))                         # google | upload
    workspace_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)   # uploads belong to one workspace
    name: Mapped[str] = mapped_column(String(120), index=True)
    designer: Mapped[str] = mapped_column(String(300), default="", server_default="")
    category: Mapped[str] = mapped_column(String(20), default="", server_default="")
    classes: Mapped[list] = mapped_column(JSON, default=list)               # app/fonttaxonomy.py keys
    classes_text: Mapped[str] = mapped_column(String(4000), default="", server_default="")   # "|serif|vintage|" for filtering
    tags: Mapped[dict] = mapped_column(JSON, default=dict)
    subsets: Mapped[list] = mapped_column(JSON, default=list)
    styles: Mapped[list] = mapped_column(JSON, default=list)                # [{weight, style, filename, full_name}]
    axes: Mapped[dict] = mapped_column(JSON, default=dict)
    variable: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    license: Mapped[str] = mapped_column(String(40))
    commercial: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    attribution: Mapped[str] = mapped_column(String(1000), default="", server_default="")
    source_url: Mapped[str] = mapped_column(String(300), default="", server_default="")
    dir: Mapped[str] = mapped_column(String(160), default="", server_default="")
    date_added: Mapped[str] = mapped_column(String(10), default="", server_default="")
    search: Mapped[str] = mapped_column(String(4000), default="", server_default="")
    installed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FontFavorite(Base):
    __tablename__ = "font_favorites"
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    family_id: Mapped[str] = mapped_column(String(80), primary_key=True)


class FontUse(Base):
    """How often one person has put a font on a title, and when last: "recently used" and "most used"."""
    __tablename__ = "font_uses"
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    family_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


from . import audit as _audit  # noqa: E402
_audit.register()  # tags audit entries with their workspace as they're saved
