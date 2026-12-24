import json
import os
import subprocess
import tempfile
import time

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/ae.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import mediatools
from app.main import app
from app.timeline import Clip, TextSpec, Timeline, Track
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
FF = mediatools.find_bin("ffmpeg")
FP = mediatools.find_bin("ffprobe")


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def ctx(c, tmp_path_factory):
    d = tmp_path_factory.mktemp("ae")
    r = register(c, json={"email": "ae@x.com", "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=25:d=4", "-f", "lavfi", "-i", "sine=f=440:d=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(d / "av.mp4")], check=True)
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=320x180:r=25:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "mute.mp4")], check=True)
    ids = {n: c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{n}.mp4", open(d / f"{n}.mp4", "rb"))}, headers=h).json()["id"] for n in ("av", "mute")}
    return h, w, ids, d


def export(c, ctx, tl, fmt, expect=202):
    h, w, _, d = ctx
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "x"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
    r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/render", json={"format": fmt} if fmt else {}, headers=h)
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
    asset = next(a for a in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if a["id"] == j["result_asset_id"])
    f = d / f"{asset['id']}.{fmt or 'mp4'}"
    f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{asset['id']}/content", headers=h).content)
    return asset, f


def streams(f):
    r = subprocess.run([FP, "-v", "error", "-show_entries", "stream=codec_type,codec_name,sample_rate,channels", "-show_entries", "format=duration", "-of", "json", str(f)],
                       capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    return j["streams"], float(j["format"]["duration"])


def level_db(f):
    raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)


def timeline(ids, volume=1.0, extra_tracks=()):
    return Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="a", asset_id=ids["av"], start=0, duration=4, volume=volume)]), *extra_tracks])


def test_mp3_is_sound_only_with_the_mixed_audio(c, ctx):
    asset, f = export(c, ctx, timeline(ctx[2]), "mp3")
    assert asset["media_type"] == "audio" and asset["mime"] == "audio/mpeg" and asset["filename"].endswith(".mp3")
    st, dur = streams(f)
    assert [s["codec_type"] for s in st] == ["audio"], "no picture in the file"
    assert st[0]["codec_name"] == "mp3" and abs(dur - 4.0) < 0.15
    assert level_db(f) > -40, "the tone from the video clip is in there"


def test_wav_is_uncompressed_and_respects_clip_volume(c, ctx):
    full, f1 = export(c, ctx, timeline(ctx[2], 1.0), "wav")
    half, f2 = export(c, ctx, timeline(ctx[2], 0.5), "wav")
    st, dur = streams(f1)
    assert st[0]["codec_name"] == "pcm_s16le" and st[0]["sample_rate"] == "48000" and st[0]["channels"] == 2 and abs(dur - 4.0) < 0.05
    assert f1.read_bytes()[:4] == b"RIFF" and full["mime"] == "audio/wav"
    assert abs((level_db(f1) - level_db(f2)) - 6.0) < 0.6, "half volume is 6 dB lower, so the mix settings carry over"


def test_picture_only_and_text_timelines_still_export_as_silence_without_needing_a_font(c, ctx, monkeypatch):
    # a timeline with a silent video clip and a title: sound-only export must not need a font or fail on the picture
    monkeypatch.setattr(mediatools, "find_font", lambda: None)
    tl = Timeline(tracks=[Track(id="V1", kind="video", clips=[Clip(id="m", asset_id=ctx[2]["mute"], start=0, duration=2)]),
                          Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=TextSpec(content="Hello"))])])
    asset, f = export(c, ctx, tl, "mp3")
    st, dur = streams(f)
    assert [s["codec_type"] for s in st] == ["audio"] and abs(dur - 2.0) < 0.15 and level_db(f) < -60
    # the same timeline as a video still needs the font
    assert "font" in export(c, ctx, tl, "mp4", expect=503).json()["detail"].lower()


def test_default_is_still_a_video_and_bad_format_is_refused(c, ctx):
    asset, f = export(c, ctx, timeline(ctx[2]), None)
    assert asset["media_type"] == "video" and asset["mime"] == "video/mp4"
    assert "video" in [s["codec_type"] for s in streams(f)[0]]
    assert export(c, ctx, timeline(ctx[2]), "flac", expect=422).status_code == 422


def integrated_lufs(f):
    r = subprocess.run([FF, "-hide_banner", "-nostats", "-i", str(f), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    summary = r.stderr[r.stderr.rindex("Summary:"):]
    import re
    return float(re.search(r"I:\s+(-?[\d.]+) LUFS", summary).group(1)), float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary).group(1))


def test_exports_can_be_levelled_to_a_loudness_target(c, ctx):
    h, w, ids, d = ctx
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=12", "-af", "volume=0.05,tremolo=f=2:d=0.6", "-c:a", "pcm_s16le", str(d / "quiet.wav")], check=True)
    q = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("quiet.wav", open(d / "quiet.wav", "rb"))}, headers=h).json()["id"]
    tl = Timeline(tracks=[Track(id="A1", kind="audio", clips=[Clip(id="q", asset_id=q, start=0, duration=12)])])
    targets = {t["key"]: t for t in c.get(f"/api/v1/workspaces/{w}/loudness-targets", headers=h).json()}
    assert set(targets) == {"podcast", "youtube", "broadcast"} and targets["podcast"]["lufs"] == -16
    out = {}
    for key in ("", "podcast", "broadcast"):
        pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": f"loud {key or 'none'}"}, headers=h).json()
        c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": tl.model_dump(), "base_revision": pr["revision"]}, headers=h)
        r = c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/render", json={"format": "wav", "loudness": key}, headers=h)
        assert r.status_code == 202, r.text
        end = time.time() + 120
        while time.time() < end:
            j = c.get(f"/api/v1/workspaces/{w}/jobs/{r.json()['id']}", headers=h).json()
            if j["status"] in ("done", "failed"):
                break
            time.sleep(0.4)
        assert j["status"] == "done", j
        f = d / f"loud-{key or 'none'}.wav"
        f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content)
        out[key] = integrated_lufs(f)
        s, dur = streams(f)
        assert s[0]["sample_rate"] == "48000" and abs(dur - 12) < 0.1
    assert out[""][0] < -35                      # the quiet source, as mixed
    assert abs(out["podcast"][0] - -16) <= 1.5, out
    assert abs(out["broadcast"][0] - -23) <= 1.5, out
    assert out["podcast"][1] <= -1.0, out         # true peak stays under the ceiling (with a little margin)
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "bad"}, headers=h).json()
    assert c.post(f"/api/v1/workspaces/{w}/projects/{pr['id']}/render", json={"loudness": "loud"}, headers=h).status_code == 422


def test_mp3_cover_art_and_artist(c, ctx):
    h, w, ids, d = ctx
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=orange:s=2000x2000", "-frames:v", "1", str(d / "cover.png")], check=True)
    cov = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("cover.png", open(d / "cover.png", "rb"))}, headers=h).json()["id"]
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Episode 12"}, headers=h).json()
    c.patch(f"/api/v1/workspaces/{w}/projects/{pr['id']}", json={"document": timeline(ids).model_dump(), "base_revision": pr["revision"]}, headers=h)
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}/render"
    assert c.post(url, json={"format": "mp4", "cover_asset_id": cov}, headers=h).status_code == 422          # MP3 only
    assert c.post(url, json={"format": "mp3", "cover_asset_id": ids["av"]}, headers=h).status_code == 422    # not an image
    assert c.post(url, json={"format": "mp3", "cover_asset_id": "nope"}, headers=h).status_code == 422
    r = c.post(url, json={"format": "mp3", "cover_asset_id": cov, "artist": "The Sunday\nShow", "album": "Season 2"}, headers=h)
    assert r.status_code == 202, r.text
    end = time.time() + 120
    while time.time() < end:
        j = c.get(f"/api/v1/workspaces/{w}/jobs/{r.json()['id']}", headers=h).json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.4)
    assert j["status"] == "done", j
    f = d / "cover.mp3"
    f.write_bytes(c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content)
    p = json.loads(subprocess.run([FP, "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:stream_disposition=attached_pic",
                                   "-show_entries", "format_tags=title,artist,album", "-of", "json", str(f)], capture_output=True, text=True, check=True).stdout)
    v = next(s for s in p["streams"] if s["codec_type"] == "video")
    assert v["codec_name"] == "mjpeg" and v["width"] == 1400 and v["height"] == 1400 and v["disposition"]["attached_pic"] == 1
    assert p["format"]["tags"]["artist"] == "The Sunday Show" and p["format"]["tags"]["title"] == "Episode 12"
    assert p["format"]["tags"]["album"] == "Season 2"
    a, dur = streams(f)
    assert abs(dur - 4) < 0.15 and any(s["codec_name"] == "mp3" for s in a)
    # the plain MP3 export still has no picture
    _, plain = export(c, ctx, timeline(ids), "mp3")
    assert [s["codec_type"] for s in streams(plain)[0]] == ["audio"]
