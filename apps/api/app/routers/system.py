"""What the machine running DataYade can do (hardware compatibility check)."""
from fastapi import APIRouter, Depends, HTTPException

from .. import hardware
from ..config import settings
from ..deps import current_user
from ..models import User

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/capabilities")
def capabilities(refresh: bool = False, user: User = Depends(current_user)):
    """In local mode (DY_ENV=dev) the person signed in owns the machine. On a hosted server the hardware is the
    operator's business, so only admins see it."""
    if settings.env != "dev" and not user.is_admin:
        raise HTTPException(403, "Only admins can see this server's hardware")
    return hardware.report(refresh)
