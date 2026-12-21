"""Who may run a studio: workspace editors (signed in) and co-hosts (guests who joined through a co-host link).

A co-host has no account, so they carry a co-host key: a short-lived token signed with a key derived from the app
secret (never accepted as a sign-in token, and sign-in tokens are never accepted as co-host keys). It names the
studio, the co-host's room identity and the link they used; revoking that link ends their co-host powers."""
import hashlib
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .deps import current_user, require_role
from .models import Studio, StudioInvite

KEY_TTL = 3 * 3600


def _key() -> bytes:
    return hashlib.sha256(("dy-cohost:" + settings.secret_key).encode()).digest()


def cohost_key(studio: Studio, identity: str, invite_id: str) -> str:
    now = int(time.time())
    return jwt.encode({"typ": "cohost", "sid": studio.id, "ws": studio.workspace_id, "idt": identity, "inv": invite_id,
                       "iat": now, "exp": now + KEY_TTL}, _key(), algorithm="HS256")


@dataclass
class Actor:
    studio: Studio
    user_id: str | None      # signed-in editor
    identity: str | None     # co-host's room identity

    @property
    def cohost(self) -> bool:
        return self.user_id is None

    def audit(self) -> dict:
        return {} if self.user_id else {"cohost": self.identity}


def _studio(db: Session, workspace_id: str, studio_id: str) -> Studio:
    s = db.get(Studio, studio_id)
    if not s or s.workspace_id != workspace_id:
        raise HTTPException(404, "Studio not found")
    return s


def studio_actor(workspace_id: str, studio_id: str, authorization: str = Header(default=""),
                 x_studio_key: str = Header(default=""), db: Session = Depends(get_db)) -> Actor:
    if x_studio_key:
        try:
            c = jwt.decode(x_studio_key, _key(), algorithms=["HS256"])
        except jwt.PyJWTError:
            raise HTTPException(401, "Your co-host access has expired; rejoin with the link") from None
        if c.get("typ") != "cohost" or c.get("sid") != studio_id or c.get("ws") != workspace_id:
            raise HTTPException(404, "Studio not found")
        inv = db.get(StudioInvite, c.get("inv", ""))
        if not inv or inv.revoked or not inv.cohost or inv.studio_id != studio_id:
            raise HTTPException(403, "Your co-host link was revoked")
        return Actor(_studio(db, workspace_id, studio_id), None, c["idt"])
    user = current_user(authorization, db)
    require_role(db, user, workspace_id, "editor")
    return Actor(_studio(db, workspace_id, studio_id), user.id, None)


def aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
