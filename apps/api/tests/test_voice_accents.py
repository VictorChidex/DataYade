"""AI voice in many English accents: the Piper voices, their accent labels and licences, the non-commercial switch,
and real voiceovers made by Piper on this machine (skipped where Piper or its voices aren't installed)."""
import json
import wave

import pytest
from fastapi.testclient import TestClient

from app import aiaudio, audiojobs
from app.config import settings
from app.main import app
from app.db import SessionLocal
from app.mediatools import find_bin
from app.models import Asset
from tests.signup import register

piper_here = pytest.mark.skipif(not aiaudio.piper_bin() or not aiaudio.PiperEngine().voices(), reason="Piper or its voices not installed")


def test_catalogue():
    assert all(len(k) <= 20 for k in aiaudio.VOICES), "voice ids fit the job table's column"
    accents = {v["accent"] for v in aiaudio.VOICE_INFO.values()}
    for a in ("American", "Canadian", "Scottish", "Welsh", "Irish", "Northern Irish", "Indian", "South African", "Australian",
              "New Zealand", "English (southern England)", "Chinese (Mandarin) speaker", "Korean speaker", "Spanish speaker"):
        assert a in accents, a
    for k, v in aiaudio.VOICE_INFO.items():
        assert v["licence"] and v["gender"] in ("female", "male")
        assert v["noncommercial"] == (v.get("model") == "l2"), k
    assert aiaudio.VOICES["p:vctk:p248"] == "Indian, female 1" and aiaudio.voice_licence("p:vctk:p248").startswith("VCTK, CC BY 4.0")


def test_speakers_are_in_their_voice_files():
    for k, (_, _, model, speaker) in aiaudio._P.items():
        meta = settings.piper_model_dir / f"{aiaudio.PIPER_MODELS[model][0]}.onnx.json"
        if not meta.exists():
            continue
        ids = json.loads(meta.read_text(encoding="utf-8")).get("speaker_id_map", {})
        assert (speaker in ids) if speaker else not ids or len(ids) == 1, k


@piper_here
def test_non_commercial_voices_only_when_allowed(monkeypatch):
    e = aiaudio.PiperEngine()
    assert not any(v.startswith("p:l2:") for v in e.voices())
    monkeypatch.setattr(settings, "voice_noncommercial", True)
    have_l2 = (settings.piper_model_dir / "en_US-l2arctic-medium.onnx").exists()
    assert any(v.startswith("p:l2:") for v in e.voices()) == have_l2


@piper_here
def test_piper_speaks_in_accents(tmp_path):
    e = aiaudio.PiperEngine()
    lens = {}
    for vid in ("p:vctk:p248", "p:vctk:p314", "p:arctic:awb", "p:alba"):
        if vid not in e.voices():
            continue
        out = tmp_path / f"{vid.replace(':', '_')}.wav"
        lens[vid] = e.speak("Welcome to the show. Today we talk about video.", vid, 1.0, out)
        with wave.open(str(out)) as w:
            assert w.getnchannels() == 1 and w.getframerate() == 22050
        assert 1.5 < lens[vid] < 8, (vid, lens[vid])
    fast = e.speak("Welcome to the show. Today we talk about video.", "p:vctk:p248", 2.0, tmp_path / "fast.wav")
    assert 0.55 < fast / lens["p:vctk:p248"] < 0.8, "twice the speed: the words are spoken twice as fast (pauses keep their length)"
    with pytest.raises(aiaudio.EngineUnavailable):
        e.speak("hi", "p:l2:LXC" if not settings.voice_noncommercial else "nope", 1.0, tmp_path / "x.wav")


@piper_here
@pytest.mark.skipif(not find_bin("ffmpeg"), reason="FFmpeg not installed")
def test_an_accent_voiceover_through_the_api(monkeypatch):
    monkeypatch.setattr(aiaudio, "enqueue", audiojobs.run)
    with TestClient(app) as c:
        r = register(c, json={"email": "accent-voice@x.com", "password": "correct-horse-1", "name": "T"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
        url = f"/api/v1/workspaces/{w}/ai-audio"
        s = c.get(url, headers=h).json()["voice"]
        assert s["ready"] is True
        sa = next(v for v in s["voices"] if v["id"] == "p:vctk:p314")
        assert sa["accent"] == "South African" and sa["gender"] == "female" and sa["noncommercial"] is False
        assert not any(v["id"].startswith("p:l2:") for v in s["voices"])
        assert c.post(url + "/voice", json={"text": "Hello there", "voice": "p:l2:LXC"}, headers=h).status_code == 422   # hidden voice
        r = c.post(url + "/voice", json={"text": "Good morning from Cape Town.", "voice": "p:vctk:p314"}, headers=h)
        assert r.status_code == 202, r.text
        j = c.get(f"{url}/{r.json()['id']}", headers=h).json()
        assert j["status"] == "ready" and j["result_seconds"] > 1, j
        with SessionLocal() as db:
            a = db.get(Asset, j["asset_id"])
            assert a.meta["voice"] == "p:vctk:p314" and a.meta["licence"].startswith("VCTK") and a.meta["duration"] > 1, a.meta


def test_words_heard_in_silence_are_dropped():
    import numpy as np
    from app import transcribe
    sr = transcribe.SAMPLE_RATE
    speech = (0.1 * np.sin(np.arange(sr * 10) * 0.05)).astype(np.float32)   # 10 s of "speech"
    samples = np.concatenate([speech, np.zeros(sr * 2, np.float32) + 0.0005])   # then 2 s of near-silence
    said = {"start": 0.0, "end": 9.9, "text": "real words", "words": [[i, i + 0.9, f"w{i}"] for i in range(10)]}
    ghost = {"start": 10.2, "end": 11.8, "text": "And that's it for the next one.", "words": [[10.2, 10.5, "And"], [10.5, 10.8, "that's"], [10.8, 11.2, "it"]]}
    tail = {"start": 9.5, "end": 10.4, "text": "end", "words": [[9.5, 9.9, "end"], [9.9, 10.4, "now"]]}   # half in speech: kept
    assert transcribe.drop_silent([said, ghost, tail], samples) == [said, tail]
    assert transcribe.drop_silent([ghost], samples) == [ghost], "too few words to judge: left alone"
