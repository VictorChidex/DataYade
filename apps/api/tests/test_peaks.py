"""Waveforms are built in the background: the endpoint answers 202 until they are ready."""
import io
import threading
import time
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import peaks
from app.main import app
from tests.signup import register

PW = "correct-horse-1"


def wav(seconds=2, rate=8000, f=440):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.sin(np.arange(seconds * rate) * 2 * np.pi * f / rate) * 8000).astype("<i2").tobytes())
    return b.getvalue()


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def slow(monkeypatch):
    """A decoder that waits for the test to release it, and counts its calls."""
    gate, calls = threading.Event(), []
    def fake(src):
        calls.append(str(src))
        gate.wait(10)
        return [10, 20, 30]
    monkeypatch.setattr(peaks.mediatools, "waveform", fake)
    return gate, calls


def account(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def upload(c, h, w, name, f=440):
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, io.BytesIO(wav(f=f)))}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_waveform_is_built_after_upload_and_the_endpoint_does_not_wait(c, slow):
    gate, calls = slow
    h, w = account(c, "pk1@x.com")
    a = upload(c, h, w, "a.wav", 330)
    url = f"/api/v1/workspaces/{w}/assets/{a}/waveform"
    t0 = time.monotonic()
    r = c.get(url, headers=h)
    assert r.status_code == 202 and r.json() == {"status": "pending"} and r.headers["retry-after"] == "1"
    assert time.monotonic() - t0 < 2, "answered at once although the decoder is still busy"
    assert c.get(url, headers=h).status_code == 202
    gate.set()
    end = time.time() + 5
    while (r := c.get(url, headers=h)).status_code == 202 and time.time() < end:
        time.sleep(0.05)
    assert r.status_code == 200 and r.json()["peaks"] == [10, 20, 30]
    assert len(calls) == 1, "queued once, even though the endpoint was asked several times"


def test_an_inline_build_and_a_background_build_share_the_work(c, slow):
    gate, calls = slow
    h, w = account(c, "pk2@x.com")
    a = upload(c, h, w, "b.wav", 550)  # background build starts and blocks on the gate
    time.sleep(0.2)
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", c.get(f"/api/v1/workspaces/{w}/assets/{a}/silences", headers=h)))
    th.start()
    time.sleep(0.2)
    gate.set()
    th.join(10)
    assert out["r"].status_code == 200
    assert len(calls) == 1, "the silences request waited for the background build instead of decoding again"


def test_a_failed_build_reports_503_then_can_be_tried_again(c, monkeypatch):
    h, w = account(c, "pk3@x.com")
    monkeypatch.setattr(peaks.mediatools, "waveform", lambda src: None)
    a = upload(c, h, w, "c.wav", 770)
    url = f"/api/v1/workspaces/{w}/assets/{a}/waveform"
    end = time.time() + 5
    while (r := c.get(url, headers=h)).status_code == 202 and time.time() < end:
        time.sleep(0.05)
    assert r.status_code == 503
    monkeypatch.setattr(peaks, "RETRY_AFTER_FAIL_S", 0)
    monkeypatch.setattr(peaks.mediatools, "waveform", lambda src: [1, 2])
    end = time.time() + 5
    while (r := c.get(url, headers=h)).status_code != 200 and time.time() < end:
        time.sleep(0.05)
    assert r.json()["peaks"] == [1, 2]


def test_files_without_audio_have_no_waveform(c):
    h, w = account(c, "pk4@x.com")
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
    a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("p.png", io.BytesIO(png))}, headers=h).json()["id"]
    assert c.get(f"/api/v1/workspaces/{w}/assets/{a}/waveform", headers=h).status_code == 404


def test_cache_swap_survives_a_reader_holding_the_file(tmp_path, monkeypatch):
    """Windows refuses to replace a file someone has open; the swap waits for the reader instead of failing."""
    import threading
    import time as _t
    from app import peaks
    dest, tmp = tmp_path / "x.peaks.json", tmp_path / "x.part"
    dest.write_text("[1]")
    tmp.write_text("[1, 2]")
    calls = {"n": 0}
    real = type(tmp).replace

    def flaky(self, target):   # behaves like Windows with a reader for the first few tries
        calls["n"] += 1
        if calls["n"] < 4:
            raise PermissionError(13, "Permission denied")
        return real(self, target)
    monkeypatch.setattr(type(tmp), "replace", flaky)
    peaks._swap_in(tmp, dest)
    assert calls["n"] == 4 and dest.read_text() == "[1, 2]"
    # a real reader on this OS while the swap happens: the swap still lands
    monkeypatch.setattr(type(tmp), "replace", real)
    tmp.write_text("[3]")
    f = open(dest)
    threading.Timer(0.2, f.close).start()
    t0 = _t.monotonic()
    peaks._swap_in(tmp, dest)
    assert dest.read_text() == "[3]" and _t.monotonic() - t0 < 1.5


def test_cached_reads_a_locked_or_partial_file_as_not_ready(tmp_path, monkeypatch):
    from app import peaks
    from app.config import settings
    monkeypatch.setattr(settings, "cache_dir", tmp_path)
    class A:
        storage_key = "abc.wav"
    assert peaks.cached(A()) is None
    (tmp_path / "abc.peaks.json").write_text("[1, 2")
    assert peaks.cached(A()) is None
    (tmp_path / "abc.peaks.json").write_text("[1, 2]")
    assert peaks.cached(A()) == [1, 2]
