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


def test_a_range_export_only_opens_the_clips_it_needs(c, ctx, tmp_path):
    """Clips that cannot be seen or heard in the range are not opened, and the result matches the old full-then-trim way."""
    from sqlalchemy import select
    from app import renderer
    from app.db import SessionLocal
    from app.models import Asset
    from app.renderer import AssetRef, build_command
    from app.storage import storage
    ids = ctx[2]
    with SessionLocal() as db:
        refs = {a.id: AssetRef(path=str(storage.path(a.storage_key)), media_type=a.media_type, has_audio=bool((a.meta or {}).get("has_audio", True)))
                for a in db.scalars(select(Asset).where(Asset.id.in_(list(ids.values()))))}
    tl = Timeline(width=320, height=180, tracks=[
        Track(id="V1", kind="video", clips=[Clip(id=f"c{k}", asset_id=ids["mute" if k % 2 == 0 else "av"], start=k * 2, duration=2) for k in range(6)]),
        Track(id="T1", kind="text", clips=[Clip(id="t0", start=0, duration=2, text={"content": "early"}), Clip(id="t1", start=6, duration=2, text={"content": "mid"})])])
    inputs = lambda cmd: sum(1 for x in cmd if x == "-i")
    full, _ = build_command(tl, refs, "x.mp4", "libx264", [], font=mediatools.find_font(), workdir=str(tmp_path), chapters=False)
    win, dur = build_command(tl, refs, "x.mp4", "libx264", [], font=mediatools.find_font(), workdir=str(tmp_path), chapters=False, window=(7.2, 7.8))
    assert inputs(full) == 6 and abs(dur - 0.6) < 1e-9
    assert inputs(win) == 1, "only the clip at 6-8 s; the one ending at 6 s is more than the 1 s ducking tail before 7.2 s"
    graph = win[win.index("-filter_complex") + 1]
    assert graph.count("drawtext") == 1, "the title outside the range is not drawn"
    edge, _ = build_command(tl, refs, "x.mp4", "libx264", [], font=mediatools.find_font(), workdir=str(tmp_path), chapters=False, window=(7.2, 8.5))
    assert inputs(edge) == 2, "6-8 s and 8-10 s"
    near, _ = build_command(tl, refs, "x.mp4", "libx264", [], font=mediatools.find_font(), workdir=str(tmp_path), chapters=False, window=(6.4, 7.0))
    assert inputs(near) == 2, "a clip that ended 0.4 s before the range is kept for its ducking tail"
    assert renderer.WINDOW_TAIL >= 0.3

    # same pixels as before: compare against the old way (whole timeline, then trim). This module has used the free plan's exports.
    from app.models import Plan, Workspace
    with SessionLocal() as db:
        if not db.get(Plan, "rg-more"):
            db.add(Plan(key="rg-more", name="More", limits={**db.get(Plan, "free").limits, "exports": 1000}))
        db.get(Workspace, ctx[1]).plan_key = "rg-more"
        db.commit()
    new = run(c, ctx, tl, {"start": 6.5, "end": 9.5})
    monkey = renderer._touches_window
    renderer._touches_window = lambda *a: True
    try:
        old = run(c, ctx, tl, {"start": 6.5, "end": 9.5})
    finally:
        renderer._touches_window = monkey
    assert abs(probe_duration(new) - probe_duration(old)) < 0.05
    for t in (0.2, 1.2, 2.5):
        assert all(abs(x - y) < 12 for x, y in zip(pixel_at(new, t), pixel_at(old, t))), t


def format_tags(f):
    r = subprocess.run([FP, "-v", "error", "-show_entries", "format_tags", "-of", "json", str(f)], capture_output=True, text=True, check=True)
    return {k.lower(): v for k, v in json.loads(r.stdout)["format"].get("tags", {}).items()}


def test_exports_are_named_and_tagged_after_the_project(c, ctx):
    from datetime import datetime
    from app.renderer import export_filename, export_title
    assert export_title("  Summer\n vlog\t2 ") == "Summer vlog 2"
    assert export_filename('Ep. 3: "Q&A" / live?', "mp4") == "Ep. 3 Q&A live.mp4"
    assert export_filename("Summer vlog", "mp3", (10, 12.5)) == "Summer vlog 0m10s-0m12.5s.mp3"
    assert export_filename(" ... ", "wav", fallback="render-ab12cd34") == "render-ab12cd34.wav"
    assert export_filename("x" * 300, "mp4").startswith("x" * 120) and len(export_filename("x" * 300, "mp4")) == 124
    h, w, _, d = ctx
    year = str(datetime.now().year)
    for fmt in ("mp4", "mp3", "wav"):
        pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Café: Ep 1"}, headers=h).json()
        c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl_two(ctx[2]).model_dump(), "base_revision": pr["revision"]}, headers=h)
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/render", json={"format": fmt, "start": 1.0, "end": 3.0}, headers=h)
        assert r.status_code == 202, r.text
        for _ in range(300):
            j = c.get(f"/api/v1/workspaces/{w}/jobs/{r.json()['id']}", headers=h).json()
            if j["status"] in ("done", "failed"):
                break
            time.sleep(0.4)
        assert j["status"] == "done", j
        got = c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h)
        assert "Caf" in got.headers["content-disposition"] and "Ep 1 0m1s-0m3s" in got.headers["content-disposition"].replace("%20", " "), got.headers["content-disposition"]
        f = d / f"tag.{fmt}"
        f.write_bytes(got.content)
        tags = format_tags(f)
        assert tags.get("title") == "Café: Ep 1", (fmt, tags)
        if fmt != "wav":
            assert tags.get("date", "").startswith(year), (fmt, tags)
