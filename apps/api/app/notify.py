"""In-app notifications: one row per person, shown under the bell on the dashboard.

add() never raises: a notification is a courtesy and must not break the export, recording or registration it reports.
Only current members of the workspace are notified; old ones are pruned so the table stays small."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import Membership, Notification

log = logging.getLogger("dy.notify")
KEEP_DAYS = 30
KEEP_MAX = 200   # per person


def add(db: Session, user_id: str | None, workspace_id: str, kind: str, text: str, link: str = "") -> None:
    if not user_id:
        return
    try:
        if not db.scalar(select(Membership.id).where(Membership.user_id == user_id, Membership.workspace_id == workspace_id)):
            return
        db.add(Notification(user_id=user_id, workspace_id=workspace_id, kind=kind[:32], text=text[:300], link=link[:200]))
        db.commit()
    except Exception:  # noqa: BLE001
        log.exception("could not add a notification")
        db.rollback()


def prune(db: Session, user_id: str, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    db.execute(delete(Notification).where(Notification.user_id == user_id, Notification.created_at < now - timedelta(days=KEEP_DAYS)))
    keep = select(Notification.id).where(Notification.user_id == user_id).order_by(Notification.created_at.desc()).limit(KEEP_MAX)
    db.execute(delete(Notification).where(Notification.user_id == user_id, Notification.id.not_in(keep)))
