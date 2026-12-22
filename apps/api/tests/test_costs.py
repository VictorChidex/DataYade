"""Cost dashboard: platform-wide activity by month, cost at the configured rates, and the projection against the budget."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import admin as admin_cli, costs
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Job
from tests.signup import register

PW = "correct-horse-1"
R0 = {"fixed_month": 0.0, "storage_gb_month": 0.0, "render_minute": 0.0, "transcription_minute": 0.0, "broadcast_minute": 0.0}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def test_month_fraction_and_projection():
    mid = datetime(2026, 4, 16, tzinfo=timezone.utc)           # 15 of 30 days gone
    assert costs.month_fraction(mid) == pytest.approx(0.5)
    assert costs.month_fraction(datetime(2026, 4, 1, tzinfo=timezone.utc)) > 0, "never zero on the 1st"
    act = {"render_minutes": 100, "transcription_minutes": 60, "broadcast_minutes": 30}
    r = {**R0, "fixed_month": 6, "storage_gb_month": 0.02, "render_minute": 0.01, "broadcast_minute": 0.1}
    p = costs.projection(act, 50, r, 20, mid)
    assert p["activity_so_far"] == 4.0 and p["fixed"] == 6 and p["storage"] == 1.0
    assert p["projected"] == 15.0, "fixed + storage + activity doubled at half the month"
    assert p["state"] == "ok", "75% of the budget"
    assert costs.projection(act, 50, r, 18, mid)["state"] == "near", "over 80% of the budget"
    assert costs.projection(act, 50, r, 12, mid)["state"] == "over"
    assert costs.projection(act, 50, r, 100, mid)["state"] == "ok"
    assert costs.projection(act, 50, R0, 20, mid)["state"] == "no_rates", "no rates set: say so, don't claim it's fine"


def test_cost_report_endpoint(c, monkeypatch):
    r = register(c, json={"email": "cost-admin@x.com", "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    assert c.get("/api/v1/admin/costs", headers=h).status_code == 403
    admin_cli.main(["grant", "cost-admin@x.com"])

    before = c.get("/api/v1/admin/costs", headers=h).json()["months"][0]
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:   # a 3-minute export that finished just now, and one that failed (not counted)
        db.add(Job(workspace_id=w, user_id="x", kind="render", status="done", created_at=now - timedelta(minutes=3), finished_at=now))
        db.add(Job(workspace_id=w, user_id="x", kind="render", status="failed", created_at=now - timedelta(minutes=9), finished_at=now))
        db.commit()
    monkeypatch.setattr(settings, "cost_fixed_usd_month", 5.0)
    monkeypatch.setattr(settings, "cost_render_usd_minute", 0.5)
    monkeypatch.setattr(settings, "cost_budget_usd", 7.0)
    rep = c.get("/api/v1/admin/costs", params={"months": 3}, headers=h).json()
    m = rep["months"][0]
    assert len(rep["months"]) == 3 and m["current"] is True and rep["months"][1]["current"] is False
    assert m["render_minutes"] == pytest.approx(before["render_minutes"] + 3, abs=0.1)
    assert m["cost"] == pytest.approx(5 + 0.5 * m["render_minutes"] + 0 * m["broadcast_minutes"], abs=0.01)
    assert rep["months"][1]["cost"] == 5.0, "past months: the flat monthly cost and their own activity"
    assert rep["budget"] == 7.0 and rep["rates"]["render_minute"] == 0.5
    t = rep["this_month"]
    assert t["fixed"] == 5.0 and t["state"] in ("near", "over") and t["projected"] >= t["fixed"] + t["activity_so_far"]
    assert {"users", "workspaces", "library_gb", "media_on_disk_gb", "database_mb"} <= set(rep["now"])
    assert rep["now"]["users"] >= 1
