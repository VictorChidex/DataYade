import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/ts.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import numpy as np
import pytest
from pydantic import ValidationError

from app import mediatools
from app.renderer import AssetRef, build_command
from app.timeline import Clip, TextSpec, Timeline, Track

pytestmark = pytest.mark.skipif(not (mediatools.available() and mediatools.find_font()), reason="FFmpeg or a font is not available")
FF = mediatools.find_bin("ffmpeg")


def frame(tmp_path, grey=False, **spec):
    base = dict(content="HOLA", size=300, color="#ffffff", position="center", box=False)
    tracks = [Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=1, text=TextSpec(**{**base, **spec}))])]
    refs = {}
    if grey:  # a mid-grey picture underneath, so a black shadow can be seen
        g = tmp_path / "grey.mp4"
        subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x808080:s=640x360:r=25:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(g)], check=True)
        refs = {"g": AssetRef(str(g), "video", False)}
        tracks.insert(0, Track(id="V1", kind="video", clips=[Clip(id="v", asset_id="g", start=0, duration=1)]))
    tl = Timeline(width=640, height=360, tracks=tracks)
    out = tmp_path / "o.mp4"
    cmd, _ = build_command(tl, refs, str(out), "libx264", ["-preset", "ultrafast"], FF, mediatools.find_font(), str(tmp_path), None)
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-500:]
    raw = subprocess.run([FF, "-v", "error", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(360, 640, 3).astype(int)


def count(img, rgb, tol=60):
    return int(np.sum(np.all(np.abs(img - np.array(rgb)) < tol, axis=2)))


def test_outline_draws_the_chosen_colour_around_the_letters(tmp_path):
    plain = frame(tmp_path)
    red = frame(tmp_path, outline=6, outline_color="#ff0000")
    assert count(plain, (255, 0, 0)) < 20, "no red without an outline"
    assert count(red, (255, 0, 0)) > 800, "a red outline appears"
    assert count(red, (255, 255, 255)) > count(plain, (255, 255, 255)) * 0.7, "the white letters are still there"


def test_thicker_outline_covers_more_and_shadow_adds_dark_pixels_on_a_light_letter(tmp_path):
    thin = count(frame(tmp_path, outline=2, outline_color="#ff0000"), (255, 0, 0))
    thick = count(frame(tmp_path, outline=10, outline_color="#ff0000"), (255, 0, 0))
    assert thick > thin * 1.8, (thin, thick)
    none = frame(tmp_path, grey=True)
    shadowed = frame(tmp_path, grey=True, shadow=8)
    dark = lambda img: int(np.sum(np.sum(img, axis=2) < 200))   # near-black pixels (the grey picture is about 384 in total)
    assert dark(shadowed) > dark(none) + 300, (dark(none), dark(shadowed))


def test_limits_and_defaults():
    t = TextSpec(content="x")
    assert (t.outline, t.outline_color, t.shadow) == (0, "#000000", 0)
    for bad in ({"outline": -1}, {"outline": 13}, {"shadow": 13}, {"outline_color": "red"}, {"outline_color": "#12345"}):
        with pytest.raises(ValidationError):
            TextSpec(content="x", **bad)
