import copy

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role
from .. import notify
from ..models import AuditLog, Membership, Project, User
from ..timeline import Timeline
from ..schemas import ProjectIn, ProjectOut, ProjectUpdate, clean_folder, moved_folder
from ..starters import STARTERS

router = APIRouter(prefix="/workspaces/{workspace_id}/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    return db.scalars(select(Project).where(Project.workspace_id == workspace_id, Project.deleted_at.is_(None))
                      .order_by(Project.updated_at.desc())).all()


class TrashedOut(BaseModel):
    id: str
    name: str
    kind: str
    deleted_at: datetime
    days_left: int


@router.delete("/trash")
def empty_trash(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Removes every project in the trash for good. Cannot be undone."""
    require_role(db, user, workspace_id, "admin")
    n = db.execute(delete(Project).where(Project.workspace_id == workspace_id, Project.deleted_at.is_not(None))).rowcount or 0
    if n:
        db.add(AuditLog(actor_id=user.id, action="project.trash_emptied", detail={"workspace": workspace_id, "count": n}))
    db.commit()
    return {"deleted": n}


@router.get("/trash", response_model=list[TrashedOut])
def list_trash(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Deleted projects that can still be restored (newest deletion first)."""
    require_role(db, user, workspace_id, "editor")
    rows = db.scalars(select(Project).where(Project.workspace_id == workspace_id, Project.deleted_at.is_not(None))
                      .order_by(Project.deleted_at.desc())).all()
    now = datetime.now(timezone.utc)
    out = []
    for p in rows:
        d = p.deleted_at if p.deleted_at.tzinfo else p.deleted_at.replace(tzinfo=timezone.utc)
        left = max(0, settings.retention_trash_days - (now - d).days)
        out.append(TrashedOut(id=p.id, name=p.name, kind=p.kind, deleted_at=d, days_left=left))
    return out


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(workspace_id: str, body: ProjectIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    if body.starter and body.starter not in STARTERS:
        raise HTTPException(422, "Unknown starter template")
    doc = copy.deepcopy(STARTERS[body.starter]["document"]) if body.starter else {}
    kind = STARTERS[body.starter].get("kind", "video") if body.starter else body.kind   # a starter knows what it is for
    p = Project(workspace_id=workspace_id, name=body.name, kind=kind, folder=clean_folder(body.folder), document=doc)
    db.add(p)
    db.add(AuditLog(actor_id=user.id, action="project.created", detail={"workspace": workspace_id, "name": p.name}))
    db.commit()
    return p


def _get(db, user, workspace_id, project_id, minimum, trashed: bool = False) -> Project:
    """A project of this workspace. Trashed projects count as not found unless `trashed=True` (restore / delete for good)."""
    require_role(db, user, workspace_id, minimum)
    p = db.get(Project, project_id)
    if not p or p.workspace_id != workspace_id or (p.deleted_at is not None) != trashed:
        raise HTTPException(404, "Project not found")
    return p


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(workspace_id: str, project_id: str, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    return _get(db, user, workspace_id, project_id, "viewer")


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(workspace_id: str, project_id: str, body: ProjectUpdate,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _get(db, user, workspace_id, project_id, "editor")
    old = p.name   # before the update below refreshes it
    values = {"revision": Project.revision + 1}
    if body.name is not None:
        values["name"] = body.name
    if body.document is not None:
        if body.document:
            try:
                Timeline.model_validate(body.document)
            except Exception as e:
                raise HTTPException(422, f"Invalid timeline: {e}")
        values["document"] = body.document
    # Atomic compare-and-set so concurrent editors can't silently overwrite each other.
    res = db.execute(update(Project).where(Project.id == p.id, Project.revision == body.base_revision)
                     .values(**values))
    db.commit()
    if res.rowcount == 0:
        raise HTTPException(409, "Project was modified elsewhere; reload and retry")
    db.refresh(p)
    if body.name is not None and p.name != old:
        db.add(AuditLog(actor_id=user.id, action="project.renamed", detail={"workspace": workspace_id, "from": old, "to": p.name}))
        db.commit()
        db.refresh(p)
    return p


class ReviewIn(BaseModel):
    action: str = Field(pattern=r"^(request|withdraw|approve|changes)$")
    note: str = Field(default="", max_length=300)


@router.post("/{project_id}/review", response_model=ProjectOut)
def review(workspace_id: str, project_id: str, body: ReviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The approval stage. Editors ask for a review (or withdraw it); owners and admins approve the revision asked about or
    ask for changes. An approval is for that revision: editing afterwards shows as "edited since approval" (the status
    stays, the revision tells). Each step notifies the other side. Like filing, it leaves "last edited" alone."""
    p = _get(db, user, workspace_id, project_id, "editor")
    who = user.name or user.email.split("@")[0]
    link = f"/editor/{workspace_id}/{p.id}"
    note = body.note.strip()
    now = datetime.now(timezone.utc)
    if body.action == "request":
        if p.is_template:
            raise HTTPException(409, "Templates are not reviewed")
        values = dict(review_status="review", review_note=note, review_requested_by=user.id, reviewed_by="", review_revision=p.revision)
        action, tell = "project.review_requested", [m.user_id for m in db.scalars(select(Membership).where(
            Membership.workspace_id == workspace_id, Membership.role.in_(("owner", "admin")), Membership.user_id != user.id))]
        text = f"{who} asked for a review of “{p.name}”" + (f": {note}" if note else "")
    elif body.action == "withdraw":
        if p.review_status != "review":
            raise HTTPException(409, "No review is waiting")
        values, action, tell, text = dict(review_status="", review_note="", review_revision=None), "project.review_withdrawn", [], ""
    else:
        require_role(db, user, workspace_id, "admin")
        if p.review_status != "review":
            raise HTTPException(409, "Nobody has asked for a review of this project")
        if body.action == "changes" and not note:
            raise HTTPException(422, "Say what should change")
        approve = body.action == "approve"
        values = dict(review_status="approved" if approve else "changes", review_note=note, reviewed_by=user.id, review_revision=p.revision)
        action = "project.approved" if approve else "project.changes_requested"
        tell = [p.review_requested_by] if p.review_requested_by and p.review_requested_by != user.id else []
        text = (f"{who} approved “{p.name}”" if approve else f"{who} asked for changes to “{p.name}”") + (f": {note}" if note else "")
    db.execute(update(Project).where(Project.id == p.id).values(**values, review_at=now, updated_at=Project.updated_at))
    db.add(AuditLog(actor_id=user.id, action=action, detail={"workspace": workspace_id, "name": p.name, "project": p.id,
                                                             "note": note, "revision": p.revision}))
    db.commit()
    for uid in tell:
        notify.add(db, uid, workspace_id, action, text, link)
    db.refresh(p)
    return p


REVIEW_STEPS = {"project.review_requested": "request", "project.review_withdrawn": "withdraw",
                "project.approved": "approve", "project.changes_requested": "changes"}


@router.get("/{project_id}/review-history")
def review_history(workspace_id: str, project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every step of the approval stage for this project, newest first (50 at most): who, what, the note and the
    revision. Read from the activity log, so it starts with v1.274.0 and is kept as long as that log is."""
    p = _get(db, user, workspace_id, project_id, "viewer")
    rows = db.scalars(select(AuditLog).where(AuditLog.workspace_id == workspace_id, AuditLog.action.in_(list(REVIEW_STEPS)))
                      .order_by(AuditLog.created_at.desc()).limit(2000)).all()
    rows = [a for a in rows if (a.detail or {}).get("project") == p.id][:50]
    names = {u.id: (u.name or u.email.split("@")[0]) for u in db.scalars(select(User).where(User.id.in_({a.actor_id for a in rows if a.actor_id})))} if rows else {}
    return {"steps": [{"step": REVIEW_STEPS[a.action], "by": names.get(a.actor_id, "Someone who left"), "note": (a.detail or {}).get("note", ""),
                       "revision": (a.detail or {}).get("revision"), "at": a.created_at.replace(tzinfo=a.created_at.tzinfo or timezone.utc).isoformat()} for a in rows]}


class KindIn(BaseModel):
    kind: str = Field(pattern=r"^(video|audio)$", description="video: made to be watched (exports MP4 by default); audio: a podcast or other sound-only piece (exports MP3 by default)")


@router.put("/{project_id}/kind", response_model=ProjectOut)
def set_kind(workspace_id: str, project_id: str, body: KindIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Change what the project is for. Like filing, this leaves the timeline, revision and "last edited" time alone."""
    p = _get(db, user, workspace_id, project_id, "editor")
    db.execute(update(Project).where(Project.id == p.id).values(kind=body.kind, updated_at=Project.updated_at))
    db.commit()
    db.refresh(p)
    return p


class FolderIn(BaseModel):
    folder: str = Field(max_length=80)


@router.put("/{project_id}/folder", response_model=ProjectOut)
def move_to_folder(workspace_id: str, project_id: str, body: FolderIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """File the project in a folder ("" takes it out of any folder). This is filing, not editing: the revision and the
    "last edited" time stay as they were, so an editor open on the project is not told it changed."""
    p = _get(db, user, workspace_id, project_id, "editor")
    db.execute(update(Project).where(Project.id == p.id)
               .values(folder=clean_folder(body.folder), updated_at=Project.updated_at))
    db.commit()
    db.refresh(p)
    return p


class FolderRenameIn(BaseModel):
    old: str = Field(max_length=80)
    new: str = Field(max_length=80)


@router.post("/folders/rename")
def rename_folder(workspace_id: str, body: FolderRenameIn, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    """Rename a folder for every project in it and its subfolders, which move along (also merges it into another folder of
    that name; "" empties it and lifts its subfolders up a level)."""
    require_role(db, user, workspace_id, "editor")
    old = clean_folder(body.old)
    if not old:
        raise HTTPException(422, "Choose a folder to rename")
    new = clean_folder(body.new)
    rows = db.execute(select(Project.id, Project.folder).where(Project.workspace_id == workspace_id, Project.folder != "")).all()
    moved = 0
    for pid, folder in rows:
        to = moved_folder(folder, old, new)
        if to is not None:
            db.execute(update(Project).where(Project.id == pid).values(folder=to, updated_at=Project.updated_at))
            moved += 1
    db.commit()
    return {"moved": moved}


class DuplicateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    template: bool = Field(default=False, description="Make the copy a template (a starting point for new projects) instead of a project")


@router.post("/{project_id}/duplicate", response_model=ProjectOut, status_code=201)
def duplicate_project(workspace_id: str, project_id: str, body: DuplicateIn | None = None,
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A separate copy of the project (same timeline, same media in the library) that can be edited without touching the original.
    With `template`, the copy is a template; copying a template without it makes a normal project from the template ("Use template")."""
    p = _get(db, user, workspace_id, project_id, "editor")
    as_template = bool(body and body.template)
    default = p.name if as_template or p.is_template else f"{p.name[:150]} (copy)"   # templates and projects made from them keep the name
    name = (body.name if body and body.name else default)
    q = Project(workspace_id=workspace_id, name=name, kind=p.kind, folder="" if as_template or p.is_template else p.folder,
                is_template=as_template, document=copy.deepcopy(p.document or {}))
    db.add(q)
    db.commit()
    return q


@router.delete("/{project_id}", status_code=204)
def delete_project(workspace_id: str, project_id: str, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """Moves the project to the trash (restorable for `retention_trash_days`); media in the library is not affected."""
    p = _get(db, user, workspace_id, project_id, "admin")
    p.deleted_at = datetime.now(timezone.utc)
    p.trash_warned_at = None
    db.add(AuditLog(actor_id=user.id, action="project.trashed", detail={"workspace": workspace_id, "name": p.name}))
    db.commit()


@router.post("/{project_id}/restore", response_model=ProjectOut)
def restore_project(workspace_id: str, project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _get(db, user, workspace_id, project_id, "admin", trashed=True)
    p.deleted_at = None
    p.trash_warned_at = None
    db.add(AuditLog(actor_id=user.id, action="project.restored", detail={"workspace": workspace_id, "name": p.name}))
    db.commit()
    return p


@router.delete("/{project_id}/permanent", status_code=204)
def delete_project_for_good(workspace_id: str, project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Removes a project that is already in the trash. Cannot be undone."""
    p = _get(db, user, workspace_id, project_id, "admin", trashed=True)
    db.add(AuditLog(actor_id=user.id, action="project.deleted", detail={"workspace": workspace_id, "name": p.name}))
    db.delete(p)
    db.commit()
