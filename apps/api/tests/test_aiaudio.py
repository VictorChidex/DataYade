import io
import sys
import types
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import aiaudio, audiojobs, transcribe
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.mediatools import find_bin
from app.models import Asset, Plan, Workspace
from tests.signup import register

PW = "correct-horse-1"


def wav(seconds=2.0, rate=48000) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.sin(np.arange(int(seconds * rate)) * 2 * np.pi * 220 / rate) * 6000).astype("<i2").tobytes())
    return b.getvalue()


class FakeVoice:
    name = "fake-kokoro"

    def __init__(self):
        self.ready, self.calls, self.fail = True, [], None

    def status(self):
        return (True, "") if self.ready else (False, "No voice model on this computer yet")

    def voices(self):
        return list(aiaudio.VOICES)

    def speak(self, text, voice, speed, out_wav):
        self.calls.append((text, voice, speed))
        if self.fail:
            raise self.fail
        out_wav.write_bytes(wav(1.5, 24000))
        return 1.5


class FakeClean:
    name = "fake-deepfilter"

    def __init__(self):
        self.ready, self.calls = True, []

    def status(self):
        return (True, "") if self.ready else (False, "The voice clean-up program isn't on this computer yet")

    def clean(self, in_wav, out_dir):
        self.calls.append(in_wav.name)
        with wave.open(str(in_wav)) as w:
            assert w.getframerate() == 48000 and w.getnchannels() == 1, "the model gets 48 kHz mono"
        out = out_dir / in_wav.name
        out.write_bytes(wav(2.0))
        return out


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def fakes(monkeypatch):
    v, cl = FakeVoice(), FakeClean()
    monkeypatch.setattr(aiaudio, "get_voice", lambda: v)
    monkeypatch.setattr(aiaudio, "get_clean", lambda: cl)
    monkeypatch.setattr(aiaudio, "enqueue", audiojobs.run)   # run at once, in the request, for the test
    return v, cl


def setup(c, email):
    r = register(c, json={"email": email, "password": PW, "name": "T"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    return h, w, f"/api/v1/workspaces/{w}/ai-audio"


needs_ffmpeg = pytest.mark.skipif(not find_bin("ffmpeg"), reason="FFmpeg not installed")


def test_not_set_up_says_why(c, fakes):
    v, cl = fakes
    v.ready = cl.ready = False
    h, w, url = setup(c, "ai-aud1@x.com")
    s = c.get(url, headers=h).json()
    assert s["voice"]["ready"] is False and "voice model" in s["voice"]["reason"] and s["clean"]["ready"] is False
    assert s["voice"]["limit_minutes"] == 10 and s["voice"]["used_seconds"] == 0   # the free plan, new workspace
    assert c.post(url + "/voice", json={"text": "Hello there"}, headers=h).status_code == 503 and v.calls == []


@needs_ffmpeg
def test_a_voiceover_lands_in_the_media_library(c, fakes):
    v, _ = fakes
    h, w, url = setup(c, "ai-aud2@x.com")
    r = c.post(url + "/voice", json={"text": "  Welcome   to the show!  ", "voice": "bm_george", "speed": 1.1}, headers=h)
    assert r.status_code == 202, r.text
    j = c.get(f"{url}/{r.json()['id']}", headers=h).json()
    assert j["status"] == "ready" and j["asset_id"] and j["result_seconds"] == 1.5, j
    assert v.calls == [("Welcome to the show!", "bm_george", 1.1)]
    with SessionLocal() as db:
        a = db.get(Asset, j["asset_id"])
        assert a.media_type == "audio" and a.mime == "audio/mp4" and a.source == "ai" and a.tags == ["ai", "ai-voice"]
        assert a.filename == "voice-welcome-to-the-show.m4a" and a.meta["voice"] == "bm_george" and a.meta["duration"] > 1
    s = c.get(url, headers=h).json()
    assert s["voice"]["used_seconds"] == 2 and s["jobs"][0]["kind"] == "voice"
    assert c.get("/api/v1/notifications", headers=h).json()["items"][0]["kind"] == "voice.ready"


def test_voice_requests_are_checked_and_limited(c, fakes):
    h, w, url = setup(c, "ai-aud3@x.com")
    for bad in ({"text": "x"}, {"text": "x" * 3001}, {"text": "hello", "voice": "nobody"}, {"text": "hello", "speed": 3}):
        assert c.post(url + "/voice", json=bad, headers=h).status_code == 422, bad
    with SessionLocal() as db:
        plan = db.get(Plan, db.get(Workspace, w).plan_key)
        old = dict(plan.limits)
        plan.limits = {**old, "ai_voice_minutes": 1}
        db.commit()
    try:   # about 3000 characters is over 3 minutes of speech: more than 1 minute allowed
        r = c.post(url + "/voice", json={"text": "word " * 600}, headers=h)
        assert r.status_code == 402 and "1 minutes" in r.json()["detail"]
    finally:
        with SessionLocal() as db:
            plan = db.get(Plan, db.get(Workspace, w).plan_key)
            plan.limits = old
            db.commit()
    other, w2, _ = setup(c, "ai-aud4@x.com")
    assert c.get(url, headers=other).status_code == 404


@needs_ffmpeg
def test_clean_up_makes_a_new_copy_and_keeps_the_original(c, fakes):
    _, cl = fakes
    h, w, url = setup(c, "ai-aud5@x.com")
    a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("interview.wav", io.BytesIO(wav(2.0, 44100)))}, headers=h).json()
    r = c.post(url + "/clean", json={"asset_id": a["id"]}, headers=h)
    assert r.status_code == 202, r.text
    j = c.get(f"{url}/{r.json()['id']}", headers=h).json()
    assert j["status"] == "ready" and j["asset_id"] != a["id"] and cl.calls == ["in.wav"], j
    with SessionLocal() as db:
        new, orig = db.get(Asset, j["asset_id"]), db.get(Asset, a["id"])
        assert new.filename == "interview (voice cleaned).m4a" and new.tags == ["ai", "cleaned"] and new.meta["cleaned_from"] == a["id"]
        assert orig is not None and orig.filename == "interview.wav"
    assert c.post(url + "/clean", json={"asset_id": "nope"}, headers=h).status_code == 404
    other, w2, url2 = setup(c, "ai-aud6@x.com")
    assert c.post(url2 + "/clean", json={"asset_id": a["id"]}, headers=other).status_code == 404


def test_whisper_uses_the_gpu_only_when_pytorch_sees_one(monkeypatch):
    monkeypatch.setattr(settings, "transcribe_device", "auto")
    fake = types.ModuleType("torch")
    fake.__file__ = str(settings.tools_dir / "no-such" / "torch" / "__init__.py")
    fake.cuda = types.SimpleNamespace(is_available=lambda: True)
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert transcribe.pick_device() == "cuda"
    fake.cuda = types.SimpleNamespace(is_available=lambda: False)
    assert transcribe.pick_device() == "cpu"
    monkeypatch.setattr(settings, "transcribe_device", "cuda")
    with pytest.raises(transcribe.EngineUnavailable):
        transcribe.pick_device()
    monkeypatch.setattr(settings, "transcribe_device", "cpu")
    fake.cuda = types.SimpleNamespace(is_available=lambda: True)
    assert transcribe.pick_device() == "cpu"


def test_the_real_engines_report_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "voice_model_dir", tmp_path / "kokoro")
    monkeypatch.setattr(settings, "tools_dir", tmp_path / "tools")
    monkeypatch.setattr(settings, "deepfilter_bin", "")
    ok, why = aiaudio.KokoroEngine().status()
    assert ok is False and "No voice model" in why
    ok, why = aiaudio.DeepFilterEngine().status()
    assert ok is False and "clean-up program" in why
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "deep-filter-0.5.6-x86_64-pc-windows-msvc.exe").write_bytes(b"MZ")
    assert aiaudio.DeepFilterEngine().status() == (True, "")
