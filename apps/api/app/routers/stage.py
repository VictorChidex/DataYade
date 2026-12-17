import json
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import livekit
from ..storage import storage
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, Studio, User
from ..stage import OVERLAY_MIMES, Stage, check_sig, sign

router = APIRouter(prefix="/workspaces/{workspace_id}/studios/{studio_id}", tags=["stage"])
public = APIRouter(prefix="/overlay", tags=["overlay"])
MAX_SCENES = 12


def _studio(db: Session, user: User, workspace_id: str, studio_id: str) -> Studio:
    require_role(db, user, workspace_id, "editor")
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    return s


def normalize(db: Session, studio: Studio, raw: dict | Stage, strict: bool) -> dict:
    """Validate, then (re)sign the logo. strict=False (applying an old scene) quietly drops a logo whose image is gone."""
    st = raw if isinstance(raw, Stage) else Stage.model_validate(raw)
    st.logo.url = None
    if st.logo.asset_id:
        a = db.get(Asset, st.logo.asset_id)
        ok = a and a.workspace_id == studio.workspace_id and a.media_type == "image" and a.mime in OVERLAY_MIMES
        if ok:
            st.logo.url = f"/overlay/{a.id}/{sign(a.id)}"
        elif strict:
            raise HTTPException(422, "Logo must be a PNG, JPEG or WebP image from this workspace's library")
        else:
            st.logo.asset_id, st.logo.visible = None, False
    out = st.model_dump()
    if len(json.dumps(out)) > 8000:
        raise HTTPException(422, "Stage settings are too large")
    return out


def push(studio: Studio) -> bool:
    try:
        return livekit.update_room_metadata(studio.room_name, json.dumps(studio.stage))
    except Exception:
        return False  # live server down: the saved state is still correct and is re-pushed when the host joins


def _view(studio: Studio, synced: bool | None = None) -> dict:
    out = {"state": studio.stage or Stage().model_dump(), "scenes": studio.scenes or []}
    if synced is not None:
        out["synced"] = synced
    return out


@router.get("/stage")
def get_stage(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _view(_studio(db, user, workspace_id, studio_id))


@router.put("/stage")
def put_stage(workspace_id: str, studio_id: str, body: Stage, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    s.stage = normalize(db, s, body, strict=True)
    db.commit()
    return _view(s, push(s))


@router.post("/stage/sync")
def sync(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    s.stage = normalize(db, s, s.stage or {}, strict=False)
    db.commit()
    return _view(s, push(s))


class SceneIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@router.post("/scenes", status_code=201)
def save_scene(workspace_id: str, studio_id: str, body: SceneIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    scenes = list(s.scenes or [])
    if len(scenes) >= MAX_SCENES:
        raise HTTPException(409, f"At most {MAX_SCENES} saved scenes; delete one first")
    state = normalize(db, s, s.stage or {}, strict=False)
    state["offstage"] = []       # who is backstage is a live decision, not part of a look
    state["lower_third"]["visible"] = state["banner"]["visible"] = False
    name = " ".join(body.name.split())
    scenes = [x for x in scenes if x["name"].lower() != name.lower()] + [{"id": uuid4().hex[:12], "name": name, "state": state}]
    s.scenes = scenes
    db.add(AuditLog(actor_id=user.id, action="stage.scene_saved", detail={"studio": s.id, "name": name}))
    db.commit()
    return _view(s)


@router.delete("/scenes/{scene_id}", status_code=204)
def delete_scene(workspace_id: str, studio_id: str, scene_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    keep = [x for x in (s.scenes or []) if x["id"] != scene_id]
    if len(keep) == len(s.scenes or []):
        raise HTTPException(404, "Scene not found")
    s.scenes = keep
    db.commit()


@router.post("/scenes/{scene_id}/apply")
def apply_scene(workspace_id: str, studio_id: str, scene_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id)
    sc = next((x for x in (s.scenes or []) if x["id"] == scene_id), None)
    if not sc:
        raise HTTPException(404, "Scene not found")
    new = normalize(db, s, sc["state"], strict=False)
    new["offstage"] = (s.stage or {}).get("offstage", [])  # keep who is backstage right now
    s.stage = new
    db.commit()
    return _view(s, push(s))


@public.get("/{asset_id}/{sig}")
def overlay_image(asset_id: str, sig: str, db: Session = Depends(get_db)):
    """Capability URL: whoever holds it can fetch this one logo image (the stream page has no login)."""
    a = db.get(Asset, asset_id)
    if not check_sig(asset_id, sig) or not a or a.media_type != "image" or a.mime not in OVERLAY_MIMES:
        raise HTTPException(404, "Not found")
    return FileResponse(storage.path(a.storage_key), media_type=a.mime,
                        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})
