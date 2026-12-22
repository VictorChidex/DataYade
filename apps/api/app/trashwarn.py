"""A heads-up before the trash empties itself: a few days before trashed projects are removed for good, the people who
can restore them (workspace owners and admins) get one email per workspace listing them. Run by the daily purge."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import mailer
from .config import settings
from .models import Membership, Project, User, Workspace

WARN_DAYS = 3   # warn when this many days (or fewer) are left


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def send_trash_warnings(db: Session, now: datetime | None = None) -> int:
    """Email owners/admins about trashed projects with WARN_DAYS or fewer days left, once per project per trip to the
    trash. Returns how many emails went out. Caller commits."""
    now = now or datetime.now(timezone.utc)
    keep = timedelta(days=settings.retention_trash_days)
    soon = now - keep + timedelta(days=WARN_DAYS)   # trashed before this -> removed within WARN_DAYS
    rows = db.scalars(select(Project).where(Project.deleted_at.is_not(None), Project.trash_warned_at.is_(None)).order_by(Project.deleted_at)).all()
    due: dict[str, list[Project]] = {}
    for p in rows:
        if _aware(p.deleted_at) <= soon:
            due.setdefault(p.workspace_id, []).append(p)
    sent = 0
    for ws_id, projects in due.items():
        ws = db.get(Workspace, ws_id)
        people = db.scalars(select(User).join(Membership, Membership.user_id == User.id)
                            .where(Membership.workspace_id == ws_id, Membership.role.in_(("owner", "admin")))).all()
        lines = []
        for p in projects:
            gone = _aware(p.deleted_at) + keep
            days = max(0, (gone - now).days)
            lines.append(f"- {p.name} (deleted for good {'within a day' if days == 0 else f'in {days} day' + ('s' if days > 1 else '')}, {gone:%d %b %Y})")
        n = len(projects)
        for u in people:
            mailer.send(u.email, f"{n} project{'s' if n > 1 else ''} will soon be deleted for good",
                        f"Hi {(u.name or '').split(' ')[0] or 'there'},\n\n"
                        f"{'These projects are' if n > 1 else 'This project is'} in the trash of \"{ws.name if ws else 'your workspace'}\" "
                        f"and will be removed for good, with no way back:\n\n" + "\n".join(lines) +
                        f"\n\nTo keep {'one' if n > 1 else 'it'}, open the trash on your dashboard and choose Restore:\n{settings.app_url}/dashboard\n\n"
                        f"Nothing to do if you meant to delete {'them' if n > 1 else 'it'}. Media files in your library are not affected.\n")
            sent += 1
        for p in projects:
            p.trash_warned_at = now
    return sent
