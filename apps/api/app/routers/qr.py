from fastapi import APIRouter, Depends, HTTPException, Response

from .. import qr
from ..deps import current_user
from ..models import User

router = APIRouter(prefix="/qr", tags=["qr"])
LINK_ONLY = "A QR code can only be made for a web link (http:// or https://, up to 300 characters)"


@router.get("")
def make(d: str, format: str = "png", user: User = Depends(current_user)):
    """A QR code for a link, to download or print (signed-in users). PNG or SVG."""
    if not qr.valid(d):
        raise HTTPException(422, LINK_ONLY)
    if format not in ("png", "svg"):
        raise HTTPException(422, "format is png or svg")
    body, mime = (qr.png(d), "image/png") if format == "png" else (qr.svg(d), "image/svg+xml")
    return Response(body, media_type=mime, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
                                                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@router.get("/{sig}.png")
def stream_image(sig: str, d: str):
    """Capability URL for the stream page (no login): one signed link's QR code."""
    if not qr.valid(d) or not qr.check(d, sig):
        raise HTTPException(404, "Not found")
    return Response(qr.png(d), media_type="image/png", headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})
