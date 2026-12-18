"""Monthly usage: exports and transcription minutes are counted, reported and limited."""
import io
import time
import wave
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import transcribe, usage
from app.db import SessionLocal
from app.main import app
from app.models import Plan, UsageEvent, Workspace

PW = "correct-horse-1"


def wav(seconds=3, rate=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.sin(np.arange(seconds * rate) * 2 * np.pi * 440 / rate) * 8000).astype("<i2").tobytes())
    return b.getvalue()


class Engine:
    name = "fake"

    def transcribe(self, samples, language, progress):
        return [{"start": 0.0, "end": 1.0, "text": "Hello.", "words": []}], language


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def eng(monkeypatch):
    monkeypatch.setattr(transcribe, "get_engine", lambda: Engine())
    monkeypatch.setattr(transcribe, "decode_audio", lambda p: np.zeros(16000 * 3, dtype=np.float32))


def account(c, email, minutes=1):
    """A workspace on its own small plan, so changing limits here never touches other tests."""
    r = c.post("/api/v1/auth/register", json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    with SessionLocal() as db:
        key = f"t-{w[:8]}"
        base = dict(db.get(Plan, "free").limits)
        db.add(Plan(key=key, name="Test", limits={**base, "transcription_minutes": minutes}))
        db.get(Workspace, w).plan_key = key
        db.commit()
    return h, w


def upload(c, h, w, name, seconds=3):
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, io.BytesIO(wav(seconds)))}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def wait_ready(c, h, url):
    end = time.time() + 10
    while time.time() < end:
        s = c.get(url, headers=h).json()["status"]
        if s in ("ready", "failed"):
            return s
        time.sleep(0.05)
    raise AssertionError("still running")


def test_month_boundaries():
    assert usage.month_start(datetime(2026, 12, 17, 15, tzinfo=timezone.utc)) == datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert usage.next_month(datetime(2026, 12, 17, tzinfo=timezone.utc)) == datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert usage.next_month(datetime(2026, 3, 31, tzinfo=timezone.utc)) == datetime(2026, 4, 1, tzinfo=timezone.utc)


def test_transcription_minutes_are_counted_reported_and_limited(c, eng):
    h, w = account(c, "use1@x.com", minutes=1)
    u = c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()
    assert u["transcription_minutes_used"] == 0 and u["transcription_minutes_limit"] == 1
    assert u["exports_used"] == 0 and u["exports_limit"] == 10
    assert u["period_start"].endswith("-01") and u["resets_on"] > u["period_start"]
    a = upload(c, h, w, "a.wav")
    url = f"/api/v1/workspaces/{w}/assets/{a}/transcript"
    assert c.post(url, headers=h).status_code == 202 and wait_ready(c, h, url) == "ready"
    assert c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()["transcription_minutes_used"] == 0.1, "3 s counted"
    # last month's usage does not count; this month's does
    with SessionLocal() as db:
        uid = db.scalar(__import__("sqlalchemy").select(UsageEvent.user_id).where(UsageEvent.workspace_id == w, UsageEvent.kind == "transcription"))
        db.add(UsageEvent(workspace_id=w, user_id=uid, kind="transcription", quantity=500, created_at=usage.month_start() - timedelta(days=2)))
        db.add(UsageEvent(workspace_id=w, user_id=uid, kind="transcription", quantity=55))
        db.commit()
    assert c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()["transcription_minutes_used"] == 1.0, "3 + 55 s this month"
    b = upload(c, h, w, "b.wav", 4)  # different bytes: an identical file would be the same asset
    r = c.post(f"/api/v1/workspaces/{w}/assets/{b}/transcript", headers=h)
    assert r.status_code == 402 and "Monthly transcription limit" in r.json()["detail"] and "0.0 of your 1 minutes" in r.json()["detail"]
    assert c.get(f"/api/v1/workspaces/{w}/assets/{b}/transcript", headers=h).status_code == 404, "nothing was queued"


def test_auto_captions_stop_when_the_minutes_are_used_up(c, eng):
    h, w = account(c, "use2@x.com", minutes=0)
    assert c.patch(f"/api/v1/workspaces/{w}/settings", json={"auto_captions": True}, headers=h).status_code == 200
    a = upload(c, h, w, "c.wav")
    time.sleep(0.3)
    assert c.get(f"/api/v1/workspaces/{w}/assets/{a}/transcript", headers=h).status_code == 404, "skipped, not failed"
    assert c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()[0]["captions"] is None


def test_failed_transcriptions_are_not_counted(c, monkeypatch):
    class Broken:
        name = "broken"
        def transcribe(self, *a):
            raise RuntimeError("boom")
    monkeypatch.setattr(transcribe, "get_engine", lambda: Broken())
    monkeypatch.setattr(transcribe, "decode_audio", lambda p: np.zeros(16000 * 3, dtype=np.float32))
    h, w = account(c, "use3@x.com", minutes=5)
    a = upload(c, h, w, "d.wav")
    url = f"/api/v1/workspaces/{w}/assets/{a}/transcript"
    assert c.post(url, headers=h).status_code == 202 and wait_ready(c, h, url) == "failed"
    assert c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()["transcription_minutes_used"] == 0
