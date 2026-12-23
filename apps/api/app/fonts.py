"""Fonts for text on the video: a fixed list of families that ship with Windows (so nothing is downloaded, and the GPU
PC running the API on Windows has the same ones). Each has its regular, bold, italic and bold-italic files where the
family has them; a style the family lacks uses the nearest one it has. The editor's preview uses the same family by
name (the browser finds it installed), with a generic fallback (serif, sans-serif, cursive, monospace) elsewhere.

A family whose regular file isn't on the computer running the API is left out of the list the editor gets, and a
text clip that names one is drawn in the default font."""
import logging
from contextvars import ContextVar
import os
import re
from functools import lru_cache
from pathlib import Path

from .config import settings

CATEGORIES = ("Classic serif", "Modern sans", "Bold display", "Handwriting", "Typewriter")

# key: (name, category, regular, bold, italic, bold italic, CSS fallback). Files are names in the fonts folder.
FAMILIES: dict[str, tuple[str, str, str, str, str, str, str]] = {
    "times":      ("Times New Roman", "Classic serif", "times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf", "serif"),
    "georgia":    ("Georgia", "Classic serif", "georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf", "serif"),
    "palatino":   ("Palatino Linotype", "Classic serif", "pala.ttf", "palab.ttf", "palai.ttf", "palabi.ttf", "serif"),
    "cambria":    ("Cambria", "Classic serif", "cambria.ttc", "cambriab.ttf", "cambriai.ttf", "cambriaz.ttf", "serif"),
    "constantia": ("Constantia", "Classic serif", "constan.ttf", "constanb.ttf", "constani.ttf", "constanz.ttf", "serif"),
    "arial":      ("Arial", "Modern sans", "arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "sans-serif"),
    "segoe":      ("Segoe UI", "Modern sans", "segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf", "sans-serif"),
    "calibri":    ("Calibri", "Modern sans", "calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf", "sans-serif"),
    "verdana":    ("Verdana", "Modern sans", "verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf", "sans-serif"),
    "tahoma":     ("Tahoma", "Modern sans", "tahoma.ttf", "tahomabd.ttf", "", "", "sans-serif"),
    "trebuchet":  ("Trebuchet MS", "Modern sans", "trebuc.ttf", "trebucbd.ttf", "trebucit.ttf", "trebucbi.ttf", "sans-serif"),
    "candara":    ("Candara", "Modern sans", "candara.ttf", "candarab.ttf", "candarai.ttf", "candaraz.ttf", "sans-serif"),
    "corbel":     ("Corbel", "Modern sans", "corbel.ttf", "corbelb.ttf", "corbeli.ttf", "corbelz.ttf", "sans-serif"),
    "franklin":   ("Franklin Gothic Medium", "Modern sans", "framd.ttf", "", "framdit.ttf", "", "sans-serif"),
    "bahnschrift": ("Bahnschrift", "Modern sans", "bahnschrift.ttf", "", "", "", "sans-serif"),
    "impact":     ("Impact", "Bold display", "impact.ttf", "", "", "", "sans-serif"),
    "arialblack": ("Arial Black", "Bold display", "ariblk.ttf", "", "", "", "sans-serif"),
    "segoescript": ("Segoe Script", "Handwriting", "segoesc.ttf", "segoescb.ttf", "", "", "cursive"),
    "segoeprint": ("Segoe Print", "Handwriting", "segoepr.ttf", "segoeprb.ttf", "", "", "cursive"),
    "inkfree":    ("Ink Free", "Handwriting", "Inkfree.ttf", "", "", "", "cursive"),
    "gabriola":   ("Gabriola", "Handwriting", "Gabriola.ttf", "", "", "", "cursive"),
    "comic":      ("Comic Sans MS", "Handwriting", "comic.ttf", "comicbd.ttf", "comici.ttf", "comicz.ttf", "cursive"),
    "mvboli":     ("MV Boli", "Handwriting", "mvboli.ttf", "", "", "", "cursive"),
    "courier":    ("Courier New", "Typewriter", "cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf", "monospace"),
    "consolas":   ("Consolas", "Typewriter", "consola.ttf", "consolab.ttf", "consolai.ttf", "consolaz.ttf", "monospace"),
    "lucidaconsole": ("Lucida Console", "Typewriter", "lucon.ttf", "", "", "", "monospace"),
    "cascadia":   ("Cascadia Code", "Typewriter", "CascadiaCode.ttf", "", "", "", "monospace"),
}

log = logging.getLogger("dataYade.fonts")

# The workspace an export or still is being made for: its own uploaded fonts (up-...) can be used, nobody else's.
WORKSPACE: ContextVar[str | None] = ContextVar("font_workspace", default=None)


def _dirs() -> list[Path]:
    """Where font files are looked for: DY_FONTS_DIR, then the system's fonts folders."""
    out = [Path(settings.fonts_dir)] if settings.fonts_dir else []
    win = os.environ.get("WINDIR", r"C:\Windows")
    out += [Path(win) / "Fonts", Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
            Path("/usr/share/fonts/truetype/msttcorefonts"), Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
    return out


@lru_cache(maxsize=256)   # fonts don't change while the API runs (restart it after installing one)
def _find(name: str) -> str | None:
    if not name:
        return None
    for d in _dirs():
        p = d / name
        if p.is_file():
            return str(p)
        try:   # Linux/macOS folders are case-sensitive; Windows file names vary in case
            hit = next((f for f in d.iterdir() if f.name.lower() == name.lower()), None) if d.is_dir() else None
        except OSError:
            hit = None
        if hit:
            return str(hit)
    return None


def path(key: str, bold: bool = False, italic: bool = False) -> str | None:
    """The file to draw `key` in that style: the exact style if the family has it, else the nearest (bold italic →
    bold → italic → regular). None when the family is unknown or not installed (the caller uses the default font)."""
    if key.startswith(("gf-", "up-")):
        return library_path(key, bold, italic)
    fam = FAMILIES.get(key)
    if not fam:
        return None
    _, _, reg, b, i, bi = fam[:6]
    order = ([bi, b, i] if bold and italic else [b] if bold else [i] if italic else []) + [reg]
    for name in order:
        if (p := _find(name)):
            return p
    return None


def available() -> list[dict]:
    """The families installed here, in catalogue order, with the styles each really has (others are drawn in the
    nearest one) and the CSS font-family the editor's preview uses."""
    out = []
    for key, (name, cat, reg, b, i, bi, generic) in FAMILIES.items():
        if not _find(reg):
            continue
        out.append({"key": key, "name": name, "category": cat, "css": f'"{name}", {generic}',
                    "bold": bool(_find(b)), "italic": bool(_find(i)), "bold_italic": bool(_find(bi))})
    return out


def pick_style(styles: list[dict], bold: bool, italic: bool) -> dict | None:
    """The library style nearest to the one asked for: the right slant first, then the weight closest to 700 (bold)
    or 400. A variable font has one file per slant, so every weight comes from that file (its default instance)."""
    if not styles:
        return None
    want_style, want_weight = ("italic" if italic else "normal"), (700 if bold else 400)
    return min(styles, key=lambda s: (s["style"] != want_style, abs(s["weight"] - want_weight), s["weight"]))


def library_path(key: str, bold: bool = False, italic: bool = False) -> str | None:
    """A font library family's file for this style, downloaded first if needed (app/fontlib.py). None when the family
    isn't in the library or can't be downloaded (the caller uses the default font)."""
    import shutil
    from . import fontlib
    from .db import SessionLocal
    from .models import FontFamily
    with SessionLocal() as db:
        fam = db.get(FontFamily, key)
        if not fam or (fam.source == "upload" and fam.workspace_id != WORKSPACE.get()):
            return None
        st = pick_style(fam.styles, bold, italic)
        if not st:
            return None
        if fam.source == "upload":
            p = fontlib.library_dir() / "upload" / fam.dir / st["filename"]
            return str(p) if p.is_file() else None
        try:
            fontlib.install(db, fam, only=[st["filename"]])
        except (ValueError, OSError) as e:
            log.warning("font %s not available: %s", key, e)
            return None
        p = fontlib.library_dir() / "google" / fam.dir / st["filename"]
    if not p.is_file():
        return None
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", p.name)   # "Roboto[wdth,wght].ttf": brackets and commas upset FFmpeg's filter syntax
    if safe != p.name:
        q = p.parent / "safe" / safe
        if not q.is_file():
            q.parent.mkdir(exist_ok=True)
            shutil.copy(p, q)
        p = q
    return str(p)

