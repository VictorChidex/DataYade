"""Title effects measured on real exports: 3D extrusion (depth, side colour, direction), glow / neon, line spacing."""
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from app.timeline import TextSpec
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not here")
FF = mediatools.find_bin("ffmpeg")
W, H = 640, 360


@pytest.fixture(scope="module")
def ctx():
    with TestClient(app) as c:
        r = register(c, json={"email": "text-effects@x.com", "password": "correct-horse-1"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        yield c, h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def _frames(ctx, text: dict, start: float = 0.0, at: tuple[float, ...] = (0.5,)) -> list[bytes]:
    """Export a 1 s black 640x360 video with one title; the frames at `at` seconds as RGB pixels."""
    c, h, w = ctx
    t = {"content": "HELLO", "size": 160, "position": "center", "box": False, **text}
    doc = {"width": W, "height": H, "fps": 25, "tracks": [
        {"id": "v", "kind": "text", "clips": [{"id": "a", "start": start, "duration": 1 - start, "text": t}]}]}
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "FX"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    assert c.patch(url, json={"document": doc, "base_revision": 1}, headers=h).status_code == 200
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 120
    while (j := c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json())["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    assert j["status"] == "done", j
    data = c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content
    out = []
    for s in at:
        out.append(subprocess.run([FF, "-v", "error", "-i", "pipe:0", "-ss", str(s), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  input=data, capture_output=True, check=True).stdout)
    return out


def _where(px: bytes, test) -> tuple[int, float, float]:
    """How many pixels pass `test(r, g, b)`, and their mean x and y."""
    n = sx = sy = 0
    for i in range(0, len(px), 3):
        if test(px[i], px[i + 1], px[i + 2]):
            k = i // 3
            n += 1; sx += k % W; sy += k // W
    return n, (sx / n if n else 0), (sy / n if n else 0)


WHITE = lambda r, g, b: r > 200 and g > 200 and b > 200   # noqa: E731
RED = lambda r, g, b: r > 150 and g < 90 and b < 90       # noqa: E731
CYAN = lambda r, g, b: b > 60 and g > 60 and r < 0.6 * b  # noqa: E731


def test_extrusion_geometry():
    t = TextSpec(content="Hi", extrude=24, extrude_dir="down-left")
    offs = t.extrusion()
    assert len(offs) == 16 and offs[0] == (-24.0, 24.0) and offs[-1] == (-1.5, 1.5)          # farthest first, even steps
    assert TextSpec(content="Hi", extrude=5, extrude_dir="up").extrusion() == [(0, -5.0), (0, -4.0), (0, -3.0), (0, -2.0), (0, -1.0)]
    assert TextSpec(content="Hi").extrusion() == []
    for bad in ({"extrude_dir": "sideways"}, {"extrude": 61}, {"glow": -1}, {"glow_color": "cyan"}, {"line_spacing": 500}):
        with pytest.raises(ValueError):
            TextSpec(content="Hi", **bad)


def test_3d_sides_are_drawn_in_their_colour_and_direction(ctx):
    flat, = _frames(ctx, {})
    for d, sx, sy in (("down-right", 1, 1), ("up-left", -1, -1)):
        px, = _frames(ctx, {"extrude": 30, "extrude_color": "#ff0000", "extrude_dir": d})
        n_red, rx, ry = _where(px, RED)
        n_white, wx, wy = _where(px, WHITE)
        assert _where(flat, RED)[0] == 0 and n_red > 1500, n_red                              # the sides are there, in red
        assert n_white > 0.6 * _where(flat, WHITE)[0]                                          # the letters stay on top
        assert (rx - wx) * sx > 3 and (ry - wy) * sy > 3, (d, rx - wx, ry - wy)                 # and the sides lie that way


def test_3d_shade_colours_match_the_preview():
    # the same layers as timeline.test.ts gives the editor's preview
    assert TextSpec(content="Hi", extrude=3, extrude_color="#ff8040").extrusion_colors() == ["#ff8040"] * 3
    assert TextSpec(content="Hi", extrude=3, extrude_color="#ff8040", extrude_shade=1).extrusion_colors() == ["#000000", "#552b15", "#aa552b"]
    assert TextSpec(content="Hi", extrude=4, extrude_color="#7a1f0f", extrude_shade=0.5).extrusion_colors() == ["#3d1008", "#4c1309", "#5c170b", "#6b1b0d"]
    assert TextSpec(content="Hi").extrusion_colors() == []
    for bad in (-0.1, 1.5):
        with pytest.raises(ValueError):
            TextSpec(content="Hi", extrude=10, extrude_shade=bad)


@pytest.fixture(scope="module")
def ctx_shade():
    """An account of its own: the free plan's 10 exports a month are used up by the other tests here."""
    with TestClient(app) as c:
        r = register(c, json={"email": "text-shade@x.com", "password": "correct-horse-1"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        yield c, h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_shaded_3d_sides_darken_towards_the_back(ctx_shade):
    def reds(text):   # the brightest red of the side pixels (reddish: not the white letters) in each row, top to bottom
        px, = _frames(ctx_shade, {"extrude": 40, "extrude_color": "#ff0000", "extrude_dir": "down", **text})
        rows: dict[int, int] = {}
        for i in range(0, len(px), 3):
            r, g, b = px[i], px[i + 1], px[i + 2]
            if r > 20 and g < 40 and b < 40:
                rows[i // 3 // W] = max(rows.get(i // 3 // W, 0), r)
        return [rows[y] for y in sorted(rows)]
    flat, shaded = reds({}), reds({"extrude_shade": 1})
    # the last two rows each way are the letters' smoothed edge, so the far end is looked at just before them
    assert min(flat[-5:-2]) > 200, flat[-5:-2]           # unshaded: bright red to the far end
    assert max(shaded[-5:-2]) < 150, shaded[-5:-2]       # shaded: well over a third darker at the back (measured 135, 107, 105)
    assert max(shaded[:8]) > 180, shaded[:8]             # and still bright next to the letters
    assert len(shaded) >= len(flat) - 8                  # the sides reach about as far (the blackest rows aren't counted)


def test_outer_glow_colour_is_a_wider_halo_around_the_glow(ctx_shade):
    px, = _frames(ctx_shade, {"glow": 36, "glow_color": "#00e5ff", "glow_outer": "#ff0000"})
    _, cx, cy = _where(px, WHITE)

    def spread(test):   # how many pixels pass, and their mean distance from the middle of the letters
        n = d = 0
        for i in range(0, len(px), 3):
            if test(px[i], px[i + 1], px[i + 2]):
                n += 1; d += abs((i // 3) % W - cx) + abs((i // 3) // W - cy)
        return n, d / max(1, n)
    n_red, d_red = spread(lambda r, g, b: r > 40 and r > g + 25 and r > b + 25)   # reddish: the halo is soft
    n_cyan, d_cyan = spread(CYAN)
    print("outer:", n_red, round(d_red), "inner:", n_cyan, round(d_cyan))
    assert n_red > 2000 and n_cyan > 150, (n_red, n_cyan)       # both colours show (the inner glow mixes with the red under it)
    assert d_red > d_cyan + 3, (d_red, d_cyan)                  # the outer colour lies further out
    with pytest.raises(ValueError):
        TextSpec(content="Hi", glow=10, glow_outer="red")


def test_glow_surrounds_the_letters_only_while_the_title_shows(ctx):
    before, during = _frames(ctx, {"glow": 40, "glow_color": "#00e5ff"}, start=0.4, at=(0.2, 0.7))
    small, = _frames(ctx, {"glow": 12, "glow_color": "#00e5ff"}, start=0.4, at=(0.7,))
    plain, = _frames(ctx, {}, start=0.4, at=(0.7,))
    n_glow, n_small = _where(during, CYAN)[0], _where(small, CYAN)[0]
    print("glow pixels:", n_small, n_glow, "letters:", _where(plain, WHITE)[0])
    assert _where(plain, CYAN)[0] == 0 and n_glow > _where(plain, WHITE)[0], n_glow           # a cyan halo bigger than the letters
    assert n_glow > 1.5 * n_small                                                              # a bigger radius glows wider
    assert _where(during, WHITE)[0] > 0.8 * _where(plain, WHITE)[0]                            # letters drawn over it
    assert _where(before, CYAN)[0] == 0 and _where(before, WHITE)[0] == 0                      # nothing before the title starts


def test_line_spacing_moves_the_second_line(ctx):
    tight, loose = (_frames(ctx, {"content": "AB\nAB", "size": 100, "line_spacing": s})[0] for s in (0, 120))
    def span(px):
        ys = [(i // 3) // W for i in range(0, len(px), 3) if px[i] > 200]
        return max(ys) - min(ys)
    assert 34 < span(loose) - span(tight) < 46, (span(tight), span(loose))   # 120 px at 1080 = 40 px at 360


def test_gradient_fills_the_letters_top_to_bottom(ctx):
    (frame,) = _frames(ctx, {"gradient": ["#ff0000", "#0000ff"]}, at=(0.5,))
    red = _where(frame, RED)
    blue = _where(frame, lambda r, g, b: b > 150 and r < 90 and g < 90)
    assert red[0] > 100 and blue[0] > 100, (red, blue)
    assert red[2] < blue[2] - 5, (red, blue)                                   # red on top, blue below
    assert _where(frame, WHITE)[0] == 0                                        # the letters are all gradient


def test_gradient_needs_two_to_four_colours():
    from app.timeline import TextSpec
    import pytest as _p
    for bad in (["#ff0000"], ["red", "#00ff00"], ["#000000"] * 5):
        with _p.raises(Exception):
            TextSpec(content="x", gradient=bad)
    assert TextSpec(content="x", gradient=["#000000", "#ffffff"]).gradient == ["#000000", "#ffffff"]


def test_gradient_line_is_laid_out_as_css_does():
    from app.renderer import gradient_line
    assert gradient_line("down", 100, 50, 300, 150) == ((200, 50), (200, 150))
    assert gradient_line("across", 100, 50, 300, 150) == ((100, 100), (300, 100))
    (x0, y0), (x1, y1) = gradient_line("diagonal", 0, 0, 200, 100)
    # CSS "to bottom right" on 200x100: through the middle, square to the bottom-left/top-right diagonal, 2wh/sqrt(w²+h²) long
    assert (x0 + x1, y0 + y1) == (200, 100)
    assert abs((x1 - x0) * 200 - (y1 - y0) * 100) < 300                      # square to the diagonal (dot product ~0)
    assert abs(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 - 2 * 200 * 100 / (200 ** 2 + 100 ** 2) ** 0.5) < 2
    from app.timeline import TextSpec
    import pytest as _p
    with _p.raises(Exception):
        TextSpec(content="x", gradient_dir="sideways")


def test_gradient_line_at_any_angle_is_laid_out_as_css_does():
    """CSS linear-gradient(Ndeg): 90 is the same as "across", 180 as "down", 270 runs right to left, and 45 runs from
    bottom-left to top-right, |w sin| + |h cos| long so the corners sit on the end colours. It overrides the direction."""
    from app.renderer import gradient_line
    assert gradient_line("down", 100, 50, 300, 150, 90) == gradient_line("across", 100, 50, 300, 150)
    assert gradient_line("across", 100, 50, 300, 150, 180) == gradient_line("down", 100, 50, 300, 150)
    assert gradient_line("down", 100, 50, 300, 150, 270) == ((300, 100), (100, 100))
    (x0, y0), (x1, y1) = gradient_line("down", 0, 0, 200, 100, 45)
    assert x0 < 100 < x1 and y0 > 50 > y1, "bottom-left to top-right"
    assert abs(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 - (200 + 100) * 0.5 ** 0.5) < 2
    from app.timeline import TextSpec
    import pytest as _p
    with _p.raises(Exception):
        TextSpec(content="x", gradient_angle=360)
