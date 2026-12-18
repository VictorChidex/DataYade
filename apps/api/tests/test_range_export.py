import json
import os
import subprocess
import tempfile
import time

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/rg.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from app.timeline import Clip, TextSpec, Timeline, Track

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")
FP = mediatools.find_bin("ffprobe")


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def ctx(c, tmp_path_factory):
    d = tmp_path_factory.mktemp("rg")
    r = c.post("/api/v1/auth/register", json={"email": "rg@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=25:d=4", "-f", "lavfi", "-i", "sine=f=440:d=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(d / "av.mp4")], check=True)
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=320x180:r=25:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "mute.mp4")], check=True)
    ids = {n: c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{n}.mp4", open(d / f"{n}.mp4", "rb"))}, headers=h).json()["id"] for n in ("av", "mute")}
    return h, w, ids, d



def run(c, ctx, tl, body, expect=202):
    h, w, _, d = ctx
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "r"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/render", json=body, headers=h)
    assert r.status_code == expect, r.text
    if expect != 202:
        return r
    end = time.time() + 120
    while time.time() < end:
        j = c.get(f"/api/v1/workspaces/{w}/jobs/{r.json()['id']}", headers=h).json()
        if j["status"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.4)
    assert j["status"] == "done", j
    f = d / f"{j['result_asset_id']}.{body.get('format', 'mp4')}"
    f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content)
    return f


def probe_duration(f):
    r = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(f)], capture_output=True, text=True, check=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def pixel_at(f, t):
    raw = subprocess.run([FF, "-v", "error", "-ss", f"{t}", "-i", str(f), "-frames:v", "1", "-vf", "scale=4:4", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return tuple(raw[:3])


def tl_two(ids):
    return Timeline(width=320, height=180, tracks=[
        Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=ids["mute"], start=0, duration=2), Clip(id="b", asset_id=ids["av"], start=2, duration=4)])])


def test_range_export_keeps_only_the_chosen_part(c, ctx):
    f = run(c, ctx, tl_two(ctx[2]), {"start": 1.5, "end": 3.5})
    assert abs(probe_duration(f) - 2.0) < 0.15
    r, g, b = pixel_at(f, 0.1)   # timeline 1.6 s: still the red clip
    assert r > 180 and b < 80, (r, g, b)
    r, g, b = pixel_at(f, 1.5)   # timeline 3.0 s: the blue clip
    assert b > 150 and r < 80, (r, g, b)


def test_range_export_of_sound_only_and_no_range_is_unchanged(c, ctx):
    f = run(c, ctx, tl_two(ctx[2]), {"format": "wav", "start": 1.0, "end": 3.0})
    assert abs(probe_duration(f) - 2.0) < 0.1
    raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
    db = lambda a, b: 20 * np.log10(np.sqrt(np.mean(x[int(a * 8000):int(b * 8000)] ** 2)) + 1e-9)
    assert db(0.05, 0.9) < -60, "timeline 1-2 s is the silent red clip"
    assert db(1.1, 1.95) > -40, "timeline 2-3 s is the clip with the tone"
    assert abs(probe_duration(run(c, ctx, tl_two(ctx[2]), {})) - 6.0) < 0.2, "no range: the whole timeline as before"


def test_range_end_past_the_timeline_is_clamped_and_bad_ranges_are_refused(c, ctx):
    f = run(c, ctx, tl_two(ctx[2]), {"start": 5.0, "end": 60})
    assert abs(probe_duration(f) - 1.0) < 0.15, "keeps what exists after 5 s"
    tl = tl_two(ctx[2])
    assert run(c, ctx, tl, {"start": 2.0}, 422).status_code == 422
    assert run(c, ctx, tl, {"start": 3.0, "end": 3.0}, 422).status_code == 422
    assert run(c, ctx, tl, {"start": 4.0, "end": 2.0}, 422).status_code == 422
    assert run(c, ctx, tl, {"start": 7.0, "end": 9.0}, 422).status_code == 422


def test_a_clip_that_starts_late_keeps_its_sound_to_the_end(c, ctx):
    """Regression: atempo=1 in the chain made FFmpeg 9 cut delayed audio short (a 6 s timeline came out with 2 s of sound)."""
    for fmt in ("wav", "mp4"):
        f = run(c, ctx, tl_two(ctx[2]), {"format": fmt})
        assert abs(probe_duration(f) - 6.0) < 0.2, fmt
        raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
        db = 20 * np.log10(np.sqrt(np.mean(x[int(4.5 * 8000):int(5.8 * 8000)] ** 2)) + 1e-9)
        assert db > -40, f"{fmt}: the tone is still playing at 4.5-5.8 s ({db:.1f} dB)"


def chapter_titles(f):
    r = subprocess.run([FP, "-v", "error", "-show_chapters", "-of", "json", str(f)], capture_output=True, text=True, check=True)
    return [ch["tags"]["title"] for ch in json.loads(r.stdout)["chapters"]]


def test_export_job_writes_chapters_by_default_and_the_flag_turns_them_off(c, ctx):
    _, _, ids, _ = ctx
    from app.timeline import Marker
    tl = tl_two(ids).model_copy(update={"markers": [Marker(t=1, label="Alpha"), Marker(t=3, label="Beta")]})
    assert chapter_titles(run(c, ctx, tl, {})) == ["Start", "Alpha", "Beta"], "on by default"
    assert chapter_titles(run(c, ctx, tl, {"chapters": False})) == [], "off when asked"
    assert chapter_titles(run(c, ctx, tl, {"start": 2, "end": 5})) == ["Start", "Beta"], "range export keeps the marker inside the range"
    assert run(c, ctx, tl, {"chapters": "maybe"}, expect=422)


def test_mp3_export_jobs_carry_chapters_and_wav_does_not(c, ctx):
    """Own account: the shared one is close to the monthly export limit after the other tests."""
    d = ctx[3]
    r = c.post("/api/v1/auth/register", json={"email": "rg-mp3@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    own = {n: c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{n}.mp4", open(d / f"{n}.mp4", "rb"))}, headers=h).json()["id"] for n in ("av", "mute")}
    mine = (h, w, own, d)
    from app.timeline import Marker
    tl = tl_two(own).model_copy(update={"markers": [Marker(t=1, label="Alpha"), Marker(t=3, label="Beta")]})
    assert chapter_titles(run(c, mine, tl, {"format": "mp3"})) == ["Start", "Alpha", "Beta"], "MP3 exports carry them too"
    assert chapter_titles(run(c, mine, tl, {"format": "mp3", "chapters": False})) == []
    assert chapter_titles(run(c, mine, tl, {"format": "wav"})) == [], "WAV cannot hold chapters"
