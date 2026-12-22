"""Admin: only admins; workspaces with usage; moving a workspace to another plan; editing plan limits; audit log; CLI."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import admin as admin_cli
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, User
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def account(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def confirmed(c, h):
    """Admin changes need a fresh password check: the headers with that confirmation added."""
    t = c.post("/api/v1/admin/confirm", json={"password": PW}, headers=h).json()["token"]
    return {**h, "X-Admin-Confirm": t}


def test_only_admins(c, capsys):
    h, _ = account(c, "adm-user@x.com")
    for method, url in (("get", "/api/v1/admin/workspaces"), ("get", "/api/v1/admin/plans"),
                        ("put", "/api/v1/admin/plans/free"), ("put", "/api/v1/admin/workspaces/x/plan")):
        assert getattr(c, method)(url, headers=h, **({"json": {}} if method == "put" else {})).status_code == 403, url
        assert getattr(c, method)(url, **({"json": {}} if method == "put" else {})).status_code == 401, url
    assert c.get("/api/v1/auth/me", headers=h).json()["is_admin"] is False

    assert admin_cli.main(["grant", "ADM-USER@x.com"]) == 0, "the CLI finds the account whatever the case"
    assert "now an admin" in capsys.readouterr().out
    assert c.get("/api/v1/auth/me", headers=h).json()["is_admin"] is True
    assert c.get("/api/v1/admin/plans", headers=h).status_code == 200
    assert admin_cli.main(["list"]) == 0 and "adm-user@x.com" in capsys.readouterr().out
    assert admin_cli.main(["revoke", "adm-user@x.com"]) == 0
    assert c.get("/api/v1/admin/plans", headers=h).status_code == 403
    assert admin_cli.main(["grant", "nobody@x.com"]) == 1 and admin_cli.main(["promote"]) == 2


def test_workspaces_and_plan_changes(c):
    ha, _ = account(c, "adm-boss@x.com")
    admin_cli.main(["grant", "adm-boss@x.com"])
    ha = confirmed(c, ha)
    hu, wu = account(c, "adm-cust@x.com")
    c.post(f"/api/v1/workspaces/{wu}/assets", files={"file": ("a.png", open(__file__, "rb"))}, headers=hu)  # may be refused; storage just stays 0

    rows = c.get("/api/v1/admin/workspaces", params={"q": "ADM-CUST"}, headers=ha).json()
    assert len(rows) == 1
    r = rows[0]
    assert r["id"] == wu and r["owner"] == "adm-cust@x.com" and r["plan_key"] == "free" and r["members"] == 1
    assert {"storage_mb", "exports", "transcription_minutes", "broadcast_minutes", "created_at"} <= set(r)
    assert len(c.get("/api/v1/admin/workspaces", headers=ha).json()) >= 2

    assert c.put(f"/api/v1/admin/workspaces/{wu}/plan", json={"plan_key": "nope"}, headers=ha).status_code == 422
    assert c.put("/api/v1/admin/workspaces/none/plan", json={"plan_key": "creator"}, headers=ha).status_code == 404
    assert c.put(f"/api/v1/admin/workspaces/{wu}/plan", json={"plan_key": "creator"}, headers=ha).json()["plan_key"] == "creator"
    u = c.get(f"/api/v1/workspaces/{wu}/usage", headers=hu).json()
    assert u["plan"] == "creator" and u["storage_limit_mb"] == 20480, "the customer sees the new limits at once"
    plans = {p["key"]: p for p in c.get("/api/v1/admin/plans", headers=ha).json()}
    assert list(plans)[:2] == ["free", "creator"] and plans["creator"]["workspaces"] >= 1
    with SessionLocal() as db:
        log = db.scalars(select(AuditLog).where(AuditLog.action == "admin.workspace_plan_changed")).all()
        assert any(a.detail == {"workspace": wu, "from": "free", "to": "creator"} for a in log)


def test_edit_plan_limits(c):
    ha, _ = account(c, "adm-boss2@x.com")
    admin_cli.main(["grant", "adm-boss2@x.com"])
    ha = confirmed(c, ha)
    before = {p["key"]: p for p in c.get("/api/v1/admin/plans", headers=ha).json()}["enterprise"]
    url = "/api/v1/admin/plans/enterprise"
    assert c.put(url, json={"limits": {"exports": -1}}, headers=ha).status_code == 422
    assert c.put(url, json={"limits": {"price": 5}}, headers=ha).status_code == 422, "only known limits"
    assert c.put(url, json={"limits": {"max_export_height": 100}}, headers=ha).status_code == 422
    assert c.put("/api/v1/admin/plans/nope", json={"limits": {}}, headers=ha).status_code == 404
    r = c.put(url, json={"name": "Enterprise beta", "limits": {"exports": 12345, "storage_mb": before["limits"]["storage_mb"]}}, headers=ha).json()
    assert r["limits"]["exports"] == 12345 and r["name"] == "Enterprise beta"
    assert r["changed"] == ["exports", "name"], "unchanged values are not recorded as changes"
    assert r["limits"]["transcription_minutes"] == before["limits"]["transcription_minutes"], "other limits are kept"
    with SessionLocal() as db:
        a = db.scalars(select(AuditLog).where(AuditLog.action == "admin.plan_edited")).all()[-1]
        assert a.detail["changed"]["exports"] == [before["limits"]["exports"], 12345]
    # put it back for other tests
    c.put(url, json={"name": before["name"], "limits": before["limits"]}, headers=ha)


def test_new_plan_limits_are_added_to_existing_plans():
    """A limit added to the defaults after a plan row was seeded is filled in on start-up; admin edits are kept."""
    from app.db import SessionLocal
    from app.main import init_db
    from app.models import Plan
    with SessionLocal() as db:
        p = db.get(Plan, "creator")
        p.limits = {k: v for k, v in p.limits.items() if k != "max_export_minutes"} | {"exports": 77}
        db.commit()
    init_db()
    with SessionLocal() as db:
        p = db.get(Plan, "creator")
        assert p.limits["max_export_minutes"] == 120 and p.limits["exports"] == 77
        p.limits = {**p.limits, "exports": 100}
        db.commit()


def test_admin_changes_need_a_fresh_password_check(c, monkeypatch):
    from app import ratelimit
    from app.routers import admin as admin_mod
    h, _ = account(c, "adm-sudo@x.com")
    admin_cli.main(["grant", "adm-sudo@x.com"])
    hu, wu = account(c, "adm-sudo-cust@x.com")
    url = f"/api/v1/admin/workspaces/{wu}/plan"
    assert c.get("/api/v1/admin/workspaces", headers=h).status_code == 200, "looking needs no confirmation"
    r = c.put(url, json={"plan_key": "creator"}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == admin_mod.CONFIRM_NEEDED
    assert c.post("/api/v1/admin/confirm", json={"password": "wrong-password-1"}, headers=h).status_code == 401
    assert c.post("/api/v1/admin/confirm", json={"password": PW}, headers=hu).status_code == 403, "not for non-admins"
    tok = c.post("/api/v1/admin/confirm", json={"password": PW}, headers=h).json()
    assert tok["expires_in"] == 600
    assert c.put(url, json={"plan_key": "creator"}, headers={**h, "X-Admin-Confirm": tok["token"]}).status_code == 200
    # the confirmation is no session: it can't call the API on its own, and it's tied to the admin who made it
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok['token']}"}).status_code == 401
    other, _ = account(c, "adm-sudo2@x.com")
    admin_cli.main(["grant", "adm-sudo2@x.com"])
    assert c.put(url, json={"plan_key": "free"}, headers={**other, "X-Admin-Confirm": tok["token"]}).status_code == 403
    assert c.put(url, json={"plan_key": "free"}, headers={**h, "X-Admin-Confirm": "nonsense"}).status_code == 403
    # a session token is not a confirmation either
    assert c.put(url, json={"plan_key": "free"}, headers={**h, "X-Admin-Confirm": h["Authorization"][7:]}).status_code == 403
    # it runs out
    from app.security import make_token
    old = make_token(c.get("/api/v1/auth/me", headers=h).json()["id"], -1, scope="admin-confirm")
    assert c.put(url, json={"plan_key": "free"}, headers={**h, "X-Admin-Confirm": old}).status_code == 403
    # guessing is limited
    ratelimit._hits.clear()
    codes = [c.post("/api/v1/admin/confirm", json={"password": "wrong-password-1"}, headers=h).status_code for _ in range(11)]
    assert codes[-1] == 429
    ratelimit._hits.clear()
