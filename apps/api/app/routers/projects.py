import copy

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_role
from ..models import Project, User
from ..timeline import Timeline
from ..schemas import ProjectIn, ProjectOut, ProjectUpdate

router = APIRouter(prefix="/workspaces/{workspace_id}/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    return db.scalars(select(Project).where(Project.workspace_id == workspace_id)
                      .order_by(Project.updated_at.desc())).all()


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(workspace_id: str, body: ProjectIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    p = Project(workspace_id=workspace_id, name=body.name, kind=body.kind, document={})
    db.add(p)
    db.commit()
    return p


def _get(db, user, workspace_id, project_id, minimum) -> Project:
    require_role(db, user, workspace_id, minimum)
    p = db.get(Project, project_id)
    if not p or p.workspace_id != workspace_id:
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
    return p


class DuplicateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)


@router.post("/{project_id}/duplicate", response_model=ProjectOut, status_code=201)
def duplicate_project(workspace_id: str, project_id: str, body: DuplicateIn | None = None,
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A separate copy of the project (same timeline, same media in the library) that can be edited without touching the original."""
    p = _get(db, user, workspace_id, project_id, "editor")
    name = (body.name if body and body.name else f"{p.name[:150]} (copy)")
    q = Project(workspace_id=workspace_id, name=name, kind=p.kind, document=copy.deepcopy(p.document or {}))
    db.add(q)
    db.commit()
    return q


@router.delete("/{project_id}", status_code=204)
def delete_project(workspace_id: str, project_id: str, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    p = _get(db, user, workspace_id, project_id, "admin")
    db.delete(p)
    db.commit()
