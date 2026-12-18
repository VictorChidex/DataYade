import io
import json
import threading
import time
import wave
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import captionfmt, transcribe
from app.db import SessionLocal
from app.main import app
from app.mediatools import find_bin
from app.models import Transcript

PW = "correct-horse-1"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def make_wav(seconds=3, rate=16000, tone=False) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        n = seconds * rate
        data = (np.sin(np.arange(n) * 2 * np.pi * 440 / rate) * 8000).astype("<i2") if tone else np.zeros(n, "<i2")
        w.writeframes(data.tobytes())
    return b.getvalue()


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


class FakeEngine:
    name = "fake"

    def __init__(self):
        self.gate, self.fail, self.calls = None, None, 0

    def transcribe(self, samples, language, progress):
        self.calls += 1
        if self.gate:
            self.gate.wait(5)
        if self.fail:
            raise self.fail
        progress(0.5)
        return [{"start": 0.0, "end": 1.4, "text": "Welcome to the show.", "words": [[0.0, 0.3, "Welcome"], [0.3, 0.4, "to"], [0.5, 0.8, "um,"], [0.9, 1.0, "uh"], [1.0, 1.4, "show."]]},
                {"start": 1.6, "end": 2.9, "text": "Let's begin.", "words": [[1.6, 2.0, "Let's"], [2.5, 2.9, "Hmm"]]}], language


@pytest.fixture()
def eng(monkeypatch):
    e = FakeEngine()
    monkeypatch.setattr(transcribe, "get_engine", lambda: e)
    monkeypatch.setattr(transcribe, "decode_audio", lambda p: np.zeros(16000 * 3, dtype=np.float32))
    return e


def setup(c, email, name="a.wav", data=None):
    r = c.post("/api/v1/auth/register", json={"email": email, "password": PW, "name": "T"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, io.BytesIO(data or make_wav()))}, headers=h)
    assert a.status_code == 201, a.text
    return h, w, a.json()["id"], f"/api/v1/workspaces/{w}/assets/{a.json()['id']}/transcript"


def wait(c, h, url, want=("ready", "failed"), secs=10):
    end = time.time() + secs
    while time.time() < end:
        r = c.get(url, headers=h).json()
        if r["status"] in want:
            return r
        time.sleep(0.05)
    raise AssertionError(f"still {r['status']}")


def test_subtitle_formats():
    segs = [{"start": 0, "end": 2.5, "text": "Hello <b>&</b> welcome"}, {"start": 3661.5, "end": 3663, "text": "x " * 60}]
    srt = captionfmt.srt(segs)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,500\nHello <b>&</b> welcome\n\n")
    assert "01:01:01,500" in srt
    vtt = captionfmt.vtt(segs)
    assert vtt.startswith("WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.500\nHello &lt;b&gt;&amp;&lt;/b&gt; welcome")
    cues = captionfmt.cues([{"start": 0, "end": 10, "text": "word " * 40}])
    assert len(cues) >= 2 and all(len(t) <= 84 for _, _, t in cues)
    assert abs(cues[0][0]) < 1e-9 and abs(cues[-1][1] - 10) < 1e-6 and all(cues[i][1] <= cues[i + 1][0] + 1e-9 for i in range(len(cues) - 1))
    assert captionfmt.cues([{"start": 1, "end": 1, "text": "zero length"}, {"start": 0, "end": 1, "text": "  "}]) == []


def test_transcribe_edit_export_flow(c, eng):
    h, w, aid, url = setup(c, "tr1@x.com")
    assert c.get(url, headers=h).status_code == 404
    r = c.post(url, headers=h)
    assert r.status_code == 202
    done = wait(c, h, url)
    assert done["status"] == "ready" and [s["text"] for s in done["segments"]] == ["Welcome to the show.", "Let's begin."]
    assert done["language"] == "en" and done["engine"] == "fake" and done["edited"] is False
    srt = c.get(f"{url}/srt", headers=h)
    assert srt.status_code == 200 and "Welcome to the show." in srt.text and 'filename="a.srt"' in srt.headers["content-disposition"]
    assert c.get(f"{url}/vtt", headers=h).text.startswith("WEBVTT")
    assert c.get(f"{url}/pdf", headers=h).status_code == 404
    # edits: out-of-order, overlapping, blank and absurd entries are cleaned up
    edit = {"segments": [{"start": 1.6, "end": 2.9, "text": "Let's  begin!"}, {"start": 0, "end": 1.8, "text": "Welcome to the show, Ana."},
                         {"start": 2.0, "end": 2.01, "text": "blip"}, {"start": 5, "end": 6, "text": "   "}, {"start": 2.95, "end": 999, "text": "tail"}]}
    saved = c.put(url, json=edit, headers=h).json()
    segs = saved["segments"]
    assert [s["text"] for s in segs] == ["Welcome to the show, Ana.", "Let's begin!", "tail"]
    assert segs[1]["start"] >= segs[0]["end"] and segs[2]["end"] <= 4.01 and saved["edited"] is True
    assert c.put(url, json={"segments": [{"start": 0, "end": 1, "text": "x" * 501}]}, headers=h).status_code == 422
    # re-running replaces the edited version
    c.post(url, headers=h)
    again = wait(c, h, url)
    assert again["edited"] is False and len(again["segments"]) == 2 and eng.calls == 2
    assert c.delete(url, headers=h).status_code == 204 and c.get(url, headers=h).status_code == 404


def test_concurrency_permissions_and_bad_inputs(c, eng):
    h, w, aid, url = setup(c, "tr2@x.com")
    eng.gate = threading.Event()
    assert c.post(url, headers=h).status_code == 202
    assert c.post(url, headers=h).status_code == 409, "no double start"
    mid = c.get(url, headers=h).json()
    assert mid["status"] in ("queued", "running") and mid["segments"] == []
    eng.gate.set()
    wait(c, h, url)
    other = {"Authorization": "Bearer " + c.post("/api/v1/auth/register", json={"email": "tr2b@x.com", "password": PW, "name": "O"}).json()["access_token"]}
    assert c.get(url, headers=other).status_code == 404 and c.post(url, headers=other).status_code == 404
    assert c.get(url).status_code == 401
    img = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("p.png", io.BytesIO(PNG))}, headers=h).json()
    assert c.post(f"/api/v1/workspaces/{w}/assets/{img['id']}/transcript", headers=h).status_code == 422, "images have no audio"


def test_engine_failure_is_reported(c, eng):
    h, w, aid, url = setup(c, "tr3@x.com")
    eng.fail = transcribe.EngineUnavailable("Speech model not found")
    c.post(url, headers=h)
    r = wait(c, h, url)
    assert r["status"] == "failed" and "model not found" in r["error"] and r["segments"] == []
    eng.fail = RuntimeError("boom with /secret/path")
    c.post(url, headers=h)
    r = wait(c, h, url)
    assert r["status"] == "failed" and "secret" not in r["error"], "internal errors are not leaked"


def test_transcripts_follow_asset_deletion_export_and_account_deletion(c, eng):
    h, w, aid, url = setup(c, "tr4@x.com")
    c.post(url, headers=h); wait(c, h, url)
    z = zipfile.ZipFile(io.BytesIO(c.get("/api/v1/account/export", headers=h).content))
    data = json.loads(z.read("data.json"))
    assert [t["asset_id"] for t in data["transcripts"]] == [aid] and "Welcome to the show." in json.dumps(data["transcripts"])
    assert c.delete(f"/api/v1/workspaces/{w}/assets/{aid}", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.scalar(select(Transcript).where(Transcript.asset_id == aid)) is None
    h2, w2, aid2, url2 = setup(c, "tr5@x.com")
    c.post(url2, headers=h2); wait(c, h2, url2)
    assert c.post("/api/v1/account/delete", json={"password": PW, "confirm": "tr5@x.com"}, headers=h2).status_code == 204
    with SessionLocal() as db:
        assert db.scalar(select(Transcript).where(Transcript.asset_id == aid2)) is None


@pytest.mark.skipif(not find_bin("ffmpeg"), reason="needs ffmpeg")
def test_real_audio_decoding(tmp_path):
    p = tmp_path / "t.wav"
    p.write_bytes(make_wav(2, rate=44100, tone=True))
    a = transcribe.decode_audio(p)
    assert a.dtype == np.float32 and abs(len(a) - 2 * 16000) < 200 and np.abs(a).max() > 0.1
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    with pytest.raises(ValueError):
        transcribe.decode_audio(bad)


# ------------------------------------------------------------------ auto-captions
def ws_of(c, h):
    return c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def upload_wav(c, h, w, name="b.wav", tone_seconds=3):
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, io.BytesIO(make_wav(tone_seconds, tone=True)))}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def has_transcript(aid):
    with SessionLocal() as db:
        return db.scalar(select(Transcript).where(Transcript.asset_id == aid))


def test_auto_captions_is_opt_in_and_admin_only(c, eng):
    r = c.post("/api/v1/auth/register", json={"email": "ac1@x.com", "password": PW, "name": "A"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = ws_of(c, h)
    assert c.get("/api/v1/workspaces", headers=h).json()[0]["auto_captions"] is False
    a0 = upload_wav(c, h, w, "off.wav", 2)
    time.sleep(0.3)
    assert has_transcript(a0) is None, "off by default"
    # an editor cannot flip it; a stranger gets 404
    t = c.post("/api/v1/workspaces", json={"name": "Crew"}, headers=h).json()["id"]
    ed = {"Authorization": "Bearer " + c.post("/api/v1/auth/register", json={"email": "ac1-ed@x.com", "password": PW, "name": "E"}).json()["access_token"]}
    inv = c.post(f"/api/v1/workspaces/{t}/invitations", json={"email": "ac1-ed@x.com", "role": "editor"}, headers=h).json()
    c.post("/api/v1/invitations/accept", json={"token": inv["path"].rsplit("/", 1)[1]}, headers=ed)
    assert c.patch(f"/api/v1/workspaces/{t}/settings", json={"auto_captions": True}, headers=ed).status_code == 403
    stranger = {"Authorization": "Bearer " + c.post("/api/v1/auth/register", json={"email": "ac1-st@x.com", "password": PW, "name": "S"}).json()["access_token"]}
    assert c.patch(f"/api/v1/workspaces/{w}/settings", json={"auto_captions": True}, headers=stranger).status_code == 404
    on = c.patch(f"/api/v1/workspaces/{w}/settings", json={"auto_captions": True}, headers=h)
    assert on.status_code == 200 and on.json()["auto_captions"] is True
    # uploads from now on get transcribed with nobody pressing a button
    a1 = upload_wav(c, h, w, "on.wav")
    done = wait(c, h, f"/api/v1/workspaces/{w}/assets/{a1}/transcript")
    assert done["status"] == "ready" and done["segments"]
    with SessionLocal() as db:
        from app.models import AuditLog
        assert db.scalar(select(AuditLog).where(AuditLog.action == "transcript.auto")) is not None
    assert has_transcript(a0) is None, "old uploads are not touched retroactively"
    # images, renders and files that already have a transcript are skipped; a duplicate upload doesn't queue twice
    img = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("p.png", io.BytesIO(PNG))}, headers=h).json()["id"]
    time.sleep(0.2)
    assert has_transcript(img) is None
    n = eng.calls
    assert upload_wav(c, h, w, "on.wav") == a1
    time.sleep(0.4)
    assert eng.calls == n
    with SessionLocal() as db:
        from app.models import Asset
        db.get(Asset, a0).source = "render"
        db.commit()
    assert transcribe.auto_enqueue(a0) is False


def test_auto_captions_queue_is_capped_and_failures_dont_break_upload(c, eng, monkeypatch):
    r = c.post("/api/v1/auth/register", json={"email": "ac2@x.com", "password": PW, "name": "A"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = ws_of(c, h)
    c.patch(f"/api/v1/workspaces/{w}/settings", json={"auto_captions": True}, headers=h)
    monkeypatch.setattr(transcribe, "MAX_AUTO_QUEUED", 1)
    eng.gate = threading.Event()
    a1 = upload_wav(c, h, w, "1.wav", 2)
    a2 = upload_wav(c, h, w, "2.wav", 4)  # different bytes -> different asset
    assert has_transcript(a1) is not None and has_transcript(a2) is None, "cap reached: extra files are left for manual transcription"
    eng.gate.set()
    wait(c, h, f"/api/v1/workspaces/{w}/assets/{a1}/transcript")
    # even if queuing blows up, the upload itself succeeds
    monkeypatch.setattr(transcribe, "enqueue", lambda tid: (_ for _ in ()).throw(RuntimeError("queue broke")))
    a3 = upload_wav(c, h, w, "3.wav", 5)
    assert a3


def test_recording_import_triggers_auto_captions(c, monkeypatch):
    from app import livekit, recorder
    calls = []
    monkeypatch.setattr(transcribe, "auto_enqueue", lambda aid: calls.append(aid) or True)
    r = c.post("/api/v1/auth/register", json={"email": "ac3@x.com", "password": PW, "name": "A"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = ws_of(c, h)
    s = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "S"}, headers=h).json()
    from app.config import settings
    monkeypatch.setattr(livekit, "start_recording", lambda room, path, preset, custom_base_url="": (
        (settings.recordings_dir.mkdir(parents=True, exist_ok=True), (settings.recordings_dir / path.rsplit("/", 1)[1]).write_bytes(b"\0" * 2048)) and None) or {"egress_id": "EG_X"})
    monkeypatch.setattr(livekit, "stop_stream", lambda room, eid: None)
    monkeypatch.setattr(livekit, "list_egress", lambda room, eid: [{"egress_id": eid, "status": "EGRESS_COMPLETE"}])
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/recordings"
    c.post(f"{base}/start", json={}, headers=h)
    done = c.post(f"{base}/stop", headers=h).json()
    assert done["status"] == "ready" and calls == [done["asset_id"]]


# ------------------------------------------------------------------ silence detection
def test_find_silences_pure():
    from app.mediatools import find_silences
    pps = 50
    quiet, loud = [0] * 100, [200] * 100  # 2 s each
    peaks = quiet + loud + quiet + loud + [0] * 10  # silence 0-2, speech 2-4, silence 4-6, speech 6-8, short silence 8-8.2
    r = find_silences(peaks, pps, -35, 0.6, 0.1)
    assert r == [[0.0, 1.9], [4.1, 5.9]], r          # file start is not padded; the 0.2 s tail is too short to count
    assert find_silences(peaks, pps, -35, 3.0, 0.1) == []  # nothing lasts 3 s
    assert find_silences([], pps) == []
    assert find_silences(loud, pps) == []
    assert find_silences(quiet, pps, -35, 0.6, 0.12) == [[0.0, 2.0]]  # all-silent file: whole thing (edges unpadded)
    # a quieter threshold ignores low-level background noise
    noise = [3] * 100 + loud
    assert find_silences(noise, pps, -35, 0.6, 0.1) == [[0.0, 1.9]] and find_silences(noise, pps, -60, 0.6, 0.1) == []


def test_silences_endpoint(c):
    r = c.post("/api/v1/auth/register", json={"email": "sil@x.com", "password": PW, "name": "S"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = ws_of(c, h)
    # 2 s silence + 2 s tone + 2 s silence
    b = io.BytesIO()
    with wave.open(b, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000)
        t = np.arange(32000)
        f.writeframes(np.zeros(32000, "<i2").tobytes() + (np.sin(t * 2 * np.pi * 440 / 16000) * 8000).astype("<i2").tobytes() + np.zeros(32000, "<i2").tobytes())
    up = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("gap.wav", io.BytesIO(b.getvalue()))}, headers=h)
    assert up.status_code == 201, up.text
    aid = up.json()["id"]
    r = c.get(f"/api/v1/workspaces/{w}/assets/{aid}/silences", headers=h).json()
    assert len(r["silences"]) == 2
    (a1, b1), (a2, b2) = r["silences"]
    assert a1 == 0 and 1.8 <= b1 <= 2.0 and 4.0 <= a2 <= 4.3 and 5.9 <= b2 <= 6.0, r
    assert 3.5 <= r["removable_seconds"] <= 4.0
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/silences?min_seconds=3", headers=h).json()["silences"] == []
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/silences?threshold_db=5", headers=h).status_code == 422
    # a stranger cannot read it, an image has no audio
    st = {"Authorization": "Bearer " + c.post("/api/v1/auth/register", json={"email": "sil2@x.com", "password": PW, "name": "T"}).json()["access_token"]}
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/silences", headers=st).status_code in (403, 404)
    img = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("p.png", io.BytesIO(PNG))}, headers=h).json()["id"]
    assert c.get(f"/api/v1/workspaces/{w}/assets/{img}/silences", headers=h).status_code == 404
    # the waveform route still works after the refactor
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/waveform", headers=h).json()["peaks"], "built by the silences call above"


# ------------------------------------------------------------------ filler words
def test_filler_helpers_pure():
    from app.transcribe import find_fillers, is_filler, strip_fillers
    assert [is_filler(w) for w in ("um,", "Uh", "HMM.", "umbrella", "hum", "yeah", "")] == [True, True, True, False, False, False, False]
    assert strip_fillers("So, um, today I want to talk about, uh, pricing.") == "So, today I want to talk about, pricing."
    assert strip_fillers("Um, it is, uh, quite simple.") == "It is, quite simple."
    assert strip_fillers("Umbrella hummus is human.") == "Umbrella hummus is human."
    assert strip_fillers("It was pricing. Um, it is simple. Uh, yes, vs. the rest.") == "It was pricing. It is simple. Yes, vs. the rest."
    assert strip_fillers("Hmm.") == "" and strip_fillers("uh") == ""
    r = find_fillers([[0.0, 0.3, "Hi"], [0.5, 0.8, "um,"], [0.82, 1.0, "uh"], [3.0, 3.2, "Hmm."]])
    assert [(f["start"], f["end"]) for f in r] == [(0.42, 1.15), (2.92, 3.35)], r  # padded, but never into the neighbouring word
    assert r[0]["word"] == "um uh"
    assert find_fillers([[0.0, 0.1, "um"]])[0]["start"] == 0.0  # never negative
    tight = find_fillers([[0.0, 0.50, "so"], [0.52, 0.7, "um"], [0.71, 1.0, "then"]])
    assert (tight[0]["start"], tight[0]["end"]) == (0.5, 0.71), tight  # squeezed between two words: cut stops at their edges
    assert find_fillers([]) == []


def test_words_are_stored_and_fillers_endpoint(c, eng):
    r = c.post("/api/v1/auth/register", json={"email": "fl1@x.com", "password": PW, "name": "F"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = ws_of(c, h)
    aid = upload_wav(c, h, w, "fill.wav", 3)
    assert c.post(f"/api/v1/workspaces/{w}/assets/{aid}/transcript", headers=h).status_code == 202
    t = wait(c, h, f"/api/v1/workspaces/{w}/assets/{aid}/transcript")
    assert t["status"] == "ready" and "words" not in str(t["segments"]), "word timings stay out of the caption payload"
    f = c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/fillers", headers=h).json()
    assert f["has_word_timings"] and [x["word"] for x in f["fillers"]] == ["um uh", "Hmm"]
    assert f["fillers"][0]["start"] == 0.42 and f["fillers"][1]["end"] == 3.05 and f["removable_seconds"] == 1.21, f
    wd = c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/words", headers=h).json()
    assert [x[2] for x in wd["words"]] == ["Welcome", "to", "show.", "Let's"] and wd["edited"] is False, wd   # fillers left out
    assert wd["words"][0][:2] == [0.0, 0.3] and all(x[1] > x[0] for x in wd["words"])
    # editing captions never disturbs the word timings
    segs = c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript", headers=h).json()["segments"]
    segs[0]["text"] = "Edited caption."
    assert c.put(f"/api/v1/workspaces/{w}/assets/{aid}/transcript", json={"segments": segs}, headers=h).status_code == 200
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/fillers", headers=h).json()["fillers"] == f["fillers"]
    # access control and the static export routes still resolve
    st = {"Authorization": "Bearer " + c.post("/api/v1/auth/register", json={"email": "fl2@x.com", "password": PW, "name": "G"}).json()["access_token"]}
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/fillers", headers=st).status_code in (403, 404)
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/words", headers=st).status_code in (403, 404)
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/words", headers=h).json()["edited"] is True
    assert c.get(f"/api/v1/workspaces/{w}/assets/{aid}/transcript/srt", headers=h).status_code == 200
    # redoing the transcript resets the words, a file with none reports that honestly
    eng.gate = None
    other = upload_wav(c, h, w, "nowords.wav", 4)
    c.post(f"/api/v1/workspaces/{w}/assets/{other}/transcript", headers=h)
    wait(c, h, f"/api/v1/workspaces/{w}/assets/{other}/transcript")
    with SessionLocal() as db:
        tr = db.scalar(select(Transcript).where(Transcript.asset_id == other))
        tr.words = []
        db.commit()
    g = c.get(f"/api/v1/workspaces/{w}/assets/{other}/transcript/fillers", headers=h).json()
    assert g == {"fillers": [], "has_word_timings": False, "removable_seconds": 0}
    assert c.get(f"/api/v1/workspaces/{w}/assets/{upload_wav(c, h, w, 'none.wav', 5)}/transcript/fillers", headers=h).status_code == 404


def test_asset_list_carries_caption_status(c, eng):
    import threading
    h, w, aid, url = setup(c, "trlist@x.com")
    lst = lambda: {a["id"]: a for a in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()}  # noqa: E731
    assert lst()[aid]["captions"] is None, "no transcript yet: nothing to show"
    eng.gate = threading.Event()
    assert c.post(url, headers=h).status_code == 202
    assert lst()[aid]["captions"]["status"] in ("queued", "running")
    eng.gate.set()
    wait(c, h, url)
    assert lst()[aid]["captions"] == {"status": "ready", "progress": 1.0, "count": 2}
    assert c.delete(url, headers=h).status_code == 204 and lst()[aid]["captions"] is None
    other, _, oid, _ = setup(c, "trlist2@x.com")
    assert c.get(f"/api/v1/workspaces/{w}/assets", headers=other).status_code in (403, 404), "never across workspaces"
