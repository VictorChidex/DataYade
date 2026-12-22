"""Per-unit costs (per user, active user, export, recording minute) and each workspace's usage-driven cost."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import admin as admin_cli, costs
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Asset, Job, Recording, Studio, UsageEvent
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def acct(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_unit_costs_follow_the_rates_and_activity(c, monkeypatch):
    h, w = acct(c, "unit-admin@x.com")
    admin_cli.main(["grant", "unit-admin@x.com"])
    _, busy = acct(c, "unit-busy@x.com")
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        # the busy workspace: one 4-minute export, a 10-minute recording of 1 GB, 30 minutes transcribed
        db.add(Job(workspace_id=busy, user_id="u-busy", kind="render", status="done", created_at=now - timedelta(minutes=4), finished_at=now))
        db.add(UsageEvent(workspace_id=busy, user_id="u-busy", kind="export", quantity=1))
        db.add(UsageEvent(workspace_id=busy, user_id="u-busy", kind="transcription", quantity=1800))
        s = Studio(workspace_id=busy, name="S", room_name="unit-room", created_by="u-busy")
        db.add(s)
        db.flush()
        db.add(Recording(studio_id=s.id, workspace_id=busy, egress_id="eg", status="ready", started_by="u-busy",
                         started_at=now - timedelta(minutes=10), ended_at=now))
        db.add(Asset(workspace_id=busy, uploader_id="u-busy", filename="rec.mp4", media_type="video", mime="video/mp4",
                     size=costs.GB, sha256="unit-rec", storage_key="unit-rec.mp4", source="recording"))
        db.commit()

    zero = c.get("/api/v1/admin/costs", headers=h).json()
    assert zero["units"]["per_export"] in (0, None) and zero["units"]["per_ai_generation"] is None, "no rates: nothing costs anything"

    monkeypatch.setattr(settings, "cost_fixed_usd_month", 10.0)
    monkeypatch.setattr(settings, "cost_render_usd_minute", 0.25)
    monkeypatch.setattr(settings, "cost_broadcast_usd_minute", 0.1)
    monkeypatch.setattr(settings, "cost_transcription_usd_minute", 0.01)
    monkeypatch.setattr(settings, "cost_storage_usd_gb_month", 0.5)
    rep = c.get("/api/v1/admin/costs", headers=h).json()
    u, tm = rep["units"], rep["this_month"]
    assert u["registered_users"] >= 2 and u["active_users"] >= 2, "signing in counts as active"
    assert u["per_registered_user"] == pytest.approx(tm["projected"] / u["registered_users"], abs=1e-3)
    assert u["per_active_user"] == pytest.approx(tm["projected"] / u["active_users"], abs=1e-3)
    assert u["per_export"] is not None and u["per_export"] > 0
    # recordings this month in the whole test database include ours: at least 10 minutes, priced at the live rate plus storage
    assert u["recording_minutes"] >= 10
    assert u["per_recording_minute"] >= 0.1
    assert u["per_transcription_minute"] == 0.01 and u["per_broadcast_minute"] == 0.1

    mine = next(x for x in rep["top_workspaces"] if x["id"] == busy)
    assert mine["render_minutes"] == pytest.approx(4, abs=0.1) and mine["live_minutes"] == pytest.approx(10, abs=0.1)
    assert mine["transcription_minutes"] == 30
    expected = 4 * 0.25 + 30 * 0.01 + 10 * 0.1 + mine["storage_gb"] * 0.5
    assert mine["cost"] == pytest.approx(expected, abs=0.02)
    assert rep["top_workspaces"][0]["cost"] >= mine["cost"], "most expensive first"

    rows = {r["id"]: r for r in c.get("/api/v1/admin/workspaces", headers=h).json()}
    assert rows[busy]["cost_usd"] == mine["cost"] and rows[w]["cost_usd"] <= mine["cost"]


def test_empty_months_divide_safely():
    assert costs._per(5.0, 0) is None and costs._per(5.0, 2) == 2.5
