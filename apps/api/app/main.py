from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import Base, SessionLocal, engine
from .models import Plan
from .plans import DEFAULT_PLANS
from .routers import qr as qr_router
from .routers import fontlib as fontlib_router
from .routers import images as images_router
from .routers import aiaudio as aiaudio_router
from .routers import activity, notifications, admin, account, uploads, mfa as mfa_router, transcripts, recordings, auth, broadcast, media, members, stage, projects, render, studio, workspaces, system, local_rec, webinars
from . import audiojobs, imagegen, jobs, privacy, proxies, recorder, starters, transcribe


def migrate(bind=None):
    """Bring the schema to the latest Alembic revision. A database made by the old create_all() is adopted at baseline 0001."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    with (bind or engine).begin() as conn:
        cfg.attributes["connection"] = conn
        names = set(inspect(conn).get_table_names())
        if "users" in names and "alembic_version" not in names:
            command.stamp(cfg, "0001")
        command.upgrade(cfg, "head")


def init_db():
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    if settings.database_url.startswith("sqlite"):
        from pathlib import Path
        Path(engine.url.database).parent.mkdir(parents=True, exist_ok=True)
    migrate()
    with SessionLocal() as db:
        for key, (name, limits) in DEFAULT_PLANS.items():
            row = db.get(Plan, key)
            if not row:
                db.add(Plan(key=key, name=name, limits=limits))
            elif missing := {k: v for k, v in limits.items() if k not in row.limits}:
                row.limits = {**row.limits, **missing}   # a limit added after the plan was seeded (new dict so it saves)
        db.commit()
    jobs.recover_stale()
    recorder.recover()
    transcribe.recover()
    imagegen.recover()
    audiojobs.recover()
    proxies.recover()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    privacy.start_purge_loop()
    watch = broadcast.start_watch()
    from . import guard
    alerts = guard.start_alert_loop()
    local_watch = local_rec.start_watch()
    reminders = webinars.start_watch()
    from . import fontlib
    fontlib.start_auto_index()
    yield
    alerts.set()
    local_watch.set()
    reminders.set()
    if watch:
        watch.set()


def docs_urls(env: str) -> dict:
    """The interactive API docs (/docs, /redoc) and the machine-readable map (/openapi.json) are for development only: a
    production server doesn't hand out a map of every route. The contract file is still made from app.openapi()."""
    dev = env == "dev"
    return {"docs_url": "/docs" if dev else None, "redoc_url": "/redoc" if dev else None, "openapi_url": "/openapi.json" if dev else None}


app = FastAPI(title="DataYade API", version="0.1.0", lifespan=lifespan, **docs_urls(settings.env))
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins.split(","), allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/v1/auth") or request.url.path.startswith("/api/v1/guest") or request.url.path.startswith("/api/v1/events"):
        resp.headers["Cache-Control"] = "no-store"
    if settings.env != "dev":
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp

for r in (fontlib_router.router, fontlib_router.files, aiaudio_router.router, images_router.router, qr_router.router, notifications.router, activity.router, admin.router, account.router, mfa_router.router, transcripts.router, recordings.router, auth.router, workspaces.router, projects.router, media.router, uploads.router, render.router, studio.router, studio.public, starters.router, broadcast.router, members.router, members.public, stage.router, stage.public, local_rec.router, webinars.router, webinars.public, system.router):
    app.include_router(r, prefix="/api/v1")


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}
