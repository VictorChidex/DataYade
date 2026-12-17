import pytest
from fastapi.testclient import TestClient

from app.main import app

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def reg(c, email):
    r = c.post("/api/v1/auth/register", json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


DOC = {"width": 1280, "height": 720, "fps": 30, "tracks": [{"id": "V1", "kind": "video", "clips": []}]}


def test_duplicate_copies_the_timeline_and_is_independent(c):
    h, w = reg(c, "pm1@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "Original"}, headers=h).json()
    c.patch(f"{base}/{p['id']}", json={"document": DOC, "base_revision": p["revision"]}, headers=h)
    d = c.post(f"{base}/{p['id']}/duplicate", headers=h)
    assert d.status_code == 201, d.text
    d = d.json()
    assert d["id"] != p["id"] and d["name"] == "Original (copy)" and d["revision"] == 1 and d["document"] == DOC
    # editing the copy leaves the original alone, and the other way round
    c.patch(f"{base}/{d['id']}", json={"document": {**DOC, "width": 1920}, "name": "Renamed", "base_revision": d["revision"]}, headers=h)
    orig = c.get(f"{base}/{p['id']}", headers=h).json()
    assert orig["document"]["width"] == 1280 and orig["name"] == "Original"
    assert c.get(f"{base}/{d['id']}", headers=h).json()["document"]["width"] == 1920
    assert {x["id"] for x in c.get(base, headers=h).json()} == {p["id"], d["id"]}
    # custom name; a copy of a copy; long names are shortened instead of failing
    assert c.post(f"{base}/{p['id']}/duplicate", json={"name": "Take 2"}, headers=h).json()["name"] == "Take 2"
    long = c.post(base, json={"name": "x" * 160}, headers=h).json()
    ok = c.post(f"{base}/{long['id']}/duplicate", headers=h)
    assert ok.status_code == 201 and len(ok.json()["name"]) <= 160 and ok.json()["name"].endswith("(copy)")
    assert c.post(f"{base}/{p['id']}/duplicate", json={"name": ""}, headers=h).status_code == 422


def test_duplicate_respects_roles_and_workspaces(c):
    h, w = reg(c, "pm2@x.com")
    other, w2 = reg(c, "pm2-other@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "Mine"}, headers=h).json()
    assert c.post(f"{base}/{p['id']}/duplicate").status_code == 401
    assert c.post(f"{base}/{p['id']}/duplicate", headers=other).status_code in (403, 404), "not a member of this workspace"
    # the project id from one workspace cannot be duplicated through another workspace the user belongs to
    assert c.post(f"/api/v1/workspaces/{w2}/projects/{p['id']}/duplicate", headers=other).status_code == 404
    assert c.post(f"{base}/{'0' * 32}/duplicate", headers=h).status_code == 404


def test_rename_and_delete_still_work_after_duplicating(c):
    h, w = reg(c, "pm3@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "A"}, headers=h).json()
    d = c.post(f"{base}/{p['id']}/duplicate", headers=h).json()
    r = c.patch(f"{base}/{p['id']}", json={"name": "B", "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "B" and r.json()["revision"] == 2
    assert c.delete(f"{base}/{p['id']}", headers=h).status_code == 204
    assert c.get(f"{base}/{d['id']}", headers=h).status_code == 200, "deleting the original keeps the copy"
    assert c.get(f"{base}/{p['id']}", headers=h).status_code == 404
