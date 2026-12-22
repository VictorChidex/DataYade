"""Audit entries carry the workspace they belong to, so a workspace can show its own activity history. Most call sites
only put a studio, file, destination or invite id in `detail`; the workspace is looked up from that as the entry is
saved. Entries about an account (sign-in, password, ...) or the platform (admin, spending guard) have none."""
from sqlalchemy import event, select


def _workspace_of(conn, d: dict) -> str | None:
    from .models import Asset, StreamDestination, Studio, StudioInvite, WorkspaceInvite
    if d.get("workspace"):
        return d["workspace"]
    if d.get("studio"):
        return conn.scalar(select(Studio.workspace_id).where(Studio.id == d["studio"]))
    if d.get("asset"):
        return conn.scalar(select(Asset.workspace_id).where(Asset.id == d["asset"]))
    if d.get("destination"):
        return conn.scalar(select(StreamDestination.workspace_id).where(StreamDestination.id == d["destination"]))
    if d.get("invite"):
        ws = conn.scalar(select(WorkspaceInvite.workspace_id).where(WorkspaceInvite.id == d["invite"]))
        if ws:
            return ws
        sid = conn.scalar(select(StudioInvite.studio_id).where(StudioInvite.id == d["invite"]))
        return conn.scalar(select(Studio.workspace_id).where(Studio.id == sid)) if sid else None
    return None


def _tag(mapper, conn, target) -> None:
    if target.workspace_id is None and isinstance(target.detail, dict):
        try:
            target.workspace_id = _workspace_of(conn, target.detail)
        except Exception:  # noqa: BLE001  (an audit entry is never refused over this)
            target.workspace_id = None


def register() -> None:
    from .models import AuditLog
    if not event.contains(AuditLog, "before_insert", _tag):
        event.listen(AuditLog, "before_insert", _tag)
