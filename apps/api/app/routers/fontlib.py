"""Font Library API: search the indexed families, see their licences, favourite and use them; font files for previews."""
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import fontlib, fontupload, ratelimit
from ..db import get_db
from ..deps import current_user, require_role
from ..fonttaxonomy import BY_KEY, GROUPS, taxonomy
from ..models import FontFamily, FontFavorite, FontUse, Membership, User

router = APIRouter(prefix="/fonts", tags=["fonts"])
files = APIRouter(prefix="/fontfiles", tags=["fonts"])

SORTS = ("popular", "recent", "alpha", "added", "recommended")
SAFE_FILE = re.compile(r"^[A-Za-z0-9_.\-\[\],]+\.(ttf|otf|ttc)$")


def _family_out(f: FontFamily, fav: bool = False, uses: int = 0) -> dict:
    lic = fontlib.LICENCE_INFO.get(f.license, {})
    regular = next((s for s in f.styles if s["weight"] == 400 and s["style"] == "normal"), f.styles[0] if f.styles else None)
    return {"id": f.id, "name": f.name, "designer": f.designer, "category": f.category, "classes": f.classes,
            "subsets": f.subsets, "variable": f.variable, "axes": f.axes,
            "styles": [{"weight": s["weight"], "style": s["style"], "filename": s["filename"]} for s in f.styles],
            "weights": sorted({s["weight"] for s in f.styles}), "italic": any(s["style"] == "italic" for s in f.styles),
            "license": f.license, "license_name": lic.get("name", f.license), "license_url": lic.get("url", ""),
            "commercial": f.commercial, "attribution": f.attribution, "source_url": f.source_url, "date_added": f.date_added,
            "installed": bool(f.installed_at), "favorite": fav, "uses": uses,
            "preview_file": f"/api/v1/fontfiles/{f.id}/{regular['filename']}" if regular else None}


def _family(db: Session, user: User, family_id: str) -> FontFamily:
    """A library family, or an uploaded one of a workspace this person is in (others' uploads don't exist for them)."""
    f = db.get(FontFamily, family_id)
    if f and f.source == "upload" and not db.scalar(select(Membership).where(Membership.user_id == user.id,
                                                                                Membership.workspace_id == f.workspace_id)):
        f = None
    if not f:
        raise HTTPException(404, "Font not found")
    return f


@router.get("/taxonomy")
def get_taxonomy(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every class (A–K) with how many indexed families are in it; effect classes are styles, not font files."""
    counts: dict[str, int] = {}
    for (classes,) in db.execute(select(FontFamily.classes).where(FontFamily.source != "upload")):
        for k in classes or []:
            counts[k] = counts.get(k, 0) + 1
    return {"groups": GROUPS, "classes": [{**c, "count": counts.get(c["key"], 0)} for c in taxonomy()],
            "families": db.scalar(select(func.count()).select_from(FontFamily).where(FontFamily.source != "upload")) or 0}


def name_rank(name: str, q: str) -> int:
    """0 the name is what was typed, 1 it starts with it, 2 every typed word is in the name, 3 the match is elsewhere."""
    n, t = name.lower(), " ".join(q.lower().split())
    if n == t:
        return 0
    if n.startswith(t):
        return 1
    return 2 if all(w in n for w in t.split()) else 3


@router.get("/library")
def search(q: str = Query("", max_length=80), cls: str = Query("", max_length=40), category: str = Query("", max_length=20),
           commercial: bool = False, variable: bool = False, multilingual: bool = False, script: str = Query("", max_length=30),
           installed: bool = False, favorites: bool = False, sort: str = "popular", limit: int = Query(48, ge=1, le=200),
           offset: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Families matching every filter, `limit` at a time. `q` matches words in the name, designer, classes, style tags
    and languages ("elegant script", "futuristic", "cyrillic"); each word must match."""
    if sort not in SORTS:
        raise HTTPException(422, f"sort must be one of {', '.join(SORTS)}")
    if cls and cls not in BY_KEY:
        raise HTTPException(422, "Unknown class")
    F = FontFamily
    query = select(F).where(F.source != "upload")   # uploads are listed with their workspace's fonts
    for word in q.lower().split()[:8]:
        query = query.where(F.search.like(f"%{word.replace('%', '').replace('_', '')}%"))
    if cls:
        query = query.where(F.classes_text.like(f"%|{cls}|%"))
    if category:
        query = query.where(F.category == category.upper())
    if commercial:
        query = query.where(F.commercial.is_(True))
    if variable:
        query = query.where(F.variable.is_(True))
    if multilingual:
        query = query.where(F.classes_text.like("%|multilingual|%"))
    if script:
        query = query.where(F.search.like(f"%{script.lower()}%"))
    if installed:
        query = query.where(F.installed_at.is_not(None))
    fav_ids = set(db.scalars(select(FontFavorite.family_id).where(FontFavorite.user_id == user.id)))
    if favorites:
        query = query.where(F.id.in_(fav_ids or {""}))
    uses = dict(db.execute(select(FontUse.family_id, func.sum(FontUse.count)).group_by(FontUse.family_id)).all())
    mine = dict(db.execute(select(FontUse.family_id, FontUse.used_at).where(FontUse.user_id == user.id)).all())
    rows = db.scalars(query).all()
    if sort == "alpha":
        rows.sort(key=lambda f: f.name.lower())
    elif sort == "added":
        rows.sort(key=lambda f: f.date_added or "", reverse=True)
    elif sort == "recent":   # recently used by me first, then the rest alphabetically
        rows.sort(key=lambda f: (mine.get(f.id) is None, -(mine[f.id].timestamp() if f.id in mine else 0), f.name.lower()))
    else:   # popular / recommended: used most here, then favourites, then families with more styles (better made, more useful)
        rows.sort(key=lambda f: (-(uses.get(f.id) or 0), f.id not in fav_ids, -len(f.styles), f.name.lower()))
    if q.strip() and sort in ("popular", "recent"):   # typing a name finds that family first: "Inter" above fonts that only mention it
        rows.sort(key=lambda f: name_rank(f.name, q))   # stable: the order above is kept within each rank
    page = rows[offset:offset + limit]
    # indexed = 0: the font list itself isn't on this computer yet (downloading, or the download failed), not "no match"
    return {"total": len(rows), "offset": offset, "indexed": fontlib.index_size(db), "indexing": fontlib.INDEXING["running"],
            "index_error": fontlib.INDEXING["error"], "fonts": [_family_out(f, f.id in fav_ids, int(uses.get(f.id) or 0)) for f in page]}


@router.get("/library/{family_id}")
def family(family_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = _family(db, user, family_id)
    fav = db.get(FontFavorite, (user.id, f.id)) is not None
    out = _family_out(f, fav)
    out["license_note"] = fontlib.LICENCE_INFO.get(f.license, {}).get("note", "")
    out["class_labels"] = [BY_KEY[k].label for k in f.classes if k in BY_KEY]
    return out


@router.post("/library/{family_id}/install")
def install(family_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Download every style of this family (for exports and offline use)."""
    f = _family(db, user, family_id)
    if f.source == "upload":
        return {"installed": True, "files": [s["filename"] for s in f.styles]}
    ratelimit.hit(f"font-install:{user.id}", 30, 60, "That's a lot of fonts at once; give it a minute")
    try:
        got = fontlib.install(db, f)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except OSError:
        raise HTTPException(502, "Couldn't download the font (no internet connection?)")
    return {"installed": len(got) == len(f.styles), "files": got}


@router.put("/favorites/{family_id}", status_code=204)
def add_favorite(family_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _family(db, user, family_id)
    if not db.get(FontFavorite, (user.id, family_id)):
        if db.scalar(select(func.count()).select_from(FontFavorite).where(FontFavorite.user_id == user.id)) >= 500:
            raise HTTPException(409, "You can keep up to 500 favourite fonts")
        db.add(FontFavorite(user_id=user.id, family_id=family_id))
        db.commit()


@router.delete("/favorites/{family_id}", status_code=204)
def remove_favorite(family_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.get(FontFavorite, (user.id, family_id))
    if row:
        db.delete(row)
        db.commit()


@router.post("/library/{family_id}/used", status_code=204)
def used(family_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The editor reports a font being put on a title: feeds "recently used" and "most popular"."""
    _family(db, user, family_id)
    row = db.get(FontUse, (user.id, family_id))
    if row:
        row.count += 1
        row.used_at = datetime.now(timezone.utc)
    else:
        db.add(FontUse(user_id=user.id, family_id=family_id, count=1, used_at=datetime.now(timezone.utc)))
    db.commit()


@files.get("/{family_id}/{filename}")
def font_file(family_id: str, filename: str, request: Request, db: Session = Depends(get_db)):
    """An open-licence font file, for the browser's previews (OFL / Apache / UFL allow redistribution). Downloaded from
    the font library the first time it's asked for. No sign-in: font files carry no one's data, and @font-face
    requests can't send one."""
    f = db.get(FontFamily, family_id)
    if not f or not SAFE_FILE.match(filename) or filename not in {s["filename"] for s in f.styles}:
        raise HTTPException(404, "Font file not found")
    path = fontlib.library_dir() / ("upload" if f.source == "upload" else "google") / f.dir / filename
    if f.source == "upload" and not path.is_file():
        raise HTTPException(404, "Font file not found")
    if not path.is_file():
        ip = request.client.host if request.client else "?"
        ratelimit.hit(f"font-file:{ip}", 120, 60, "Too many font downloads at once")
        try:
            fontlib.install(db, f, only=[filename])
        except (ValueError, OSError):
            raise HTTPException(502, "Couldn't download the font")
    media = "font/otf" if filename.endswith(".otf") else "font/collection" if filename.endswith(".ttc") else "font/ttf"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=31536000, immutable",
                                                         "Access-Control-Allow-Origin": "*"})


# ---------------------------------------------------------------- a workspace's own fonts
@router.get("/workspaces/{workspace_id}/uploads")
def uploads(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The fonts this workspace uploaded, newest first."""
    require_role(db, user, workspace_id, "viewer")
    fams = db.scalars(select(FontFamily).where(FontFamily.source == "upload", FontFamily.workspace_id == workspace_id)
                      .order_by(FontFamily.installed_at.desc()))
    return {"fonts": [_family_out(f) for f in fams], "max_files": fontupload.MAX_FILES}


@router.post("/workspaces/{workspace_id}/uploads", status_code=201)
async def upload_font(workspace_id: str, file: UploadFile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Add a TTF, OTF or WOFF file to the workspace's fonts. It's checked first (a real single font, its embedding
    setting allows use); styles of one family (bold, italic) join that family."""
    require_role(db, user, workspace_id, "editor")
    ratelimit.hit(f"font-upload:{user.id}", 30, 600, "That's a lot of font uploads: give it a few minutes")
    data = await file.read(fontlib.MAX_FONT_BYTES + 1)
    if len(data) > fontlib.MAX_FONT_BYTES:
        raise HTTPException(413, "Font file is too large (25 MB at most)")
    try:
        fam = fontupload.store(db, workspace_id, user.id, data, file.filename or "font")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return _family_out(fam)


@router.delete("/workspaces/{workspace_id}/uploads/{family_id}", status_code=204)
def delete_font(workspace_id: str, family_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Remove an uploaded font (every style of it). Titles that used it are drawn in the default font."""
    require_role(db, user, workspace_id, "editor")
    f = db.get(FontFamily, family_id)
    if not f or f.source != "upload" or f.workspace_id != workspace_id:
        raise HTTPException(404, "Font not found")
    fontupload.delete(db, f)
