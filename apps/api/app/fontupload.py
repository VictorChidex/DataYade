"""Your own fonts: a workspace uploads TTF, OTF or WOFF files and uses them on titles like library fonts.

Every file is checked before it's kept:
- WOFF is unpacked to the TrueType/OpenType file inside it (zlib; sizes checked so a small file can't unpack to a huge one).
- The result must be a well-formed single font (fontlib.validate: header, table directory, cmap/name/outline tables).
- The font's own embedding setting (OS/2 fsType) must allow it: fonts marked "restricted licence embedding" are refused.
- The family name, weight and italic come from the font's own name, OS/2 and head tables.

Files are kept in data/fonts/upload/<workspace>/<family>/<sha256[:16]>.<ttf|otf>. A family's styles share one id,
"up-<workspace[:8]>-<family>", so bold and italic files of the same family make one font in the picker. WOFF2 needs a
Brotli decoder, which isn't installed: those files are refused with a note to convert them.
"""
import hashlib
import re
import struct
import zlib
from datetime import datetime, timezone

from . import fontlib

MAX_FILES = 40          # font files per workspace
WEIGHTS = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold",
           800: "ExtraBold", 900: "Black"}


def unwoff(data: bytes) -> bytes:
    """The TrueType/OpenType file inside a WOFF 1.0 file."""
    if len(data) < 44:
        raise ValueError("WOFF file is damaged (too small)")
    _, flavor, _, num, _, total = struct.unpack(">4sIIHHI", data[:20])
    if not 1 <= num <= 200 or total > fontlib.MAX_FONT_BYTES or 44 + 20 * num > len(data):
        raise ValueError("WOFF file is damaged (table directory)")
    tables = []
    for i in range(num):
        tag, off, comp, orig, chk = struct.unpack(">4sIIII", data[44 + 20 * i:64 + 20 * i])
        if off + comp > len(data) or comp > orig or orig > fontlib.MAX_FONT_BYTES:
            raise ValueError("WOFF file is damaged (a table lies outside the file)")
        raw = data[off:off + comp]
        if comp < orig:
            d = zlib.decompressobj()
            raw = d.decompress(raw, orig + 1)
            if len(raw) != orig:
                raise ValueError("WOFF file is damaged (a table doesn't unpack to its size)")
        tables.append((tag, chk, raw))
    tables.sort(key=lambda t: t[0])
    es = max(k for k in range(0, 8) if 2 ** k <= num)
    sr = 2 ** es * 16
    out = bytearray(struct.pack(">IHHHH", flavor, num, sr, es, num * 16 - sr))
    off = 12 + 16 * num
    body = bytearray()
    for tag, chk, raw in tables:
        out += struct.pack(">4sIII", tag, chk, off + len(body), len(raw))
        body += raw + b"\0" * (-len(raw) % 4)
    if len(out) + len(body) > fontlib.MAX_FONT_BYTES:
        raise ValueError("Font file is too large (25 MB at most)")
    return bytes(out + body)


def _tables(data: bytes) -> dict[bytes, bytes]:
    num = struct.unpack(">H", data[4:6])[0]
    out = {}
    for i in range(num):
        tag, _, off, length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
        out[tag] = data[off:off + length]
    return out


def _names(t: bytes) -> dict[int, str]:
    """nameID -> text, preferring Windows English (UTF-16), then Mac Roman."""
    if len(t) < 6:
        return {}
    _, count, base = struct.unpack(">HHH", t[:6])
    found: dict[int, tuple[int, str]] = {}
    for i in range(min(count, 2000)):
        rec = t[6 + 12 * i:18 + 12 * i]
        if len(rec) < 12:
            break
        plat, enc, lang, nid, length, off = struct.unpack(">HHHHHH", rec)
        raw = t[base + off:base + off + length]
        if plat == 3 and enc in (0, 1, 10):
            rank, text = (0 if lang == 0x409 else 1), raw.decode("utf-16-be", "replace")
        elif plat == 1 and enc == 0:
            rank, text = 2, raw.decode("latin-1")
        else:
            continue
        if nid not in found or rank < found[nid][0]:
            found[nid] = (rank, text.strip())
    return {k: v for k, (_, v) in found.items()}


def info(data: bytes) -> dict:
    """Family name, style name, weight (100-900), italic, and whether the font's embedding setting allows using it."""
    t = _tables(data)
    names = _names(t.get(b"name", b""))
    family = names.get(16) or names.get(1) or ""
    sub = names.get(17) or names.get(2) or ""
    weight, italic, fs_type = 400, "italic" in sub.lower() or "oblique" in sub.lower(), 0
    os2 = t.get(b"OS/2", b"")
    if len(os2) >= 64:
        weight = struct.unpack(">H", os2[4:6])[0]
        fs_type = struct.unpack(">H", os2[8:10])[0]
        italic = italic or bool(struct.unpack(">H", os2[62:64])[0] & 1)
    elif len(t.get(b"head", b"")) >= 46:
        mac = struct.unpack(">H", t[b"head"][44:46])[0]
        weight, italic = (700 if mac & 1 else 400), italic or bool(mac & 2)
    weight = min(900, max(100, round((weight or 400) / 100) * 100))
    return {"family": re.sub(r"\s+", " ", family)[:100], "style": sub[:60], "full_name": (names.get(4) or f"{family} {sub}")[:160],
            "weight": weight, "italic": italic, "restricted": (fs_type & 0x000F) == 0x0002}


def family_id(workspace_id: str, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:26].strip("-") or "font"
    return f"up-{workspace_id[:8]}-{slug}"


def check(data: bytes) -> tuple[bytes, str, dict]:
    """(font bytes, 'ttf' or 'otf', info) for an uploaded file; raises ValueError with a message for the person."""
    if data[:4] == b"wOF2":
        raise ValueError("WOFF2 files can't be read here yet: convert the font to TTF or OTF and upload that")
    if data[:4] == b"wOFF":
        data = unwoff(data)
    kind = fontlib.validate(data)
    if kind == "ttc":
        raise ValueError("That's a font collection: upload the single font files (TTF or OTF) instead")
    meta = info(data)
    if not meta["family"]:
        raise ValueError("The font has no family name")
    if meta["restricted"]:
        raise ValueError("This font's licence setting doesn't allow it to be embedded or used in other files")
    return data, kind, meta


def store(db, workspace_id: str, user_id: str, data: bytes, filename: str):
    """Check the file and add it to the workspace's fonts (a new family, or a style of one it has). Returns the family."""
    from .models import FontFamily
    from sqlalchemy import select
    data, kind, meta = check(data)
    fams = list(db.scalars(select(FontFamily).where(FontFamily.source == "upload", FontFamily.workspace_id == workspace_id)))
    if sum(len(f.styles) for f in fams) >= MAX_FILES:
        raise ValueError(f"A workspace can keep up to {MAX_FILES} uploaded font files: delete some first")
    fid = family_id(workspace_id, meta["family"])
    fam = next((f for f in fams if f.id == fid), None) or db.get(FontFamily, fid)
    if fam and fam.workspace_id != workspace_id:
        raise ValueError("That font name is taken: rename the font file's family")
    digest = hashlib.sha256(data).hexdigest()
    name = f"{digest[:16]}.{kind}"   # unguessable: the file address is served without sign-in, for the browser's previews
    d = fontlib.library_dir() / "upload" / workspace_id / fid
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    style = {"weight": meta["weight"], "style": "italic" if meta["italic"] else "normal", "filename": name, "full_name": meta["full_name"]}
    now = datetime.now(timezone.utc)
    if not fam:
        fam = FontFamily(id=fid, source="upload", workspace_id=workspace_id, name=meta["family"], designer="", category="",
                         classes=[], classes_text="", tags={}, subsets=[], styles=[], axes={}, variable=False, license="upload",
                         commercial=False, attribution=f"Uploaded as {filename[:120]}", source_url="", dir=f"{workspace_id}/{fid}",
                         date_added=now.strftime("%Y-%m-%d"), search=meta["family"].lower(), installed_at=now)
        db.add(fam)
    old = [s for s in fam.styles if (s["weight"], s["style"]) == (style["weight"], style["style"])]
    for s in old:   # a new file for the same style replaces the old one
        if s["filename"] != name:
            (d / s["filename"]).unlink(missing_ok=True)
    fam.styles = sorted([s for s in fam.styles if s not in old] + [style], key=lambda s: (s["style"], s["weight"]))
    db.commit()
    return fam


def delete(db, fam) -> None:
    import shutil
    shutil.rmtree(fontlib.library_dir() / "upload" / fam.dir, ignore_errors=True)
    db.delete(fam)
    db.commit()
