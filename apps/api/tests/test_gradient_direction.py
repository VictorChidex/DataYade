"""Gradient titles that run across or diagonally, measured on real exports (an account of their own: the free plan's
monthly exports are shared by every test in a file)."""
import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from tests.signup import register
from tests.test_text_effects import RED, WHITE, _frames, _where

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

