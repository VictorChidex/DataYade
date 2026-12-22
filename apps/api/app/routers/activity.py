"""A workspace's activity history: who did what and when (projects, media, members, studios, broadcasts, recordings,
webinars), read from the audit log. Owners and admins only, newest first, 50 at a time."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_role
from ..models import AuditLog, Studio, User
from ..security import aware

router = APIRouter(prefix="/workspaces/{workspace_id}/activity", tags=["activity"])

# what a reader may see from an entry's detail (ids, IP addresses and guest identities stay in the log)
SHOWN = {"name", "count", "role", "from", "to", "platform", "status", "reason", "waiting_room", "files", "cohost", "restarts"}


def _who(u: User | None) -> dict | None:
    return {"name": u.name or u.email.split("@")[0], "email": u.email} if u else None


@router.get("")
def activity(workspace_id: str, before: datetime | None = None, limit: int = Query(50, ge=1, le=100),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "admin")
    q = select(AuditLog).where(AuditLog.workspace_id == workspace_id)
    if before is not None:
        q = q.where(AuditLog.created_at < before)
    rows = db.scalars(q.order_by(AuditLog.created_at.desc()).limit(limit + 1)).all()
    more, rows = len(rows) > limit, rows[:limit]
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(
        {r.actor_id for r in rows if r.actor_id} | {r.detail.get("user") for r in rows if isinstance(r.detail, dict) and r.detail.get("user")})))}
    studios = dict(db.execute(select(Studio.id, Studio.name).where(Studio.id.in_(
        {r.detail.get("studio") for r in rows if isinstance(r.detail, dict) and r.detail.get("studio")}))).all())
    items = []
    for r in rows:
        d = r.detail if isinstance(r.detail, dict) else {}
        shown = {k: v for k, v in d.items() if k in SHOWN}
        if d.get("studio"):
            shown["studio"] = studios.get(d["studio"], "a deleted studio")
        if d.get("user"):
            shown["member"] = _who(people.get(d["user"]))
        items.append({"id": r.id, "action": r.action, "at": aware(r.created_at).isoformat(), "actor": _who(people.get(r.actor_id)), "detail": shown})
    return {"items": items, "more": more}
