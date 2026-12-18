"""Monthly usage per workspace, counted from the usage ledger (calendar month, UTC). Shared by the limit checks and the usage page."""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Job, Plan, UsageEvent, Workspace


def month_start(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month(now: datetime | None = None) -> datetime:
    m = month_start(now)
    return m.replace(year=m.year + 1, month=1) if m.month == 12 else m.replace(month=m.month + 1)


def limits(db: Session, workspace_id: str) -> dict:
    return db.get(Plan, db.get(Workspace, workspace_id).plan_key).limits


def exports_used(db: Session, workspace_id: str) -> int:
    """Finished exports this month (failed ones are not counted)."""
    return db.scalar(select(func.count()).select_from(UsageEvent).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.kind == "export", UsageEvent.created_at >= month_start())) or 0


def exports_active(db: Session, workspace_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Job).where(Job.workspace_id == workspace_id, Job.status.in_(["queued", "running"]))) or 0


def transcription_seconds(db: Session, workspace_id: str) -> int:
    """Seconds of audio transcribed this month (recorded when a transcript finishes)."""
    return db.scalar(select(func.coalesce(func.sum(UsageEvent.quantity), 0)).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.kind == "transcription", UsageEvent.created_at >= month_start())) or 0


def transcription_room(db: Session, workspace_id: str, seconds: float) -> tuple[bool, str]:
    """Whether `seconds` more of transcription fit in this month's allowance, and a message when they do not."""
    limit_min = limits(db, workspace_id).get("transcription_minutes", 0)
    used = transcription_seconds(db, workspace_id)
    if used + max(0.0, seconds) <= limit_min * 60:
        return True, ""
    left = max(0, limit_min * 60 - used) / 60
    return False, (f"Monthly transcription limit reached: this file needs {seconds / 60:.1f} min and "
                   f"{left:.1f} of your {limit_min} minutes are left this month")


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # SQLite hands datetimes back without a zone


def broadcast_seconds(db: Session, workspace_id: str, now: datetime | None = None) -> int:
    """Seconds streamed this month: every broadcast that reached the output service, from its start (or the
    start of the month) to its end (or now, while it is still on air). Streams that never started are free."""
    from .models import Broadcast, Studio
    now = now or datetime.now(timezone.utc)
    m = month_start(now)
    rows = db.scalars(select(Broadcast).join(Studio, Studio.id == Broadcast.studio_id).where(
        Studio.workspace_id == workspace_id, Broadcast.egress_id != "")).all()
    total = 0.0
    for b in rows:
        end = _aware(b.ended_at) if b.ended_at else (now if b.status in ("starting", "live") else None)
        if end is None:
            continue
        start = max(_aware(b.started_at), m)
        total += max(0.0, (end - start).total_seconds())
    return int(total)


def broadcast_left(db: Session, workspace_id: str) -> int:
    """Seconds of streaming left this month (0 or more)."""
    return max(0, limits(db, workspace_id).get("broadcast_minutes", 0) * 60 - broadcast_seconds(db, workspace_id))
