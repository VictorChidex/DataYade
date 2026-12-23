"""Your own fonts: upload checks (TTF/OTF/WOFF, damaged files, restricted embedding), families built from styles, privacy
between workspaces, use in exports, deletion."""
import struct
import time
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import fonts, fontupload, mediatools
from app.config import settings
from app.main import app
from tests.signup import register

WIN = Path("C:/Windows/Fonts")
pytestmark = pytest.mark.skipif(not (WIN / "arial.ttf").is_file(), reason="needs the Arial files Windows ships")


def woff(sfnt: bytes) -> bytes:
    """Pack a TrueType file as WOFF 1.0 (zlib per table), as a font tool would."""
    num = struct.unpack(">H", sfnt[4:6])[0]
    recs, body = [], b""
    off = 44 + 20 * num
    for i in range(num):
        tag, chk, o, n = struct.unpack(">4sIII", sfnt[12 + 16 * i:28 + 16 * i])
        raw = sfnt[o:o + n]
        comp = zlib.compress(raw)
        comp = comp if len(comp) < n else raw
        recs.append(struct.pack(">4sIIII", tag, off + len(body), len(comp), n, chk))
        body += comp + b"\0" * (-len(comp) % 4)
    head = struct.pack(">4sIIHHIHHIIIII", b"wOFF", struct.unpack(">I", sfnt[:4])[0], 44 + 20 * num + len(body), num, 0,
                       len(sfnt), 1, 0, 0, 0, 0, 0, 0)
    return head + b"".join(recs) + body


def restricted(sfnt: bytes) -> bytes:
    """The same font with its OS/2 embedding setting changed to "restricted licence"."""
    num = struct.unpack(">H", sfnt[4:6])[0]
    for i in range(num):
        tag, _, o, _ = struct.unpack(">4sIII", sfnt[12 + 16 * i:28 + 16 * i])
        if tag == b"OS/2":
            return sfnt[:o + 8] + struct.pack(">H", 2) + sfnt[o + 10:]
    raise AssertionError("no OS/2 table")


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    old = settings.fonts_library_dir
    settings.fonts_library_dir = str(tmp_path_factory.mktemp("fonts"))
    with TestClient(app) as c:
        out = []
        for e in ("font-upload@x.com", "font-upload-other@x.com"):
            h = {"Authorization": f"Bearer {register(c, json={'email': e, 'password': 'correct-horse-1'}).json()['access_token']}"}
            out.append((h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]))
        yield c, out
    settings.fonts_library_dir = old


def _up(c, h, ws, data: bytes, name: str):
    return c.post(f"/api/v1/fonts/workspaces/{ws}/uploads", files={"file": (name, data, "font/ttf")}, headers=h)


def test_upload_builds_a_family_from_its_styles(ctx):
    c, [(h, ws), _] = ctx
    r = _up(c, h, ws, (WIN / "arial.ttf").read_bytes(), "arial.ttf")
    assert r.status_code == 201, r.text
    fam = r.json()
    assert fam["id"] == f"up-{ws[:8]}-arial" and fam["name"] == "Arial" and fam["license"] == "upload"
    assert [(s["weight"], s["style"]) for s in fam["styles"]] == [(400, "normal")]
    for f in ("arialbd.ttf", "ariali.ttf"):
        assert _up(c, h, ws, (WIN / f).read_bytes(), f).status_code == 201
    r = _up(c, h, ws, woff((WIN / "arialbi.ttf").read_bytes()), "arialbi.woff")          # WOFF is unpacked
    assert r.status_code == 201, r.text
    assert sorted((s["weight"], s["style"]) for s in r.json()["styles"]) == [(400, "italic"), (400, "normal"), (700, "italic"), (700, "normal")]
    assert len(_up(c, h, ws, (WIN / "arial.ttf").read_bytes(), "again.ttf").json()["styles"]) == 4   # same style: replaced
    listed = c.get(f"/api/v1/fonts/workspaces/{ws}/uploads", headers=h).json()
    assert [f["id"] for f in listed["fonts"]] == [fam["id"]] and listed["max_files"] == fontupload.MAX_FILES
    assert len(list((Path(settings.fonts_library_dir) / "upload" / ws / fam["id"]).iterdir())) == 4
    d = c.get(f"/api/v1/fonts/library/{fam['id']}", headers=h).json()
    assert "responsible" in d["license_note"]
    # the browser can load it for previews (an unguessable file name, no sign-in)
    f = c.get(fam["preview_file"])
    assert f.status_code == 200 and f.content == (WIN / "arial.ttf").read_bytes()


def test_bad_files_are_refused(ctx):
    c, [(h, ws), _] = ctx
    arial = (WIN / "arial.ttf").read_bytes()
    for data, words in ((restricted(arial), "licence"), (b"wOF2" + b"\0" * 100, "WOFF2"), (b"hello, not a font" * 20, "font"),
                        (arial[:2000], "outside"), (woff(arial)[:3000], "WOFF")):
        r = _up(c, h, ws, data, "x.ttf")
        assert r.status_code == 422 and words.lower() in r.json()["detail"].lower(), (words, r.text)
    viewer_ws = ctx[1][1][1]
    assert _up(c, h, viewer_ws, arial, "a.ttf").status_code == 404                           # not their workspace


def test_uploads_stay_in_their_workspace(ctx):
    c, [(h, ws), (h2, ws2)] = ctx
    fid = f"up-{ws[:8]}-arial"
    assert c.get(f"/api/v1/fonts/library/{fid}", headers=h2).status_code == 404
    assert c.put(f"/api/v1/fonts/favorites/{fid}", headers=h2).status_code == 404
    assert c.get(f"/api/v1/fonts/workspaces/{ws}/uploads", headers=h2).status_code == 404
    assert fid not in {f["id"] for f in c.get("/api/v1/fonts/library", params={"q": "arial", "limit": 200}, headers=h).json()["fonts"]}
    # exports draw it only for its own workspace; anyone else's export gets the default font
    tok = fonts.WORKSPACE.set(ws)
    assert fonts.path(fid, bold=True).endswith(".ttf")
    fonts.WORKSPACE.reset(tok)
    tok = fonts.WORKSPACE.set(ws2)
    assert fonts.path(fid) is None
    fonts.WORKSPACE.reset(tok)


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not here")
def test_export_with_an_uploaded_font(ctx):
    c, [(h, ws), _] = ctx
    doc = {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "t", "kind": "text", "clips": [
        {"id": "a", "start": 0, "duration": 1, "text": {"content": "Mine", "font": f"up-{ws[:8]}-arial", "bold": True}}]}]}
    p = c.post(f"/api/v1/workspaces/{ws}/projects", json={"name": "Own font"}, headers=h).json()
    url = f"/api/v1/workspaces/{ws}/projects/{p['id']}"
    assert c.patch(url, json={"document": doc, "base_revision": 1}, headers=h).status_code == 200
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 120
    while (j := c.get(f"/api/v1/workspaces/{ws}/jobs/{jid}", headers=h).json())["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    assert j["status"] == "done", j


def test_delete(ctx):
    c, [(h, ws), (h2, _)] = ctx
    fid = f"up-{ws[:8]}-arial"
    assert c.delete(f"/api/v1/fonts/workspaces/{ws}/uploads/{fid}", headers=h2).status_code == 404
    assert c.delete(f"/api/v1/fonts/workspaces/{ws}/uploads/{fid}", headers=h).status_code == 204
    assert c.get(f"/api/v1/fonts/workspaces/{ws}/uploads", headers=h).json()["fonts"] == []
    assert not (Path(settings.fonts_library_dir) / "upload" / ws / fid).exists()
