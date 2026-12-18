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


def test_month_list():
    ms = usage.months(3, datetime(2026, 2, 10, tzinfo=timezone.utc))
    assert [a.strftime("%Y-%m") for a, _ in ms] == ["2026-02", "2026-01", "2025-12"]
    assert ms[2][1] == datetime(2026, 1, 1, tzinfo=timezone.utc), "each month ends where the next starts"


def test_usage_history_by_month_and_by_member(c):
    from sqlalchemy import select
    from app.models import Broadcast, Membership, Studio, User
    h, w = account(c, "hist1@x.com", minutes=60)
    r2 = c.post("/api/v1/auth/register", json={"email": "hist2@x.com", "password": PW, "name": "Second"})
    h2 = {"Authorization": f"Bearer {r2.json()['access_token']}"}
    m, prev = usage.month_start(), usage.month_start() - timedelta(days=3)
    with SessionLocal() as db:
        u1 = db.scalar(select(User).where(User.email == "hist1@x.com")).id
        u2 = db.scalar(select(User).where(User.email == "hist2@x.com")).id
        db.add(Membership(user_id=u2, workspace_id=w, role="viewer"))
        ev = lambda uid, kind, q, when=None: db.add(UsageEvent(workspace_id=w, user_id=uid, kind=kind, quantity=q, **({"created_at": when} if when else {})))
        ev(u1, "export", 1); ev(u1, "export", 1); ev(u2, "export", 1)
        ev(u1, "transcription", 90); ev(u2, "transcription", 30, prev)
        ev(u1, "storage.upload", 3 * 1048576); ev(u2, "storage.recording", 1048576, prev)
        ev("gone-user", "export", 1)
        ev(u1, "export", 1, usage.month_start() - timedelta(days=200))  # older than 6 months: not listed
        s = Studio(workspace_id=w, name="S", created_by=u1, room_name="hist-" + w[:8]); db.add(s); db.flush()
        db.add(Broadcast(studio_id=s.id, egress_id="EG_h", status="ended", started_by=u2, destination_ids=[],
                         started_at=m - timedelta(minutes=20), ended_at=m + timedelta(minutes=10)))  # 20 min last month, 10 this month
        db.commit()
    r = c.get(f"/api/v1/workspaces/{w}/usage/history", headers=h).json()
    assert len(r["months"]) == 6 and r["months"][0]["month"] == m.strftime("%Y-%m")
    now_, last = r["months"][0], r["months"][1]
    assert now_ == {"month": m.strftime("%Y-%m"), "exports": 4, "transcription_minutes": 1.5, "broadcast_minutes": 10.0, "uploaded_mb": 3.0}
    assert last == {"month": prev.strftime("%Y-%m"), "exports": 0, "transcription_minutes": 0.5, "broadcast_minutes": 20.0, "uploaded_mb": 1.0}
    assert sum(x["exports"] for x in r["months"]) == 4
    people = {x["name"]: x for x in r["members"]}
    assert r["members"][0]["email"] == "hist1@x.com", "busiest first"
    assert people["Second"]["exports"] == 1 and people["Second"]["broadcast_minutes"] == 10.0 and people["Second"]["transcription_minutes"] == 0
    assert people["Former member"]["exports"] == 1 and people["Former member"]["email"] == ""
    # a viewer sees the months but not who used what
    rv = c.get(f"/api/v1/workspaces/{w}/usage/history?months=2", headers=h2).json()
    assert len(rv["months"]) == 2 and rv["members"] is None
    assert len(c.get(f"/api/v1/workspaces/{w}/usage/history?months=99", headers=h).json()["months"]) == 12
    # someone outside the workspace learns nothing
    r3 = c.post("/api/v1/auth/register", json={"email": "hist3@x.com", "password": PW})
    assert c.get(f"/api/v1/workspaces/{w}/usage/history", headers={"Authorization": f"Bearer {r3.json()['access_token']}"}).status_code == 404
