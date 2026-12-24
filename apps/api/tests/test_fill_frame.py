import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/f.db"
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
    r = subprocess.run([FF, "-v", "error", "-i", str(path), "-vf", f"crop=4:4:{x}:{y},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    return tuple(r.stdout[:3])


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def ctx(c, tmp_path_factory):
    d = tmp_path_factory.mktemp("ff")
    r = register(c, json={"email": "ff@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    # 1280x720 landscape: left third red, middle third green, right third blue
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=427x720:r=25:d=2", "-f", "lavfi", "-i", "color=c=0x00ff00:s=426x720:r=25:d=2",
                    "-f", "lavfi", "-i", "color=c=blue:s=427x720:r=25:d=2", "-filter_complex", "[0][1][2]hstack=inputs=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "10", str(d / "land.mp4")], check=True)
    aid = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("land.mp4", open(d / "land.mp4", "rb"))}, headers=h).json()["id"]
    return h, w, aid, d


def still(c, ctx, fx, size=(1080, 1920), name="s"):
    h, w, aid, d = ctx
    tl = Timeline(width=size[0], height=size[1], tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=aid, start=0, duration=2, fx=fx)])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": name}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    # thumbnail presets are fixed sizes, so render the still through the preset that matches the canvas
    preset = {(1080, 1920): "vertical-1080", (1080, 1080): "square-1080", (1920, 1080): "1080p"}[size]
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": 1.0, "preset": preset}, headers=h)
    assert r.status_code == 201, r.text
    f = d / f"{name}.jpg"
    f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
    return f, r.json()


def test_contain_letterboxes_and_cover_fills_vertical(c, ctx):
    f, info = still(c, ctx, None, name="contain")
    assert (info["width"], info["height"]) == (1080, 1920)
    assert sum(pixel(f, 540, 100)) < 40 and sum(pixel(f, 540, 1800)) < 40, "contain: black bars above and below the picture"
    f2, _ = still(c, ctx, Fx(fit="cover"), name="cover")
    assert sum(pixel(f2, 540, 100)) > 150 and sum(pixel(f2, 540, 1800)) > 150, "cover: no bars, picture reaches the top and bottom edges"
    mid = pixel(f2, 540, 960)
    assert mid[1] > 200 and mid[0] < 60 and mid[2] < 60, f"centred focus keeps the green middle third: {mid}"


def test_focus_picks_which_part_stays(c, ctx):
    left, _ = still(c, ctx, Fx(fit="cover", focus_x=0.0), name="fl")
    right, _ = still(c, ctx, Fx(fit="cover", focus_x=1.0), name="fr")
    a, b = pixel(left, 540, 960), pixel(right, 540, 960)
    assert a[0] > 200 and a[1] < 60 and a[2] < 60, f"focus left shows the red part: {a}"
    assert b[2] > 200 and b[0] < 60 and b[1] < 60, f"focus right shows the blue part: {b}"


def test_cover_on_a_square_canvas_and_matching_shape(c, ctx):
    sq, _ = still(c, ctx, Fx(fit="cover"), size=(1080, 1080), name="sq")
    assert sum(pixel(sq, 540, 20)) > 150 and sum(pixel(sq, 540, 1050)) > 150, "square: filled top and bottom"
    wide, _ = still(c, ctx, Fx(fit="cover", focus_x=0.0), size=(1920, 1080), name="same")
    assert pixel(wide, 100, 540)[0] > 200 and pixel(wide, 1800, 540)[2] > 200, "same shape as the source: nothing is cropped, focus changes nothing"


def test_cover_combines_with_other_effects(c, ctx):
    f, _ = still(c, ctx, Fx(fit="cover", flip_h=True), name="flip")
    mid = pixel(f, 540, 960)
    assert mid[1] > 200, f"a flip is symmetric about the centre, so the middle third is still green: {mid}"
    g, _ = still(c, ctx, Fx(fit="cover", focus_x=0.0, flip_h=True), name="flipleft")
    assert pixel(g, 540, 960)[2] > 200, "flip happens before the crop, so focus-left now lands on the (flipped) blue side"


def test_validation_and_defaults():
    assert Fx().fit == "contain" and Fx().focus_x == 0.5
    with pytest.raises(ValidationError):
        Fx(fit="stretch")
    with pytest.raises(ValidationError):
        Fx(fit="cover", focus_x=1.5)


def test_blur_keeps_the_whole_picture_over_a_blurred_copy(c, ctx):
    f, info = still(c, ctx, Fx(fit="blur"), name="blur")
    assert (info["width"], info["height"]) == (1080, 1920)
    # the bars above and below are filled (not black) with the enlarged, blurred picture: the middle third of the source is green
    top, bottom = pixel(f, 540, 100), pixel(f, 540, 1820)
    for px in (top, bottom):
        assert px[1] > 120 and px[1] > px[0] and px[1] > px[2], f"bars are filled with the blurred picture's colours (green in the middle): {px}"
    # the sharp picture sits in the middle and is complete: red left, green middle, blue right (nothing cropped, unlike fill)
    row = 960
    assert pixel(f, 60, row)[0] > 200 and pixel(f, 60, row)[2] < 60
    assert pixel(f, 540, row)[1] > 200 and pixel(f, 540, row)[0] < 60
    assert pixel(f, 1020, row)[2] > 200 and pixel(f, 1020, row)[0] < 60
    # the blur is a soft copy: far fewer sharp transitions than the real picture would have
    plain, _ = still(c, ctx, None, name="plain-for-blur")
    assert sum(pixel(plain, 540, 100)) < 40 and sum(top) > 150, "same place was black without the blur option"


def test_blur_on_a_matching_shape_changes_nothing_visible(c, ctx):
    f, _ = still(c, ctx, Fx(fit="blur"), size=(1920, 1080), name="blur-same")
    assert pixel(f, 100, 540)[0] > 200 and pixel(f, 960, 540)[1] > 200 and pixel(f, 1800, 540)[2] > 200
    assert pixel(f, 960, 5)[1] > 200, "the picture reaches the top edge: the blurred copy is fully hidden behind it"


def test_blur_with_animation_and_fades_still_renders(c, ctx):
    from app.timeline import Keyframe
    h, w, aid, d = ctx
    clip = Clip(id="a", asset_id=aid, start=0, duration=2, fx=Fx(fit="blur"), fade_in=0.5,
                keys=[Keyframe(t=0, scale=1.0), Keyframe(t=2, scale=1.3)])
    tl = Timeline(width=1080, height=1920, tracks=[Track(id="V1", kind="video", clips=[clip])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "blur-anim"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": 1.5}, headers=h)
    assert r.status_code == 201, r.text


def test_backdrop_blur_strength_is_adjustable(c, ctx):
    """bg_blur sets how far the backdrop's colours run together. On a square canvas the backdrop shows the red/green
    edge at about x=220 (above the picture, which starts at y=236): the more blur, the more red reaches x=260."""
    reds = {}
    for b in (0, 40, 100):
        f, _ = still(c, ctx, Fx(fit="blur", bg_blur=b), size=(1080, 1080), name=f"bgblur{b}")
        reds[b] = pixel(f, 260, 100)[0]
        assert pixel(f, 540, 540)[1] > 200, "the sharp picture in the middle is unchanged"
    print("red past the backdrop's edge", reds)
    assert reds[0] < 30 and reds[0] + 15 < reds[40] < reds[100] - 15, reds


def test_backdrop_darkness_scales_its_colours(c, ctx):
    """bg_dim darkens only the backdrop: half darkness halves the green above the picture, and the picture keeps its own."""
    g = {}
    for d in (0.0, 0.5):
        f, _ = still(c, ctx, Fx(fit="blur", bg_dim=d), name=f"bgdim{d}")
        g[d] = pixel(f, 540, 100)[1]
        assert pixel(f, 540, 960)[1] > 200, "the picture itself isn't darkened"
    print("backdrop green", g)
    assert g[0.0] > 150 and abs(g[0.5] - g[0.0] / 2) < 20, g


def test_backdrop_tint_mixes_in_a_colour(c, ctx):
    """bg_tint lays a colour over the backdrop only: a 50% blue tint over the green backdrop gives about half green and
    half blue, and the picture keeps its own colours. No colour (or 0 strength) changes nothing."""
    from app.renderer import backdrop_tint
    assert backdrop_tint("#0000ff", 0.5) == "lutrgb=r=val*0.500+0.00:g=val*0.500+0.00:b=val*0.500+127.50,"
    base, _ = still(c, ctx, Fx(fit="blur"), name="bgtint-none")
    f, _ = still(c, ctx, Fx(fit="blur", bg_tint="#0000ff", bg_tint_amount=0.5), name="bgtint-blue")
    g0, px = pixel(base, 540, 100), pixel(f, 540, 100)
    print("backdrop before", g0, "with a 50% blue tint", px)
    assert abs(px[1] - g0[1] / 2) < 20 and abs(px[2] - (g0[2] / 2 + 127)) < 20, (g0, px)
    assert pixel(f, 540, 960)[1] > 200 and pixel(f, 540, 960)[2] < 60, "the picture itself isn't tinted"
    z, _ = still(c, ctx, Fx(fit="blur", bg_tint="#0000ff", bg_tint_amount=0), name="bgtint-zero")
    assert abs(pixel(z, 540, 100)[1] - g0[1]) < 6, "0 strength: unchanged"
    import pytest
    with pytest.raises(Exception):
        Fx(fit="blur", bg_tint="blue;drawbox")


def test_the_focus_can_pan_across_the_clip(c, ctx, monkeypatch):
    """focus_x_end moves the kept part at a steady speed: from the red left third at the start to the blue right third at
    the end. A thumbnail half-way (1.0 s of 2) sees the middle; one at 0.1 s sees mostly red, at 1.9 s mostly blue.
    Without an end point nothing moves, and the crop expression stays a plain number."""
    from app import ratelimit
    from app.renderer import cover_focus
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)   # this module makes more than 20 thumbnails a minute
    assert cover_focus(Fx(fit="cover", focus_x=0.2), 2) == ("0.2000", "0.5000")
    assert cover_focus(Fx(fit="cover", focus_x=0.0, focus_x_end=1.0), 2)[0] == "(0.0000+(1.0000)*clip(t/2.0000,0,1))"
    h, w, aid, d = ctx
    tl = Timeline(width=1080, height=1920, tracks=[Track(id="V1", kind="video", clips=[
        Clip(id="a", asset_id=aid, start=0, duration=2, fx=Fx(fit="cover", focus_x=0.0, focus_x_end=1.0))])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "pan"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    seen = {}
    for at in (0.1, 1.0, 1.9):
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": at, "preset": "vertical-1080"}, headers=h)
        assert r.status_code == 201, r.text
        f = d / f"pan{at}.jpg"
        f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
        seen[at] = pixel(f, 540, 960)
    print("middle of the frame as it pans", seen)
    assert seen[0.1][0] > 200 and seen[0.1][2] < 60, "near the start: the red left part"
    assert seen[1.0][1] > 200 and seen[1.0][0] < 60 and seen[1.0][2] < 60, "half-way: the green middle"
    assert seen[1.9][2] > 200 and seen[1.9][0] < 60, "near the end: the blue right part"
    with pytest.raises(ValidationError):
        Fx(fit="cover", focus_x_end=1.5)


def test_the_pan_can_start_and_stop_smoothly(c, ctx, monkeypatch):
    """focus_ease uses the smooth curve: 30% of the way through the clip the steady pan is 30% across, the eased one only
    21.6%, so the red/green edge of the picture sits further right in the eased frame."""
    from app import ratelimit
    from app.renderer import CURVES, cover_focus
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)
    assert CURVES["smooth"].format(u="clip(t/2.0000,0,1)") in cover_focus(Fx(fit="cover", focus_x=0, focus_x_end=1, focus_ease=True), 2)[0]
    h, w, aid, d = ctx
    seen = {}
    for ease in (False, True):
        tl = Timeline(width=1080, height=1920, tracks=[Track(id="V1", kind="video", clips=[
            Clip(id="a", asset_id=aid, start=0, duration=2, fx=Fx(fit="cover", focus_x=0.0, focus_x_end=1.0, focus_ease=ease))])])
        pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": f"ease{ease}"}, headers=h).json()
        c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": 0.6, "preset": "vertical-1080"}, headers=h)
        assert r.status_code == 201, r.text
        f = d / f"ease{ease}.jpg"
        f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
        # where the red/green edge is: the frame is 1080 wide and shows a 1080-wide window of the 3413-wide scaled picture
        row = [pixel(f, x, 960) for x in range(0, 1080, 20)]
        seen[ease] = next((x * 20 for x, p in enumerate(row) if p[1] > 128), 1080)
    print("red/green edge at 0.6 s: steady", seen[False], "eased", seen[True])
    # steady: 30% across (offset 0.3*2333=700, edge at 1138-700=438); eased: 21.6% (offset 504, edge at 634)
    assert abs(seen[False] - 438) < 40 and abs(seen[True] - 634) < 40, seen


def test_a_thumbnail_can_zoom_in_on_part_of_the_frame(c, ctx, monkeypatch):
    """zoom 3 keeps a third of the picture: zoom_x 0 the red left third, 0.5 the green middle, 1 the blue right third,
    filling the whole thumbnail (its corners take that colour too). A title is drawn after the zoom, so it is still there,
    sharp, at the bottom."""
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)
    h, w, aid, d = ctx
    tl = Timeline(width=1280, height=720, tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=aid, start=0, duration=2)])])
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "zoom"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)

    def thumb(name, **kw):
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/thumbnail", json={"at": 1.0, **kw}, headers=h)
        assert r.status_code == 201, r.text
        f = d / f"{name}.jpg"
        f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{r.json()['id']}/content", headers=h).content)
        return f

    seen = {x: [pixel(thumb(f"z{x}", zoom=3, zoom_x=x), px, 360) for px in (20, 640, 1260)] for x in (0.0, 0.5, 1.0)}
    print("left / middle / right of zoomed thumbnails", seen)
    for x, want in ((0.0, 0), (0.5, 1), (1.0, 2)):
        for p in seen[x]:
            assert p[want] > 200 and all(v < 60 for i, v in enumerate(p) if i != want), (x, seen[x])
    plain = thumb("whole")
    assert pixel(plain, 20, 360)[0] > 200 and pixel(plain, 1260, 360)[2] > 200, "without zoom: the whole frame, as before"
    titled = thumb("ztitle", zoom=3, zoom_x=0.0, title="HELLO THERE", position="bottom")
    row = subprocess.run([FF, "-v", "error", "-i", str(titled), "-vf", "crop=1280:2:0:632", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    px = [tuple(row[i:i + 3]) for i in range(0, 1280 * 3, 3)]
    white = sum(1 for r_, g_, b_ in px if min(r_, g_, b_) > 200)
    dark = sum(1 for r_, g_, b_ in px if r_ < 170 and g_ < 60)   # the see-through dark box over red
    print("title row: white", white, "dark", dark, "corner", pixel(titled, 20, 100))
    assert white > 40 and dark > 100, "the title's white letters on their dark box, over the zoomed picture"
    assert pixel(titled, 20, 100)[0] > 200, "the zoomed red picture behind it"
    with pytest.raises(ValidationError):
        from app.routers.render import ThumbIn
        ThumbIn(at=0, zoom=5)
