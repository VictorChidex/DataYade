"""Gradient titles that run across or diagonally, measured on real exports (an account of their own: the free plan's
monthly exports are shared by every test in a file)."""
import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from tests.signup import register
from tests.test_text_effects import RED, WHITE, W, _frames, _where

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not here")


@pytest.fixture(scope="module")
def ctx():
    with TestClient(app) as c:
        r = register(c, json={"email": "gradient-direction@x.com", "password": "correct-horse-1"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        yield c, h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_gradient_can_run_across_and_diagonally(ctx):
    BLUE = lambda r, g, b: b > 150 and r < 90 and g < 90   # noqa: E731
    (frame,) = _frames(ctx, {"gradient": ["#ff0000", "#0000ff"], "gradient_dir": "across"}, at=(0.5,))
    red, blue = _where(frame, RED), _where(frame, BLUE)
    assert red[0] > 100 and blue[0] > 100, (red, blue)
    assert red[1] < blue[1] - 60, (red, blue)                                  # red on the left, blue on the right
    assert abs(red[2] - blue[2]) < 8, (red, blue)                              # not top and bottom
    (frame,) = _frames(ctx, {"gradient": ["#ff0000", "#0000ff"], "gradient_dir": "diagonal", "offset_x": 0.1}, at=(0.5,))
    red, blue = _where(frame, RED), _where(frame, BLUE)
    assert red[1] < blue[1] - 30 and red[2] < blue[2] - 3, (red, blue)        # red top left, blue bottom right
    assert _where(frame, WHITE)[0] == 0



def test_gradient_can_spread_out_from_the_middle(ctx):
    BLUE = lambda r, g, b: b > 150 and r < 120 and g < 90   # noqa: E731
    (frame,) = _frames(ctx, {"gradient": ["#ff0000", "#0000ff"], "gradient_dir": "radial"}, at=(0.5,))
    red = _where(frame, RED)
    assert red[0] > 100 and abs(red[1] - W / 2) < 25, red                     # red in the middle of the word
    halves = [0, 0]
    for i in range(0, len(frame), 3):
        if BLUE(frame[i], frame[i + 1], frame[i + 2]):
            halves[(i // 3) % W >= W / 2] += 1
    assert halves[0] > 100 and halves[1] > 100, halves                        # blue at both ends, not one side


def test_radial_gradient_point_stays_inside_the_frame():
    from app.renderer import gradient_radial
    (cx, cy), (x1, y1) = gradient_radial(100, 40, 300, 100, 640, 360)
    assert (cx, cy) == (200, 70)
    assert abs(((x1 - cx) ** 2 + (y1 - cy) ** 2) ** 0.5 - (200 ** 2 + 60 ** 2) ** 0.5 / 2) < 1.5, (x1, y1)   # the half-diagonal
    (cx, cy), (x1, y1) = gradient_radial(-200, 0, 840, 360, 640, 360)       # wider than the frame
    assert 0 <= x1 <= 639 and 0 <= y1 <= 359, (x1, y1)


def test_gradient_can_run_at_any_angle(ctx):
    """gradient_angle 270 runs right to left: blue on the left, red on the right (the reverse of "across"); the angle
    wins over the direction."""
    BLUE = lambda r, g, b: b > 150 and r < 90 and g < 90   # noqa: E731
    (frame,) = _frames(ctx, {"gradient": ["#ff0000", "#0000ff"], "gradient_dir": "down", "gradient_angle": 270}, at=(0.5,))
    red, blue = _where(frame, RED), _where(frame, BLUE)
    print("angle 270: red", red, "blue", blue)
    assert red[0] > 100 and blue[0] > 100, (red, blue)
    assert blue[1] < red[1] - 60 and abs(red[2] - blue[2]) < 8, (red, blue)
