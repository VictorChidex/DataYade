from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import Membership, User
from .security import aware, read_claims

ROLE_RANK = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    scheme, _, token = authorization.partition(" ")
    claims = read_claims(token) if scheme.lower() == "bearer" else None
    user = db.get(User, claims["sub"]) if claims else None
    if not user:
        raise HTTPException(401, "Not authenticated")
    pc = user.password_changed_at
    if pc is not None and claims.get("iat", 0) < aware(pc).timestamp():
        raise HTTPException(401, "Not authenticated")  # token predates a password change/reset
    return user


def verified_user(user: User = Depends(current_user)) -> User:
    """For actions with outward effects (inviting people, going live): the account's email must be confirmed."""
    if settings.require_verified_email and not user.email_verified_at:
        raise HTTPException(403, "Please verify your email address first")
    return user


def require_role(db: Session, user: User, workspace_id: str, minimum: str) -> Membership:
    m = db.scalar(select(Membership).where(Membership.user_id == user.id,
                                           Membership.workspace_id == workspace_id))
    if not m:
        raise HTTPException(404, "Workspace not found")  # don't leak existence
    if ROLE_RANK[m.role] < ROLE_RANK[minimum]:
        raise HTTPException(403, f"Requires {minimum} role")
    return m
