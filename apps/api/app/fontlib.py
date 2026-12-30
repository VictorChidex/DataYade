"""The font library: Google Fonts' open-licence families, indexed locally, with each family's files downloaded only when
someone previews or uses it (approved by the owner on 2026-12-22: the index now, fonts on demand, never the whole library).

- `sync()` downloads the index: the list of families in github.com/google/fonts (ofl/, apache/, ufl/), every family's
  METADATA.pb (name, designer, licence, category, styles and their files, languages, variable axes, copyright) and the
  style tags (tags/all/families.csv), then classifies each family (app/fonttaxonomy.py) and stores it in font_families.
  About 2,000 small text files (8.5 MB); nothing else. Run: python -m app.fontlib sync
  After changing the classes: python -m app.fontlib reclassify (offline, from the cached files).
- `install(db, family)` downloads one family's font files into data/fonts/google/<dir>/, checks each is a real font file
  (validate()), and marks the family installed. Previews and exports call it when a family isn't installed yet.

Licences: OFL (SIL Open Font License 1.1) and Apache 2.0 allow commercial use, embedding in videos and images, and
redistribution; UFL (Ubuntu Font Licence 1.0) too. Each family keeps its licence, copyright line and source address.
"""
import csv
import io
import logging
import re
import struct
import sys
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .config import settings
from .fonttaxonomy import classify

log = logging.getLogger("dataYade.fontlib")

REPO = "google/fonts"
RAW = f"https://raw.githubusercontent.com/{REPO}/main"
API = f"https://api.github.com/repos/{REPO}"
LICENCE_DIRS = {"ofl": "OFL", "apache": "Apache-2.0", "ufl": "UFL"}
LICENCE_INFO = {   # what each licence allows (all three: free for commercial use; attribution kept with the files)
    "OFL": {"name": "SIL Open Font License 1.1", "url": "https://openfontlicense.org", "commercial": True,
            "note": "Free to use commercially, embed in videos and images, and redistribute; the font may not be sold on its own."},
    "Apache-2.0": {"name": "Apache License 2.0", "url": "https://www.apache.org/licenses/LICENSE-2.0", "commercial": True,
                   "note": "Free to use commercially; keep the licence and copyright notice when redistributing the font files."},
    "upload": {"name": "Uploaded by your workspace", "url": "", "commercial": False,
               "note": "A font you uploaded: you're responsible for having the right to use it in your videos and images."},
    "UFL": {"name": "Ubuntu Font Licence 1.0", "url": "https://ubuntu.com/legal/font-licence", "commercial": True,
            "note": "Free to use commercially and embed; modified versions must be renamed."},
}
MAX_FONT_BYTES = 25 * 1024 * 1024
UA = {"User-Agent": "DataYade-font-library"}   # generic: no personal details go to the font host
_install_lock = threading.Lock()


def library_dir() -> Path:
    return Path(settings.fonts_library_dir)


# ---------------------------------------------------------------- METADATA.pb (protobuf text format)
_TOKEN = re.compile(r'\s*(?:(#[^\n]*)|([A-Za-z_][A-Za-z0-9_]*)\s*:\s*("(?:[^"\\]|\\.)*"|[^\s{}]+)|([A-Za-z_][A-Za-z0-9_]*)\s*\{|(\}))')


def parse_metadata(text: str) -> dict:
    """A protobuf text-format message as nested dicts; every field is a list (fields can repeat)."""
    root: dict = {}
    stack = [root]
    pos = 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            if text[pos:].strip() == "":
                break
            raise ValueError(f"METADATA.pb: can't read near {text[pos:pos + 40]!r}")
        pos = m.end()
        comment, key, value, block, close = m.groups()
        if comment:
            continue
        if key:
            if value.startswith('"'):
                value = bytes(value[1:-1], "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
            elif re.fullmatch(r"-?\d+", value):
                value = int(value)
            elif re.fullmatch(r"-?\d*\.\d+(e-?\d+)?", value):
                value = float(value)
            stack[-1].setdefault(key, []).append(value)
        elif block:
            child: dict = {}
            stack[-1].setdefault(block, []).append(child)
            stack.append(child)
        elif close:
            if len(stack) == 1:
                raise ValueError("METADATA.pb: unbalanced }")
            stack.pop()
    return root


def _one(d: dict, k: str, default=""):
    v = d.get(k)
    return v[0] if v else default


def family_record(dirname: str, licence_dir: str, meta: dict, tags: dict[str, float]) -> dict:
    """One row of font_families from a METADATA.pb (parsed) and the family's style tags."""
    name = _one(meta, "name")
    styles = []
    for f in meta.get("fonts", []):
        styles.append({"weight": int(_one(f, "weight", 400)), "style": _one(f, "style", "normal"),
                       "filename": _one(f, "filename"), "full_name": _one(f, "full_name")})
    axes = {_one(a, "tag"): (float(_one(a, "min_value", 0)), float(_one(a, "max_value", 0))) for a in meta.get("axes", [])}
    subsets = [s for s in meta.get("subsets", []) if s != "menu"]
    categories = meta.get("category", []) or ["SANS_SERIF"]
    lic = LICENCE_DIRS.get(licence_dir, _one(meta, "license", "OFL"))
    copyright_ = next((_one(f, "copyright") for f in meta.get("fonts", []) if _one(f, "copyright")), "")
    classes = classify(category=categories[0], tags={k: int(v) for k, v in tags.items()}, subsets=subsets, name=name, axes=axes)
    for c in categories[1:]:   # a few families list two categories
        classes += [k for k in classify(category=c, tags={}, subsets=[], name="") if k not in classes]
    return {
        "id": f"gf-{dirname}", "source": "google", "name": name, "designer": _one(meta, "designer"),
        "category": categories[0], "classes": classes, "tags": {k: round(v) for k, v in tags.items()},
        "subsets": subsets, "styles": styles, "axes": {k: list(v) for k, v in axes.items()}, "variable": bool(axes),
        "license": lic, "commercial": LICENCE_INFO.get(lic, {}).get("commercial", False), "attribution": copyright_[:1000],
        "source_url": f"https://github.com/{REPO}/tree/main/{licence_dir}/{dirname}", "dir": f"{licence_dir}/{dirname}",
        "date_added": _one(meta, "date_added"), "primary_script": _one(meta, "primary_script"),
    }


# ---------------------------------------------------------------- font file checks
REQUIRED = {b"cmap", b"name"}
OUTLINES = {b"glyf", b"CFF ", b"CFF2"}


def validate(data: bytes) -> str:
    """'ttf', 'otf' or 'ttc' for a well-formed font file; raises ValueError otherwise. Checks the header, that every
    table sits inside the file, and that the tables every usable font needs are there. (WOFF/WOFF2 uploads are
    unpacked to TTF/OTF before this check: see the upload code.)"""
    if len(data) < 12:
        raise ValueError("Not a font file (too small)")
    if len(data) > MAX_FONT_BYTES:
        raise ValueError("Font file is too large (25 MB at most)")
    tag = data[:4]
    if tag == b"ttcf":
        n = struct.unpack(">I", data[8:12])[0]
        if not 0 < n <= 64 or len(data) < 12 + 4 * n:
            raise ValueError("Font collection header is damaged")
        for off in struct.unpack(f">{n}I", data[12:12 + 4 * n]):
            _check_sfnt(data, off)
        return "ttc"
    _check_sfnt(data, 0)
    return "otf" if tag == b"OTTO" else "ttf"


def _check_sfnt(data: bytes, base: int) -> None:
    if base + 12 > len(data) or data[base:base + 4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise ValueError("Not a TrueType or OpenType font")
    num = struct.unpack(">H", data[base + 4:base + 6])[0]
    if not 3 <= num <= 200 or base + 12 + 16 * num > len(data):
        raise ValueError("Font table directory is damaged")
    tables = set()
    for i in range(num):
        tag, _, off, length = struct.unpack(">4sIII", data[base + 12 + 16 * i:base + 28 + 16 * i])
        if off + length > len(data) or off < 12:
            raise ValueError(f"Font table {tag!r} lies outside the file")
        tables.add(tag)
    if not REQUIRED <= tables or not tables & OUTLINES:
        raise ValueError("Font is missing required tables (cmap, name and outlines)")


# ---------------------------------------------------------------- downloads
def _get(url: str, timeout: float = 30) -> bytes:
    if not url.startswith(("https://raw.githubusercontent.com/google/fonts/", "https://api.github.com/repos/google/fonts/")):
        raise ValueError("Only the approved font source can be downloaded from")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310  (fixed https host, checked above)
        data = r.read(MAX_FONT_BYTES + 1)
    if len(data) > MAX_FONT_BYTES:
        raise ValueError("Download too large")
    return data


def _family_dirs() -> list[tuple[str, str]]:
    """(licence dir, family dir) for every family in the repository: 4 GitHub API calls."""
    import json
    root = json.loads(_get(f"{API}/git/trees/main"))
    out = []
    for t in root["tree"]:
        if t["path"] in LICENCE_DIRS and t["type"] == "tree":
            sub = json.loads(_get(f"{API}/git/trees/{t['sha']}"))
            out += [(t["path"], e["path"]) for e in sub["tree"] if e["type"] == "tree"]
    return out


def _tags() -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for row in csv.reader(io.StringIO(_get(f"{RAW}/tags/all/families.csv").decode("utf-8"))):
        if len(row) >= 4 and row[2].startswith("/"):
            try:
                out.setdefault(row[0], {})[row[2]] = float(row[3])
            except ValueError:
                pass
    return out


def fetch_index(workers: int = 8, progress=None) -> list[dict]:
    """Download the whole index (no font files) and return one record per family."""
    dirs = _family_dirs()
    tags = _tags()
    cache = library_dir() / "google"
    done = [0]

    def one(item):
        lic, d = item
        try:
            text = _get(f"{RAW}/{lic}/{d}/METADATA.pb").decode("utf-8")
        except Exception as e:   # noqa: BLE001  a family without a readable METADATA.pb is skipped, not fatal
            log.warning("font index: %s/%s skipped (%s)", lic, d, e)
            return None
        (cache / lic / d).mkdir(parents=True, exist_ok=True)
        (cache / lic / d / "METADATA.pb").write_text(text, encoding="utf-8")
        try:
            meta = parse_metadata(text)
            rec = family_record(d, lic, meta, tags.get(_one(meta, "name"), {}))
        except ValueError as e:
            log.warning("font index: %s/%s unreadable (%s)", lic, d, e)
            return None
        done[0] += 1
        if progress and done[0] % 100 == 0:
            progress(done[0], len(dirs))
        return rec if rec["name"] and rec["styles"] else None

    with ThreadPoolExecutor(workers) as ex:
        return [r for r in ex.map(one, dirs) if r]


def store(db, records: list[dict]) -> tuple[int, int]:
    """Upsert the index. Families already installed stay installed. Returns (added, updated)."""
    from .models import FontFamily
    have = {f.id: f for f in db.query(FontFamily).filter(FontFamily.source == "google")}
    added = updated = 0
    for r in records:
        row = have.get(r["id"])
        search = " ".join([r["name"], r["designer"], r["category"], *r["classes"], *(t.split("/")[-1] for t in r["tags"]), *r["subsets"]]).lower()
        fields = dict(name=r["name"], designer=r["designer"], category=r["category"], classes=r["classes"], tags=r["tags"],
                      subsets=r["subsets"], styles=r["styles"], axes=r["axes"], variable=r["variable"], license=r["license"],
                      classes_text="|" + "|".join(r["classes"]) + "|",
                      commercial=r["commercial"], attribution=r["attribution"], source_url=r["source_url"], dir=r["dir"],
                      date_added=r["date_added"], search=search[:4000])
        if row:
            for k, v in fields.items():
                setattr(row, k, v)
            updated += 1
        else:
            db.add(FontFamily(id=r["id"], source="google", **fields))
            added += 1
    db.commit()
    return added, updated


def sync(db, progress=None) -> dict:
    records = fetch_index(progress=progress)
    added, updated = store(db, records)
    return {"families": len(records), "added": added, "updated": updated, "at": datetime.now(timezone.utc).isoformat()}


INDEXING = {"running": False, "error": ""}   # the start-up download of an empty index, shown on the font library page


def index_size(db) -> int:
    from sqlalchemy import func, select
    from .models import FontFamily
    return db.scalar(select(func.count()).select_from(FontFamily).where(FontFamily.source == "google")) or 0


def start_auto_index(session_factory=None) -> threading.Thread | None:
    """A new install has no font list until someone runs `python -m app.fontlib sync`, so the library page was empty.
    On start, when the list is empty (and DY_FONTS_AUTO_INDEX is on), download it in the background: the index only."""
    if not settings.fonts_auto_index:
        return None
    if session_factory is None:
        from .db import SessionLocal as session_factory
    with session_factory() as db:
        if index_size(db):
            return None

    def run():
        INDEXING.update(running=True, error="")
        try:
            with session_factory() as db:
                if not index_size(db):
                    log.info("font index: empty, downloading the list of families")
                    log.info("font index: %s", sync(db))
        except Exception as e:   # offline, rate-limited: the page says so and the next start tries again
            log.warning("font index: download failed (%s)", e)
            INDEXING["error"] = str(e)[:200] or type(e).__name__
        finally:
            INDEXING["running"] = False

    INDEXING["running"] = True
    t = threading.Thread(target=run, name="font-index", daemon=True)
    t.start()
    return t


def reclassify(db) -> int:
    """Classify every indexed family again from the METADATA.pb files cached by sync() and the tags already stored:
    for after app/fonttaxonomy.py changes. No downloads. Returns how many families were updated."""
    from .models import FontFamily
    n = 0
    for f in db.query(FontFamily).filter(FontFamily.source == "google"):
        meta_file = library_dir() / "google" / f.dir / "METADATA.pb"
        if not meta_file.is_file():
            continue
        lic, d = f.dir.split("/", 1)
        rec = family_record(d, lic, parse_metadata(meta_file.read_text(encoding="utf-8")), f.tags)
        f.classes, f.classes_text = rec["classes"], "|" + "|".join(rec["classes"]) + "|"
        n += 1
    db.commit()
    return n


def installed_files(fam) -> dict[str, Path]:
    """filename -> path of this family's files that are on disk."""
    d = library_dir() / "google" / fam.dir
    return {s["filename"]: d / s["filename"] for s in fam.styles if (d / s["filename"]).is_file()}


def install(db, fam, only: list[str] | None = None) -> list[str]:
    """Download (if needed) and check this family's font files; `only` limits it to some filenames (a preview needs
    just the regular one). Returns the filenames now on disk. Raises on a download or a bad file."""
    want = [s["filename"] for s in fam.styles if not only or s["filename"] in only]
    d = library_dir() / "google" / fam.dir
    with _install_lock:
        d.mkdir(parents=True, exist_ok=True)
        for name in want:
            p = d / name
            if p.is_file():
                continue
            if "/" in name or "\\" in name or name.startswith("."):
                raise ValueError("Bad file name in the index")
            data = _get(f"{RAW}/{fam.dir}/{urllib.request.quote(name)}", timeout=60)
            validate(data)
            tmp = p.with_suffix(p.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(p)
        have = installed_files(fam)
        if len(have) == len(fam.styles) and not fam.installed_at:
            fam.installed_at = datetime.now(timezone.utc)
            db.commit()
    return [n for n in want if n in have]


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    if argv[:1] not in (["sync"], ["reclassify"]):
        print("usage: python -m app.fontlib sync | reclassify")
        return 2
    from .db import SessionLocal
    with SessionLocal() as db:
        if argv[0] == "reclassify":
            print({"reclassified": reclassify(db)})
        else:
            print(sync(db, progress=lambda n, total: print(f"  {n}/{total} families read", flush=True)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
