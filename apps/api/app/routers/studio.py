import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import livekit
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_role, verified_user
from ..models import AuditLog, Studio, StudioInvite, StudioRequest, User
from ..studio_access import Actor, aware, cohost_key, studio_actor

router = APIRouter(prefix="/workspaces/{workspace_id}/studios", tags=["studio"])
public = APIRouter(prefix="/guest", tags=["guest"])


class StudioIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    template_id: str | None = Field(default=None, max_length=12)   # start with a studio template's scenes, rundown and custom layout


class StudioOut(BaseModel):
    id: str
    name: str
    room_name: str
    waiting_room: bool = False
    model_config = {"from_attributes": True}


class InviteIn(BaseModel):
    label: str = Field(default="", max_length=80)
    expires_minutes: int = Field(default=120, ge=5, le=60 * 24 * 7)
    max_uses: int = Field(default=5, ge=1, le=50)
    allow_video: bool = True
    allow_audio: bool = True
    allow_screen: bool = False
    cohost: bool = False   # a co-host link: skips the waiting room, can admit guests and run the stage


class JoinOut(BaseModel):
    url: str
    token: str
    room: str
    identity: str
    studio_name: str


class GuestJoinOut(BaseModel):
    """Either the room details (url, token, ...) or, when the studio has a waiting room, a place in it."""
    studio_name: str
    url: str = ""
    token: str = ""
    room: str = ""
    identity: str = ""
    waiting: bool = False
    request_id: str = ""
    wait_token: str = ""     # the guest's secret for asking whether they were let in
    cohost_key: str = ""     # only for co-hosts: sent as X-Studio-Key to run the studio
    workspace_id: str = ""   # needed to call the studio's endpoints (local recording uploads; co-hosts: running the studio)
    studio_id: str = ""


WAIT_MINUTES = 30


def _studio(db: Session, user: User, workspace_id: str, studio_id: str, minimum: str) -> Studio:
    require_role(db, user, workspace_id, minimum)
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    return s


def _lk(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except livekit.LiveKitNotConfigured as e:
        raise HTTPException(503, str(e))
    except httpx.HTTPError:
        raise HTTPException(502, "Live server unreachable")


@router.post("", response_model=StudioOut, status_code=201)
def create_studio(workspace_id: str, body: StudioIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "editor")
    s = Studio(workspace_id=workspace_id, name=body.name, room_name=f"st-{secrets.token_urlsafe(18)}", created_by=user.id)
    if body.template_id:
        from .stage import fill_from_template, find_template
        t = find_template(db, workspace_id, body.template_id)   # 404 before anything is created
        db.add(s)
        db.flush()
        fill_from_template(db, s, t)
        db.add(AuditLog(actor_id=user.id, action="studio_template.loaded", detail={"workspace": workspace_id, "studio": s.id, "template": t["id"], "new": True}))
    db.add(s)
    db.commit()
    return s


@router.get("", response_model=list[StudioOut])
def list_studios(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_role(db, user, workspace_id, "viewer")
    return db.scalars(select(Studio).where(Studio.workspace_id == workspace_id).order_by(Studio.created_at.desc())).all()


@router.post("/{studio_id}/host-token", response_model=JoinOut)
def host_token(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id, "editor")
    identity = f"host-{user.id[:12]}"
    tok = _lk(livekit.access_token, identity, user.name or user.email.split("@")[0], s.room_name, admin=True,
              metadata={"role": "host"})
    db.add(AuditLog(actor_id=user.id, action="studio.host_join", detail={"studio": s.id}))
    db.commit()
    return JoinOut(url=settings.livekit_url, token=tok, room=s.room_name, identity=identity, studio_name=s.name)


@router.post("/{studio_id}/invites", status_code=201)
def create_invite(workspace_id: str, studio_id: str, body: InviteIn, user: User = Depends(verified_user),
                  db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id, "editor")
    secret = secrets.token_urlsafe(32)  # shown once; only its hash is stored
    inv = StudioInvite(studio_id=s.id, token_hash=hashlib.sha256(secret.encode()).hexdigest(), label=body.label,
                       allow_video=body.allow_video, allow_audio=body.allow_audio, allow_screen=body.allow_screen, cohost=body.cohost,
                       max_uses=body.max_uses, expires_at=datetime.now(timezone.utc) + timedelta(minutes=body.expires_minutes),
                       created_by=user.id)
    db.add(inv)
    db.add(AuditLog(actor_id=user.id, action="studio.invite_created", detail={"studio": s.id, "invite": inv.id, "cohost": body.cohost}))
    db.commit()
    return {"id": inv.id, "token": secret, "path": f"/join/{secret}", "expires_at": inv.expires_at.isoformat()}


@router.get("/{studio_id}/invites")
def list_invites(workspace_id: str, studio_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id, "editor")
    rows = db.scalars(select(StudioInvite).where(StudioInvite.studio_id == s.id).order_by(StudioInvite.created_at.desc())).all()
    return [{"id": i.id, "label": i.label, "uses": i.uses, "max_uses": i.max_uses, "revoked": i.revoked, "cohost": i.cohost,
             "expires_at": i.expires_at.isoformat()} for i in rows]


@router.delete("/{studio_id}/invites/{invite_id}", status_code=204)
def revoke_invite(workspace_id: str, studio_id: str, invite_id: str, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    s = _studio(db, user, workspace_id, studio_id, "editor")
    inv = db.get(StudioInvite, invite_id)
    if not inv or inv.studio_id != s.id:
        raise HTTPException(404, "Invite not found")
    inv.revoked = True
    db.add(AuditLog(actor_id=user.id, action="studio.invite_revoked", detail={"invite": inv.id}))
    db.commit()


@router.get("/{studio_id}/participants")
def participants(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor)):
    s = a.studio
    out = _lk(livekit.list_participants, s.room_name)
    return [{"identity": p["identity"], "name": p.get("name", ""),
             "tracks": [{"sid": t["sid"], "type": t.get("type"), "muted": t.get("muted", False)} for t in p.get("tracks", [])]}
            for p in out]


@router.post("/{studio_id}/participants/{identity}/remove", status_code=204)
def remove(workspace_id: str, studio_id: str, identity: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    s = a.studio
    if identity.startswith("host-"):
        raise HTTPException(400, "Hosts cannot be removed this way")
    if a.cohost and not identity.startswith("guest-"):
        raise HTTPException(403, "Only the host can remove a co-host")
    _lk(livekit.remove_participant, s.room_name, identity)
    db.add(AuditLog(actor_id=a.user_id, action="studio.guest_removed", detail={"studio": s.id, "identity": identity, **a.audit()}))
    db.commit()


# ---- waiting room ----
class StudioSettingsIn(BaseModel):
    waiting_room: bool


@router.patch("/{studio_id}/settings", response_model=StudioOut)
def studio_settings(workspace_id: str, studio_id: str, body: StudioSettingsIn, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    a.studio.waiting_room = body.waiting_room
    db.add(AuditLog(actor_id=a.user_id, action="studio.settings", detail={"studio": a.studio.id, "waiting_room": body.waiting_room, **a.audit()}))
    db.commit()
    return a.studio


def _expired(r: StudioRequest) -> bool:
    return r.status == "waiting" and aware(r.created_at) < datetime.now(timezone.utc) - timedelta(minutes=WAIT_MINUTES)


@router.get("/{studio_id}/lobby")
def lobby(workspace_id: str, studio_id: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    """Guests waiting to be let in, oldest first."""
    rows = db.scalars(select(StudioRequest).where(StudioRequest.studio_id == a.studio.id, StudioRequest.status == "waiting")
                      .order_by(StudioRequest.created_at)).all()
    return {"waiting_room": a.studio.waiting_room,
            "waiting": [{"id": r.id, "name": r.name, "since": aware(r.created_at).isoformat()} for r in rows if not _expired(r)]}


@router.post("/{studio_id}/lobby/{request_id}/{decision}", status_code=204)
def decide(workspace_id: str, studio_id: str, request_id: str, decision: str, a: Actor = Depends(studio_actor), db: Session = Depends(get_db)):
    if decision not in ("admit", "deny"):
        raise HTTPException(404, "Unknown decision")
    r = db.get(StudioRequest, request_id)
    if not r or r.studio_id != a.studio.id or r.status != "waiting" or _expired(r):
        raise HTTPException(404, "That guest is no longer waiting")
    r.status = "admitted" if decision == "admit" else "denied"
    r.decided_at = datetime.now(timezone.utc)
    db.add(AuditLog(actor_id=a.user_id, action=f"studio.guest_{'admitted' if decision == 'admit' else 'denied'}",
                    detail={"studio": a.studio.id, "identity": r.identity, **a.audit()}))
    db.commit()


# ---- public guest entry (no account): the link secret is the credential ----
_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def _rate_limit(key: str, limit: int = 10, window: int = 60) -> None:
    now = time.monotonic()
    with _hits_lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many attempts; wait a minute")
        q.append(now)


class GuestJoinIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    name: str = Field(min_length=1, max_length=60)


@public.post("/join", response_model=GuestJoinOut)
def guest_join(body: GuestJoinIn, request: Request, db: Session = Depends(get_db)):
    _rate_limit(f"{request.client.host if request.client else '?'}")
    h = hashlib.sha256(body.token.encode()).hexdigest()
    inv = db.scalar(select(StudioInvite).where(StudioInvite.token_hash == h))
    # One generic error for every failure so links cannot be probed.
    bad = HTTPException(403, "This invite link is invalid, expired or full")
    if not inv or inv.revoked:
        raise bad
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise bad
    # Atomic use-count: concurrent joins cannot exceed max_uses.
    res = db.execute(update(StudioInvite).where(StudioInvite.id == inv.id, StudioInvite.uses < inv.max_uses)
                     .values(uses=StudioInvite.uses + 1))
    db.commit()
    if res.rowcount == 0:
        raise bad
    studio = db.get(Studio, inv.studio_id)
    name = " ".join(body.name.split())[:60]
    identity = f"{'cohost' if inv.cohost else 'guest'}-{secrets.token_hex(6)}"
    if studio.waiting_room and not inv.cohost:
        secret = secrets.token_urlsafe(24)
        req = StudioRequest(studio_id=studio.id, invite_id=inv.id, name=name, identity=identity,
                            poll_hash=hashlib.sha256(secret.encode()).hexdigest())
        db.add(req)
        db.add(AuditLog(actor_id=None, action="studio.guest_waiting", detail={"studio": studio.id, "invite": inv.id, "identity": identity}))
        db.commit()
        return GuestJoinOut(studio_name=studio.name, waiting=True, request_id=req.id, wait_token=secret)
    out = _guest_token(studio, inv, identity, name)
    db.add(AuditLog(actor_id=None, action="studio.guest_join", detail={"studio": studio.id, "invite": inv.id, "identity": identity}))
    db.commit()
    return out


def _guest_token(studio: Studio, inv: StudioInvite, identity: str, name: str) -> GuestJoinOut:
    sources = (["camera"] if inv.allow_video else []) + (["microphone"] if inv.allow_audio else []) + \
              (["screen_share", "screen_share_audio"] if inv.allow_screen else [])
    role = "cohost" if inv.cohost else "guest"
    tok = _lk(livekit.access_token, identity, name, studio.room_name, admin=False, can_publish=bool(sources),
              publish_sources=sources, ttl=3 * 3600, metadata={"role": role, "invite": inv.id})
    extra = {"cohost_key": cohost_key(studio, identity, inv.id)} if inv.cohost else {}
    # the ids alone open nothing: guests use them with their room pass (local recording uploads), co-hosts with their key
    return GuestJoinOut(studio_name=studio.name, url=settings.livekit_url, token=tok, room=studio.room_name, identity=identity,
                        workspace_id=studio.workspace_id, studio_id=studio.id, **extra)


class WaitIn(BaseModel):
    request_id: str = Field(min_length=1, max_length=32)
    wait_token: str = Field(min_length=20, max_length=100)


@public.post("/wait")
def guest_wait(body: WaitIn, request: Request, db: Session = Depends(get_db)):
    """A waiting guest asks whether they were let in. Returns {status: waiting|denied|expired} or the room details."""
    _rate_limit(f"wait:{body.request_id}", limit=60)
    r = db.get(StudioRequest, body.request_id)
    if not r or not secrets.compare_digest(r.poll_hash, hashlib.sha256(body.wait_token.encode()).hexdigest()):
        raise HTTPException(404, "Not found")
    if _expired(r):
        return {"status": "expired"}
    if r.status != "admitted":
        return {"status": r.status}
    if aware(r.decided_at) < datetime.now(timezone.utc) - timedelta(minutes=WAIT_MINUTES):
        return {"status": "expired"}   # let in a while ago: ask for a fresh link rather than keep this pass forever
    inv, studio = db.get(StudioInvite, r.invite_id), db.get(Studio, r.studio_id)
    if not inv or inv.revoked:
        return {"status": "denied"}
    out = _guest_token(studio, inv, r.identity, r.name)
    db.add(AuditLog(actor_id=None, action="studio.guest_join", detail={"studio": studio.id, "invite": inv.id, "identity": r.identity}))
    db.commit()
    return {"status": "admitted", **out.model_dump()}
