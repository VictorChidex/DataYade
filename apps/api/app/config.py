from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_prefix="DY_", extra="ignore")

    env: str = "dev"
    secret_key: str = "dev-insecure-change-me-0123456789abcdef"
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'dataYade.db').as_posix()}"
    media_dir: Path = ROOT / "data" / "media"
    # Cost dashboard (admin): the monthly budget and what each resource costs where this runs. All 0 by default because
    # the beta runs on one local machine; set them in .env when hosted (e.g. DY_COST_FIXED_USD_MONTH=6 for a small VPS).
    cost_budget_usd: float = 20.0
    cost_fixed_usd_month: float = 0.0            # server, domain and other flat monthly costs
    cost_storage_usd_gb_month: float = 0.0
    cost_render_usd_minute: float = 0.0          # per minute of export work (queue to finish)
    cost_transcription_usd_minute: float = 0.0   # per minute of audio transcribed
    cost_broadcast_usd_minute: float = 0.0       # per minute on air (SFU + egress)
    token_minutes: int = 15                 # access token lifetime; sessions persist via the refresh cookie
    refresh_days: int = 30                  # sliding lifetime of one refresh token
    session_max_days: int = 90              # absolute cap for a login session, however often it refreshes
    refresh_grace_seconds: int = 10         # concurrent tabs may reuse a just-rotated token once within this window
    lockout_threshold: int = 5              # failed logins before an email is locked
    lockout_minutes: int = 15
    auth_rate_per_min: int = 20             # per-IP budget for login/refresh/forgot/accept endpoints
    register_rate_per_hour: int = 10        # per-IP
    require_verified_email: bool = True     # gate outward-facing actions (invites, go-live) on a verified email
    app_url: str = "http://localhost:3000"  # used in emailed links
    mail_backend: str = "console"           # console (dev outbox files) | smtp
    mail_from: str = "DataYade <no-reply@localhost>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    outbox_dir: Path = ROOT / "data" / "outbox"
    max_upload_mb: int = 500
    cors_origins: str = "http://localhost:3000"
    ffmpeg_dir: str = ""
    livekit_url: str = "ws://localhost:7880"        # what browsers connect to
    livekit_api_url: str = "http://localhost:7880"  # what this server calls for admin actions
    livekit_key: str = ""
    livekit_secret: str = ""
    # Page Egress renders as the stream picture. Must be reachable FROM the egress container (not just your browser).
    egress_layout_url: str = ""
    font_file: str = ""
    cache_dir: Path = ROOT / "data" / "cache"
    render_dir: Path = ROOT / "data" / "renders"
    fonts_library_dir: str = str(ROOT / "data" / "fonts")   # the font library's index cache and downloaded font files (not in git)
    fonts_auto_index: bool = True   # on start, download the font list (the index only, never font files) when it is empty
    # A running export is stopped once it has taken this many times its own length, never sooner than the floor
    # and never longer than the ceiling, so a stuck FFmpeg cannot hold the machine.
    cost_alert_percents: str = "50,80,100"       # email admins once a month as the projection crosses each share of the budget
    cost_alert_check_minutes: int = 15
    render_time_factor: float = 6.0
    render_time_floor_s: int = 600
    render_time_ceiling_s: int = 4 * 3600
    recordings_dir: Path = ROOT / "data" / "recordings"  # Egress writes here (mounted into its container); we move finished files into media storage
    recording_import_wait_s: int = 60  # how long to wait for a finished file to show up in the shared folder (Docker file shares lag)
    # Transcription (local Whisper via faster-whisper; "off" disables). English-only model by default.
    transcribe_engine: str = "whisper"
    transcribe_model_dir: Path = ROOT / "data" / "models" / "base.en"
    transcribe_language: str = "en"
    transcribe_max_minutes: int = 90
    # image generation (local GPU; see docs/GPU_PC_SETUP.md). Off until the model folder exists and torch sees a GPU.
    image_model_dir: Path = ROOT / "data" / "models" / "sd15"
    image_allow_cpu: bool = False   # for trying it out without a GPU: minutes per picture
    # speech to text on the GPU: "auto" uses an NVIDIA GPU when the CUDA libraries are there, else the CPU
    transcribe_device: str = "auto"
    # AI audio (see app/aiaudio.py): Kokoro voice model files and the DeepFilterNet clean-up program
    voice_model_dir: Path = ROOT / "data" / "models" / "kokoro"
    tools_dir: Path = ROOT / "data" / "tools"
    # Piper voices in many English accents (data/models/piper, the piper program in data/tools/piper). Voices whose
    # recordings are licensed for non-commercial use only (L2-ARCTIC: Arabic, Mandarin, Hindi, Korean, Spanish and
    # Vietnamese speakers of English) stay hidden unless this is turned on.
    piper_model_dir: Path = ROOT / "data" / "models" / "piper"
    voice_noncommercial: bool = False
    fonts_dir: str = ""   # an extra folder searched first for the text fonts (app/fonts.py); the system's fonts folder otherwise
    deepfilter_bin: str = ""
    # Retention (days). Operational records are purged on a schedule; user content is kept until its owner deletes it.
    retention_audit_days: int = 365
    retention_usage_days: int = 365
    retention_jobs_days: int = 90
    retention_token_days: int = 30
    retention_trash_days: int = 30  # a deleted project stays restorable this long, then is removed for good
    retention_purge_hours: int = 24
    # How often the server checks streams that are on air (ends them when the month's broadcast minutes run out,
    # and notices streams that stopped on their own), even when nobody has the studio open. 0 turns it off.
    broadcast_check_seconds: float = 30
    # Disk sweep (runs with the purge): files no record points at are removed once older than this, and the
    # rebuildable cache (thumbnails, waveforms) is trimmed oldest-first above this size. Proxies are never trimmed.
    sweep_min_age_minutes: int = 60
    cache_limit_mb: int = 1024


settings = Settings()

if settings.env != "dev" and settings.secret_key == "dev-insecure-change-me-0123456789abcdef":
    raise RuntimeError("DY_SECRET_KEY must be set outside dev")

if settings.env != "dev" and settings.mail_backend == "console":
    import logging
    logging.getLogger("dy.config").warning("DY_MAIL_BACKEND=console outside dev: emails are written to disk, not sent")
