"""Transitions and title animations measured on real exports: video clips sliding and zooming in and out, titles
fading, sliding, popping, typing on letter by letter and word by word."""
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from app.timeline import Timeline
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not here")
FF = mediatools.find_bin("ffmpeg")
W, H = 320, 180


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    d = tmp_path_factory.mktemp("tr")
    with TestClient(app) as c:
        h = {"Authorization": f"Bearer {register(c, json={'email': 'transitions@x.com', 'password': 'correct-horse-1'}).json()['access_token']}"}
        w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
        ids = {}
        for col in ("red", "blue"):
            p = d / f"{col}.mp4"
            subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={col}:s={W}x{H}:r=25:d=3", "-pix_fmt", "yuv420p", str(p)], check=True)
            ids[col] = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{col}.mp4", open(p, "rb"))}, headers=h).json()["id"]
        yield c, h, w, ids


def _export(ctx, tracks, at):
    c, h, w, _ = ctx
    doc = {"width": W, "height": H, "fps": 25, "tracks": tracks}
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Tr"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    r = c.patch(url, json={"document": doc, "base_revision": 1}, headers=h)
    assert r.status_code == 200, r.text
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 120
    while (j := c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json())["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    assert j["status"] == "done", j
    data = c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content
    return [subprocess.run([FF, "-v", "error", "-i", "pipe:0", "-ss", f"{s:.3f}", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           input=data, capture_output=True, check=True).stdout for s in at]


def _px(frame, x, y):
    i = (y * W + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


def _red_share(frame, y=H // 2):
    """Fraction of the row (left to right) that is red, and whether the red part is on the left."""
    reds = [x for x in range(W) if (lambda p: p[0] > 150 and p[2] < 100)(_px(frame, x, y))]
    return len(reds) / W, (sum(reds) / len(reds) if reds else -1)


def _video(ids, **clip):
    return [{"id": "b", "kind": "video", "clips": [{"id": "B", "asset_id": ids["blue"], "start": 0, "duration": 2}]},
            {"id": "r", "kind": "video", "clips": [{"id": "R", "asset_id": ids["red"], "start": 0, "duration": 2, **clip}]}]


def test_video_slides_in_and_out(ctx):
    ids = ctx[3]
    f = _export(ctx, _video(ids, fade_in=1, in_style="slide-left", fade_out=1, out_style="slide-up"), at=(0.2, 0.5, 1.0, 1.5))
    share02, mid02 = _red_share(f[0])
    share05, _ = _red_share(f[1])
    # coming in from the right, slowing down: (1-u)^3 of the width still to go
    assert abs(share02 - (1 - 0.512)) < 0.06 and mid02 > W / 2, share02   # the right side first
    assert abs(share05 - (1 - 0.125)) < 0.06, share05
    assert _red_share(f[2])[0] > 0.97                                        # fully in
    # leaving upwards: at 1.5 s (u = 0.5) it has moved up 12.5% of the height: blue shows at the bottom
    col = [_px(f[3], W // 2, y) for y in range(H)]
    blue_rows = [y for y, p in enumerate(col) if p[2] > 150 and p[0] < 100]
    assert blue_rows and min(blue_rows) > H * 0.8 and abs(len(blue_rows) / H - 0.125) < 0.06, len(blue_rows)


def test_video_zooms_in(ctx):
    ids = ctx[3]
    f0, f1 = _export(ctx, _video(ids, fade_in=1, in_style="zoom"), at=(0.12, 1.2))
    corner, centre = _px(f0, 3, 3), _px(f0, W // 2, H // 2)
    assert corner[2] > 150 and corner[0] < 100, corner                       # small at first: blue shows round it
    assert centre[0] > corner[0] + 60, centre                                # the red picture (40% faded in) in the middle
    assert _px(f1, 3, 3)[0] > 150                                            # full size once in


def test_typewriter_and_words_are_titles_only():
    base = {"width": W, "height": H, "tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": "a", "asset_id": "x", "start": 0, "duration": 1, "fade_in": 0.5, "in_style": "typewriter"}]}]}
    with pytest.raises(Exception):
        Timeline.model_validate(base)
    base["tracks"][0]["clips"][0]["in_style"] = "slide-up"
    Timeline.model_validate(base)


def _title(content, **clip):
    return [{"id": "t", "kind": "text", "clips": [{"id": "T", "start": 0, "duration": 2,
                                                  "text": {"content": content, "size": 200, "position": "center", "box": False}, **clip}]}]


def _white(frame, lo=140):
    """Bounding box (x0, x1, y0, y1) and count of the bright pixels."""
    xs, ys = [], []
    for i in range(0, len(frame), 3):
        if frame[i] > lo and frame[i + 1] > lo and frame[i + 2] > lo:
            xs.append((i // 3) % W); ys.append((i // 3) // W)
    return (min(xs), max(xs), min(ys), max(ys), len(xs)) if xs else (0, 0, 0, 0, 0)


def test_title_fades_and_slides_in(ctx):
    f = _export(ctx, _title("HI", fade_in=1, in_style="slide-up", fade_out=0.5, out_style="fade"), at=(0.5, 1.2, 1.9))
    early, settled, leaving = _white(f[0], lo=50), _white(f[1], lo=50), _white(f[2])
    assert settled[4] > 100
    # coming up from a quarter of the frame below, slowing down: (1-0.5)^3 of that still to go at 0.5 s, fading in
    assert abs((early[2] - settled[2]) - 0.125 * 0.25 * H) < 4, (early, settled)
    assert 0 < early[4] < settled[4]
    assert leaving[4] < settled[4] * 0.5, leaving                           # fading out at the end


def test_title_pops_in(ctx):
    f = _export(ctx, _title("POP", fade_in=1, in_style="zoom"), at=(0.2, 1.2))
    small, full = (_white(x) for x in f)
    assert full[4] > 100
    w_small, w_full = small[1] - small[0], full[1] - full[0]
    assert 0.75 * w_full < w_small < 0.95 * w_full, (w_small, w_full)       # 88% of its size at 0.2 s, growing
    assert abs((small[0] + small[1]) / 2 - (full[0] + full[1]) / 2) < 4      # about its own centre


def test_typewriter_types_letter_by_letter(ctx):
    f = _export(ctx, _title("HELLO", fade_in=1, in_style="typewriter"), at=(0.1, 0.5, 1.2))
    one, three, done = (_white(x) for x in f)
    assert done[4] > 100
    assert one[4] and abs(one[0] - done[0]) <= 2, (one, done)                # the first letter, where it ends up
    assert one[1] < done[0] + (done[1] - done[0]) * 0.3                      # only "H" at 0.1 s (1 of 5 letters)
    assert done[0] + (done[1] - done[0]) * 0.4 < three[1] < done[0] + (done[1] - done[0]) * 0.75, (three, done)   # "HEL" at 0.5 s


def test_words_appear_one_at_a_time(ctx):
    f = _export(ctx, _title("A BB\nCCC", fade_in=0.9, in_style="words"), at=(0.1, 0.45, 1.2))
    first, two, done = (_white(x) for x in f)
    assert first[4] and first[3] < (done[2] + done[3]) / 2                   # only "A" (first line) at first
    assert two[1] > first[1] + 5 and two[3] < (done[2] + done[3]) / 2        # then "BB", still nothing on line two
    assert done[3] > two[3] + 10                                            # "CCC" on the second line in the end
