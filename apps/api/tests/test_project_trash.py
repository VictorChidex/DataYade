from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import privacy
from app.db import SessionLocal
from app.main import app
from app.models import Project
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def reg(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_delete_moves_to_trash_and_restore_brings_it_back(c):
    h, w = reg(c, "trash1@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    keep = c.post(base, json={"name": "Keep"}, headers=h).json()
    p = c.post(base, json={"name": "Doomed"}, headers=h).json()
    doc = {"width": 1280, "height": 720, "fps": 30, "tracks": [{"id": "V1", "kind": "video", "clips": []}]}
    c.patch(f"{base}/{p['id']}", json={"document": doc, "base_revision": p["revision"]}, headers=h)

    assert c.delete(f"{base}/{p['id']}", headers=h).status_code == 204
    assert [x["id"] for x in c.get(base, headers=h).json()] == [keep["id"]], "gone from the project list"
    assert c.get(f"{base}/{p['id']}", headers=h).status_code == 404, "cannot be opened while trashed"
    assert c.patch(f"{base}/{p['id']}", json={"name": "x", "base_revision": 2}, headers=h).status_code == 404
    assert c.post(f"{base}/{p['id']}/duplicate", headers=h).status_code == 404
    presets = c.get(f"/api/v1/workspaces/{w}/presets", headers=h).json()
    preset = presets[0]["id"] if isinstance(presets, list) else next(iter(presets))
    assert c.post(f"/api/v1/workspaces/{w}/projects/{p['id']}/render", json={"preset": preset}, headers=h).status_code == 404, "a trashed project cannot be exported"
    assert c.post(f"/api/v1/workspaces/{w}/projects/{p['id']}/thumbnail", json={"at": 0}, headers=h).status_code == 404, "nor thumbnailed"
    t = c.get(f"{base}/trash", headers=h).json()
    assert [x["id"] for x in t] == [p["id"]] and t[0]["name"] == "Doomed" and t[0]["days_left"] == 30

    r = c.post(f"{base}/{p['id']}/restore", headers=h)
    assert r.status_code == 200 and r.json()["document"] == doc, "restored with its timeline intact"
    assert {x["id"] for x in c.get(base, headers=h).json()} == {keep["id"], p["id"]}
    assert c.get(f"{base}/trash", headers=h).json() == []
    assert c.post(f"{base}/{p['id']}/restore", headers=h).status_code == 404, "a live project cannot be 'restored'"


def test_delete_for_good_only_works_from_the_trash(c):
    h, w = reg(c, "trash2@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "P"}, headers=h).json()
    assert c.delete(f"{base}/{p['id']}/permanent", headers=h).status_code == 404, "a live project must go to the trash first"
    c.delete(f"{base}/{p['id']}", headers=h)
    assert c.delete(f"{base}/{p['id']}/permanent", headers=h).status_code == 204
    assert c.get(f"{base}/trash", headers=h).json() == []
    assert c.post(f"{base}/{p['id']}/restore", headers=h).status_code == 404
    assert c.delete(f"{base}/{p['id']}", headers=h).status_code == 404, "deleting twice is not found"


def test_trash_is_private_to_the_workspace_and_needs_the_right_role(c):
    h1, w1 = reg(c, "trash3@x.com")
    h2, w2 = reg(c, "trash4@x.com")
    p = c.post(f"/api/v1/workspaces/{w1}/projects", json={"name": "Mine"}, headers=h1).json()
    c.delete(f"/api/v1/workspaces/{w1}/projects/{p['id']}", headers=h1)
    assert c.get(f"/api/v1/workspaces/{w1}/projects/trash", headers=h2).status_code in (403, 404), "another account cannot see it"
    assert c.post(f"/api/v1/workspaces/{w1}/projects/{p['id']}/restore", headers=h2).status_code in (403, 404)
    assert c.post(f"/api/v1/workspaces/{w2}/projects/{p['id']}/restore", headers=h2).status_code == 404, "wrong workspace"
    assert c.delete(f"/api/v1/workspaces/{w1}/projects/{p['id']}/permanent", headers=h2).status_code in (403, 404)


def test_the_purge_removes_only_projects_trashed_longer_than_the_retention(c):
    h, w = reg(c, "trash5@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    ids = {n: c.post(base, json={"name": n}, headers=h).json()["id"] for n in ("live", "fresh", "old")}
    c.delete(f"{base}/{ids['fresh']}", headers=h)
    c.delete(f"{base}/{ids['old']}", headers=h)
    with SessionLocal() as db:
        db.get(Project, ids["old"]).deleted_at = datetime.now(timezone.utc) - timedelta(days=31)
        db.commit()
        res = privacy.purge(db)
        assert res["trashed_projects"] >= 1
        assert db.get(Project, ids["old"]) is None, "past 30 days: gone for good"
        assert db.get(Project, ids["fresh"]) is not None and db.get(Project, ids["live"]) is not None
    t = c.get(f"{base}/trash", headers=h).json()
    assert [x["id"] for x in t] == [ids["fresh"]]
    assert [x["id"] for x in c.get(base, headers=h).json()] == [ids["live"]]


def test_days_left_counts_down(c):
    h, w = reg(c, "trash6@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "P"}, headers=h).json()
    c.delete(f"{base}/{p['id']}", headers=h)
    with SessionLocal() as db:
        db.get(Project, p["id"]).deleted_at = datetime.now(timezone.utc) - timedelta(days=10, hours=1)
        db.commit()
    assert c.get(f"{base}/trash", headers=h).json()[0]["days_left"] == 20


def test_empty_trash_removes_only_trashed_projects_of_this_workspace(c):
    h, w = reg(c, "trash7@x.com")
    h2, w2 = reg(c, "trash8@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    live = c.post(base, json={"name": "Live"}, headers=h).json()
    a = c.post(base, json={"name": "A"}, headers=h).json()
    b = c.post(base, json={"name": "B"}, headers=h).json()
    other = c.post(f"/api/v1/workspaces/{w2}/projects", json={"name": "Other"}, headers=h2).json()
    c.delete(f"{base}/{a['id']}", headers=h); c.delete(f"{base}/{b['id']}", headers=h); c.delete(f"/api/v1/workspaces/{w2}/projects/{other['id']}", headers=h2)
    assert c.delete(f"{base}/trash", headers=h2).status_code in (403, 404), "another account cannot empty this trash"
    r = c.delete(f"{base}/trash", headers=h)
    assert r.status_code == 200 and r.json() == {"deleted": 2}
    assert c.get(f"{base}/trash", headers=h).json() == []
    assert [x["id"] for x in c.get(base, headers=h).json()] == [live["id"]]
    assert [x["id"] for x in c.get(f"/api/v1/workspaces/{w2}/projects/trash", headers=h2).json()] == [other["id"]], "the other workspace's trash is untouched"
    assert c.delete(f"{base}/trash", headers=h).json() == {"deleted": 0}, "emptying an empty trash is fine"


def test_owners_are_warned_once_before_the_trash_deletes_a_project(c, monkeypatch):
    from app import mailer, trashwarn
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    h, w = reg(c, "trash9@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    old = c.post(base, json={"name": "Old cut"}, headers=h).json()
    new = c.post(base, json={"name": "Fresh cut"}, headers=h).json()
    for p in (old, new):
        c.delete(f"{base}/{p['id']}", headers=h)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.get(Project, old["id"]).deleted_at = now - timedelta(days=28)   # 2 days left
        db.commit()
        sent.clear()
        assert trashwarn.send_trash_warnings(db, now) >= 1
        db.commit()
        mine = [m for m in sent if m[0] == "trash9@x.com"]
        assert len(mine) == 1 and mine[0][1] == "1 project will soon be deleted for good"
        assert "Old cut (deleted for good in 2 days" in mine[0][2] and "To keep it," in mine[0][2] and "Fresh cut" not in mine[0][2] and "/dashboard" in mine[0][2]
        sent.clear()
        trashwarn.send_trash_warnings(db, now + timedelta(hours=12))   # once only
        assert [m for m in sent if m[0] == "trash9@x.com"] == []
    # restored and trashed again: a new trip to the trash gets a new warning later
    c.post(f"{base}/{old['id']}/restore", headers=h)
    c.delete(f"{base}/{old['id']}", headers=h)
    with SessionLocal() as db:
        p = db.get(Project, old["id"])
        assert p.trash_warned_at is None
        p.deleted_at = now - timedelta(days=29, hours=12)
        db.commit()
        sent.clear()
        trashwarn.send_trash_warnings(db, now)
        db.commit()
        assert "within a day" in [m for m in sent if m[0] == "trash9@x.com"][0][2]


def test_trash_warning_goes_to_owners_and_admins_only(c, monkeypatch):
    from app import mailer, trashwarn
    from app.models import Membership, User
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append(to))
    h, w = reg(c, "trash10@x.com")
    hv, _ = reg(c, "trash10v@x.com")
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Shared"}, headers=h).json()
    c.delete(f"/api/v1/workspaces/{w}/projects/{p['id']}", headers=h)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        from sqlalchemy import select
        v = db.scalar(select(User).where(User.email == "trash10v@x.com"))
        db.add(Membership(user_id=v.id, workspace_id=w, role="editor"))
        db.get(Project, p["id"]).deleted_at = now - timedelta(days=27, hours=1)
        db.commit()
        sent.clear()
        trashwarn.send_trash_warnings(db, now)
        db.commit()
    assert "trash10@x.com" in sent and "trash10v@x.com" not in sent
