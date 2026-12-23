"""Text in different fonts: the list the editor gets, validation, and real exports drawn in each font."""
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app import fonts, mediatools
from app.main import app
from app.timeline import TextSpec
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available() or not fonts.available(), reason="FFmpeg or the system fonts not here")
FF = mediatools.find_bin("ffmpeg")


@pytest.fixture(scope="module")
def ctx():
    with TestClient(app) as c:
        r = register(c, json={"email": "fonts@x.com", "password": "correct-horse-1"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
        yield c, h, w


def test_font_list(ctx):
    c, h, w = ctx
    r = c.get(f"/api/v1/workspaces/{w}/fonts", headers=h).json()
    assert r["categories"] == ["Classic serif", "Modern sans", "Bold display", "Handwriting", "Typewriter"]
    keys = {f["key"]: f for f in r["fonts"]}
    assert {"times", "georgia", "arial", "impact", "segoescript", "courier"} <= set(keys)       # one of every kind, at least
    assert {f["category"] for f in r["fonts"]} == set(r["categories"])
    assert keys["georgia"]["css"] == '"Georgia", serif' and keys["georgia"]["bold"] and keys["georgia"]["bold_italic"]
    assert not keys["impact"]["bold"]                                                            # only one style: drawn as it is
    assert c.get(f"/api/v1/workspaces/{w}/fonts").status_code == 401


def test_styles_pick_the_right_file():
    assert fonts.path("georgia").lower().endswith("georgia.ttf")
    assert fonts.path("georgia", bold=True).lower().endswith("georgiab.ttf")
    assert fonts.path("georgia", italic=True).lower().endswith("georgiai.ttf")
    assert fonts.path("georgia", True, True).lower().endswith("georgiaz.ttf")
    assert fonts.path("impact", True, True).lower().endswith("impact.ttf")    # nearest style the family has
    assert fonts.path("nope") is None


def test_unknown_font_is_refused():
    TextSpec(content="Hi", font="times", bold=True, italic=True)
    for bad in ("nope", "../arial", "Times New Roman"):
        with pytest.raises(ValueError):
            TextSpec(content="Hi", font=bad)


def _frame(ctx, **style) -> bytes:
    """Export a 1 s black video with "Quality Hamburgefonstiv" drawn in this style; the middle frame as grey pixels."""
    c, h, w = ctx
    text = {"content": "Quality Hamburgefonstiv", "size": 120, "position": "center", "box": False, **style}
    doc = {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "t", "kind": "text", "clips": [
        {"id": "a", "start": 0, "duration": 1, "text": text}]}]}
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "F"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    assert c.patch(url, json={"document": doc, "base_revision": 1}, headers=h).status_code == 200, doc
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 120
    while (j := c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json())["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    assert j["status"] == "done", j
    data = c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content
    return subprocess.run([FF, "-v", "error", "-i", "pipe:0", "-ss", "0.5", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                          input=data, capture_output=True, check=True).stdout


def _ink(px: bytes) -> int:
    return sum(1 for v in px if v > 128)


def _diff(a: bytes, b: bytes) -> int:
    return sum(1 for x, y in zip(a, b) if abs(x - y) > 100)


def test_exports_are_drawn_in_the_chosen_font(ctx):
    default, times, courier, script = (_frame(ctx), _frame(ctx, font="times"), _frame(ctx, font="courier"), _frame(ctx, font="segoescript"))
    assert all(_ink(f) > 1500 for f in (default, times, courier, script))   # text was drawn in each
    for a, b in ((default, times), (times, courier), (courier, script), (default, script)):
        assert _diff(a, b) > 2000, "two different fonts drew the same pixels"


def test_bold_and_italic(ctx):
    reg, bold, italic = _frame(ctx, font="georgia"), _frame(ctx, font="georgia", bold=True), _frame(ctx, font="georgia", italic=True)
    assert _ink(bold) > _ink(reg) * 1.15        # thicker strokes
    assert _diff(reg, italic) > 2000            # slanted letters land elsewhere


def test_highlighted_captions_use_the_font(ctx):
    words = [[0, 0.3], [0.3, 0.6]]
    plain = _frame(ctx, content="Quality Hamburgefonstiv", highlight="#ffcc00", words=words)
    fancy = _frame(ctx, content="Quality Hamburgefonstiv", highlight="#ffcc00", words=words, font="courier", bold=True)
    assert _ink(plain) > 1500 and _ink(fancy) > 1500
    assert _diff(plain, fancy) > 2000


def test_library_styles_pick_the_nearest():
    st = [{"weight": 400, "style": "normal", "filename": "R"}, {"weight": 700, "style": "normal", "filename": "B"},
          {"weight": 400, "style": "italic", "filename": "I"}, {"weight": 300, "style": "normal", "filename": "L"}]
    assert fonts.pick_style(st, False, False)["filename"] == "R" and fonts.pick_style(st, True, False)["filename"] == "B"
    assert fonts.pick_style(st, False, True)["filename"] == "I" and fonts.pick_style(st, True, True)["filename"] == "I"
    assert fonts.pick_style(st[3:], True, False)["filename"] == "L" and fonts.pick_style([], True, True) is None
    TextSpec(content="Hi", font="gf-lobster")                        # a library family
    for bad in ("gf-", "gf-../x", "gf-Lobster"):
        with pytest.raises(ValueError):
            TextSpec(content="Hi", font=bad)
    assert fonts.path("gf-not-in-library") is None                    # drawn in the default font


def test_exports_use_a_library_font(ctx, monkeypatch, tmp_path):
    """A library family's file is downloaded the first time an export needs it, then drawn: here the "download" is
    Windows' Impact under a Google-style variable-font name (brackets and a comma, which FFmpeg's filter syntax trips on)."""
    from pathlib import Path
    from app import fontlib
    from app.config import settings
    from app.db import SessionLocal
    from app.models import FontFamily
    c = ctx[0]
    r = register(c, json={"email": "fonts-library@x.com", "password": "correct-horse-1"})   # its own exports allowance
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    ctx = (c, h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"])
    impact = Path(fonts.path("impact")).read_bytes()
    monkeypatch.setattr(settings, "fonts_library_dir", str(tmp_path))
    calls = []
    monkeypatch.setattr(fontlib, "_get", lambda url, timeout=30: calls.append(url) or impact)
    with SessionLocal() as db:
        if not db.get(FontFamily, "gf-testimpact"):
            db.add(FontFamily(id="gf-testimpact", source="google", name="Test Impact", license="OFL", dir="ofl/testimpact",
                              styles=[{"weight": 400, "style": "normal", "filename": "TestImpact[wdth,wght].ttf", "full_name": "x"}]))
            db.commit()
    lib, sys_impact, default = _frame(ctx, font="gf-testimpact"), _frame(ctx, font="impact"), _frame(ctx)
    assert len(calls) == 1 and calls[0].endswith("/ofl/testimpact/TestImpact%5Bwdth%2Cwght%5D.ttf")
    assert _ink(lib) > 1500 and _diff(lib, default) > 2000
    assert _diff(lib, sys_impact) < 200                               # the same letters as the font it really is
    _frame(ctx, font="gf-testimpact", bold=True)                      # no second download: the file is kept
    assert len(calls) == 1
