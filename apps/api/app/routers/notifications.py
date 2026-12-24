from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import notify
from ..db import get_db
from ..deps import current_user
from ..models import Membership, Notification, User, Workspace

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _mine(user: User):
    """This person's notifications, only for workspaces they still belong to."""
    ws = select(Membership.workspace_id).where(Membership.user_id == user.id)
    return (Notification.user_id == user.id, Notification.workspace_id.in_(ws))


@router.get("")
def list_notifications(limit: int = 30, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Newest first, with the unread count (for the bell)."""
    notify.prune(db, user.id)
    db.commit()
    limit = max(1, min(limit, 100))
    rows = db.scalars(select(Notification).where(*_mine(user)).order_by(Notification.created_at.desc()).limit(limit)).all()
    names = dict(db.execute(select(Workspace.id, Workspace.name).where(Workspace.id.in_({n.workspace_id for n in rows}))).all())
    unread = db.scalar(select(func.count()).select_from(Notification).where(*_mine(user), Notification.read_at.is_(None))) or 0
    return {"unread": unread, "items": [{
        "id": n.id, "kind": n.kind, "text": n.text, "link": n.link, "workspace_id": n.workspace_id, "workspace": names.get(n.workspace_id, ""),
        "read": n.read_at is not None,
        "at": (n.created_at if n.created_at.tzinfo else n.created_at.replace(tzinfo=timezone.utc)).isoformat()} for n in rows]}


class SettingsIn(BaseModel):
    off: list[str] = Field(default_factory=list, max_length=20, description="Kinds to stop sending (see `kinds`); failures always come through")


@router.get("/settings")
def get_settings(user: User = Depends(current_user)):
    """Which kinds of notification this person turned off, and every kind there is (key and label)."""
    return {"off": [k for k in (user.notify_off or []) if k in notify.GROUPS], "kinds": [{"key": k, "label": v} for k, v in notify.GROUPS.items()]}


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unknown = [k for k in body.off if k not in notify.GROUPS]
    if unknown:
        raise HTTPException(422, f"Unknown kind of notification: {', '.join(unknown[:3])}")
    user.notify_off = sorted(set(body.off))
    db.commit()
    return get_settings(user)


class ReadIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=100)   # empty: mark everything read


@router.post("/read")
def mark_read(body: ReadIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids:
        q = q.where(Notification.id.in_(body.ids))
    n = db.execute(q.values(read_at=datetime.now(timezone.utc))).rowcount or 0
    db.commit()
    return {"marked": n}
