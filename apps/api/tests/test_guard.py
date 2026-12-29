"""Spending guard: the spending limit pauses new heavy work once the month's projection passes the budget, and the
emergency stop halts exports, broadcasts, recordings and queued transcriptions until an admin resumes."""
import os
from datetime import datetime, timezone
import subprocess
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import admin as admin_cli
from app import guard, jobs, livekit, mediatools, recorder, transcribe
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Broadcast, Job, Recording, Studio, Transcript
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _fresh_projection():
    guard._projection.clear()
    yield
    guard._projection.clear()
    with SessionLocal() as db:  # leave the platform as other tests expect it
        guard.resume(db, None)
        guard.set_spend_limit(db, True, None)


def login(c, email):
    r = register(c, json={"email": email, "password": PW})
    if r.status_code != 201:  # already signed up earlier in this module
        r = c.post("/api/v1/auth/login", json={"email": email, "password": PW})
    tok = r.json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def confirmed(c, h):
    """Admin changes need a fresh password check: the headers with that confirmation added."""
    t = c.post("/api/v1/admin/confirm", json={"password": PW}, headers=h).json()["token"]
    return {**h, "X-Admin-Confirm": t}


@pytest.fixture(scope="module")
def project(c):
    """An exportable one-clip project and an audio asset to transcribe."""
    h, w = login(c, "guard-user@x.com")
    path = os.path.join(tempfile.mkdtemp(), "clip.mp4")
    subprocess.run([mediatools.find_bin("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=320x180:r=25:d=1",
                    "-f", "lavfi", "-i", "sine=f=440:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path], check=True)
    asset = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("clip.mp4", open(path, "rb"))}, headers=h).json()
    pr = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "G"}, headers=h).json()
    tl = {"width": 320, "height": 180, "fps": 25, "tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": "a", "asset_id": asset["id"], "start": 0, "duration": 1}]}]}
    url = f"/api/v1/workspaces/{w}/projects/{pr['id']}"
    assert c.patch(url, json={"document": tl, "base_revision": 1}, headers=h).status_code == 200
    return h, w, url, asset


def admin(c):
    h, _ = login(c, "guard-admin@x.com")
    admin_cli.main(["grant", "guard-admin@x.com"])
    return confirmed(c, h)


def test_only_admins_and_defaults(c):
    h, _ = login(c, "guard-nobody@x.com")
    assert c.get("/api/v1/admin/guard", headers=h).status_code == 403
    assert c.post("/api/v1/admin/guard/emergency", json={"on": True, "reason": "x"}, headers=h).status_code == 403
    st = c.get("/api/v1/admin/guard", headers=admin(c)).json()
    assert st["spend_limit"] is True and st["emergency"]["on"] is False
    assert st["projection"]["state"] == "no_rates" and st["blocked"] == "", "a $0 local machine is never blocked"


def test_over_budget_pauses_new_heavy_work_until_the_limit_is_lifted(c, project, monkeypatch):
    h, w, url, asset = project
    ah = admin(c)
    monkeypatch.setattr(settings, "cost_fixed_usd_month", 100.0)
    monkeypatch.setattr(settings, "cost_budget_usd", 20.0)
    monkeypatch.setattr(jobs, "submit", lambda job_id: None)  # keep exports queued: nothing to render here
    st = c.get("/api/v1/admin/guard", headers=ah).json()
    assert st["projection"]["state"] == "over" and "passed the budget" in st["blocked"]
    r = c.post(url + "/render", json={"hardware": False}, headers=h)
    assert r.status_code == 503 and "New exports are paused" in r.json()["detail"] and "$100.00" in r.json()["detail"]
    r = c.post(f"/api/v1/workspaces/{w}/assets/{asset['id']}/transcript", headers=h)
    assert r.status_code == 503 and "transcription" in r.json()["detail"]
    with SessionLocal() as db:
        ws = db.get(__import__("app.models", fromlist=["Workspace"]).Workspace, w)
        ws.auto_captions = True
        db.commit()
    assert transcribe.auto_enqueue(asset["id"]) is False, "auto-captions don't sneak past the limit"
    assert c.put("/api/v1/admin/guard/spend-limit", json={"on": False}, headers=ah).json()["blocked"] == ""
    assert c.post(url + "/render", json={"hardware": False}, headers=h).status_code == 202
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "guard.spend_limit"))


def test_emergency_stop_halts_running_work_and_refuses_new_until_resumed(c, project, monkeypatch):
    h, w, url, asset = project
    ah = admin(c)
    monkeypatch.setattr(jobs, "submit", lambda job_id: None)
    stopped, finalized = [], []
    monkeypatch.setattr(livekit, "stop_stream", lambda room, egress_id: stopped.append(egress_id) or {})
    monkeypatch.setattr(recorder, "finalize_later", lambda rid, timeout=180: finalized.append(rid))
    job_id = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    with SessionLocal() as db:
        s = Studio(workspace_id=w, name="S", room_name="guard-room", created_by="x")
        db.add(s)
        db.flush()
        b = Broadcast(studio_id=s.id, egress_id="eg-live", status="live", started_by="x")
        rec = Recording(studio_id=s.id, workspace_id=w, egress_id="eg-rec", status="recording", started_by="x")
        t = Transcript(asset_id="guard-asset", workspace_id=w, status="queued")
        db.add_all([b, rec, t])
        db.commit()
        ids = b.id, rec.id, t.id

    assert c.post("/api/v1/admin/guard/emergency", json={"on": True, "reason": "  "}, headers=ah).status_code == 422
    r = c.post("/api/v1/admin/guard/emergency", json={"on": True, "reason": "bill spike"}, headers=ah).json()
    assert r["emergency"]["on"] is True and r["stopped"]["broadcasts"] >= 1 and r["stopped"]["recordings"] >= 1
    assert {"eg-live", "eg-rec"} <= set(stopped) and ids[1] in finalized, "recordings keep what was recorded"
    with SessionLocal() as db:
        assert db.get(Job, job_id).status == "cancelled"
        b, rec, t = db.get(Broadcast, ids[0]), db.get(Recording, ids[1]), db.get(Transcript, ids[2])
        assert b.status == "ended" and b.retry_at is None and "administrator" in b.error
        assert rec.status == "processing"
        assert t.status == "failed"
        assert db.scalar(select(AuditLog).where(AuditLog.action == "guard.emergency_stop"))

    r = c.post(url + "/render", json={"hardware": False}, headers=h)
    assert r.status_code == 503 and "bill spike" in r.json()["detail"]
    assert c.post("/api/v1/admin/guard/emergency", json={"on": False}, headers=ah).json()["blocked"] == ""
    assert c.post(url + "/render", json={"hardware": False}, headers=h).status_code == 202


def test_spend_alerts_email_admins_once_per_threshold(c, monkeypatch, tmp_path):
    import json
    h, _ = login(c, "alert-admin@x.com")
    admin_cli.main(["grant", "alert-admin@x.com"])
    h = confirmed(c, h)
    monkeypatch.setattr(settings, "outbox_dir", tmp_path)
    with SessionLocal() as db:   # a clean slate for this month
        guard._put(db, "spend_alerts", {}, None)
        db.commit()
    assert c.post("/api/v1/admin/guard/alerts/check", headers=h).json()["just_sent"] == [], "no rates: no alert"

    monkeypatch.setattr(settings, "cost_fixed_usd_month", 9.0)   # $9 of a $10 budget: past 50% and 80%, not 100%
    monkeypatch.setattr(settings, "cost_budget_usd", 10.0)
    monkeypatch.setattr(settings, "cost_alert_percents", "50, 80,100,bad")
    for k in ("render", "broadcast", "transcription"):
        monkeypatch.setattr(settings, f"cost_{k}_usd_minute", 0.0)
    monkeypatch.setattr(settings, "cost_storage_usd_gb_month", 0.0)
    r = c.post("/api/v1/admin/guard/alerts/check", headers=h).json()
    assert r["just_sent"] == [50, 80] and r["alerts"]["sent"] == [50, 80] and r["alerts"]["last"]["percent"] == 80
    mails = [json.loads(f.read_text()) for f in tmp_path.glob("*.json")]
    mine = [m for m in mails if m["to"] == "alert-admin@x.com"]
    assert len(mine) == 1 and "90%" in mine[0]["subject"] and "/admin" in mine[0]["body"], "one email names the highest"
    assert c.post("/api/v1/admin/guard/alerts/check", headers=h).json()["just_sent"] == [], "not sent twice in a month"

    monkeypatch.setattr(settings, "cost_fixed_usd_month", 12.0)
    assert c.post("/api/v1/admin/guard/alerts/check", headers=h).json()["just_sent"] == [100]
    assert "paused" in [json.loads(f.read_text()) for f in sorted(tmp_path.glob("*.json"))][-1]["body"]
    with SessionLocal() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "guard.spend_alert")).first() is not None
        assert guard.alerts(db, datetime(2099, 1, 5, tzinfo=timezone.utc))["sent"] == [], "a new month starts again"
        guard._put(db, "spend_alerts", {}, None)
        db.commit()
    assert guard.alert_percents() == [50, 80, 100]
    other, _ = login(c, "alert-user@x.com")
    assert c.post("/api/v1/admin/guard/alerts/check", headers=other).status_code == 403


def test_the_internal_plan_has_no_quotas_but_the_emergency_stop_still_applies(c, project, monkeypatch):
    from app.plans import UNLIMITED
    h, w, url, asset = project
    ah = admin(c)
    monkeypatch.setattr(jobs, "submit", lambda job_id: None)
    plans = {p["key"]: p for p in c.get("/api/v1/admin/plans", headers=ah).json()}
    assert plans["internal"]["name"].startswith("Internal") and plans["internal"]["limits"]["exports"] == UNLIMITED
    assert c.put(f"/api/v1/admin/workspaces/{w}/plan", json={"plan_key": "internal"}, headers=ah).status_code == 200
    try:
        u = c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()
        assert u["plan"] == "internal" and u["storage_limit_mb"] == UNLIMITED and u["exports_limit"] == UNLIMITED
        assert c.post("/api/v1/admin/guard/emergency", json={"on": True, "reason": "internal too"}, headers=ah).status_code == 200
        r = c.post(url + "/render", json={"hardware": False}, headers=h)
        assert r.status_code == 503 and "internal too" in r.json()["detail"], "no quota is not the same as no safety stop"
        assert c.post("/api/v1/admin/guard/emergency", json={"on": False}, headers=ah).json()["blocked"] == ""
        assert c.post(url + "/render", json={"hardware": False}, headers=h).status_code == 202
    finally:
        c.post("/api/v1/admin/guard/emergency", json={"on": False}, headers=ah)
        c.put(f"/api/v1/admin/workspaces/{w}/plan", json={"plan_key": "free"}, headers=ah)
