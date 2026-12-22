"""Monthly usage per workspace, counted from the usage ledger (calendar month, UTC). Shared by the limit checks and the usage page."""
from datetime import datetime, timedelta, timezone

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


def _broadcast_spans(db: Session, workspace_id: str, start: datetime, end: datetime, now: datetime):
    """(user id, seconds) for each broadcast's time on air inside [start, end). Streams that never reached the
    output service are free; one still on air counts up to now."""
    from .models import Broadcast, Studio
    rows = db.scalars(select(Broadcast).join(Studio, Studio.id == Broadcast.studio_id).where(
        Studio.workspace_id == workspace_id, Broadcast.egress_id != "")).all()
    for b in rows:
        stop = _aware(b.ended_at) if b.ended_at else (now if b.status in ("starting", "live") else None)
        if stop is None:
            continue
        secs = (min(stop, end) - max(_aware(b.started_at), start)).total_seconds()
        if secs > 0:
            yield b.started_by, secs


def broadcast_seconds(db: Session, workspace_id: str, now: datetime | None = None) -> int:
    """Seconds streamed this month (see _broadcast_spans)."""
    now = now or datetime.now(timezone.utc)
    return int(sum(s for _, s in _broadcast_spans(db, workspace_id, month_start(now), now, now)))


def broadcast_left(db: Session, workspace_id: str) -> int:
    """Seconds of streaming left this month (0 or more)."""
    return max(0, limits(db, workspace_id).get("broadcast_minutes", 0) * 60 - broadcast_seconds(db, workspace_id))


UPLOAD_KINDS = ("storage.upload", "storage.recording", "storage.thumbnail", "storage.ai")


def months(n: int, now: datetime | None = None) -> list[tuple[datetime, datetime]]:
    """The last n calendar months (UTC), newest first, as [start, end) pairs; the current month is first."""
    out, start = [], month_start(now)
    for _ in range(n):
        out.append((start, next_month(start)))
        start = month_start(start - timedelta(days=1))
    return out


def _empty() -> dict:
    return {"exports": 0, "transcription_seconds": 0, "broadcast_seconds": 0.0, "uploaded_bytes": 0}


def breakdown(db: Session, workspace_id: str, start: datetime, end: datetime, now: datetime | None = None) -> dict[str, dict]:
    """Usage in [start, end) per user id: exports, seconds transcribed, seconds streamed and bytes added."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, dict] = {}
    rows = db.execute(select(UsageEvent.user_id, UsageEvent.kind, func.count(), func.coalesce(func.sum(UsageEvent.quantity), 0)).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.created_at >= start, UsageEvent.created_at < end)
        .group_by(UsageEvent.user_id, UsageEvent.kind)).all()
    for uid, kind, count, qty in rows:
        r = out.setdefault(uid or "", _empty())
        if kind == "export":
            r["exports"] += count
        elif kind == "transcription":
            r["transcription_seconds"] += qty
        elif kind in UPLOAD_KINDS:
            r["uploaded_bytes"] += qty
    for uid, secs in _broadcast_spans(db, workspace_id, start, end, now):
        out.setdefault(uid or "", _empty())["broadcast_seconds"] += secs
    return out


def total(rows: dict[str, dict]) -> dict:
    t = _empty()
    for r in rows.values():
        for k in t:
            t[k] += r[k]
    return t
