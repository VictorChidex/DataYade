import json
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import livekit
from ..storage import storage
from ..db import get_db
from ..models import Asset, AuditLog, Studio, User
from ..studio_access import Actor, studio_actor
from ..stage import OVERLAY_MIMES, Stage, check_sig, sign

router = APIRouter(prefix="/workspaces/{workspace_id}/studios/{studio_id}", tags=["stage"])
public = APIRouter(prefix="/overlay", tags=["overlay"])
MAX_SCENES = 12


def normalize(db: Session, studio: Studio, raw: dict | Stage, strict: bool) -> dict:
    """Validate, then (re)sign the logo. strict=False (applying an old scene) quietly drops a logo whose image is gone."""
    st = raw if isinstance(raw, Stage) else Stage.model_validate(raw)
    st.logo.url = None
    for label, pic in (("Logo", st.logo), ("Background image", st.bg_image), ("Overlay", st.overlay)):
        pic.url = None
        if not pic.asset_id:
            continue
        a = db.get(Asset, pic.asset_id)
        ok = a and a.workspace_id == studio.workspace_id and a.media_type == "image" and a.mime in OVERLAY_MIMES
        if ok:
            pic.url = f"/overlay/{a.id}/{sign(a.id)}"
        elif strict:
            raise HTTPException(422, f"{label} must be a PNG, JPEG or WebP image from this workspace's library")
        else:
            pic.asset_id, pic.visible = None, False
    out = st.model_dump(mode="json")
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
def get_stage(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor)):
    return _view(a.studio)


@router.put("/stage")
def put_stage(workspace_id: str, studio_id: str, body: Stage, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    s.stage = normalize(db, s, body, strict=True)
    db.commit()
    return _view(s, push(s))


@router.post("/stage/sync")
def sync(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    s.stage = normalize(db, s, s.stage or {}, strict=False)
    db.commit()
    return _view(s, push(s))


class SceneIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@router.post("/scenes", status_code=201)
def save_scene(workspace_id: str, studio_id: str, body: SceneIn, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    scenes = list(s.scenes or [])
    if len(scenes) >= MAX_SCENES and not any(x["name"].lower() == " ".join(body.name.split()).lower() for x in scenes):
        raise HTTPException(409, f"At most {MAX_SCENES} saved scenes; delete one first")
    state = normalize(db, s, s.stage or {}, strict=False)
    state["offstage"] = []       # who is backstage is a live decision, not part of a look
    state["lower_third"]["visible"] = state["banner"]["visible"] = state["countdown"]["visible"] = False   # timed things are live decisions
    name = " ".join(body.name.split())
    same = next((i for i, x in enumerate(scenes) if x["name"].lower() == name.lower()), None)
    if same is None:
        scenes.append({"id": uuid4().hex[:12], "name": name, "state": state})
    else:   # saving under an existing name updates that scene where it is (same id, same number key)
        scenes[same] = {**scenes[same], "name": name, "state": state}
    s.scenes = scenes
    db.add(AuditLog(actor_id=a.user_id, action="stage.scene_saved", detail={"studio": s.id, "name": name, **a.audit()}))
    db.commit()
    return _view(s)


@router.delete("/scenes/{scene_id}", status_code=204)
def delete_scene(workspace_id: str, studio_id: str, scene_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    keep = [x for x in (s.scenes or []) if x["id"] != scene_id]
    if len(keep) == len(s.scenes or []):
        raise HTTPException(404, "Scene not found")
    s.scenes = keep
    db.commit()


@router.post("/scenes/{scene_id}/apply")
def apply_scene(workspace_id: str, studio_id: str, scene_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    sc = next((x for x in (s.scenes or []) if x["id"] == scene_id), None)
    if not sc:
        raise HTTPException(404, "Scene not found")
    new = normalize(db, s, sc["state"], strict=False)
    new["offstage"] = (s.stage or {}).get("offstage", [])  # keep who is backstage right now
    if (s.stage or {}).get("countdown"):
        new["countdown"] = s.stage["countdown"]               # and a countdown that is running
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


def _scene_index(s: Studio, scene_id: str) -> int:
    i = next((i for i, x in enumerate(s.scenes or []) if x["id"] == scene_id), None)
    if i is None:
        raise HTTPException(404, "Scene not found")
    return i


def copy_name(name: str, taken: list[str]) -> str:
    """"Interview" -> "Interview copy", then "Interview copy 2", ... (at most 40 characters, never a taken name)."""
    low = {t.lower() for t in taken}
    n = 1
    while True:
        tail = " copy" if n == 1 else f" copy {n}"
        cand = name[:40 - len(tail)].rstrip() + tail
        if cand.lower() not in low:
            return cand
        n += 1


@router.patch("/scenes/{scene_id}")
def rename_scene(workspace_id: str, studio_id: str, scene_id: str, body: SceneIn, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    i = _scene_index(s, scene_id)
    name = " ".join(body.name.split())
    if any(x["name"].lower() == name.lower() and j != i for j, x in enumerate(s.scenes)):
        raise HTTPException(409, f'There is already a scene called "{name}"')
    scenes = list(s.scenes)
    scenes[i] = {**scenes[i], "name": name}
    s.scenes = scenes
    db.commit()
    return _view(s)


@router.post("/scenes/{scene_id}/duplicate", status_code=201)
def duplicate_scene(workspace_id: str, studio_id: str, scene_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    i = _scene_index(s, scene_id)
    scenes = list(s.scenes)
    if len(scenes) >= MAX_SCENES:
        raise HTTPException(409, f"At most {MAX_SCENES} saved scenes; delete one first")
    src = scenes[i]
    scenes.insert(i + 1, {"id": uuid4().hex[:12], "name": copy_name(src["name"], [x["name"] for x in scenes]),
                          "state": json.loads(json.dumps(src["state"]))})
    s.scenes = scenes
    db.commit()
    return _view(s)


class OrderIn(BaseModel):
    ids: list[str] = Field(max_length=MAX_SCENES)


@router.put("/scenes/order")
def order_scenes(workspace_id: str, studio_id: str, body: OrderIn, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    """Put the saved scenes in this order (it decides the number keys). Must list every scene exactly once."""
    s = a.studio
    by_id = {x["id"]: x for x in (s.scenes or [])}
    if sorted(body.ids) != sorted(by_id):
        raise HTTPException(409, "The scenes changed while you were reordering; reload and try again")
    s.scenes = [by_id[i] for i in body.ids]
    db.commit()
    return _view(s)
