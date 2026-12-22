import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/k.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import mediatools
from app.main import app
from app.timeline import Clip, Fx, Timeline, Track
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")


def pixel(path, x, y):
    r = subprocess.run([FF, "-v", "error", "-i", str(path), "-vf", f"crop=4:4:{x}:{y},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return tuple(r.stdout[:3])


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def ctx(c, tmp_path_factory):
    d = tmp_path_factory.mktemp("k")
    r = register(c, json={"email": "k@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    ids = {}
    # a red backdrop, and a "green screen" shot: green everywhere with a white square in the middle and a slightly different green strip
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "red.mp4")], check=True)
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x00ff00:s=640x360:r=25:d=2", "-vf",
                    "drawbox=x=220:y=110:w=200:h=140:color=white:t=fill,drawbox=x=0:y=300:w=640:h=60:color=0x10e010:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", str(d / "green.mp4")], check=True)
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=720x720:r=25:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "redsq.mp4")], check=True)
    # a pale subject with a green cast from the screen behind it
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x00ff00:s=640x360:r=25:d=2", "-vf", "drawbox=x=220:y=110:w=200:h=140:color=0xc8f0c8:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", str(d / "spill.mp4")], check=True)
    for n in ("red", "redsq", "green", "spill"):
        ids[n] = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{n}.mp4", open(d / f"{n}.mp4", "rb"))}, headers=h).json()["id"]
    return h, w, ids, d


def still(c, ctx, fx, name="p", at=1.0, fg="green"):
    h, w, ids, d = ctx
    tl = Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="bg", asset_id=ids["red"], start=0, duration=2)]),
                          Track(id="V2", kind="video", clips=[Clip(id="fg", asset_id=ids[fg], start=0, duration=2, fx=fx)])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": name}, headers=h).json()
    up = c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    assert up.status_code == 200, up.text
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": at, "preset": "720p"}, headers=h)
    assert r.status_code == 201, r.text
    f = d / f"{name}.jpg"
    f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
    return f


def test_key_removes_green_and_keeps_subject(c, ctx):
    off = still(c, ctx, None, "off")
    assert pixel(off, 20, 20)[1] > 200 and pixel(off, 20, 20)[0] < 60, "without the key the green backdrop covers the red"
    on = still(c, ctx, Fx(key_color="#00ff00"), "on")
    corner = pixel(on, 20, 20)
    assert corner[0] > 200 and corner[1] < 60 and corner[2] < 60, f"green is keyed out so the red backdrop shows: {corner}"
    centre = pixel(on, 640, 360)
    assert min(centre) > 200, f"the white subject stays: {centre}"


def test_similarity_controls_how_much_goes(c, ctx):
    # the bottom strip is a slightly different green: a tight key leaves it, a wide one removes it
    tight = pixel(still(c, ctx, Fx(key_color="#00ff00", key_similarity=0.02, key_blend=0.0), "tight"), 20, 660)
    wide = pixel(still(c, ctx, Fx(key_color="#00ff00", key_similarity=0.3), "wide"), 20, 660)
    assert tight[1] > 150 and tight[0] < 80, f"tight key keeps the off-green strip: {tight}"
    assert wide[0] > 200 and wide[1] < 80, f"wide key removes it: {wide}"


def test_other_key_colour_leaves_green_alone(c, ctx):
    blue_key = pixel(still(c, ctx, Fx(key_color="#0000ff"), "bluekey"), 20, 20)
    assert blue_key[1] > 200 and blue_key[0] < 60, "keying blue does not remove a green screen"


def test_keyed_clip_letterbox_is_transparent(c, ctx):
    # a square canvas pads the 16:9 clip (the square backdrop fills it); the padding must not turn into an opaque black frame over the backdrop
    h, w, ids, d = ctx
    tl = Timeline(width=1080, height=1080, tracks=[Track(id="V1", kind="video", clips=[Clip(id="bg", asset_id=ids["redsq"], start=0, duration=2)]),
        Track(id="V2", kind="video", clips=[Clip(id="fg", asset_id=ids["green"], start=0, duration=2, fx=Fx(key_color="#00ff00"))])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "sq"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": 1.0, "preset": "square-1080"}, headers=h)
    assert r.status_code == 201, r.text
    f = d / "sq.jpg"
    f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
    top = pixel(f, 540, 10)  # in the letterbox band above the 16:9 picture
    assert top[0] > 200 and top[1] < 60, f"backdrop shows through the padding: {top}"


def test_despill_removes_the_green_cast(c, ctx):
    plain = pixel(still(c, ctx, Fx(key_color="#00ff00"), "spill0", fg="spill"), 640, 360)
    clean = pixel(still(c, ctx, Fx(key_color="#00ff00", key_despill=1), "spill1", fg="spill"), 640, 360)
    assert plain[1] - (plain[0] + plain[2]) / 2 > 25, f"without despill the subject is tinted green: {plain}"
    assert abs(clean[1] - (clean[0] + clean[2]) / 2) < 10, f"despill brings green down to the other channels: {clean}"
    assert min(clean) > 150, f"the subject stays: {clean}"
    corner = pixel(still(c, ctx, Fx(key_color="#00ff00", key_despill=1), "spill2", fg="spill"), 20, 20)
    assert corner[0] > 200 and corner[1] < 60, f"the backdrop still shows through: {corner}"


def test_validation():
    with pytest.raises(ValidationError):
        Fx(key_color="green")
    with pytest.raises(ValidationError):
        Fx(key_color="#00ff00'; drawtext=")
    with pytest.raises(ValidationError):
        Fx(key_color="#00ff00", key_similarity=0)
    with pytest.raises(ValidationError):
        Fx(key_color="#00ff00", key_despill=1.5)
    assert Fx().key_color == "" and Fx(key_color="#00FF00").key_color == "#00FF00"
