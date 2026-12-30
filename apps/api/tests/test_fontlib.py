"""The font library: METADATA.pb reading, classification, file checks, search and filters (also at 1,500 families),
favourites, recently used, and font files downloaded on first use. No network: downloads are replaced by a local file."""
import random
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import fontlib, fonttaxonomy
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import FontFamily, FontFavorite, FontUse
from tests.signup import register

LOBSTER = '''name: "Lobster"
designer: "Impallari Type"
license: "OFL"
category: "DISPLAY"
date_added: "2010-05-17"
fonts {
  name: "Lobster"
  style: "normal"
  weight: 400
  filename: "Lobster-Regular.ttf"
  post_script_name: "Lobster-Regular"
  full_name: "Lobster Regular"
  copyright: "Copyright 2010 The Lobster Project Authors (https://github.com/impallari/The-Lobster-Font), with Reserved Font Name \\"Lobster\\"."
}
subsets: "cyrillic"
subsets: "latin"
subsets: "menu"
axes {
  tag: "wght"
  min_value: 100.0
  max_value: 900.0
}
'''
WIN_FONT = Path(r"C:\Windows\Fonts\georgia.ttf")


def test_metadata_is_read():
    m = fontlib.parse_metadata(LOBSTER)
    assert m["name"] == ["Lobster"] and m["fonts"][0]["weight"] == [400] and m["subsets"] == ["cyrillic", "latin", "menu"]
    assert "Reserved Font Name \"Lobster\"" in m["fonts"][0]["copyright"][0]
    r = fontlib.family_record("lobster", "ofl", m, {"/Script/Informal": 80, "/Expressive/Fancy": 60})
    assert r["id"] == "gf-lobster" and r["license"] == "OFL" and r["commercial"] is True and r["variable"] is True
    assert r["subsets"] == ["cyrillic", "latin"] and r["styles"][0]["filename"] == "Lobster-Regular.ttf"
    assert {"display", "fancy", "cursive", "cyrillic", "variable-display"} <= set(r["classes"])
    with pytest.raises(ValueError):
        fontlib.parse_metadata('name: "x"\n}')


def test_taxonomy_covers_the_brief():
    t = fonttaxonomy.taxonomy()
    assert len(t) == 159 and len({c["key"] for c in t}) == 159      # 161 numbered entries; "Old English" and "Marker" merged
    assert {c["group"] for c in t} == set("ABCDEFGHIJK")
    effects = {c["key"] for c in t if c["kind"] == "effect"}
    assert {"neon", "chrome", "metallic", "glitch", "3d", "embossed"} <= effects   # treatments, not pretend fonts
    cls = lambda **k: set(fonttaxonomy.classify(**{"category": "", "tags": {}, "subsets": [], "name": "", **k}))  # noqa: E731
    assert {"blackletter", "gothic", "fraktur", "old-english"} <= cls(tags={"/Theme/Blackletter": 90})
    assert "condensed" in cls(name="Roboto Condensed") and "condensed" in cls(axes={"wdth": (75, 100)})
    assert "condensed" not in cls(name="Second")                                         # whole words only
    assert "multilingual" in cls(subsets=["latin", "cyrillic", "greek", "arabic"])
    assert "multilingual" not in cls(subsets=["latin", "latin-ext", "vietnamese"])
    assert "african" not in cls(subsets=["latin-ext"]) and "african" in cls(subsets=["ethiopic"])
    assert "variable-display" not in cls(category="DISPLAY") and "variable-display" in cls(category="DISPLAY", axes={"wght": (100, 900)})
    assert "nature" in cls(name="Rose Garden")                                           # umbrella class takes in floral


def test_font_files_are_checked():
    assert fontlib.validate(WIN_FONT.read_bytes()) == "ttf"
    data = WIN_FONT.read_bytes()
    for bad in (b"", b"not a font at all", data[:600], b"\x00\x01\x00\x00" + b"\xff" * 60, b"<html>" * 100):
        with pytest.raises(ValueError):
            fontlib.validate(bad)
    with pytest.raises(ValueError):
        fontlib._get("https://example.com/evil.ttf")                                       # only the approved source


def _rec(i: int, name: str, category: str, classes: list[str], **kw) -> dict:
    return {"id": f"gf-test{i}", "name": name, "designer": kw.get("designer", "Test Foundry"), "category": category,
            "classes": classes, "tags": kw.get("tags", {}), "subsets": kw.get("subsets", ["latin"]),
            "styles": kw.get("styles", [{"weight": 400, "style": "normal", "filename": f"Test{i}-Regular.ttf", "full_name": name}]),
            "axes": {}, "variable": kw.get("variable", False), "license": kw.get("license", "OFL"), "commercial": True,
            "attribution": f"Copyright {name} authors", "source_url": "https://github.com/google/fonts/tree/main/ofl/x",
            "dir": f"ofl/test{i}", "date_added": kw.get("date_added", "2020-01-01")}


@pytest.fixture(scope="module")
def lib():
    recs = [_rec(1, "Elegant Swirl", "HANDWRITING", ["handwritten", "cursive", "elegant-script", "wedding"], designer="Ana Script"),
            _rec(2, "Neo Orbit", "SANS_SERIF", ["sans-serif", "futuristic", "sci-fi", "space"], tags={"/Expressive/Futuristic": 90}, variable=True),
            _rec(3, "Old Press", "SERIF", ["serif", "vintage", "newspaper"], subsets=["latin", "cyrillic", "greek", "arabic"], date_added="2024-05-01"),
            _rec(4, "Fraktur Night", "DISPLAY", ["display", "blackletter", "gothic"])]
    recs[2]["classes"].append("multilingual")
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(FontFamily).filter(FontFamily.id.like("gf-test%")).delete(synchronize_session=False)
            db.commit()
            fontlib.store(db, recs)
        r = register(c, json={"email": "fontlib@x.com", "password": "correct-horse-1"})
        yield c, {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_search_and_filters(lib):
    c, h = lib
    get = lambda **p: c.get("/api/v1/fonts/library", params=p, headers=h).json()  # noqa: E731
    names = lambda r: {f["name"] for f in r["fonts"] if f["id"].startswith("gf-test")}  # noqa: E731
    assert names(get(q="elegant")) == {"Elegant Swirl"}
    assert names(get(q="ana script")) == {"Elegant Swirl"}                     # designer, every word must match
    assert names(get(q="futuristic")) == {"Neo Orbit"}                         # style tag
    assert names(get(cls="blackletter")) >= {"Fraktur Night"} and "Neo Orbit" not in names(get(cls="blackletter"))
    assert names(get(category="serif")) >= {"Old Press"} and "Neo Orbit" not in names(get(category="serif"))
    assert "Neo Orbit" in names(get(variable=True)) and "Old Press" not in names(get(variable=True))
    assert names(get(multilingual=True, q="press")) == {"Old Press"}
    assert get(sort="sideways").get("detail") and c.get("/api/v1/fonts/library", params={"cls": "nope"}, headers=h).status_code == 422
    f = get(q="old press")["fonts"][0]
    assert f["license_name"] == "SIL Open Font License 1.1" and f["commercial"] and f["attribution"].startswith("Copyright")
    assert f["preview_file"] == "/api/v1/fontfiles/gf-test3/Test3-Regular.ttf"
    alpha = [x["name"] for x in get(sort="alpha", q="test foundry")["fonts"]]
    assert alpha == sorted(alpha, key=str.lower)
    assert get(sort="added", q="test foundry")["fonts"][0]["name"] == "Old Press"
    assert c.get("/api/v1/fonts/library").status_code == 401


def test_taxonomy_counts(lib):
    c, h = lib
    t = c.get("/api/v1/fonts/taxonomy", headers=h).json()
    counts = {x["key"]: x["count"] for x in t["classes"]}
    assert counts["blackletter"] >= 1 and counts["elegant-script"] >= 1 and t["families"] >= 4
    assert next(x for x in t["classes"] if x["key"] == "neon")["kind"] == "effect"


def test_favourites_and_recently_used(lib):
    c, h = lib
    assert c.put("/api/v1/fonts/favorites/gf-test2", headers=h).status_code == 204
    assert c.put("/api/v1/fonts/favorites/gf-test2", headers=h).status_code == 204          # twice: still one
    assert c.put("/api/v1/fonts/favorites/gf-nope", headers=h).status_code == 404
    favs = c.get("/api/v1/fonts/library", params={"favorites": True}, headers=h).json()["fonts"]
    assert [f["id"] for f in favs] == ["gf-test2"] and favs[0]["favorite"]
    for _ in range(3):
        assert c.post("/api/v1/fonts/library/gf-test4/used", headers=h).status_code == 204
    c.post("/api/v1/fonts/library/gf-test1/used", headers=h)
    recent = [f["id"] for f in c.get("/api/v1/fonts/library", params={"sort": "recent"}, headers=h).json()["fonts"] if f["id"].startswith("gf-test")]
    assert recent[0] == "gf-test1" and recent[1] == "gf-test4"                              # most recent first
    popular = c.get("/api/v1/fonts/library", params={"q": "test foundry"}, headers=h).json()["fonts"]
    assert popular[0]["id"] == "gf-test4" and popular[0]["uses"] == 3                       # used most
    assert c.delete("/api/v1/fonts/favorites/gf-test2", headers=h).status_code == 204
    assert c.get("/api/v1/fonts/library", params={"favorites": True}, headers=h).json()["fonts"] == []


def test_font_file_downloaded_on_first_use(lib, monkeypatch, tmp_path):
    c, h = lib
    monkeypatch.setattr(settings, "fonts_library_dir", str(tmp_path))
    calls = []
    monkeypatch.setattr(fontlib, "_get", lambda url, timeout=30: calls.append(url) or WIN_FONT.read_bytes())
    r = c.get("/api/v1/fontfiles/gf-test1/Test1-Regular.ttf")
    assert r.status_code == 200 and r.content[:4] == b"\x00\x01\x00\x00" and r.headers["content-type"] == "font/ttf"
    assert "immutable" in r.headers["cache-control"]
    assert calls == ["https://raw.githubusercontent.com/google/fonts/main/ofl/test1/Test1-Regular.ttf"]
    assert c.get("/api/v1/fontfiles/gf-test1/Test1-Regular.ttf").status_code == 200 and len(calls) == 1   # kept: no second download
    with SessionLocal() as db:
        assert db.get(FontFamily, "gf-test1").installed_at is not None                     # its only style is on disk
    for bad in ("../../config.py", "Other.ttf", "Test1-Regular.ttf.exe"):
        assert c.get(f"/api/v1/fontfiles/gf-test1/{bad}").status_code == 404
    monkeypatch.setattr(fontlib, "_get", lambda url, timeout=30: b"<html>not a font</html>" * 20)
    assert c.get("/api/v1/fontfiles/gf-test2/Test2-Regular.ttf").status_code == 502        # a bad download isn't kept
    assert not (tmp_path / "google" / "ofl" / "test2" / "Test2-Regular.ttf").exists()


def test_search_stays_fast_with_1500_families(lib):
    c, h = lib
    words = ["Nova", "Script", "Serif", "Mono", "Display", "Grotesk", "Hand", "Sans", "Slab", "Pixel", "Deco", "Brush"]
    classes = [k.key for k in fonttaxonomy.CLASSES]
    rnd = random.Random(7)
    recs = [_rec(1000 + i, f"{rnd.choice(words)} {rnd.choice(words)} {i}", rnd.choice(["SERIF", "SANS_SERIF", "DISPLAY", "HANDWRITING", "MONOSPACE"]),
                 rnd.sample(classes, 6), subsets=rnd.sample(["latin", "cyrillic", "greek", "arabic", "japanese", "devanagari"], 3),
                 variable=rnd.random() < 0.3) for i in range(1500)]
    with SessionLocal() as db:
        fontlib.store(db, recs)
    try:
        timings = {}
        for name, params in {"all": {}, "word": {"q": "script"}, "two words": {"q": "nova serif"}, "class": {"cls": "blackletter"},
                             "filters": {"category": "display", "variable": True, "commercial": True},
                             "alpha": {"sort": "alpha"}, "page 10": {"offset": 480}}.items():
            t = time.perf_counter()
            r = c.get("/api/v1/fonts/library", params=params, headers=h)
            timings[name] = (time.perf_counter() - t) * 1000
            assert r.status_code == 200
        total = c.get("/api/v1/fonts/library", headers=h).json()["total"]
        assert total >= 1500
        print("\nsearch over", total, "families (ms):", {k: round(v) for k, v in timings.items()})
        assert max(timings.values()) < 1500, timings          # a laptop CPU, SQLite; typically well under 300 ms
    finally:
        with SessionLocal() as db:
            db.query(FontFamily).filter(FontFamily.id.in_([r["id"] for r in recs])).delete(synchronize_session=False)
            db.query(FontUse).filter(FontUse.family_id.like("gf-test%")).delete(synchronize_session=False)
            db.query(FontFavorite).filter(FontFavorite.family_id.like("gf-test%")).delete(synchronize_session=False)
            db.commit()


def test_reclassify_reads_the_cached_index(lib, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "fonts_library_dir", str(tmp_path))
    d = tmp_path / "google" / "ofl" / "test1"
    d.mkdir(parents=True)
    (d / "METADATA.pb").write_text(LOBSTER, encoding="utf-8")       # cached by sync(); the family's own file
    monkeypatch.setattr(fontlib, "_get", lambda *a, **k: pytest.fail("reclassify must not download"))
    with SessionLocal() as db:
        f = db.get(FontFamily, "gf-test1")
        f.classes, f.classes_text = [], "||"
        db.commit()
        assert fontlib.reclassify(db) >= 1
        db.refresh(f)
        assert "display" in f.classes and "|display|" in f.classes_text


def test_an_empty_font_list_is_downloaded_on_start(tmp_path, monkeypatch):
    """A new install had no font list until someone ran `python -m app.fontlib sync`, and the page said "No fonts match".
    Now the start downloads the list when it is empty (the index only, never font files)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db import Base
    eng = create_engine(f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}")
    Base.metadata.create_all(eng)
    fresh = sessionmaker(bind=eng)
    rec = fontlib.family_record("lobster", "ofl", fontlib.parse_metadata(LOBSTER), {})
    calls = []
    monkeypatch.setattr(fontlib, "fetch_index", lambda progress=None: calls.append(1) or [rec])
    monkeypatch.setattr(settings, "fonts_auto_index", False)
    assert fontlib.start_auto_index(fresh) is None and not calls            # switched off: nothing downloaded
    monkeypatch.setattr(settings, "fonts_auto_index", True)
    fontlib.start_auto_index(fresh).join(10)
    with fresh() as db:
        assert calls == [1] and fontlib.index_size(db) == 1 and not fontlib.INDEXING["running"]
    assert fontlib.start_auto_index(fresh) is None and calls == [1]          # already there: no second download

    def offline(progress=None):
        raise OSError("offline")
    monkeypatch.setattr(fontlib, "fetch_index", offline)
    eng2 = create_engine(f"sqlite:///{(tmp_path / 'offline.db').as_posix()}")
    Base.metadata.create_all(eng2)
    fontlib.start_auto_index(sessionmaker(bind=eng2)).join(10)
    assert fontlib.INDEXING == {"running": False, "error": "offline"}       # the page says so; the next start tries again
    fontlib.INDEXING.update(running=False, error="")


def test_the_search_reports_the_size_of_the_font_list(lib):
    c, h = lib
    r = c.get("/api/v1/fonts/library", params={"q": "no-such-font-anywhere"}, headers=h).json()
    assert r["total"] == 0 and r["indexed"] > 0 and r["indexing"] is False and r["index_error"] == ""


def test_typing_a_name_finds_that_family_first():
    from app.routers.fontlib import name_rank
    ranked = sorted(["Lisu Bosa", "Inter Tight", "Lobster Two", "Inter", "Interstate Sans"], key=lambda n: name_rank(n, "  inter "))
    assert ranked[:3] == ["Inter", "Inter Tight", "Interstate Sans"]
    assert name_rank("Lobster", "lobster") < name_rank("Lobster Two", "lobster") < name_rank("Lisu Bosa", "lobster")
    assert name_rank("Open Sans Condensed", "sans open") == 2
