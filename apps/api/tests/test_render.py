import io
import os
import subprocess
import tempfile
import time

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/r.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from app.renderer import AssetRef, build_command
from app.timeline import Clip, Timeline, Track
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")


def make_clip(path, color, secs, tone=None):
    args = [FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:r=25:d={secs}"]
    if tone:
        args += ["-f", "lavfi", "-i", f"sine=f={tone}:d={secs}", "-c:a", "aac"]
    subprocess.run(args + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(path)], check=True)


def pixel(path, t):
    r = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                        "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return tuple(r.stdout[:3])


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def ctx(c):
    r = register(c, json={"email": "r@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    ids = {}
    for name, color, tone in (("red", "red", 440), ("blue", "blue", None)):
        p = f"{_tmp}/{name}.mp4"
        make_clip(p, color, 2, tone)
        up = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{name}.mp4", open(p, "rb"))}, headers=h)
        assert up.status_code == 201, up.text
        ids[name] = up.json()
    return h, w, ids


def wait(c, h, w, jid, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json()
        if j["status"] in ("done", "failed", "cancelled"):
            return j
        time.sleep(0.5)
    raise AssertionError(f"render timed out: {j}")


def test_probe_on_upload(ctx):
    _, _, ids = ctx
    m = ids["red"]["meta"]
    assert abs(m["duration"] - 2.0) < 0.2 and m["width"] == 640 and m["has_audio"] is True
    assert ids["blue"]["meta"]["has_audio"] is False


def test_render_real_media(c, ctx):
    h, w, ids = ctx
    tl = {"width": 640, "height": 360, "fps": 25, "tracks": [
        {"id": "v1", "kind": "video", "clips": [
            {"id": "a", "asset_id": ids["red"]["id"], "start": 0, "duration": 2},
            {"id": "b", "asset_id": ids["blue"]["id"], "start": 3, "duration": 2}]}]}
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "R"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.patch(url, json={"document": {"width": 1, "bogus": 1, "tracks": "x"}, "base_revision": 1},
                   headers=h).status_code == 422
    assert c.patch(url, json={"document": tl, "base_revision": 1}, headers=h).status_code == 200
    job = c.post(url + "/render", json={"hardware": False}, headers=h)
    assert job.status_code == 202, job.text
    j = wait(c, h, w, job.json()["id"])
    assert j["status"] == "done", j
    asset = next(a for a in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()
                 if a["id"] == j["result_asset_id"])
    assert asset["source"] == "render" and abs(asset["meta"]["duration"] - 5.0) < 0.3
    assert asset["meta"]["has_audio"] and asset["meta"]["width"] == 640
    out = f"{_tmp}/out.mp4"
    open(out, "wb").write(c.get(f"/api/v1/workspaces/{w}/assets/{asset['id']}/content", headers=h).content)
    r, g, b = pixel(out, 1.0)
    assert r > 200 and g < 60 and b < 60, "expected red at 1s"
    assert max(pixel(out, 2.5)) < 40, "expected black gap at 2.5s"
    r, g, b = pixel(out, 4.0)
    assert b > 200 and r < 60, "expected blue at 4s"


def test_speed_and_vertical_preset(c, ctx):
    h, w, ids = ctx
    tl = {"tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": "a", "asset_id": ids["red"]["id"], "start": 0, "duration": 1, "speed": 2.0}]}]}
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "S"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    c.patch(url, json={"document": tl, "base_revision": 1}, headers=h)
    j = wait(c, h, w, c.post(url + "/render", json={"preset": "vertical-1080", "hardware": False},
                             headers=h).json()["id"])
    assert j["status"] == "done", j
    a = next(a for a in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if a["id"] == j["result_asset_id"])
    assert (a["meta"]["width"], a["meta"]["height"]) == (1080, 1920)
    assert abs(a["meta"]["duration"] - 1.0) < 0.3


def test_failed_job_not_counted_and_validation(c, ctx):
    h, w, ids = ctx
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "E"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.post(url + "/render", json={}, headers=h).status_code == 422  # empty timeline
    bad = {"tracks": [{"id": "v", "kind": "video", "clips": [{"id": "a", "asset_id": "nope", "start": 0, "duration": 1}]}]}
    c.patch(url, json={"document": bad, "base_revision": 1}, headers=h)
    assert c.post(url + "/render", json={}, headers=h).status_code == 422  # unknown asset
    assert c.post(url + "/render", json={"preset": "8k"}, headers=h).status_code == 422


def test_cancel(c, ctx):
    h, w, ids = ctx
    big = {"width": 1920, "height": 1080, "fps": 30, "tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": f"c{i}", "asset_id": ids["red"]["id"], "start": i * 2, "duration": 2} for i in range(60)]}]}
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "C"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.patch(url, json={"document": big, "base_revision": 1}, headers=h).status_code == 200
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    time.sleep(2)
    c.post(f"/api/v1/workspaces/{w}/jobs/{jid}/cancel", headers=h)
    assert wait(c, h, w, jid)["status"] == "cancelled"


def test_overlap_rejected_and_command_is_pure():
    with pytest.raises(ValueError):
        Timeline(tracks=[Track(id="a", kind="audio", clips=[
            Clip(id="1", asset_id="x", start=0, duration=2), Clip(id="2", asset_id="x", start=1, duration=2)])])
    tl = Timeline(tracks=[Track(id="v", kind="video", clips=[Clip(id="1", asset_id="x", start=0, duration=1)])])
    cmd, d = build_command(tl, {"x": AssetRef("/m.mp4", "video", True)}, "o.mp4", "libx264", [])
    assert d == 1.0 and "-filter_complex" in cmd


def test_hardware_encoder_path(c, ctx):
    """Uses h264_qsv/nvenc where this machine has it, else falls back to libx264."""
    h, w, ids = ctx
    tl = {"tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": "a", "asset_id": ids["red"]["id"], "start": 0, "duration": 2}]}]}
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "H"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    c.patch(url, json={"document": tl, "base_revision": 1}, headers=h)
    j = wait(c, h, w, c.post(url + "/render", json={"preset": "720p", "hardware": True}, headers=h).json()["id"])
    assert j["status"] == "done", j


def test_thumbnail_and_waveform(c, ctx):
    h, w, ids = ctx
    base = f"/api/v1/workspaces/{w}/assets"
    tok = c.get("/api/v1/auth/media-token", headers=h).json()["access_token"]
    r = c.get(f"{base}/{ids['red']['id']}/thumb", params={"t": tok})
    assert r.status_code == 200 and r.content[:3] == b"\xff\xd8\xff"
    end = time.time() + 30
    while (r := c.get(f"{base}/{ids['red']['id']}/waveform", headers=h)).status_code == 202 and time.time() < end:
        time.sleep(0.1)  # built in the background after upload
    wf = r.json()  # 2 s sine tone
    assert wf["peaks_per_second"] == 50 and 95 <= len(wf["peaks"]) <= 105
    assert 28 <= max(wf["peaks"]) <= 36, "FFmpeg sine is 1/8 full scale = ~32 of 255"
    assert c.get(f"{base}/{ids['blue']['id']}/waveform", headers=h).status_code == 404  # no audio
    assert c.get(f"{base}/{ids['red']['id']}/thumb").status_code == 401


def avg_color(path, t, crop):
    r = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                        "-vf", f"crop={crop},scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return tuple(r.stdout[:3])


def test_text_clip_burned_in(c, ctx):
    h, w, ids = ctx
    tl = {"width": 1280, "height": 720, "fps": 25, "tracks": [
        {"id": "T1", "kind": "text", "clips": [{"id": "t", "start": 1, "duration": 1, "text": {
            "content": "HELLO: 100% 'quoted' [x],y;z", "size": 200, "color": "#ff0000", "position": "center", "box": False}}]},
        {"id": "V1", "kind": "video", "clips": [{"id": "v", "asset_id": ids["blue"]["id"], "start": 0, "duration": 3}]}]}
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "TXT"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.patch(url, json={"document": tl, "base_revision": 1}, headers=h).status_code == 200
    j = wait(c, h, w, c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"])
    assert j["status"] == "done", j
    out = f"{_tmp}/text.mp4"
    open(out, "wb").write(c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content)
    crop = "900:250:190:235"
    on, off = avg_color(out, 1.5, crop), avg_color(out, 0.5, crop)
    assert on[0] > off[0] + 8, f"red text should raise red channel: on={on} off={off}"


def test_text_track_validation(c, ctx):
    h, w, ids = ctx
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "BAD"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    def put(tl, rev=1):
        return c.patch(url, json={"document": tl, "base_revision": rev}, headers=h).status_code
    bad_color = {"tracks": [{"id": "T", "kind": "text", "clips": [{"id": "t", "start": 0, "duration": 1,
                 "text": {"content": "x", "color": "red'];evil"}}]}]}
    assert put(bad_color) == 422  # color is injected into a filtergraph: must be strict hex
    no_text = {"tracks": [{"id": "T", "kind": "text", "clips": [{"id": "t", "start": 0, "duration": 1}]}]}
    assert put(no_text) == 422
    text_on_video = {"tracks": [{"id": "V", "kind": "video", "clips": [{"id": "t", "start": 0, "duration": 1,
                     "asset_id": ids["red"]["id"], "text": {"content": "x"}}]}]}
    assert put(text_on_video) == 422


def _settle(c, h, w, tl_doc, name):
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": name}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.patch(url, json={"document": tl_doc, "base_revision": 1}, headers=h).status_code == 200
    j = wait(c, h, w, c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"])
    assert j["status"] == "done", j
    out = f"{_tmp}/{name}.mp4"
    open(out, "wb").write(c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content)
    return out


def test_crossfade_and_fade_from_black(c, ctx):
    h, w, ids = ctx
    R, B = ids["red"]["id"], ids["blue"]["id"]
    out = _settle(c, h, w, {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "V", "kind": "video", "clips": [
        {"id": "r", "asset_id": R, "start": 0, "duration": 2, "muted": True},
        {"id": "b", "asset_id": B, "start": 1, "duration": 2, "fade_in": 1}]}]}, "xfade")
    r0, g0, b0 = pixel(out, 0.5)
    rm, gm, bm = pixel(out, 1.5)   # halfway through the crossfade: both colours present
    r2, g2, b2 = pixel(out, 2.8)
    assert r0 > 200 and b0 < 60
    assert rm > 60 and bm > 60, f"crossfade midpoint should mix red and blue, got {(rm, gm, bm)}"
    assert b2 > 200 and r2 < 60
    out2 = _settle(c, h, w, {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "V", "kind": "video", "clips": [
        {"id": "r", "asset_id": R, "start": 0, "duration": 2, "fade_in": 1, "fade_out": 1}]}]}, "fadeblack")
    assert max(pixel(out2, 0.1)) < 60 and pixel(out2, 1.0)[0] > 180 and max(pixel(out2, 1.9)) < 60


def test_audio_fade_out(c, ctx):
    h, w, ids = ctx
    out = _settle(c, h, w, {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "V", "kind": "video", "clips": [
        {"id": "r", "asset_id": ids["red"]["id"], "start": 0, "duration": 2, "fade_out": 1.0}]}]}, "afade")
    def level(ss):
        r = subprocess.run([FF, "-hide_banner", "-ss", str(ss), "-t", "0.2", "-i", out, "-af", "volumedetect",
                            "-vn", "-f", "null", "-"], capture_output=True, text=True)
        return float([l for l in r.stderr.splitlines() if "max_volume" in l][0].split(":")[1].split()[0])
    assert level(0.2) > level(1.8) + 10, "audio should be much quieter at the end of a fade-out"


def test_hidden_track_and_fade_validation(c, ctx):
    h, w, ids = ctx
    R, B = ids["red"]["id"], ids["blue"]["id"]
    out = _settle(c, h, w, {"width": 640, "height": 360, "fps": 25, "tracks": [
        {"id": "V1", "kind": "video", "clips": [{"id": "r", "asset_id": R, "start": 0, "duration": 2}]},
        {"id": "V2", "kind": "video", "hidden": True, "clips": [{"id": "b", "asset_id": B, "start": 0, "duration": 5}]}]}, "hid")
    meta = mediatools.probe(out)
    assert abs(meta["duration"] - 2.0) < 0.3, "hidden track must not extend or appear in export"
    assert pixel(out, 1.0)[0] > 200
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "FV"}, headers=h).json()
    bad = {"tracks": [{"id": "V", "kind": "video", "clips": [
        {"id": "r", "asset_id": R, "start": 0, "duration": 1, "fade_in": 0.8, "fade_out": 0.8}]}]}
    assert c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": bad, "base_revision": 1},
                   headers=h).status_code == 422


def test_proxy_generated_for_large_video(c, ctx):
    h, w, _ = ctx
    p = f"{_tmp}/big.mp4"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=25:d=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", p], check=True)
    up = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("big.mp4", open(p, "rb"))}, headers=h).json()
    tok = c.get("/api/v1/auth/media-token", headers=h).json()["access_token"]
    url = f"/api/v1/workspaces/{w}/assets/{up['id']}"
    end = time.time() + 60
    while time.time() < end and c.get(url + "/proxy", params={"t": tok}).status_code != 200:
        time.sleep(0.5)
    r = c.get(url + "/proxy", params={"t": tok})
    assert r.status_code == 200
    open(f"{_tmp}/proxy.mp4", "wb").write(r.content)
    assert mediatools.probe(f"{_tmp}/proxy.mp4")["height"] == 540
    meta = next(a for a in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if a["id"] == up["id"])["meta"]
    assert meta.get("proxy") == "ready"
    small = c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()
    assert all(a["meta"].get("proxy") != "ready" for a in small if a["meta"].get("height", 0) <= 720)


def test_crossfade_independent_of_clip_array_order(c, ctx):
    h, w, ids = ctx
    R, B = ids["red"]["id"], ids["blue"]["id"]
    # blue (later start, fading in) listed FIRST in the array: it must still draw on top.
    out = _settle(c, h, w, {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "V", "kind": "video", "clips": [
        {"id": "b", "asset_id": B, "start": 1, "duration": 2, "fade_in": 1},
        {"id": "r", "asset_id": R, "start": 0, "duration": 2, "muted": True}]}]}, "xfade-order")
    rm, _, bm = pixel(out, 1.5)
    assert rm > 60 and bm > 60, f"crossfade must survive reordered clips, got r={rm} b={bm}"


def test_reexport_of_identical_timeline_reuses_asset(c):
    # own workspace: the shared one has used up the Free plan's monthly export cap by now
    r = register(c, json={"email": "same@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    p = f"{_tmp}/same.mp4"
    make_clip(p, "blue", 1)
    up = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("s.mp4", open(p, "rb"))}, headers=h).json()
    tl = {"width": 320, "height": 180, "fps": 25, "tracks": [{"id": "V", "kind": "video", "clips": [
        {"id": "r", "asset_id": up["id"], "start": 0, "duration": 1}]}]}
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "SAME"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    c.patch(url, json={"document": tl, "base_revision": 1}, headers=h)
    results = []
    for _ in range(2):
        j = wait(c, h, w, c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"])
        assert j["status"] == "done", j  # previously: IntegrityError on the 2nd export
        results.append(j["result_asset_id"])
    assert results[0] == results[1]


def test_enhance_audio_only_when_asked():
    def cmd_for(enh):
        tl = Timeline(tracks=[Track(id="v", kind="video", clips=[Clip(id="1", asset_id="x", start=0, duration=2, enhance=enh, volume=0.5)])])
        return " ".join(build_command(tl, {"x": AssetRef("/m.mp4", "video", True)}, "o.mp4", "libx264", [])[0])
    on, off = cmd_for(True), cmd_for(False)
    assert "afftdn" in on and "loudnorm" in on and "highpass" in on
    assert "afftdn" not in off and "loudnorm" not in off
    assert on.index("loudnorm") < on.index("volume=0.5"), "clean-up first, then the user's own volume"
    assert Clip(id="z", asset_id="x", start=0, duration=1).enhance is False  # old documents keep working


def test_ducking_graph():
    def graph(duck_music=True, with_voice=True):
        tracks = [Track(id="m", kind="audio", clips=[Clip(id="m1", asset_id="mu", start=0, duration=5, duck=duck_music)])]
        if with_voice:
            tracks.insert(0, Track(id="v", kind="video", clips=[Clip(id="v1", asset_id="x", start=0, duration=5)]))
        cmd = build_command(Timeline(tracks=tracks), {"x": AssetRef("/m.mp4", "video", True), "mu": AssetRef("/m.wav", "audio", True)}, "o.mp4", "libx264", [])[0]
        return " ".join(cmd)
    g = graph()
    assert "sidechaincompress" in g and "asplit=2" in g
    assert g.count("sidechaincompress") == 1
    assert "sidechaincompress" not in graph(duck_music=False)          # off by default
    assert "sidechaincompress" not in graph(with_voice=False)           # nothing to duck under: plays normally, no broken graph
    assert Clip(id="z", asset_id="x", start=0, duration=1).duck is False
    # two music clips, each gets its own compressor from the shared voice mix
    tl = Timeline(tracks=[Track(id="v", kind="video", clips=[Clip(id="v1", asset_id="x", start=0, duration=9)]),
                          Track(id="m", kind="audio", clips=[Clip(id="m1", asset_id="mu", start=0, duration=4, duck=True), Clip(id="m2", asset_id="mu", start=5, duration=4, duck=True)])])
    g2 = " ".join(build_command(tl, {"x": AssetRef("/m.mp4", "video", True), "mu": AssetRef("/m.wav", "audio", True)}, "o.mp4", "libx264", [])[0])
    assert g2.count("sidechaincompress") == 2 and "asplit=3" in g2


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_ducking_depth_limits_how_far_music_dips(tmp_path):
    """A real WAV export of music (a steady 220 Hz tone) under a "voice" (a steady 1 kHz tone at 0.5; FFmpeg's sine source is 1/8 before the volume), at each depth: full ducks it as before,
    deep twice as far (in dB) and light much less (at most 9.5 dB: a third is kept un-ducked); with no voice, none changes it."""
    import numpy as np
    ff = mediatools.find_bin("ffmpeg")
    mu, vo = tmp_path / "mu.wav", tmp_path / "vo.wav"
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=6,volume=0.4", "-ac", "2", str(mu)], check=True)
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=1000:d=6,volume=4", "-ac", "2", str(vo)], check=True)

    def music_db(depth, voice=True, duck=True):
        tracks = [Track(id="m", kind="audio", clips=[Clip(id="m1", asset_id="mu", start=0, duration=6, duck=duck, duck_depth=depth)])]
        if voice:
            tracks.insert(0, Track(id="v", kind="audio", clips=[Clip(id="v1", asset_id="vo", start=0, duration=6)]))
        out = tmp_path / f"{depth}{voice}{duck}.wav"
        cmd, _ = build_command(Timeline(tracks=tracks), {"mu": AssetRef(str(mu), "audio", True), "vo": AssetRef(str(vo), "audio", True)},
                               str(out), "", [], ffmpeg=ff, audio_only="wav", chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-i", str(out), "-f", "f32le", "-ac", "1", "-ar", "48000", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, np.float32)[48000 * 2:48000 * 5].astype(float)   # the steady middle
        tone = np.exp(-2j * np.pi * 220 * np.arange(len(a)) / 48000)
        return 20 * np.log10(2 * abs((a * tone).mean()) + 1e-9)   # the 220 Hz tone's own level: the noise averages out

    alone = music_db("full", voice=False)
    # the reference is the same mix without ducking: the export's limiter (a loud voice) then acts on both alike
    ref = music_db("full", duck=False)
    dips = {d: ref - music_db(d) for d in ("light", "full", "deep")}
    print("dips (dB)", {k: round(v, 1) for k, v in dips.items()}, "light alone", round(alone - music_db("light", voice=False), 2))
    assert abs(alone - music_db("light", voice=False)) < 0.5 and abs(alone - music_db("deep", voice=False)) < 0.5, "no voice: no dip"
    assert dips["full"] > 15, "full: the usual dip, deep under a loud voice"
    assert abs(dips["deep"] - dips["full"] * 2) < 2, "deep: twice"
    assert 0.3 * dips["full"] < dips["light"] < 9.6, "light: much less, never past 9.5 dB"
    # light with an ordinary dip of 12 dB: a third dry plus two thirds at a quarter -> half the level, 6 dB
    assert abs(20 * np.log10(1 / 3 + 2 / 3 * 10 ** (-12 / 20)) + 6.0) < 0.1


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_ducking_sensitivity_sets_how_quiet_a_voice_still_ducks(tmp_path):
    """A soft "voice" (a 1 kHz tone at 0.04, RMS 0.028: just over the usual threshold of 0.02): usual barely dips the
    music, high sensitivity dips it well, low (threshold 0.06) not at all. Measured on the 220 Hz music tone alone."""
    import numpy as np
    ff = mediatools.find_bin("ffmpeg")
    mu, vo = tmp_path / "mu.wav", tmp_path / "vo.wav"
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=6,volume=0.4", "-ac", "2", str(mu)], check=True)
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=1000:d=6,volume=0.32", "-ac", "2", str(vo)], check=True)   # 1/8 x 0.32 = 0.04

    def music_db(sense, duck=True):
        tracks = [Track(id="v", kind="audio", clips=[Clip(id="v1", asset_id="vo", start=0, duration=6)]),
                  Track(id="m", kind="audio", clips=[Clip(id="m1", asset_id="mu", start=0, duration=6, duck=duck, duck_sense=sense)])]
        out = tmp_path / f"{sense}{duck}.wav"
        cmd, _ = build_command(Timeline(tracks=tracks), {"mu": AssetRef(str(mu), "audio", True), "vo": AssetRef(str(vo), "audio", True)},
                               str(out), "", [], ffmpeg=ff, audio_only="wav", chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-i", str(out), "-f", "f32le", "-ac", "1", "-ar", "48000", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, np.float32)[48000 * 2:48000 * 5].astype(float)
        return 20 * np.log10(2 * abs((a * np.exp(-2j * np.pi * 220 * np.arange(len(a)) / 48000)).mean()) + 1e-9)

    ref = music_db("usual", duck=False)
    dips = {s: ref - music_db(s) for s in ("high", "usual", "low")}
    print("dips (dB)", {k: round(v, 1) for k, v in dips.items()})
    assert dips["low"] < 0.3, "low: a soft voice doesn't dip it"
    assert dips["usual"] < 4, "usual: barely, just over the threshold"
    assert dips["high"] > dips["usual"] + 5, "high: a soft voice dips it well"


def test_export_length_limit_and_time_limit(c, ctx, monkeypatch):
    """Plans cap how long one export may be (refused before a job exists); a running export that overruns its time
    limit is stopped and marked failed, so nothing is charged."""
    from app import jobs
    from app.config import settings
    from app.db import SessionLocal
    from app.models import Plan, Workspace
    h, w, ids = ctx
    tl = {"tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": f"c{i}", "asset_id": ids["red"]["id"], "start": i * 2, "duration": 2} for i in range(45)]}]}   # 90 s
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Long"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.patch(url, json={"document": tl, "base_revision": 1}, headers=h).status_code == 200
    with SessionLocal() as db:
        plan = db.get(Plan, db.get(Workspace, w).plan_key)
        saved = dict(plan.limits)
        assert saved["max_export_minutes"] == 30, "seeded with the plan"
        plan.limits = {**saved, "max_export_minutes": 1, "exports": 1000}   # earlier tests used up the free exports
        db.commit()
    try:
        from app.models import Job
        count = lambda: SessionLocal().query(Job).filter(Job.workspace_id == w).count()
        before = count()
        r = c.post(url + "/render", json={"hardware": False}, headers=h)
        assert r.status_code == 402 and "1.5 min long" in r.json()["detail"] and "up to 1 min" in r.json()["detail"]
        assert count() == before, "no job was created"
        ok = c.post(url + "/render", json={"hardware": False, "start": 0, "end": 30, "format": "mp3"}, headers=h)
        assert ok.status_code in (200, 201, 202), "a range inside the limit is allowed"
        assert wait(c, h, w, ok.json()["id"])["status"] == "done"
        with SessionLocal() as db:
            db.get(Plan, db.get(Workspace, w).plan_key).limits = {**saved, "exports": 1000}
            db.commit()
        _overrun(c, h, w, url, monkeypatch)
    finally:
        with SessionLocal() as db:
            db.get(Plan, db.get(Workspace, w).plan_key).limits = saved
            db.commit()


def _overrun(c, h, w, url, monkeypatch):
    from app import jobs
    from app.config import settings
    assert jobs.time_limit(10) == settings.render_time_floor_s, "short exports get the floor"
    assert jobs.time_limit(10 ** 6) == settings.render_time_ceiling_s, "never longer than the ceiling"
    monkeypatch.setattr(settings, "render_time_floor_s", 0)
    monkeypatch.setattr(settings, "render_time_factor", 0.005)    # 90 s of video -> stopped after about half a second
    j = wait(c, h, w, c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"])
    assert j["status"] == "failed" and j["error"].startswith("Stopped: the export was still running"), j
