"""Effects, crop/rotate, keyframes, reverse, freeze: verified by sampling real rendered pixels."""
import os
import subprocess
import tempfile
import time

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/f.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"

import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")
FP = mediatools.find_bin("ffprobe")
ENC = ["-c:v", "libx264", "-pix_fmt", "yuv420p"]


def lavfi(path, *inputs, graph=None, extra=None):
    args = [FF, "-v", "error", "-y"]
    for i in inputs:
        args += ["-f", "lavfi", "-i", i]
    if graph:
        args += ["-filter_complex", graph]
    subprocess.run(args + (extra or []) + ENC + [str(path)], check=True)


def px(path, t, x, y):
    r = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                        "-vf", f"crop=4:4:{x}:{y},scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return tuple(r.stdout[:3])


def edge_energy(path, t=0.5):
    r = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "scale=640:360",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True)
    d = r.stdout
    return sum(abs(d[i] - d[i + 1]) for i in range(len(d) - 1))


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def media(c):
    """Own workspace (the Free plan caps exports per month, so each test group gets fresh quota)."""
    out = {}
    lavfi(f"{_tmp}/halves.mp4", "color=c=red:s=320x360:r=25:d=3", "color=c=blue:s=320x360:r=25:d=3",
          graph="[0:v][1:v]hstack")
    lavfi(f"{_tmp}/seq.mp4", "color=c=red:s=640x360:r=25:d=1", "color=c=blue:s=640x360:r=25:d=1",
          graph="[0:v][1:v]concat=n=2:v=1:a=0")
    lavfi(f"{_tmp}/bars.mp4", "testsrc2=s=640x360:r=25:d=3")
    lavfi(f"{_tmp}/blue.mp4", "color=c=0x2255ff:s=640x360:r=25:d=3")
    lavfi(f"{_tmp}/red.mp4", "color=c=red:s=640x360:r=25:d=3")
    return {k: f"{_tmp}/{k}.mp4" for k in ("halves", "seq", "bars", "blue", "red")}


class Ws:
    def __init__(self, c, media, n):
        r = register(c, json={"email": f"fx{n}@x.com", "password": "correct-horse-1"})
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        self.c = c
        self.w = c.get("/api/v1/workspaces", headers=self.h).json()[0]["id"]
        self.ids = {}
        for k, p in media.items():
            up = c.post(f"/api/v1/workspaces/{self.w}/assets", files={"file": (k + ".mp4", open(p, "rb"))}, headers=self.h)
            assert up.status_code == 201, up.text
            self.ids[k] = up.json()["id"]
        self.n = 0

    def render(self, clips, dur=None, size=(640, 360), expect=200):
        self.n += 1
        tl = {"width": size[0], "height": size[1], "fps": 25, "tracks": [{"id": "V", "kind": "video", "clips": clips}]}
        pr = self.c.post(f"/api/v1/workspaces/{self.w}/projects", json={"name": f"p{self.n}"}, headers=self.h).json()
        url = f"/api/v1/workspaces/{self.w}/projects/{pr['id']}"
        r = self.c.patch(url, json={"document": tl, "base_revision": 1}, headers=self.h)
        if expect != 200:
            assert r.status_code == expect, r.text
            return None
        assert r.status_code == 200, r.text
        job = self.c.post(url + "/render", json={"hardware": False}, headers=self.h).json()
        end = time.time() + 120
        while time.time() < end:
            j = self.c.get(f"/api/v1/workspaces/{self.w}/jobs/{job['id']}", headers=self.h).json()
            if j["status"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.4)
        assert j["status"] == "done", j
        out = f"{_tmp}/out{self.n}.mp4"
        open(out, "wb").write(self.c.get(f"/api/v1/workspaces/{self.w}/assets/{j['result_asset_id']}/content",
                                          headers=self.h).content)
        return out


def clip(asset, **kw):
    return {"id": "c1", "asset_id": asset, "start": 0, "duration": 2, **kw}


def test_colour_grade_desaturates_and_brightens(c, media):
    ws = Ws(c, media, 1)
    base = ws.render([clip(ws.ids["blue"], muted=True)])
    r, g, b = px(base, 1, 320, 180)
    assert b > r + 80, "baseline is clearly blue"
    gray = ws.render([clip(ws.ids["blue"], muted=True, fx={"saturation": 0})])
    r, g, b = px(gray, 1, 320, 180)
    assert max(r, g, b) - min(r, g, b) < 12, f"saturation 0 must be grayscale, got {(r, g, b)}"
    bright = ws.render([clip(ws.ids["blue"], muted=True, fx={"saturation": 0, "brightness": 0.4})])
    assert sum(px(bright, 1, 320, 180)) > sum(px(gray, 1, 320, 180)) + 60


def test_blur_reduces_detail(c, media):
    ws = Ws(c, media, 2)
    sharp = edge_energy(ws.render([clip(ws.ids["bars"], muted=True)]))
    soft = edge_energy(ws.render([clip(ws.ids["bars"], muted=True, fx={"blur": 12})]))
    assert soft < sharp * 0.5, f"blur should cut edge energy (sharp={sharp}, blurred={soft})"


def test_crop_rotate_flip(c, media):
    ws = Ws(c, media, 3)
    plain = ws.render([clip(ws.ids["halves"], muted=True)])
    assert px(plain, 1, 250, 180)[0] > 200 and px(plain, 1, 390, 180)[2] > 200  # red | blue around centre
    flipped = ws.render([clip(ws.ids["halves"], muted=True, fx={"flip_h": True})])
    assert px(flipped, 1, 250, 180)[2] > 200 and px(flipped, 1, 390, 180)[0] > 200
    rot = ws.render([clip(ws.ids["halves"], muted=True, fx={"rotate": 180})])
    assert px(rot, 1, 250, 180)[2] > 200, "rotate 180 swaps left/right"
    left_only = ws.render([clip(ws.ids["halves"], muted=True, fx={"crop_x": 0, "crop_w": 0.5})])
    assert px(left_only, 1, 320, 180)[0] > 200 and px(left_only, 1, 400, 180)[2] < 60, "cropped to the red half only"


def test_keyframes_scale_position_opacity(c, media):
    ws = Ws(c, media, 4)
    small = ws.render([clip(ws.ids["red"], muted=True, keys=[{"t": 0, "scale": 0.5}, {"t": 2, "scale": 0.5}])])
    assert px(small, 1, 320, 180)[0] > 200 and max(px(small, 1, 20, 20)) < 40, "half-size: red centre, black corners"
    slide = ws.render([clip(ws.ids["red"], muted=True, keys=[{"t": 0, "scale": 0.5, "x": -0.25}, {"t": 2, "scale": 0.5, "x": 0.25}])])
    assert px(slide, 0.1, 100, 180)[0] > 200 and max(px(slide, 0.1, 540, 180)) < 40, "starts on the left"
    assert px(slide, 1.9, 540, 180)[0] > 200 and max(px(slide, 1.9, 100, 180)) < 60, "ends on the right"
    fade = ws.render([clip(ws.ids["red"], muted=True, keys=[{"t": 0, "opacity": 1}, {"t": 2, "opacity": 0}])])
    assert px(fade, 0.1, 320, 180)[0] > 200 and px(fade, 1.9, 320, 180)[0] < 60, "opacity keyframes fade to black"
    mid = px(fade, 1.0, 320, 180)[0]
    assert 70 < mid < 190, f"linear interpolation should be about half way, got {mid}"



def test_eased_keyframes_start_and_stop_slowly(c, media):
    ws = Ws(c, media, 40)
    keys = [{"t": 0, "opacity": 1}, {"t": 2, "opacity": 0}]
    lin = ws.render([clip(ws.ids["red"], muted=True, keys=keys)])
    ease = ws.render([clip(ws.ids["red"], muted=True, keys=[{**keys[0], "ease": True}, keys[1]])])
    r = lambda f, t: px(f, t, 320, 180)[0]
    # smoothstep: a quarter of the way in, an eased fade has done about 16% of its change, a linear one 25%
    assert r(ease, 0.5) > r(lin, 0.5) + 10, (r(ease, 0.5), r(lin, 0.5))
    assert r(ease, 1.5) < r(lin, 1.5) - 10, (r(ease, 1.5), r(lin, 1.5))
    assert abs(r(ease, 1.0) - r(lin, 1.0)) < 25, "both are half way at the midpoint"


def test_ease_expression_matches_smoothstep():
    from app.renderer import _interp
    e = _interp([(0, 0.0), (2, 1.0)], "t", [True, False])
    val = lambda t: eval(e.replace("if(", "_if(").replace("lte(", "_lte(").replace("lt(", "_lt("), {
        "_if": lambda c, a, b: a if c else b, "_lt": lambda a, b: a < b, "_lte": lambda a, b: a <= b, "t": t})
    for t in (0, 0.5, 1, 1.5, 2, 3):
        u = min(max(t / 2, 0), 1)
        assert abs(val(t) - u * u * (3 - 2 * u)) < 1e-4, t
    assert "3-2*" not in _interp([(0, 0.0), (2, 1.0)], "t"), "linear unless asked"


def test_every_curve_expression_matches_its_python_twin():
    from app.renderer import CURVES, _interp, curve_at
    env = {"_if": lambda c, a, b: a if c else b, "_lt": lambda a, b: a < b, "_lte": lambda a, b: a <= b, "pow": pow}
    for shape in CURVES:
        e = _interp([(0, 0.0), (2, 1.0)], "t", [shape, ""])
        for t in (0.3, 0.5, 1, 1.4, 1.9):
            got = eval(e.replace("if(", "_if(").replace("lte(", "_lte(").replace("lt(", "_lt("), env | {"t": t})
            assert abs(got - curve_at(shape, t / 2)) < 1e-4, (shape, t)
    assert curve_at("in", 0.5) == 0.125 and curve_at("out", 0.5) == 0.875
    assert max(curve_at("back", u / 100) for u in range(101)) == pytest.approx(1.1, abs=0.005), "back passes the target by about 10%"
    assert curve_at("back", 1) == pytest.approx(1) and curve_at("linear", 0.3) == 0.3


def test_curved_keyframes_speed_up_slow_down_and_overshoot(c, media):
    ws = Ws(c, media, 41)
    fade = lambda shape: ws.render([clip(ws.ids["red"], muted=True, keys=[{"t": 0, "opacity": 1, "curve": shape}, {"t": 2, "opacity": 0}])])  # noqa: E731
    r = lambda f, t: px(f, t, 320, 180)[0]  # noqa: E731
    slow_start, slow_end = fade("in"), fade("out")
    print("a quarter in: speed up", r(slow_start, 0.5), "slow down", r(slow_end, 0.5))
    assert r(slow_start, 0.5) > 230, "speed up: has hardly started a quarter of the way in (1.6% done)"
    assert r(slow_end, 0.5) < 140, "slow down: over half done a quarter of the way in (58%)"

    def left_edge(path, t):   # the first red column on the middle row
        raw = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "crop=640:2:0:180",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        return next(x for x in range(640) if raw[3 * x] > 128)
    back = ws.render([clip(ws.ids["red"], muted=True, keys=[{"t": 0, "scale": 0.5, "x": 0, "curve": "back"}, {"t": 2, "scale": 0.5, "x": 0.25}])])
    over, settled = left_edge(back, 1.4), left_edge(back, 1.95)
    print("left edge: overshoot", over, "settled", settled)
    assert settled == pytest.approx(320, abs=3), "ends where the keyframe says (a quarter of the width right of centre)"
    assert over > settled + 8, "on the way it goes past (about 8% further at 70%: 13 px)"


def test_overshoot_comes_in_three_sizes(c, media):
    from app.renderer import curve_at
    """back_small, back and back_big pass the target by about 5%, 10% and 20%, and all end on it. On a real export the
    picture's left edge at 70% of the move sits where the curve says (160 px + 160 px times the curve)."""
    for shape, peak in (("back_small", 1.05), ("back", 1.1), ("back_big", 1.2)):
        assert max(curve_at(shape, u / 1000) for u in range(1001)) == pytest.approx(peak, abs=0.003), shape
        assert curve_at(shape, 1) == pytest.approx(1) and curve_at(shape, 0) == pytest.approx(0)
    ws = Ws(c, media, 42)

    def left_edge(path, t):
        raw = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "crop=640:2:0:180",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        return next(x for x in range(640) if raw[3 * x] > 128)
    seen = {}
    for shape in ("back_small", "back_big"):
        f = ws.render([clip(ws.ids["red"], muted=True, keys=[{"t": 0, "scale": 0.5, "x": 0, "curve": shape}, {"t": 2, "scale": 0.5, "x": 0.25}])])
        seen[shape] = left_edge(f, 1.4)
        # frame at 1.4 s is the one shown from 1.4 to 1.433: u from 0.7 (the export's frame time)
        assert seen[shape] == pytest.approx(160 + 160 * curve_at(shape, 0.7), abs=4), (shape, seen[shape])
        assert left_edge(f, 1.95) == pytest.approx(320, abs=3), "ends on the keyframe"
    print("left edge at 70%", seen)
    assert seen["back_big"] > seen["back_small"] + 10
    ws.render([clip(ws.ids["red"], keys=[{"t": 0, "curve": "back_huge"}, {"t": 1}])], expect=422)


def test_reverse_and_freeze(c, media):
    ws = Ws(c, media, 5)
    fwd = ws.render([clip(ws.ids["seq"], muted=True)])
    assert px(fwd, 0.3, 320, 180)[0] > 200 and px(fwd, 1.7, 320, 180)[2] > 200
    rev = ws.render([clip(ws.ids["seq"], reverse=True, muted=True)])
    assert px(rev, 0.3, 320, 180)[2] > 200 and px(rev, 1.7, 320, 180)[0] > 200, "reverse plays blue then red"
    frozen = ws.render([clip(ws.ids["seq"], freeze=True, in_point=0.5, duration=2.0)])
    assert px(frozen, 0.2, 320, 180)[0] > 200 and px(frozen, 1.8, 320, 180)[0] > 200, "frame at 0.5s (red) is held"
    assert px(frozen, 1.8, 320, 180)[2] < 60


def test_validation(c, media):
    ws = Ws(c, media, 6)
    a = ws.ids["red"]
    ws.render([clip(a, keys=[{"t": 1}, {"t": 0.5}])], expect=422)          # not increasing
    ws.render([clip(a, keys=[{"t": 0}, {"t": 5}])], expect=422)            # beyond clip
    ws.render([clip(a, fx={"crop_x": 0.6, "crop_w": 0.6})], expect=422)    # crop exceeds frame
    ws.render([clip(a, fx={"blur": 999})], expect=422)
    ws.render([clip(a, duration=601, reverse=True)], expect=422)           # reverse too long (over 10 min of source)
    ws.render([clip(a, reverse=True, freeze=True)], expect=422)
    ws.render([clip(a, keys=[{"t": 0, "scale": 99}])], expect=422)


def test_command_line_stays_short_for_huge_timelines(tmp_path):
    """Windows caps command lines near 32k chars; the filtergraph must travel via a file."""
    from app.renderer import AssetRef, build_command
    from app.timeline import Clip, Fx, Keyframe, Timeline, Track
    clips = [Clip(id=f"c{i}", asset_id="x", start=i, duration=1, fx=Fx(blur=2, saturation=0.5),
                  keys=[Keyframe(t=0, scale=1), Keyframe(t=1, scale=1.2, opacity=0.5)]) for i in range(200)]
    tl = Timeline(tracks=[Track(id="V", kind="video", clips=clips)])
    cmd, _ = build_command(tl, {"x": AssetRef("/m.mp4", "video", False)}, "o.mp4", "libx264", [],
                           workdir=str(tmp_path), graph_flag="-/filter_complex")
    assert len(" ".join(cmd)) < 20000
    assert len((tmp_path / "graph.txt").read_text()) > 50000, "graph really was large"


def test_long_reverse_goes_through_pieces_on_disk(c, media, tmp_path):
    """14 s of source (over the 10 s that is reversed inside the export) in 7 colours of 2 s each, with a rising tone:
    played backwards the colours come in the opposite order and the tone falls; picture and sound stay in step."""
    from app import renderer
    cols = ["red", "green", "blue", "yellow", "white", "magenta", "cyan"]
    ins = [f"color=c={x}:s=320x180:r=25:d=2" for x in cols]
    src = tmp_path / "rainbow.mp4"
    args = [FF, "-v", "error", "-y"]
    for i in ins:
        args += ["-f", "lavfi", "-i", i]
    args += ["-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*(200*t+20*t*t))':s=48000:d=14"]
    args += ["-filter_complex", "".join(f"[{k}:v]" for k in range(7)) + "concat=n=7:v=1:a=0[v]", "-map", "[v]", "-map", "7:a",
             *ENC, "-c:a", "aac", str(src)]
    subprocess.run(args, check=True)
    ws = Ws(c, {"rainbow": str(src)}, 9)
    calls = []
    real = renderer.prepare_reversed
    import app.jobs as jobs_mod
    jobs_mod.prepare_reversed = lambda *a, **k: calls.append(1) or real(*a, **k)
    try:
        out = ws.render([clip(ws.ids["rainbow"], duration=13, in_point=0.5, reverse=True)], size=(320, 180))
    finally:
        jobs_mod.prepare_reversed = real
    assert calls
    # source 0.5..13.5 backwards: cyan first, then magenta, white, ... red last
    # (output time u shows source time 13.5 - u: the middle of each 2 s colour)
    want = {0.75: (0, 255, 255), 2.5: (255, 0, 255), 4.5: (255, 255, 255), 6.5: (255, 255, 0), 8.5: (0, 0, 255),
            10.5: (0, 128, 0), 12.5: (255, 0, 0)}
    for t, rgb in want.items():
        got = px(out, t, 160, 90)
        assert all(abs(g - w) < 70 for g, w in zip(got, rgb)), (t, got, rgb)
    r = subprocess.run([FF, "-v", "error", "-i", out, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True)
    import numpy as np
    x = np.frombuffer(r.stdout, dtype="<i2").astype(float)
    def pitch(t):   # strongest frequency in a short window
        seg = x[int(t * 8000):int(t * 8000) + 2048]
        return np.argmax(np.abs(np.fft.rfft(seg * np.hanning(len(seg))))) * 8000 / len(seg)
    # forward, the tone is 200 + 40*t Hz; backwards at output time u the source time is 13.5 - u
    for u in (1.0, 6.0, 11.0):
        assert abs(pitch(u) - (200 + 40 * (13.5 - u))) < 25, (u, pitch(u))
    r = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True, check=True)
    assert abs(float(r.stdout) - 13) < 0.15
