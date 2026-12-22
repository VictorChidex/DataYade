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
from .models import Asset, Job, Recording, RefreshToken, UsageEvent, User, Workspace

GB = 1024 ** 3


def rates() -> dict[str, float]:
    return {"fixed_month": settings.cost_fixed_usd_month, "storage_gb_month": settings.cost_storage_usd_gb_month,
            "render_minute": settings.cost_render_usd_minute, "transcription_minute": settings.cost_transcription_usd_minute,
            "broadcast_minute": settings.cost_broadcast_usd_minute}


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def render_seconds(db: Session, start: datetime, end: datetime, workspace_id: str | None = None) -> float:
    """Export work finished in [start, end): queue to finish, for jobs that produced something."""
    total = 0.0
    q = select(Job.created_at, Job.finished_at).where(
        Job.status == "done", Job.finished_at.is_not(None), Job.finished_at >= start, Job.finished_at < end)
    if workspace_id:
        q = q.where(Job.workspace_id == workspace_id)
    for created, finished in db.execute(q).all():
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
            "this_month": (tm := projection(rows[0], storage_gb, r, settings.cost_budget_usd, now)),
            "units": unit_costs(db, r, tm["projected"], now),
            "top_workspaces": workspace_costs(db, r, now, limit=10),
            "months": rows}


# ---------- unit costs and per-workspace accounting ----------
def recording_seconds(db: Session, start: datetime, end: datetime, now: datetime, workspace_id: str | None = None) -> float:
    """Time recorded in [start, end). Recording runs an Egress like a broadcast, so it is priced at the live rate."""
    q = select(Recording.started_at, Recording.ended_at, Recording.status, Recording.paused_at, Recording.paused_s).where(Recording.egress_id != "")
    if workspace_id:
        q = q.where(Recording.workspace_id == workspace_id)
    total = 0.0
    for started, ended, status, paused_at, paused_s in db.execute(q).all():
        # paused right now: nothing runs from paused_at on; earlier pauses (paused_s) ran no Egress either
        stop = _aware(ended) if ended else (_aware(paused_at) if status == "paused" and paused_at else (now if status in ("starting", "recording") else None))
        if stop is not None:
            span = (min(stop, end) - max(_aware(started), start)).total_seconds()
            whole = (stop - _aware(started)).total_seconds()
            # pauses are spread over the recording in proportion when only part of it falls in the window (exact when it all does)
            total += max(0.0, span - (paused_s or 0) * (span / whole if whole > 0 else 0))
    return total


def active_users(db: Session, start: datetime, end: datetime) -> int:
    """Monthly active users: signed in or refreshed a session, or used something metered, in [start, end)."""
    ids = set(db.scalars(select(RefreshToken.user_id).where(RefreshToken.created_at >= start, RefreshToken.created_at < end)))
    ids |= set(db.scalars(select(UsageEvent.user_id).where(UsageEvent.created_at >= start, UsageEvent.created_at < end)))
    ids.discard("")
    ids.discard(None)
    return len(ids)


def _per(cost: float, count: float) -> float | None:
    return round(cost / count, 4) if count else None


def unit_costs(db: Session, r: dict, month_projected: float, now: datetime) -> dict:
    """What one user, export or minute costs this month at the configured rates. None where there is nothing to divide by."""
    start, end = usage_mod.month_start(now), usage_mod.next_month(now)
    users = db.scalar(select(func.count()).select_from(User)) or 0
    mau = active_users(db, start, end)
    exports = db.scalar(select(func.count()).select_from(UsageEvent).where(
        UsageEvent.kind == "export", UsageEvent.created_at >= start, UsageEvent.created_at < end)) or 0
    render_min = render_seconds(db, start, end) / 60
    rec_min = recording_seconds(db, start, end, now) / 60
    rec_bytes = db.scalar(select(func.coalesce(func.sum(Asset.size), 0)).where(
        Asset.source == "recording", Asset.created_at >= start, Asset.created_at < end)) or 0
    rec_cost = rec_min * r["broadcast_minute"] + rec_bytes / GB * r["storage_gb_month"]
    return {"registered_users": users, "active_users": mau, "exports": exports, "recording_minutes": round(rec_min, 1),
            "per_registered_user": _per(month_projected, users), "per_active_user": _per(month_projected, mau),
            "per_export": _per(render_min * r["render_minute"], exports),
            "per_recording_minute": _per(rec_cost, rec_min),
            "per_transcription_minute": r["transcription_minute"], "per_broadcast_minute": r["broadcast_minute"],
            "per_storage_gb_month": r["storage_gb_month"],
            "per_ai_generation": None}  # no AI generation exists yet


def workspace_costs(db: Session, r: dict, now: datetime, limit: int | None = None) -> list[dict]:
    """Each workspace's usage-driven cost this month (fixed costs are not shared out), most expensive first."""
    start, end = usage_mod.month_start(now), usage_mod.next_month(now)
    storage = dict(db.execute(select(Asset.workspace_id, func.coalesce(func.sum(Asset.size), 0)).group_by(Asset.workspace_id)).all())
    out = []
    for w in db.scalars(select(Workspace)):
        t = usage_mod.total(usage_mod.breakdown(db, w.id, start, end, now))
        render_min = render_seconds(db, start, end, w.id) / 60
        live_min = t["broadcast_seconds"] / 60 + recording_seconds(db, start, end, now, w.id) / 60
        trans_min = t["transcription_seconds"] / 60
        gb = storage.get(w.id, 0) / GB
        cost = render_min * r["render_minute"] + trans_min * r["transcription_minute"] + live_min * r["broadcast_minute"] \
            + gb * r["storage_gb_month"]
        out.append({"id": w.id, "name": w.name, "plan_key": w.plan_key, "cost": round(cost, 2),
                    "render_minutes": round(render_min, 1), "transcription_minutes": round(trans_min, 1),
                    "live_minutes": round(live_min, 1), "storage_gb": round(gb, 3)})
    out.sort(key=lambda x: (-x["cost"], -x["render_minutes"] - x["live_minutes"], x["name"]))
    return out[:limit] if limit else out
