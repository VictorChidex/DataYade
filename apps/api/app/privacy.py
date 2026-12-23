"""Privacy operations: export a user's data, delete accounts/workspaces completely, purge old operational records.

Deletion removes database rows *and* the files they point to (originals, proxies, thumbnails, waveforms, renders),
ends any live room, and scrubs the person from records that must survive in a team workspace.
"""
import io
import json
import logging
import os
import shutil
import tempfile
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from . import livekit
from .config import settings
from .models import (Notification, Webinar, WebinarChat, WebinarPoll, WebinarQuestion, WebinarRegistration, UploadSession, Asset, AuditLog, Broadcast, EmailToken, Job, Membership, Project, Recording, Transcript, RefreshToken, Studio,
                     StreamDestination, StudioInvite, StudioRequest, LocalTake, LocalTrack, UsageEvent, User, Workspace, WorkspaceInvite, LoginThrottle, SignupRequest)
from .storage import remove_file, storage

log = logging.getLogger("dy.privacy")
CACHE_SUFFIXES = ("thumb.jpg", "peaks.json", "proxy.mp4")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime | None) -> str | None:
    if d is None:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


# ---------------------------------------------------------------- files
def delete_asset_files(a: Asset) -> None:
    stem = a.storage_key.split(".")[0]
    try:
        storage.delete(a.storage_key)
    except ValueError:
        log.warning("skipping unsafe storage key on asset %s", a.id)
    for suf in CACHE_SUFFIXES:
        remove_file(settings.cache_dir / f"{stem}.{suf}")


def _delete_job_files(job_id: str) -> None:
    remove_file(settings.render_dir / f"{job_id}.mp4")
    shutil.rmtree(settings.render_dir / f"{job_id}-work", ignore_errors=True)


# ---------------------------------------------------------------- recording retention (opt-in per workspace)
def _asset_ids(doc) -> set[str]:
    """Every asset id a project document points at (clips on any track, at any depth)."""
    out: set[str] = set()
    stack = [doc]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            v = x.get("asset_id")
            if isinstance(v, str):
                out.add(v)
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    return out


def expire_recordings(db: Session, now: datetime | None = None) -> dict:
    """In workspaces that chose a recording retention, delete studio recordings older than it. A recording used in
    any project (trashed ones included, since they can be restored) is kept. Caller commits."""
    now = now or _now()
    out = {"deleted": 0, "deleted_bytes": 0, "kept_in_use": 0}
    for ws in db.scalars(select(Workspace).where(Workspace.recording_retention_days > 0)).all():
        cutoff = now - timedelta(days=ws.recording_retention_days)
        old = db.scalars(select(Asset).where(Asset.workspace_id == ws.id, Asset.source == "recording", Asset.created_at < cutoff)).all()
        if not old:
            continue
        used: set[str] = set()
        for doc in db.scalars(select(Project.document).where(Project.workspace_id == ws.id)):
            used |= _asset_ids(doc)
        gone = []
        for a in old:
            if a.id in used:
                out["kept_in_use"] += 1
                continue
            delete_asset_files(a)
            db.execute(delete(Transcript).where(Transcript.asset_id == a.id))
            for r in db.scalars(select(Recording).where(Recording.asset_id == a.id)):
                r.asset_id = None
            gone.append(a.filename)
            out["deleted_bytes"] += a.size or 0
            db.delete(a)
        if gone:
            out["deleted"] += len(gone)
            db.add(AuditLog(actor_id=None, action="recording.expired",
                            detail={"workspace": ws.id, "days": ws.recording_retention_days, "count": len(gone), "files": gone[:50]}))
    return out


# ---------------------------------------------------------------- workspace deletion
def delete_workspace_data(db: Session, ws_id: str) -> dict:
    """Irreversibly remove a workspace and everything in it. Caller commits."""
    counts = {"assets": 0, "projects": 0, "studios": 0}
    for wid in db.scalars(select(Webinar.id).where(Webinar.workspace_id == ws_id)).all():   # registrants' names and emails too
        db.execute(delete(WebinarQuestion).where(WebinarQuestion.webinar_id == wid))
        db.execute(delete(WebinarPoll).where(WebinarPoll.webinar_id == wid))
        db.execute(delete(WebinarChat).where(WebinarChat.webinar_id == wid))
        db.execute(delete(WebinarRegistration).where(WebinarRegistration.webinar_id == wid))
    db.execute(delete(Webinar).where(Webinar.workspace_id == ws_id))
    studios = db.scalars(select(Studio).where(Studio.workspace_id == ws_id)).all()
    for s in studios:
        for b in db.scalars(select(Broadcast).where(Broadcast.studio_id == s.id, Broadcast.status.in_(["starting", "live"]))):
            try:
                livekit.stop_stream(s.room_name, b.egress_id)
            except Exception:  # noqa: BLE001 - best effort, the room is closed next anyway
                log.warning("could not stop egress for studio %s", s.id)
        livekit.delete_room(s.room_name)
        for rid in db.scalars(select(Recording.id).where(Recording.studio_id == s.id)).all():
            remove_file(settings.recordings_dir / f"{rid}.mp4")
        db.execute(delete(Recording).where(Recording.studio_id == s.id))
        db.execute(delete(Broadcast).where(Broadcast.studio_id == s.id))
        db.execute(delete(StudioInvite).where(StudioInvite.studio_id == s.id))
        db.execute(delete(StudioRequest).where(StudioRequest.studio_id == s.id))
        _drop_local_takes(db, LocalTake.studio_id == s.id)
        db.delete(s)
        counts["studios"] += 1
    db.execute(delete(Transcript).where(Transcript.workspace_id == ws_id))
    from . import fontlib
    from .models import FontFamily, FontFavorite, FontUse
    up = list(db.scalars(select(FontFamily.id).where(FontFamily.source == "upload", FontFamily.workspace_id == ws_id)))
    if up:   # the workspace's own fonts: files, and anyone's favourites and use counts of them
        db.execute(delete(FontFavorite).where(FontFavorite.family_id.in_(up)))
        db.execute(delete(FontUse).where(FontUse.family_id.in_(up)))
        db.execute(delete(FontFamily).where(FontFamily.id.in_(up)))
    shutil.rmtree(fontlib.library_dir() / "upload" / ws_id, ignore_errors=True)
    _drop_uploads(db, UploadSession.workspace_id == ws_id)
    for a in db.scalars(select(Asset).where(Asset.workspace_id == ws_id)):
        delete_asset_files(a)
        db.delete(a)
        counts["assets"] += 1
    for j in db.scalars(select(Job).where(Job.workspace_id == ws_id)):
        _delete_job_files(j.id)
        db.delete(j)
    counts["projects"] = db.execute(delete(Project).where(Project.workspace_id == ws_id)).rowcount or 0
    db.execute(delete(StreamDestination).where(StreamDestination.workspace_id == ws_id))
    db.execute(delete(WorkspaceInvite).where(WorkspaceInvite.workspace_id == ws_id))
    db.execute(delete(UsageEvent).where(UsageEvent.workspace_id == ws_id))
    db.execute(delete(Notification).where(Notification.workspace_id == ws_id))
    db.execute(delete(Membership).where(Membership.workspace_id == ws_id))
    db.execute(delete(Workspace).where(Workspace.id == ws_id))
    return counts


# ---------------------------------------------------------------- account deletion
def deletion_blockers(db: Session, user: User) -> list[dict]:
    """Teams where this person is the only owner but others still depend on the workspace."""
    out = []
    for m in db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.role == "owner")):
        ws = db.get(Workspace, m.workspace_id)
        if ws.kind != "team":
            continue
        others = db.scalars(select(Membership).where(Membership.workspace_id == ws.id, Membership.user_id != user.id)).all()
        if others and not any(o.role == "owner" for o in others):
            out.append({"workspace": ws.id, "name": ws.name, "members": len(others)})
    return out


def delete_user_data(db: Session, user: User) -> dict:
    """Delete the account. Personal workspace and sole-member teams are erased; in other teams the person leaves and
    their uploads stay with the team (re-assigned to a remaining owner). Caller must check deletion_blockers() first."""
    erased = []
    for m in db.scalars(select(Membership).where(Membership.user_id == user.id)).all():
        ws = db.get(Workspace, m.workspace_id)
        others = db.scalars(select(Membership).where(Membership.workspace_id == ws.id, Membership.user_id != user.id)).all()
        if ws.kind == "personal" or not others:
            erased.append(ws.id)
            delete_workspace_data(db, ws.id)
        else:
            new_owner = next(o.user_id for o in others if o.role == "owner")
            db.execute(update(Asset).where(Asset.workspace_id == ws.id, Asset.uploader_id == user.id).values(uploader_id=new_owner))
            db.delete(m)
    # pseudonymous ids left in surviving team records no longer point at anyone
    for model, col in ((Job, Job.user_id), (UsageEvent, UsageEvent.user_id), (Studio, Studio.created_by),
                       (StudioInvite, StudioInvite.created_by), (StreamDestination, StreamDestination.created_by),
                       (Broadcast, Broadcast.started_by), (Recording, Recording.started_by), (WorkspaceInvite, WorkspaceInvite.invited_by)):
        db.execute(update(model).where(col == user.id).values({col.key: "deleted"}))
    db.execute(delete(WorkspaceInvite).where(WorkspaceInvite.email == user.email.lower()))
    _drop_uploads(db, UploadSession.user_id == user.id)
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.execute(delete(EmailToken).where(EmailToken.user_id == user.id))
    db.execute(delete(SignupRequest).where(SignupRequest.email == user.email.lower()))
    db.execute(delete(AuditLog).where(AuditLog.actor_id == user.id))
    db.execute(delete(Membership).where(Membership.user_id == user.id))
    db.delete(user)
    # a data-free record that a deletion happened (no id, no email)
    db.add(AuditLog(actor_id=None, action="account.deleted"))
    return {"workspaces_erased": len(erased)}


# ---------------------------------------------------------------- export
def _rows(db, model, where):
    out = []
    for r in db.scalars(select(model).where(where)):
        d = {}
        for c in model.__table__.columns:
            v = getattr(r, c.key)
            d[c.key] = iso(v) if isinstance(v, datetime) else v
        out.append(d)
    return out


SECRET_COLS = {"password_hash", "token_hash", "token_sealed", "key_encrypted", "stage", "totp_secret", "recovery_hashes", "totp_last_step"}


def _strip(rows: list[dict], drop=SECRET_COLS) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in drop} for r in rows]


def build_export(db: Session, user: User, include_media: bool) -> Path:
    """Write a zip with everything we hold about the user. Secrets (password hash, token hashes, stream keys) are excluded."""
    ws_ids = [m.workspace_id for m in db.scalars(select(Membership).where(Membership.user_id == user.id))]
    data = {
        "exported_at": iso(_now()),
        "account": _strip(_rows(db, User, User.id == user.id))[0],
        "memberships": _rows(db, Membership, Membership.user_id == user.id),
        "workspaces": _rows(db, Workspace, Workspace.id.in_(ws_ids)),
        "projects": _rows(db, Project, Project.workspace_id.in_(ws_ids)),
        "assets": _rows(db, Asset, Asset.workspace_id.in_(ws_ids)),
        "transcripts": _rows(db, Transcript, Transcript.workspace_id.in_(ws_ids)),
        "studios": _strip(_rows(db, Studio, Studio.workspace_id.in_(ws_ids))),
        "webinars": _rows(db, Webinar, Webinar.workspace_id.in_(ws_ids)),
        "webinar_registrations": _strip(_rows(db, WebinarRegistration, WebinarRegistration.webinar_id.in_(
            select(Webinar.id).where(Webinar.workspace_id.in_(ws_ids))))),
        "webinar_questions": _rows(db, WebinarQuestion, WebinarQuestion.webinar_id.in_(
            select(Webinar.id).where(Webinar.workspace_id.in_(ws_ids)))),
        "webinar_chat": _rows(db, WebinarChat, WebinarChat.webinar_id.in_(
            select(Webinar.id).where(Webinar.workspace_id.in_(ws_ids)))),
        "webinar_polls": _rows(db, WebinarPoll, WebinarPoll.webinar_id.in_(
            select(Webinar.id).where(Webinar.workspace_id.in_(ws_ids)))),
        "stream_destinations": _strip(_rows(db, StreamDestination, StreamDestination.workspace_id.in_(ws_ids))),
        "jobs": _rows(db, Job, Job.workspace_id.in_(ws_ids)),
        "sign_in_sessions": _strip(_rows(db, RefreshToken, RefreshToken.user_id == user.id)),
        "activity_log": _rows(db, AuditLog, AuditLog.actor_id == user.id),
        "usage": _rows(db, UsageEvent, UsageEvent.user_id == user.id),
    }
    readme = ("DataYade data export\n\ndata.json holds your account and everything in the workspaces you belong to "
              "(a team's data is included because you are a member of it).\n"
              "Left out on purpose: your password hash, session/token hashes and saved stream keys.\n"
              + ("media/ holds your original files.\n" if include_media else "Media files were not included.\n"))
    fd, name = tempfile.mkstemp(prefix="dy-export-", suffix=".zip", dir=_tmpdir())
    os.close(fd)
    tmp = Path(name)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", readme)
        z.writestr("data.json", json.dumps(data, indent=2, default=str))
        if include_media:
            for a in data["assets"]:
                try:
                    p = storage.path(a["storage_key"])
                except ValueError:
                    continue
                if p.exists():
                    z.write(p, f"media/{a['workspace_id']}/{a['id']}_{Path(a['filename']).name}")
    return tmp


def _tmpdir() -> str:
    d = settings.cache_dir / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


# ---------------------------------------------------------------- retention
def _drop_local_tracks(db: Session, *conds) -> int:
    """Unfinished local-recording uploads: delete their part files and mark them failed (finished ones are in the library)."""
    n = 0
    for t in db.scalars(select(LocalTrack).where(*conds)):
        try:
            storage.delete(t.part_key)
        except ValueError:
            pass
        t.status, t.error, n = "failed", "The upload never finished", n + 1
    return n


def _drop_local_takes(db: Session, *conds) -> None:
    for take in db.scalars(select(LocalTake).where(*conds)).all():
        _drop_local_tracks(db, LocalTrack.take_id == take.id, LocalTrack.status == "uploading")
        db.execute(delete(LocalTrack).where(LocalTrack.take_id == take.id))
        db.delete(take)


def _drop_uploads(db: Session, *conds) -> int:
    rows = db.scalars(select(UploadSession).where(*conds)).all()
    for u in rows:
        storage.delete(u.part_key)
        db.delete(u)
    return len(rows)


def purge(db: Session, now: datetime | None = None) -> dict:
    """Delete operational records past their retention. User content (media, live projects) is not touched, with two
    exceptions: projects that have sat in the trash past their retention, and studio recordings in workspaces whose
    owner chose a recording retention (never ones used in a project)."""
    now = now or _now()
    day = timedelta(days=1)
    tok = now - settings.retention_token_days * day
    r = {}
    r["email_tokens"] = db.execute(delete(EmailToken).where(or_(EmailToken.expires_at < tok, EmailToken.used_at < tok))).rowcount
    r["refresh_tokens"] = db.execute(delete(RefreshToken).where(or_(RefreshToken.expires_at < tok, RefreshToken.revoked_at < tok))).rowcount
    r["login_throttle"] = db.execute(delete(LoginThrottle).where(LoginThrottle.updated_at < now - day)).rowcount
    r["studio_invites"] = db.execute(delete(StudioInvite).where(StudioInvite.expires_at < tok)).rowcount
    r["local_tracks"] = _drop_local_tracks(db, LocalTrack.status == "uploading", LocalTrack.updated_at < now - day)  # unfinished local uploads
    r["studio_requests"] = db.execute(delete(StudioRequest).where(StudioRequest.created_at < now - day)).rowcount  # waiting-room entries: names of guests
    r["workspace_invites"] = db.execute(delete(WorkspaceInvite).where(or_(WorkspaceInvite.expires_at < tok, WorkspaceInvite.accepted_at < tok))).rowcount
    r["audit_log"] = db.execute(delete(AuditLog).where(AuditLog.created_at < now - settings.retention_audit_days * day)).rowcount
    r["usage_events"] = db.execute(delete(UsageEvent).where(UsageEvent.created_at < now - settings.retention_usage_days * day)).rowcount
    r["recordings"] = db.execute(delete(Recording).where(Recording.status.in_(("ready", "failed")), Recording.started_at < now - settings.retention_jobs_days * day)).rowcount
    old_jobs = db.scalars(select(Job).where(Job.finished_at.is_not(None), Job.finished_at < now - settings.retention_jobs_days * day)).all()
    for j in old_jobs:
        _delete_job_files(j.id)
        db.delete(j)
    r["jobs"] = len(old_jobs)
    r["trashed_projects"] = db.execute(delete(Project).where(Project.deleted_at.is_not(None), Project.deleted_at < now - settings.retention_trash_days * day)).rowcount
    from .trashwarn import send_trash_warnings   # after the delete: those still in the trash with a few days left
    r["trash_warnings"] = send_trash_warnings(db, now)
    r["upload_sessions"] = _drop_uploads(db, UploadSession.updated_at < now - day)
    e = expire_recordings(db, now)   # only in workspaces whose owner chose a retention
    r.update({"expired_recordings": e["deleted"], "expired_recording_bytes": e["deleted_bytes"]})
    db.commit()
    # stale export files that a crashed request left behind
    for f in (settings.cache_dir / "exports").glob("dy-export-*.zip") if (settings.cache_dir / "exports").exists() else []:
        if now.timestamp() - f.stat().st_mtime > 3600:
            f.unlink(missing_ok=True)
    from .sweep import sweep  # files that no record points at any more, plus the cache size cap
    s = sweep(db, now)
    r.update({"swept_files": s["orphans"] + s["trimmed"], "swept_bytes": s["orphan_bytes"] + s["trimmed_bytes"]})
    return r


def start_purge_loop() -> None:
    """Daily purge in a daemon thread (single-process deployment; move to a scheduler when scaling out)."""
    from .db import SessionLocal
    stop = threading.Event()

    def run():
        while not stop.wait(settings.retention_purge_hours * 3600):
            try:
                with SessionLocal() as db:
                    log.info("retention purge: %s", purge(db))
            except Exception:  # noqa: BLE001
                log.exception("retention purge failed")
    threading.Thread(target=run, name="retention-purge", daemon=True).start()
