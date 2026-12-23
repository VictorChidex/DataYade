"""Turning titles, measured on real exports: a fixed angle about the title's own centre (kept in its place on the
frame) and angle keyframes, linear and eased."""
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import mediatools, renderer
from app.main import app
from app.timeline import TextSpec
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not here")
FF = mediatools.find_bin("ffmpeg")
W, H = 320, 180


@pytest.fixture(scope="module")
def ctx():
    with TestClient(app) as c:
        h = {"Authorization": f"Bearer {register(c, json={'email': 'rotation@x.com', 'password': 'correct-horse-1'}).json()['access_token']}"}
        w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
        yield c, h, w


def _export(ctx, clips, at):
    c, h, w = ctx
    tracks = [{"id": f"t{i}", "kind": "text", "clips": [cl]} for i, cl in enumerate(clips)]
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Rot"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    r = c.patch(url, json={"document": {"width": W, "height": H, "fps": 25, "tracks": tracks}, "base_revision": 1}, headers=h)
    assert r.status_code == 200, r.text
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 120
    while (j := c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json())["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    assert j["status"] == "done", j
    data = c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content
    return [subprocess.run([FF, "-v", "error", "-i", "pipe:0", "-ss", f"{s:.3f}", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           input=data, capture_output=True, check=True).stdout for s in at]


def _box(frame, lo=140):
    """Width, height and centre (x, y) of the bright pixels."""
    xs, ys = [], []
    for i in range(0, len(frame), 3):
        if frame[i] > lo and frame[i + 1] > lo and frame[i + 2] > lo:
            xs.append((i // 3) % W); ys.append((i // 3) // W)
    assert xs, "nothing drawn"
    return max(xs) - min(xs), max(ys) - min(ys), (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2


def _clip(cid, start, **text):
    return {"id": cid, "start": start, "duration": 1,
            "text": {"content": "HHHHHH", "size": 200, "position": "center", "box": False, **text}}


def test_angle_checks():
    with pytest.raises(ValidationError):
        TextSpec(content="x", rotate=200)
    with pytest.raises(ValidationError):
        TextSpec(content="x", spin=[{"t": 1, "angle": 0}, {"t": 0.5, "angle": 90}])
    assert not TextSpec(content="x").turning() and TextSpec(content="x", spin=[{"t": 0, "angle": 720}]).turning()
    sp = TextSpec(content="x", spin=[{"t": 0, "angle": 0, "ease": True}, {"t": 1, "angle": 90}, {"t": 2, "angle": 450}])
    e = renderer.angle_expr(sp)
    assert "*(3-2*" in e and e.count("if(lt(t,") == 2 and renderer.angle_expr(TextSpec(content="x", rotate=-30)) == "-30.000"


def test_fixed_angle_turns_about_the_titles_centre(ctx):
    f = _export(ctx, [_clip("A", 0), _clip("B", 1, rotate=90), _clip("C", 2, rotate=180, position="bottom"),
                      _clip("D", 3, position="bottom")], at=(0.5, 1.5, 2.5, 3.5))
    flat, upright, upside, bottom = (_box(x) for x in f)
    assert flat[0] > 3 * flat[1], flat                     # wide when flat
    assert upright[1] > 3 * upright[0], upright            # tall when turned a quarter
    assert abs(upright[1] - flat[0]) < 8 and abs(upright[2] - W / 2) < 4 and abs(upright[3] - H / 2) < 4
    # a half turn keeps the title where it was (the bottom), the same size
    assert abs(upside[3] - bottom[3]) < 4 and abs(upside[2] - bottom[2]) < 4 and abs(upside[0] - bottom[0]) < 6, (upside, bottom)


def test_angle_keyframes(ctx):
    spin = [{"t": 0.2, "angle": 0}, {"t": 0.6, "angle": 90}]
    f = _export(ctx, [{**_clip("S", 0, spin=spin), "duration": 1.2},
                      {**_clip("E", 1.2, spin=[{"t": 0, "angle": 0, "ease": True}, {"t": 0.8, "angle": 90}]), "duration": 0.8}],
                at=(0.1, 0.4, 0.9, 1.3))
    before, half, after, eased_early = (_box(x) for x in f)
    assert before[0] > 3 * before[1]                         # held at the first keyframe's angle
    assert abs(half[0] - half[1]) < 0.25 * max(half[:2]), half   # 45° halfway: as wide as tall
    assert after[1] > 3 * after[0]                           # held at the last
    # eased: 0.1 s into 0.8 s is u = 0.125, smoothstep 0.04 -> about 4°, still nearly flat (linear would be 11°)
    assert eased_early[0] > 3.5 * eased_early[1], eased_early
