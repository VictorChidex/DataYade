import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/j.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import numpy as np
import pytest

from app import mediatools
from app.renderer import AssetRef, _join_edges, build_command
from app.timeline import Clip, Timeline, Track

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")


def C(i, start, dur, inp=0.0, **kw):
    return Clip(id=i, asset_id="t", start=start, duration=dur, in_point=inp, **kw)


def test_edges_cut_vs_continuous_vs_gap():
    cut = Track(id="A1", kind="audio", clips=[C("a", 0, 2, 0), C("b", 2, 2, 5)])
    assert _join_edges(cut, cut.clips[0]) == (False, True) and _join_edges(cut, cut.clips[1]) == (True, False)
    same = Track(id="A1", kind="audio", clips=[C("a", 0, 2, 0), C("b", 2, 2, 2)])
    assert _join_edges(same, same.clips[0]) == (False, False), "the source carries straight on: nothing to smooth"
    gap = Track(id="A1", kind="audio", clips=[C("a", 0, 2, 0), C("b", 2.5, 2, 5)])
    assert _join_edges(gap, gap.clips[0]) == (False, False), "a real gap already has silence"
    fast = Track(id="A1", kind="audio", clips=[C("a", 0, 2, 0, speed=2), C("b", 2, 2, 4, speed=2)])
    assert _join_edges(fast, fast.clips[0]) == (False, False), "continuity accounts for speed"
    ramp = Track(id="A1", kind="audio", clips=[C("a", 0, 2, 0, speed=1), C("b", 2, 1, 2, speed=2)])
    assert _join_edges(ramp, ramp.clips[0]) == (False, False), "a speed change on continuous source (speed ramp) is not a cut"
    lone = Track(id="A1", kind="audio", clips=[C("a", 0, 2, 0)])
    assert _join_edges(lone, lone.clips[0]) == (False, False)


def render(tmp_path, clips, join_fade=None):
    tone = tmp_path / "tone.wav"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=12:sample_rate=44100", "-ac", "1", str(tone)], check=True)
    tl = Timeline(tracks=[Track(id="A1", kind="audio", clips=clips)], **({"join_fade": join_fade} if join_fade else {}))
    out = tmp_path / "o.mp4"
    cmd, _ = build_command(tl, {"t": AssetRef(str(tone), "audio", True)}, str(out), "libx264", ["-preset", "ultrafast"], FF, None, str(tmp_path), None)
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-600:]
    raw = subprocess.run([FF, "-v", "error", "-i", str(out), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(float) / 32768, 16000


def peak(x, sr, a, b):
    return float(np.max(np.abs(x[int(a * sr):int(b * sr)])))


def test_a_cut_dips_for_a_few_milliseconds_and_a_continuous_join_does_not(tmp_path):
    x, sr = render(tmp_path, [C("a", 0, 2, 0), C("b", 2, 2, 5)])
    body = peak(x, sr, 0.5, 1.5)
    low = min(peak(x, sr, t, t + 0.001) for t in np.arange(1.985, 2.02, 0.001))  # the encoder shifts things by a few ms
    assert low < body * 0.15, "the sound dips almost to silence at the cut"
    assert peak(x, sr, 1.96, 1.975) > body * 0.9, "but the fade is short: 30 ms earlier it is at full level"
    assert peak(x, sr, 2.03, 2.5) > body * 0.9, "and the next clip is at full level shortly after"
    y, sr = render(tmp_path, [C("a", 0, 2, 0), C("b", 2, 2, 2)])
    assert min(peak(y, sr, t, t + 0.001) for t in np.arange(1.985, 2.02, 0.001)) > body * 0.9, "no dip when the same source carries straight on"


def test_explicit_fades_are_respected_and_the_edges_of_the_timeline_are_untouched(tmp_path):
    x, sr = render(tmp_path, [C("a", 0, 2, 0, fade_out=0.5), C("b", 2, 2, 5)])
    body = peak(x, sr, 0.5, 1.0)
    assert peak(x, sr, 1.95, 1.99) < body * 0.2, "the user's 0.5 s fade-out still applies"
    assert peak(x, sr, 0.0, 0.01) > 0.3 * body, "a clip with no neighbour starts immediately (no fade added at the very start)"


def test_the_fade_at_cuts_can_be_longer(tmp_path):
    """join_fade 0.15 softens a hard cut over about 150 ms either side: 75 ms before the cut the sound is about half,
    where the usual 12 ms fade is already back at full level. The default stays 12 ms."""
    assert Timeline().join_fade == 0.012
    usual, sr = render(tmp_path, [C("a", 0, 2, 0), C("b", 2, 2, 5)])
    soft, _ = render(tmp_path, [C("a", 0, 2, 0), C("b", 2, 2, 5)], join_fade=0.15)
    body = peak(usual, sr, 0.5, 1.5)
    at = lambda x, t: peak(x, sr, t - 0.005, t + 0.005) / body  # noqa: E731
    print("level 75 ms before / after the cut: usual", at(usual, 1.925), at(usual, 2.075), "soft", at(soft, 1.925), at(soft, 2.075))
    assert at(usual, 1.925) > 0.9 and at(usual, 2.075) > 0.9
    assert 0.3 < at(soft, 1.925) < 0.7 and 0.3 < at(soft, 2.075) < 0.7, "half-way through the 150 ms fades"
    assert at(soft, 1.8) > 0.9 and at(soft, 2.2) > 0.9, "full level outside them"
    with pytest.raises(Exception):
        Timeline(join_fade=1.0)
