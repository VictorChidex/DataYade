"""Workspace intro and outro clips: chosen from the library, checked, and shown as none once deleted."""
import subprocess
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.signup import register
from tests.test_render import FF

PW = "correct-horse-battery-1"
_tmp = tempfile.mkdtemp()


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def user(c, email):
    h = {"Authorization": "Bearer " + register(c, json={"email": email, "password": PW}).json()["access_token"]}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def clip(c, h, w, name, secs, audio=False):
    p = f"{_tmp}/{name}"
    args = [FF, "-v", "error", "-y"]
    args += ["-f", "lavfi", "-i", f"sine=f=440:d={secs}", "-c:a", "libmp3lame"] if audio else ["-f", "lavfi", "-i", f"color=c=blue:s=64x36:r=10:d={secs}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    subprocess.run(args + [p], check=True)
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, open(p, "rb"))}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_choose_check_and_clear(c):
    h, w = user(c, "bk1@x.com")
    url = f"/api/v1/workspaces/{w}/bookends"
    assert c.get(url, headers=h).json() == {"intro": None, "outro": None, "max_seconds": 60}
    intro, outro = clip(c, h, w, "intro.mp4", 2), clip(c, h, w, "outro.mp3", 3, audio=True)
    r = c.put(url, json={"intro": intro, "outro": outro}, headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["intro"]["id"] == intro and b["intro"]["media_type"] == "video" and 1.9 < b["intro"]["duration"] < 2.2
    assert b["outro"]["media_type"] == "audio" and b["outro"]["has_audio"] is True
    assert c.get(url, headers=h).json() == b
    # too long, an image, another workspace's file
    long = clip(c, h, w, "long.mp4", 61)
    r = c.put(url, json={"intro": long}, headers=h)
    assert r.status_code == 422 and "60 seconds" in r.json()["detail"]
    png = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("logo.png", open(make_png(), "rb"))}, headers=h)
    assert png.status_code == 201, png.text
    assert c.put(url, json={"outro": png.json()["id"]}, headers=h).status_code == 422
    h2, w2 = user(c, "bk2@x.com")
    assert c.put(f"/api/v1/workspaces/{w2}/bookends", json={"intro": intro}, headers=h2).status_code == 422
    assert c.get(url, headers=h2).status_code in (403, 404)
    assert c.put(url, json={"intro": None}, headers=h2).status_code in (403, 404)
    # a deleted file shows as none; null clears
    assert c.delete(f"/api/v1/workspaces/{w}/assets/{outro}", headers=h).status_code in (200, 204)
    assert c.get(url, headers=h).json()["outro"] is None
    assert c.put(url, json={}, headers=h).json()["intro"] is None


def make_png():
    from tests.test_stage import PNG
    p = f"{_tmp}/logo.png"
    open(p, "wb").write(PNG)
    return p
