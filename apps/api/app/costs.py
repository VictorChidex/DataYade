"""Platform-wide resource use by month and what it costs at the configured rates, against the monthly budget
(admin cost dashboard). Rates are settings, not prices billed to anyone."""
import calendar
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import usage as usage_mod
from .config import settings
from .models import Asset, Job, User, Workspace

GB = 1024 ** 3


def rates() -> dict[str, float]:
    return {"fixed_month": settings.cost_fixed_usd_month, "storage_gb_month": settings.cost_storage_usd_gb_month,
            "render_minute": settings.cost_render_usd_minute, "transcription_minute": settings.cost_transcription_usd_minute,
            "broadcast_minute": settings.cost_broadcast_usd_minute}


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def render_seconds(db: Session, start: datetime, end: datetime) -> float:
    """Export work finished in [start, end): queue to finish, for jobs that produced something."""
    total = 0.0
    for created, finished in db.execute(select(Job.created_at, Job.finished_at).where(
            Job.status == "done", Job.finished_at.is_not(None), Job.finished_at >= start, Job.finished_at < end)).all():
        total += max(0.0, (_aware(finished) - _aware(created)).total_seconds())
    return total


def month_activity(db: Session, start: datetime, end: datetime, now: datetime | None = None) -> dict:
    """Everything that happened in [start, end) across all workspaces."""
    t = usage_mod._empty()
    for (wid,) in db.execute(select(Workspace.id)).all():
        r = usage_mod.total(usage_mod.breakdown(db, wid, start, end, now))
        for k in t:
            t[k] += r[k]
    return {"exports": t["exports"], "render_minutes": round(render_seconds(db, start, end) / 60, 1),
            "transcription_minutes": round(t["transcription_seconds"] / 60, 1),
            "broadcast_minutes": round(t["broadcast_seconds"] / 60, 1), "uploaded_gb": round(t["uploaded_bytes"] / GB, 3)}


def activity_cost(a: dict, r: dict) -> float:
    return a["render_minutes"] * r["render_minute"] + a["transcription_minutes"] * r["transcription_minute"] \
        + a["broadcast_minutes"] * r["broadcast_minute"]


def month_fraction(now: datetime) -> float:
    """How much of the current month has gone by (at least one hour, so a projection never divides by ~0)."""
    days = calendar.monthrange(now.year, now.month)[1]
    elapsed = (now - usage_mod.month_start(now)).total_seconds()
    return min(1.0, max(elapsed, 3600) / (days * 86400))


def projection(activity: dict, storage_gb: float, r: dict, budget: float, now: datetime) -> dict:
    """This month so far and where it is heading at the same pace: fixed and storage costs are monthly, activity
    scales with the share of the month gone by."""
    so_far = activity_cost(activity, r)
    frac = month_fraction(now)
    fixed, storage = r["fixed_month"], storage_gb * r["storage_gb_month"]
    projected = fixed + storage + so_far / frac
    state = "no_rates" if not any(r.values()) else ("over" if projected > budget else ("near" if projected > 0.8 * budget else "ok"))
    return {"fixed": round(fixed, 2), "storage": round(storage, 2), "activity_so_far": round(so_far, 2),
            "projected": round(projected, 2), "budget": budget, "month_gone": round(frac, 3), "state": state}


def dir_bytes(path: Path) -> int:
    n = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n


def report(db: Session, months: int = 6, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    r = rates()
    library = db.scalar(select(func.coalesce(func.sum(Asset.size), 0))) or 0
    disk = dir_bytes(settings.media_dir) if settings.media_dir.exists() else 0
    db_file = 0
    if settings.database_url.startswith("sqlite:///"):
        p = Path(settings.database_url.removeprefix("sqlite:///"))
        db_file = p.stat().st_size if p.exists() else 0
    storage_gb = max(library, disk) / GB
    rows = []
    for start, end in usage_mod.months(max(1, min(12, months)), now):
        a = month_activity(db, start, end, now)
        current = start <= now < end
        cost = activity_cost(a, r) + r["fixed_month"] + (storage_gb * r["storage_gb_month"] if current else 0)
        rows.append({"month": start.strftime("%Y-%m"), **a, "cost": round(cost, 2), "current": current})
    return {"rates": r, "budget": settings.cost_budget_usd,
            "now": {"users": db.scalar(select(func.count()).select_from(User)) or 0,
                    "workspaces": db.scalar(select(func.count()).select_from(Workspace)) or 0,
                    "library_gb": round(library / GB, 3), "media_on_disk_gb": round(disk / GB, 3), "database_mb": round(db_file / 1048576, 1)},
            "this_month": projection(rows[0], storage_gb, r, settings.cost_budget_usd, now),
            "months": rows}
