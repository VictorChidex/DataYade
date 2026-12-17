import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/v.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import numpy as np
import pytest
from pydantic import ValidationError

from app import mediatools
from app.renderer import AssetRef, _envelope, build_command
from app.timeline import Clip, Timeline, Track, VolKey

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")


def render(tmp_path, clip_kwargs, dur=6, speed=1.0):
    tone = tmp_path / "tone.wav"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=440:d={dur * speed + 1}:sample_rate=44100", "-ac", "1", str(tone)], check=True)
    tl = Timeline(tracks=[Track(id="A1", kind="audio", clips=[Clip(id="a", asset_id="t", start=0, duration=dur, speed=speed, **clip_kwargs)])])
    out = tmp_path / "out.mp4"
    cmd, _ = build_command(tl, {"t": AssetRef(str(tone), "audio", True)}, str(out), "libx264", ["-preset", "ultrafast"], FF, None, str(tmp_path), None)
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-600:]
    raw = subprocess.run([FF, "-v", "error", "-i", str(out), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(float) / 32768, 8000


def rms_db(x, sr, a, b):
    seg = x[int(a * sr):int(b * sr)]
    return 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)


def test_envelope_follows_points(tmp_path):
    # full level, then ramps down to silence between 2 s and 3 s, silent until 4 s, back to full by 5 s
    x, sr = render(tmp_path, {"vol_keys": [VolKey(t=0, gain=1), VolKey(t=2, gain=1), VolKey(t=3, gain=0), VolKey(t=4, gain=0), VolKey(t=5, gain=1)]})
    full = rms_db(x, sr, 0.3, 1.7)
    assert full > -35, f"the tone is audible at full level: {full}"
    assert abs(rms_db(x, sr, 2.45, 2.55) - (full - 6)) < 2.5, "halfway down the ramp is about half the amplitude (-6 dB)"
    assert rms_db(x, sr, 3.2, 3.8) < -60, "silent in the middle"
    assert abs(rms_db(x, sr, 5.3, 5.9) - full) < 1.0, "back to full level after the ramp up"


def test_envelope_multiplies_with_volume_and_speed(tmp_path):
    flat, sr = render(tmp_path, {"volume": 0.5})
    env, _ = render(tmp_path, {"volume": 0.5, "vol_keys": [VolKey(t=0, gain=2), VolKey(t=6, gain=2)]})
    assert abs(rms_db(env, sr, 1, 5) - (rms_db(flat, sr, 1, 5) + 6.0)) < 0.7, "gain 2 doubles the clip volume"
    # at 2x speed the clip lasts 3 s on the timeline; points are in timeline seconds, so a drop to 0 at 2 s..2.5 s lands there
    sp, sr = render(tmp_path, {"vol_keys": [VolKey(t=0, gain=1), VolKey(t=2, gain=1), VolKey(t=2.5, gain=0)]}, dur=3, speed=2.0)
    assert rms_db(sp, sr, 0.3, 1.8) > -35 and rms_db(sp, sr, 2.6, 2.95) < -60


def test_no_points_adds_nothing_and_duplicates_are_safe():
    c = Clip(id="a", asset_id="t", start=0, duration=4)
    assert _envelope(c) == ""
    dup = Clip(id="a", asset_id="t", start=0, duration=4, vol_keys=[VolKey(t=1, gain=1), VolKey(t=1, gain=0.2), VolKey(t=2, gain=1)])
    e = _envelope(dup)
    assert "eval=frame" in e and "/0.0000" not in e, "no division by a zero-length segment"


def test_validation():
    with pytest.raises(ValidationError):
        VolKey(t=-1, gain=1)
    with pytest.raises(ValidationError):
        VolKey(t=1, gain=5)
    with pytest.raises(ValidationError):
        Clip(id="a", asset_id="t", start=0, duration=4, vol_keys=[VolKey(t=i, gain=1) for i in range(51)])
