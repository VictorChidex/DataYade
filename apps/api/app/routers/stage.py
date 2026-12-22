import json
import threading
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import livekit
from ..storage import storage
from ..db import get_db
from ..deps import current_user, require_role
from ..models import Asset, AuditLog, Studio, User, Workspace
from ..studio_access import Actor, studio_actor
from .. import qr as qrcodes
from ..stage import CLIP_MAX_SECONDS, OVERLAY_MIMES, Stage, check_media_sig, check_sig, sign, sign_media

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
    cl = st.clip
    cl.url = cl.kind = cl.duration = None
    cl.name = ""
    if cl.asset_id:
        a = db.get(Asset, cl.asset_id)
        dur = float((a.meta or {}).get("duration") or 0) if a else 0
        if a and a.workspace_id == studio.workspace_id and a.media_type in ("video", "audio") and 0 < dur <= CLIP_MAX_SECONDS:
            cl.url, cl.kind, cl.duration, cl.name = f"/overlay/media/{a.id}/{sign_media(a.id)}", a.media_type, round(dur, 3), a.filename[:120]
        elif strict:
            raise HTTPException(422, f"A clip on the stream must be a video or audio file from this workspace's library, up to {CLIP_MAX_SECONDS // 60} minutes")
        else:
            cl.asset_id, cl.visible = None, False
    if cl.visible and (not cl.url or not cl.started_at):
        if strict:
            raise HTTPException(422, "Choose a clip and when it starts")
        cl.visible = False
    st.qr.url, st.qr.link = None, st.qr.link.strip()
    if st.qr.link:
        if qrcodes.valid(st.qr.link):
            st.qr.url = qrcodes.public_url(st.qr.link)
        elif strict:
            raise HTTPException(422, "The QR code needs a web link starting with http:// or https://")
        else:
            st.qr.link, st.qr.visible = "", False
    elif st.qr.visible and strict:
        raise HTTPException(422, "Add the link the QR code should open")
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
    state["clip"]["visible"] = False   # a clip plays once, when it is started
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


@public.get("/media/{asset_id}/{sig}")
def stage_media(asset_id: str, sig: str, db: Session = Depends(get_db)):
    """Capability URL for one clip played on the stream (the stream page has no login). Range requests work, so a
    screen that joins mid-clip can seek straight to the right moment."""
    a = db.get(Asset, asset_id)
    if not check_media_sig(asset_id, sig) or not a or a.media_type not in ("video", "audio"):
        raise HTTPException(404, "Not found")
    return FileResponse(storage.path(a.storage_key), media_type=a.mime,
                        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})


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


# ---- brand kits: a workspace's saved looks (colours, logo, picture and lower-third/banner styles) ----
MAX_KITS = 10
KIT_FIELDS = ("background", "names", "logo", "bg_image", "overlay")


def kit_look(stage: dict) -> dict:
    """The branding part of a stage: never who is on it, the layout, texts or anything that is showing right now."""
    look = {k: stage[k] for k in KIT_FIELDS}
    look["lower_third"] = {"color": stage["lower_third"]["color"]}
    look["banner"] = {"color": stage["banner"]["color"]}
    for k in ("logo", "bg_image", "overlay"):
        look[k] = {**look[k], "url": None}
    return look


def apply_look(stage: dict, look: dict) -> dict:
    out = {**stage, **{k: look[k] for k in KIT_FIELDS if k in look}}
    out["lower_third"] = {**stage["lower_third"], "color": look.get("lower_third", {}).get("color", stage["lower_third"]["color"])}
    out["banner"] = {**stage["banner"], "color": look.get("banner", {}).get("color", stage["banner"]["color"])}
    return out


def _kits(db: Session, workspace_id: str) -> list:
    ws = db.get(Workspace, workspace_id)
    return list(ws.brand_kits or []) if ws else []


@router.get("/brand-kits")
def list_kits(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    return [{"id": k["id"], "name": k["name"], "look": k["look"]} for k in _kits(db, workspace_id)]


class KitIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@router.post("/brand-kits", status_code=201)
def save_kit(workspace_id: str, studio_id: str, body: KitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save this studio's current look as a brand kit for the whole workspace (same name: updated in place)."""
    require_role(db, user, workspace_id, "editor")
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    ws = db.get(Workspace, workspace_id)
    kits = list(ws.brand_kits or [])
    name = " ".join(body.name.split())
    look = kit_look(normalize(db, s, s.stage or {}, strict=False))
    same = next((i for i, k in enumerate(kits) if k["name"].lower() == name.lower()), None)
    if same is None:
        if len(kits) >= MAX_KITS:
            raise HTTPException(409, f"At most {MAX_KITS} brand kits; delete one first")
        kits.append({"id": uuid4().hex[:12], "name": name, "look": look})
    else:
        kits[same] = {**kits[same], "name": name, "look": look}
    ws.brand_kits = kits
    db.add(AuditLog(actor_id=user.id, action="brand_kit.saved", detail={"workspace": workspace_id, "name": name}))
    db.commit()
    return list_kits(workspace_id, studio_id, None, db)


@router.delete("/brand-kits/{kit_id}", status_code=204)
def delete_kit(workspace_id: str, studio_id: str, kit_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    ws = db.get(Workspace, workspace_id)
    keep = [k for k in (ws.brand_kits or []) if k["id"] != kit_id]
    if len(keep) == len(ws.brand_kits or []):
        raise HTTPException(404, "Brand kit not found")
    ws.brand_kits = keep
    db.add(AuditLog(actor_id=user.id, action="brand_kit.deleted", detail={"workspace": workspace_id, "kit": kit_id}))
    db.commit()


@router.post("/brand-kits/{kit_id}/apply")
def apply_kit(workspace_id: str, studio_id: str, kit_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    """Put a brand kit's look on this studio's stage. Images deleted since the kit was saved are dropped quietly."""
    kit = next((k for k in _kits(db, workspace_id) if k["id"] == kit_id), None)
    if not kit:
        raise HTTPException(404, "Brand kit not found")
    s = a.studio
    cur = normalize(db, s, s.stage or {}, strict=False)
    s.stage = normalize(db, s, apply_look(cur, kit["look"]), strict=False)
    db.commit()
    return _view(s, push(s))


# ---- rundown: the show's steps, each a line of director commands, run one after another with "Next" ----
MAX_STEPS = 40


class StepIn(BaseModel):
    id: str = Field(default="", max_length=12)
    label: str = Field(default="", max_length=60)
    command: str = Field(min_length=1, max_length=400)
    minutes: float | None = Field(default=None, ge=0.25, le=240)   # planned length, for the show clock
    notes: str = Field(default="", max_length=500)                 # for the host and co-hosts; never on the stream
    auto: bool = False                                             # move on to the next step when the planned length is up


class RundownIn(BaseModel):
    steps: list[StepIn] = Field(default_factory=list, max_length=MAX_STEPS)


class AtIn(BaseModel):
    at: int = Field(ge=-1, lt=MAX_STEPS)
    expect: int | None = Field(default=None, ge=-1, lt=MAX_STEPS)   # the step this screen thinks is current (automatic moves)


_at_lock = threading.Lock()   # two screens moving the show on at the same moment: only one wins


def _rundown(s: Studio) -> dict:
    """Steps, where the show is, and its clock: when the show started (step 1 run) and when the current step started,
    in server time, with the server's 'now' so every screen can correct its own clock."""
    r = s.rundown or {}
    steps = [{"label": "", "minutes": None, "notes": "", "auto": False, **x} for x in (r.get("steps") or [])]
    at = min(int(r.get("at", -1)), len(steps) - 1)
    return {"steps": steps, "at": at, "max_steps": MAX_STEPS, "show_started": r.get("show_started") if at >= 0 else None,
            "step_started": r.get("step_started") if at >= 0 else None, "now": datetime.now(timezone.utc).isoformat()}


def _keep_clock(r: dict) -> dict:
    return {"show_started": r["show_started"], "step_started": r["step_started"]}


@router.get("/rundown")
def get_rundown(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor)):
    return _rundown(a.studio)


@router.put("/rundown")
def put_rundown(workspace_id: str, studio_id: str, body: RundownIn, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    """Replace the steps (the browser checks each command; the stage save re-checks whatever a step changes).
    Kept steps keep their place in the show; a rundown that changed under the "at" marker starts over."""
    s = a.studio
    old = _rundown(s)
    steps = [{"id": x.id or uuid4().hex[:12], "label": " ".join(x.label.split()), "command": " ".join(x.command.split()),
              "minutes": round(x.minutes, 2) if x.minutes else None, "notes": x.notes.strip(), "auto": x.auto} for x in body.steps]
    if any(x["auto"] and not x["minutes"] for x in steps):
        raise HTTPException(422, "A step that moves on by itself needs a length in minutes")
    if steps and steps[-1]["auto"]:
        raise HTTPException(422, "The last step has nothing to move on to, so it can't move on by itself")
    if len({x["id"] for x in steps}) != len(steps):
        raise HTTPException(422, "Two steps have the same id")
    same_start = [x["id"] for x in steps[:old["at"] + 1]] == [x["id"] for x in old["steps"][:old["at"] + 1]]
    s.rundown = {"steps": steps, "at": old["at"], **_keep_clock(old)} if same_start else {"steps": steps, "at": -1}
    db.commit()
    return _rundown(s)


@router.post("/rundown/at")
def set_rundown_at(workspace_id: str, studio_id: str, body: AtIn, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    """Where the show is: the last step run (-1 = from the top). Host and co-hosts share it."""
    s = a.studio
    with _at_lock:
        db.refresh(s)
        r = _rundown(s)
        if body.at >= len(r["steps"]):
            raise HTTPException(422, "There is no such step")
        if body.expect is not None and body.expect != r["at"]:
            raise HTTPException(409, "The show has already moved on")       # another screen moved it first
        now = datetime.now(timezone.utc).isoformat()
        if body.at < 0:
            s.rundown = {"steps": r["steps"], "at": -1}                       # back to the top: the clock resets
        else:
            moved = body.at != r["at"]
            s.rundown = {"steps": r["steps"], "at": body.at, "show_started": r["show_started"] or now,
                         "step_started": now if moved or not r["step_started"] else r["step_started"]}   # running a step again keeps its clock
        db.commit()
    return _rundown(s)


# ---- studio templates: a show (its scenes, rundown and custom layout) saved for the workspace and loaded into any studio ----
MAX_TEMPLATES = 10


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


def _summary(t: dict) -> dict:
    return {"id": t["id"], "name": t["name"], "scenes": [x["name"] for x in t.get("scenes", [])], "steps": len(t.get("steps", [])),
            "custom_boxes": len(t.get("custom", [])), "saved_at": t.get("saved_at")}


def _editor_studio(db: Session, user: User, workspace_id: str, studio_id: str) -> Studio:
    require_role(db, user, workspace_id, "editor")
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    return s


def find_template(db: Session, workspace_id: str, template_id: str) -> dict:
    t = next((x for x in (db.get(Workspace, workspace_id).studio_templates or []) if x["id"] == template_id), None)
    if not t:
        raise HTTPException(404, "Template not found")
    return t


def fill_from_template(db: Session, s: Studio, t: dict) -> None:
    """The template's scenes (fresh ids, checked again for this studio), rundown (from the top) and custom layout."""
    s.scenes = [{"id": uuid4().hex[:12], "name": x["name"], "state": normalize(db, s, x["state"], strict=False)} for x in t.get("scenes", [])][:MAX_SCENES]
    s.rundown = {"steps": [{"id": uuid4().hex[:12], **x} for x in t.get("steps", [])][:MAX_STEPS], "at": -1}
    cur = normalize(db, s, s.stage or {}, strict=False)
    s.stage = normalize(db, s, {**cur, "custom": t.get("custom", [])}, strict=False)


@router.get("/templates")
def list_templates(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _editor_studio(db, user, workspace_id, studio_id)
    return [_summary(t) for t in (db.get(Workspace, workspace_id).studio_templates or [])]


@router.post("/templates", status_code=201)
def save_template(workspace_id: str, studio_id: str, body: TemplateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save this studio's show: its saved scenes, its rundown and its custom layout (same name: updated in place).
    Never who is backstage, what is showing right now or where the rundown has got to."""
    s = _editor_studio(db, user, workspace_id, studio_id)
    scenes = list(s.scenes or [])
    steps = [{"label": x.get("label", ""), "command": x["command"], "minutes": x.get("minutes"), "notes": x.get("notes", ""),
              "auto": bool(x.get("auto"))} for x in (s.rundown or {}).get("steps", [])]
    custom = normalize(db, s, s.stage or {}, strict=False)["custom"]
    if not scenes and not steps and not custom:
        raise HTTPException(422, "Nothing to save yet: save a scene, write a rundown or design a custom layout first")
    ws = db.get(Workspace, workspace_id)
    tpls = list(ws.studio_templates or [])
    name = " ".join(body.name.split())
    t = {"name": name, "scenes": [{"name": x["name"], "state": x["state"]} for x in scenes], "steps": steps, "custom": custom,
         "saved_at": datetime.now(timezone.utc).isoformat()}
    same = next((i for i, x in enumerate(tpls) if x["name"].lower() == name.lower()), None)
    if same is None:
        if len(tpls) >= MAX_TEMPLATES:
            raise HTTPException(409, f"At most {MAX_TEMPLATES} studio templates; delete one first")
        tpls.append({"id": uuid4().hex[:12], **t})
    else:
        tpls[same] = {"id": tpls[same]["id"], **t}
    ws.studio_templates = tpls
    db.add(AuditLog(actor_id=user.id, action="studio_template.saved", detail={"workspace": workspace_id, "studio": s.id, "name": name}))
    db.commit()
    return [_summary(x) for x in tpls]


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(workspace_id: str, studio_id: str, template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _editor_studio(db, user, workspace_id, studio_id)
    ws = db.get(Workspace, workspace_id)
    keep = [t for t in (ws.studio_templates or []) if t["id"] != template_id]
    if len(keep) == len(ws.studio_templates or []):
        raise HTTPException(404, "Template not found")
    ws.studio_templates = keep
    db.add(AuditLog(actor_id=user.id, action="studio_template.deleted", detail={"workspace": workspace_id, "template": template_id}))
    db.commit()


@router.post("/templates/{template_id}/load")
def load_template(workspace_id: str, studio_id: str, template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Replace this studio's saved scenes, rundown and custom layout with the template's. What is on the stream right
    now is left alone (except a custom layout showing now takes the template's boxes). Pictures or clips deleted since
    the template was saved are dropped quietly, as when applying an old scene."""
    s = _editor_studio(db, user, workspace_id, studio_id)
    t = find_template(db, workspace_id, template_id)
    fill_from_template(db, s, t)
    db.add(AuditLog(actor_id=user.id, action="studio_template.loaded", detail={"workspace": workspace_id, "studio": s.id, "template": template_id}))
    db.commit()
    synced = push(s)
    return {**_view(s, synced), "scenes": s.scenes, "rundown": _rundown(s)}
