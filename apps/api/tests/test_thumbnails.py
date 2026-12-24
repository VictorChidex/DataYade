import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/t.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import pytest
from fastapi.testclient import TestClient

from app import mediatools, thumbnail
from app.main import app
from app.timeline import Clip, Timeline, Track
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")


def make_clip(path, color, secs):
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:r=25:d={secs}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)


def pixel(path, x_frac=0.5, y_frac=0.5):
    """Colour of one point of a JPEG (cropped to 1 px, so it is robust to compression)."""
    r = subprocess.run([FF, "-v", "error", "-i", str(path), "-vf", f"crop=4:4:(iw-4)*{x_frac}:(ih-4)*{y_frac},scale=1:1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def ctx(c):
    r = register(c, json={"email": "th@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    ids = {}
    for name, color in (("red", "red"), ("blue", "blue")):
        p = f"{_tmp}/{name}.mp4"
        make_clip(p, color, 2)
        ids[name] = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{name}.mp4", open(p, "rb"))}, headers=h).json()["id"]
    tl = Timeline(tracks=[Track(id="V1", kind="video", clips=[
        Clip(id="a", asset_id=ids["red"], start=0, duration=2), Clip(id="b", asset_id=ids["blue"], start=2, duration=2)])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "T"}, headers=h).json()
    up = c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    assert up.status_code == 200, up.text
    return h, w, pr["id"], ids


def thumb(c, ctx, tmp_path, **body):
    h, w, pid, _ = ctx
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json=body, headers=h)
    if r.status_code != 201:
        return r, None
    img = c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h)
    f = tmp_path / f"{r.json()['id']}.jpg"
    f.write_bytes(img.content)
    return r, f


def test_frame_at_each_moment(c, ctx, tmp_path):
    r, f = thumb(c, ctx, tmp_path, at=1.0)
    assert r.status_code == 201, r.text
    assert r.json()["width"] == 1280 and r.json()["height"] == 720
    assert f.read_bytes()[:3] == b"\xff\xd8\xff", "a JPEG"
    red = pixel(f)
    assert red[0] > 200 and red[2] < 60, f"expected red at 1s, got {red}"
    _, g = thumb(c, ctx, tmp_path, at=3.0)
    blue = pixel(g)
    assert blue[2] > 150 and blue[0] < 60, f"expected blue at 3s, got {blue}"
    # exactly at the cut: the second clip is on screen from 2.0 on
    _, e = thumb(c, ctx, tmp_path, at=2.0)
    assert pixel(e)[2] > 150
    # 1920x1080 preset, and an empty moment past the end is a black frame (not an error)
    r2, f2 = thumb(c, ctx, tmp_path, at=1.0, preset="1080p")
    assert r2.json()["width"] == 1920
    r3, f3 = thumb(c, ctx, tmp_path, at=30.0)
    assert r3.status_code == 201 and sum(pixel(f3)) < 40


def test_title_is_drawn_over_the_frame(c, ctx, tmp_path):
    if not mediatools.find_font():
        pytest.skip("no font")
    _, plain = thumb(c, ctx, tmp_path, at=1.0)
    r, titled = thumb(c, ctx, tmp_path, at=1.0, title="BIG NEWS")
    assert r.status_code == 201, r.text
    assert titled.read_bytes() != plain.read_bytes()
    # the title sits in a dark box near the bottom: the bottom strip is no longer pure red, the top still is
    assert pixel(titled, 0.5, 0.88) != pixel(plain, 0.5, 0.88)
    assert pixel(titled, 0.5, 0.05)[0] > 200


def test_same_request_twice_reuses_the_asset(c, ctx, tmp_path):
    a, _ = thumb(c, ctx, tmp_path, at=0.5)
    b, _ = thumb(c, ctx, tmp_path, at=0.5)
    assert a.json()["id"] == b.json()["id"]


def test_rejects_and_access(c, ctx, tmp_path):
    h, w, pid, _ = ctx
    url = f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail"
    assert c.post(url, json={"at": -1}, headers=h).status_code == 422
    assert c.post(url, json={"at": 1, "preset": "nope"}, headers=h).status_code == 422
    assert c.post(url, json={"at": 1, "title": "x" * 500}, headers=h).status_code == 422
    assert c.post(url, json={"at": 1}).status_code == 401
    other = register(c, json={"email": "th2@x.com", "password": "correct-horse-1"}).json()["access_token"]
    assert c.post(url, json={"at": 1}, headers={"Authorization": f"Bearer {other}"}).status_code in (403, 404)
    assert c.post(f"/api/v1/workspaces/{w}/projects/{'0' * 32}/thumbnail", json={"at": 1}, headers=h).status_code == 404


def test_window_keeps_trims_and_falls_back_for_keyframes():
    tl = Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id="x", start=5, duration=10, in_point=3, speed=2.0)])])
    w = thumbnail.window_timeline(tl, 7.0)
    c0 = w.tracks[0].clips[0]
    assert c0.start == 0 and abs(c0.in_point - (3 + 2 * 2.0)) < 1e-9, "2 s into the clip at 2x speed = 4 s further into the source"
    assert abs(c0.duration - thumbnail.SPAN) < 1e-9
    assert thumbnail.window_timeline(tl, 20.0).tracks[0].clips == [], "after the clip ends nothing is kept"
    rev = Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id="x", start=0, duration=4, reverse=True)])])
    assert thumbnail.window_timeline(rev, 1.0) is None, "reverse clips fall back to render-and-seek"


def test_a_clip_mid_transition_falls_back_to_render_and_seek():
    from app.timeline import TextSpec
    def one(**kw):
        return Timeline(tracks=[Track(id="T", kind="text", clips=[Clip(id="a", start=0, duration=4, text=TextSpec(content="HI", **kw.pop("text", {})), **kw)])])
    assert thumbnail.window_timeline(one(fade_in=1.6, in_style="wipe-right"), 0.8) is None, "half wiped in"
    assert thumbnail.window_timeline(one(fade_out=1, out_style="slide-left"), 3.5) is None, "half way out"
    assert thumbnail.window_timeline(one(text={"loop": "breathe"}), 2) is None, "a loop's phase depends on the clip's clock"
    assert thumbnail.window_timeline(one(text={"spin": [{"t": 0, "angle": 0}, {"t": 3, "angle": 90}]}), 2) is None
    assert thumbnail.window_timeline(one(fade_in=1.6, in_style="wipe-right"), 0.0) is not None, "starting right there: nothing to restart"
    settled = thumbnail.window_timeline(one(fade_in=1, fade_out=1), 2)
    assert settled is not None and settled.tracks[0].clips[0].fade_in == 0, "in place and not leaving yet: shifted as before"
    later = Timeline(tracks=[Track(id="T", kind="text", clips=[Clip(id="a", start=2.1, duration=2, fade_in=1, text=TextSpec(content="HI", loop="sway"))])])
    assert thumbnail.window_timeline(later, 2.0) is not None, "a clip that starts after the moment keeps its own clock"


def _project(c, ctx, name, tl):
    h, w, _, _ = ctx
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": name}, headers=h).json()
    up = c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    assert up.status_code == 200, up.text
    return pr["id"]


def test_trimmed_and_reversed_clips_show_the_right_frame(c, ctx, tmp_path):
    h, w, _, _ = ctx
    # one source that is red for 2 s and then blue for 2 s
    src = tmp_path / "rb.mp4"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=2", "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=25:d=2",
                    "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)], check=True)
    aid = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("rb.mp4", open(src, "rb"))}, headers=h).json()["id"]
    # trimmed: timeline 0..3 plays the source from 1 s, so timeline 0.5 s is source 1.5 s (red) and 1.5 s is source 2.5 s (blue)
    pid = _project(c, ctx, "trim", Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=aid, start=0, duration=3, in_point=1)])]))
    for at, want_blue in ((0.5, False), (1.5, True)):
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json={"at": at}, headers=h)
        f = tmp_path / f"trim{at}.jpg"
        f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
        px = pixel(f)
        assert (px[2] > 150 and px[0] < 60) if want_blue else (px[0] > 200 and px[2] < 60), (at, px)
    # reversed (takes the render-and-seek path): the source played backwards is blue first, then red
    pid = _project(c, ctx, "rev", Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=aid, start=0, duration=4, reverse=True)])]))
    for at, want_blue in ((0.7, True), (3.3, False)):
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json={"at": at}, headers=h)
        assert r.status_code == 201, r.text
        f = tmp_path / f"rev{at}.jpg"
        f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
        px = pixel(f)
        assert (px[2] > 150 and px[0] < 60) if want_blue else (px[0] > 200 and px[2] < 60), (at, px)


def test_default_size_follows_the_project_shape(c, ctx, tmp_path):
    h, w, pid, ids = ctx
    # a vertical 1080x1920 project gives a vertical thumbnail (720x1280), a square one a square (720x720), 720p-or-smaller stays as is
    for (cw, ch), want in (((1080, 1920), (720, 1280)), ((1080, 1080), (720, 720)), ((1280, 720), (1280, 720)), ((1080, 1350), (720, 900))):
        tl = Timeline(width=cw, height=ch, tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=ids["red"], start=0, duration=2)])])
        pr = _project(c, ctx, f"shape{cw}x{ch}", tl)
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pr}/thumbnail", json={"at": 1.0}, headers=h)
        assert r.status_code == 201, r.text
        assert (r.json()["width"], r.json()["height"]) == want, (cw, ch, r.json())


def test_title_and_subtitle_stack_without_overlapping():
    specs = thumbnail.title_specs("Big news", "Episode 12 out now", "bottom", "#ffcc00")
    assert [(s.content, s.size, s.color, s.position) for s in specs] == [("Big news", 120, "#ffcc00", "bottom"), ("Episode 12 out now", 64, "#ffcc00", "bottom")]
    for pos, base in (("top", 0.12), ("center", 0.5), ("bottom", 0.88)):
        t, s = thumbnail.title_specs("A", "B", pos)
        ty, sy = base + t.offset_y, base + s.offset_y
        # each line's box reaches about (size/1080) * 0.75 from its centre; they must not touch, and must stay on the picture
        assert ty + 120 / 1080 * 0.75 < sy - 64 / 1080 * 0.75, pos
        assert ty - 120 / 1080 * 0.75 > 0 and sy + 64 / 1080 * 0.75 < 1, pos
    one = thumbnail.title_specs("", "Only a subtitle", "center")
    assert len(one) == 1 and one[0].size == 120 and one[0].offset_y == 0, "a single line keeps the usual place and size"
    assert thumbnail.title_specs("  ", "") == []


def test_subtitle_and_position_are_drawn(c, ctx, tmp_path, monkeypatch):
    if not mediatools.find_font():
        pytest.skip("no font")
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)  # this module makes more than 20 thumbnails a minute
    _, plain = thumb(c, ctx, tmp_path, at=1.0)
    r, f = thumb(c, ctx, tmp_path, at=1.0, title="BIG NEWS", subtitle="Episode twelve is out now")
    assert r.status_code == 201, r.text
    assert pixel(f, 0.5, 0.78) != pixel(plain, 0.5, 0.78), "title moved up"
    assert pixel(f, 0.5, 0.91) != pixel(plain, 0.5, 0.91), "subtitle below it"
    assert pixel(f, 0.5, 0.05)[0] > 200 and pixel(f, 0.5, 0.5)[0] > 200, "the rest of the picture is untouched"
    r, top = thumb(c, ctx, tmp_path, at=1.0, title="BIG NEWS", subtitle="Episode twelve", position="top", color="#ffff00")
    assert r.status_code == 201, r.text
    assert pixel(top, 0.5, 0.12) != pixel(plain, 0.5, 0.12) and pixel(top, 0.5, 0.26) != pixel(plain, 0.5, 0.26)
    assert pixel(top, 0.5, 0.88)[0] > 200, "nothing at the bottom"
    h, w, pid, _ = ctx
    url = f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail"
    assert c.post(url, json={"at": 1, "position": "left"}, headers=h).status_code == 422
    assert c.post(url, json={"at": 1, "color": "red;drawbox"}, headers=h).status_code == 422
    assert c.post(url, json={"at": 1, "subtitle": "x" * 200}, headers=h).status_code == 422


def test_the_subtitle_can_have_its_own_colour(c, ctx, tmp_path, monkeypatch):
    """subtitle_color colours the subtitle only; empty keeps the title's colour, as before."""
    specs = thumbnail.title_specs("Big news", "Episode 12", "bottom", "#ffcc00", subtitle_color="#00e5ff")
    assert [s.color for s in specs] == ["#ffcc00", "#00e5ff"]
    assert [s.color for s in thumbnail.title_specs("Big news", "Episode 12", "bottom", "#ffcc00")] == ["#ffcc00", "#ffcc00"], "empty: the title's"
    assert thumbnail.title_specs("", "Only a subtitle", color="#ffcc00", subtitle_color="#00e5ff")[0].color == "#00e5ff", "a lone subtitle keeps its own"
    if not mediatools.find_font():
        pytest.skip("no font")
    import numpy as np
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)
    r, f = thumb(c, ctx, tmp_path, at=1.0, title="BIG NEWS", subtitle="EPISODE TWELVE", position="center", color="#ffff00", subtitle_color="#00ffff")
    assert r.status_code == 201, r.text
    raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    wd, ht = r.json()["width"], r.json()["height"]
    img = np.frombuffer(raw, np.uint8).reshape(ht, wd, 3).astype(int)
    yellow = (img[..., 0] > 200) & (img[..., 1] > 200) & (img[..., 2] < 90)
    cyan = (img[..., 0] < 90) & (img[..., 1] > 200) & (img[..., 2] > 200)
    ys, yc = np.nonzero(yellow)[0], np.nonzero(cyan)[0]
    print("yellow", len(ys), "cyan", len(yc))
    assert len(ys) > 300 and len(yc) > 150, "both colours are drawn"
    assert ys.mean() < yc.mean(), "the yellow title sits above the cyan subtitle"
    h, w, pid, _ = ctx
    assert c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json={"at": 1, "subtitle_color": "blue;x"}, headers=h).status_code == 422


def test_the_text_can_line_up_left_or_right(c, ctx, tmp_path, monkeypatch):
    """side=left puts both lines against the left side (left-aligned, 6% in), right against the right; the default is
    centred, as before. On a real thumbnail the text's dark box covers the left part of the picture only, or the right."""
    for side, ox in (("left", -0.44), ("right", 0.44), ("center", 0.0)):
        specs = thumbnail.title_specs("Big news", "Episode 12", "bottom", side=side)
        assert [(s.align, s.offset_x) for s in specs] == [(side, pytest.approx(ox))] * 2, side
    assert thumbnail.title_specs("Big news")[0].align == "center"
    if not mediatools.find_font():
        pytest.skip("no font")
    import numpy as np
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)

    def dark_columns(side):
        r, f = thumb(c, ctx, tmp_path, at=1.0, title="NEWS", position="center", side=side)
        assert r.status_code == 201, r.text
        wd, ht = r.json()["width"], r.json()["height"]
        raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        row = np.frombuffer(raw, np.uint8).reshape(ht, wd, 3)[ht // 2].astype(int)
        cols = np.nonzero(row.max(axis=1) < 140)[0]   # the box darkens the picture behind the text
        return cols.min() / wd, cols.max() / wd
    left, right, mid = dark_columns("left"), dark_columns("right"), dark_columns("center")
    print("text box spans", {"left": left, "right": right, "center": mid})
    assert 0.03 < left[0] < 0.09 and left[1] < 0.5, left
    assert 0.91 < right[1] < 0.97 and right[0] > 0.5, right
    assert mid[0] > 0.2 and mid[1] < 0.8 and abs((mid[0] + mid[1]) / 2 - 0.5) < 0.05, mid
    h, w, pid, _ = ctx
    assert c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json={"at": 1, "side": "middle"}, headers=h).status_code == 422


def test_the_text_can_have_an_outline_or_a_shadow_instead_of_a_box(c, ctx, tmp_path, monkeypatch):
    """look=outline and look=shadow drop the dark box: the picture around the letters keeps its colours, and the letters
    get a black edge (outline) or a dark soft spot beside them (shadow). The default keeps the box."""
    assert thumbnail.title_specs("A")[0].box is True
    o = thumbnail.title_specs("A", look="outline")[0]
    assert (o.box, o.outline, o.outline_color) == (False, 8, "#000000")
    sh = thumbnail.title_specs("A", look="shadow")[0]
    assert (sh.box, sh.shadow, sh.shadow_blur) == (False, 8, 6)
    if not mediatools.find_font():
        pytest.skip("no font")
    import numpy as np
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)

    def middle_band(look):
        r, f = thumb(c, ctx, tmp_path, at=1.0, title="NEWS" if look else "", position="center", look=look or "box")
        assert r.status_code == 201, r.text
        wd, ht = r.json()["width"], r.json()["height"]
        raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        img = np.frombuffer(raw, np.uint8).reshape(ht, wd, 3).astype(int)
        band = img[int(ht * 0.44):int(ht * 0.56), int(wd * 0.3):int(wd * 0.7)]
        return band
    plain = middle_band("")
    bands = {k: middle_band(k) for k in ("box", "outline", "shadow")}
    # share of near-black, share of near-white, share made much darker than the picture without text
    looks = {k: ((b.max(axis=2) < 60).mean(), (b.min(axis=2) > 200).mean(), ((plain - b).sum(axis=2) > 120).mean()) for k, b in bands.items()}
    print("near-black, near-white, darkened share of the text area", looks)
    # the box darkens the whole area (little pure black, as it is 55% see-through); the outline draws solid black edges
    assert looks["outline"][0] > looks["box"][0] + 0.03, looks
    assert looks["outline"][1] > 0.05 and looks["shadow"][1] > 0.05, "white letters in both"
    assert 0.04 < looks["shadow"][2] < looks["box"][2] - 0.3, "a dark soft shadow beside the letters, not a box over everything"
    h, w, pid, _ = ctx
    assert c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json={"at": 1, "look": "glow"}, headers=h).status_code == 422


def test_the_outline_or_shadow_can_be_any_colour(c, ctx, tmp_path, monkeypatch):
    """edge_color colours the outline or the shadow; the box look ignores it. On a real thumbnail (a red picture) a green
    outline puts strong green pixels around the white letters, where the black outline put none."""
    assert thumbnail.title_specs("A", look="outline", edge_color="#ff0000")[0].outline_color == "#ff0000"
    assert thumbnail.title_specs("A", look="shadow", edge_color="#0000ff")[0].shadow_color == "#0000ff"
    assert thumbnail.title_specs("A", look="box", edge_color="#ff0000")[0].box is True
    if not mediatools.find_font():
        pytest.skip("no font")
    import numpy as np
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)

    def greens(edge):
        r, f = thumb(c, ctx, tmp_path, at=1.0, title="NEWS", position="center", look="outline", edge_color=edge)
        assert r.status_code == 201, r.text
        wd, ht = r.json()["width"], r.json()["height"]
        raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        b = np.frombuffer(raw, np.uint8).reshape(ht, wd, 3).astype(int)[int(ht * 0.44):int(ht * 0.56), int(wd * 0.3):int(wd * 0.7)]
        return ((b[..., 1] > 200) & (b[..., 0] < 60) & (b[..., 2] < 60)).mean(), (b.max(axis=2) < 60).mean()
    black, green = greens("#000000"), greens("#00ff00")
    print("green share, black share: black outline", black, "green outline", green)
    assert black[0] < 0.005 and green[0] > 0.05 and green[1] < black[1] - 0.05, (black, green)
    h, w, pid, _ = ctx
    assert c.post(f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail", json={"at": 1, "edge_color": "red"}, headers=h).status_code == 422


def test_text_offset_moves_editor_text_too():
    from app.renderer import build_command
    from app.timeline import TextSpec
    tl = Timeline(tracks=[Track(id="T", kind="text", clips=[Clip(id="t", start=0, duration=1, text=TextSpec(content="hi", offset_y=-0.1))])])
    cmd, _ = build_command(tl, {}, "out.mp4", "libx264", [], "ffmpeg", "font.ttf", tempfile.mkdtemp(), None)
    graph = " ".join(cmd)
    for i, part in enumerate(cmd):  # long graphs are passed in a file
        if part in ("-/filter_complex", "-filter_complex_script"):
            graph += open(cmd[i + 1], encoding="utf-8").read()
    assert "y=(h*0.88+h*-0.1000)-text_h/2" in graph
    tl0 = Timeline(tracks=[Track(id="T", kind="text", clips=[Clip(id="t", start=0, duration=1, text=TextSpec(content="hi"))])])
    assert "y=h*0.88-text_h/2" in " ".join(build_command(tl0, {}, "out.mp4", "libx264", [], "ffmpeg", "font.ttf", tempfile.mkdtemp(), None)[0]), "no offset: unchanged"


def test_long_titles_wrap_and_shrink_to_fit():
    long = "How I rebuilt my entire home studio for under two hundred dollars in one weekend"
    t, s = thumbnail.title_specs(long, "Episode twelve of the build series, out now everywhere", "bottom")
    assert t.content.count("\n") in (1, 2) and t.size <= 120 and s.content.count("\n") <= 1
    avail = thumbnail.WIDTH * 1920 / 1080 * 1080
    for sp in (t, s):
        assert all(thumbnail.text_width(line) * sp.size <= avail for line in sp.content.split("\n"))
    assert t.offset_y + 0.88 - (t.content.count("\n") + 1) * t.size * 1.2 / 1080 / 2 > 0, "the block stays on the picture"
    v = thumbnail.title_specs("A really long vertical title that needs wrapping", "", "center", width=1080, height=1920)[0]
    assert v.content.count("\n") >= 1, "a narrow picture wraps sooner"
    huge = thumbnail.title_specs("word " * 60, "")[0]
    assert huge.content.count("\n") == 2 and huge.content.endswith("…") and huge.size == thumbnail.MIN_TITLE, "too long: smallest size, cut short"
    one_word = thumbnail.title_specs("Supercalifragilisticexpialidocious" * 2, "")[0]
    assert all(thumbnail.text_width(x) * one_word.size <= avail for x in one_word.content.split("\n")), "an over-long word is broken"
    assert thumbnail.title_specs("Short", "")[0].content == "Short" and thumbnail.title_specs("Short", "")[0].offset_y == 0


def test_a_long_title_is_drawn_on_several_lines_inside_the_picture(c, ctx, tmp_path, monkeypatch):
    if not mediatools.find_font():
        pytest.skip("no font")
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)
    _, plain = thumb(c, ctx, tmp_path, at=1.0)
    r, f = thumb(c, ctx, tmp_path, at=1.0, title="HOW I REBUILT MY ENTIRE HOME STUDIO FOR UNDER TWO HUNDRED DOLLARS IN A WEEKEND")
    assert r.status_code == 201, r.text
    for y in (0.6, 0.7, 0.8, 0.9):
        assert pixel(f, 0.02, y)[0] > 200 and pixel(f, 0.98, y)[0] > 200, f"nothing reaches the side edges at {y}"
    rows = [round(0.4 + i * 0.025, 3) for i in range(23)]
    changed = [y for y in rows if pixel(f, 0.5, y) != pixel(plain, 0.5, y)]
    one_line = 120 * 1.2 / 1080 + 0.06                        # a single title line with its box, at most
    assert changed and max(changed) - min(changed) > one_line, f"the title covers several lines: {changed}"


def test_multi_line_text_files_have_plain_line_breaks(tmp_path):
    from app.renderer import build_command
    from app.timeline import TextSpec
    tl = Timeline(tracks=[Track(id="T", kind="text", clips=[Clip(id="t", start=0, duration=1, text=TextSpec(content="one\ntwo"))])])
    cmd, _ = build_command(tl, {}, str(tmp_path / "o.mp4"), "libx264", [], font=mediatools.find_font() or "x.ttf", workdir=str(tmp_path))
    assert (tmp_path / "text0.txt").read_bytes() == b"one\ntwo", "a \\r would show as an empty line"
    graph = " ".join(cmd) + "".join(p.read_text() for p in tmp_path.glob("*.txt") if p.name != "text0.txt")
    assert "text_align=C" in graph, "lines are centred"


def test_titles_use_the_chosen_font_and_wrap_with_its_widths():
    from app import fonts
    if not fonts.path("arialblack") or not fonts.path("impact"):
        pytest.skip("fonts not installed")
    text = "How I rebuilt my entire home studio for under two hundred dollars"
    avail = thumbnail.WIDTH * 1920 / 1080 * 1080
    for key in ("arialblack", "impact"):
        t, s = thumbnail.title_specs(text, "Episode twelve", "bottom", font=key, bold=True)
        assert t.font == key and t.bold and s.font == key, "title and subtitle both in the font"
        width = thumbnail.font_width(fonts.path(key, True))
        assert all(width(line) * t.size <= avail for line in t.content.split("\n")), f"{key}: every line fits the picture"
    wide, narrow = thumbnail.font_width(fonts.path("arialblack")), thumbnail.font_width(fonts.path("impact"))
    assert wide("HOME STUDIO") > narrow("HOME STUDIO"), "measured, not guessed: Arial Black is wider than Impact"
    assert thumbnail.title_specs("Short", "")[0].font == "", "no font: the default"
    assert thumbnail.font_width(None) is thumbnail.text_width


def test_thumbnail_in_another_font(c, ctx, tmp_path, monkeypatch):
    from app import fonts, ratelimit
    if not mediatools.find_font() or not fonts.path("impact"):
        pytest.skip("no font")
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)
    _, plain = thumb(c, ctx, tmp_path, at=1.0, title="BIG NEWS")
    r, impact = thumb(c, ctx, tmp_path, at=1.0, title="BIG NEWS", font="impact", bold=True)
    assert r.status_code == 201, r.text
    assert impact.read_bytes() != plain.read_bytes(), "drawn in Impact"
    h, w, pid, _ = ctx
    url = f"/api/v1/workspaces/{w}/projects/{pid}/thumbnail"
    assert c.post(url, json={"at": 1, "title": "x", "font": "nosuchfont"}, headers=h).status_code == 422
    assert c.post(url, json={"at": 1, "title": "x", "font": "Impact;drawbox"}, headers=h).status_code == 422
