import io
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/t.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.signup import register

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
MP4 = b"\0\0\0\x18ftypisom" + b"\0" * 64


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def signup(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-1", "name": "T"})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    ws = c.get("/api/v1/workspaces", headers=h).json()[0]
    return h, ws["id"]


def test_auth_flow(c):
    signup(c, "a@x.com")
    assert register(c, json={"email": "A@x.com", "password": "correct-horse-1"}).status_code == 202  # same reply as a new address; no account made
    assert c.post("/api/v1/auth/login", json={"email": "a@x.com", "password": "wrong"}).status_code == 401
    r = c.post("/api/v1/auth/login", json={"email": "a@x.com", "password": "correct-horse-1"})
    assert r.status_code == 200
    assert c.get("/api/v1/auth/me").status_code == 401
    assert register(c, json={"email": "b@x.com", "password": "short"}).status_code == 422


def test_tenant_isolation_and_projects(c):
    ha, wa = signup(c, "iso-a@x.com")
    hb, wb = signup(c, "iso-b@x.com")
    p = c.post(f"/api/v1/workspaces/{wa}/projects", json={"name": "P"}, headers=ha)
    assert p.status_code == 201
    pid = p.json()["id"]
    assert c.get(f"/api/v1/workspaces/{wa}/projects", headers=hb).status_code == 404
    assert c.get(f"/api/v1/workspaces/{wb}/projects/{pid}", headers=hb).status_code == 404


def test_optimistic_concurrency(c):
    h, w = signup(c, "oc@x.com")
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "P"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    r1 = c.patch(url, json={"name": "v2", "base_revision": 1}, headers=h)
    assert r1.status_code == 200 and r1.json()["revision"] == 2
    assert c.patch(url, json={"name": "stale", "base_revision": 1}, headers=h).status_code == 409


def test_upload_rules(c):
    h, w = signup(c, "up@x.com")
    base = f"/api/v1/workspaces/{w}/assets"
    r = c.post(base, files={"file": ("a.png", io.BytesIO(PNG))}, headers=h)
    assert r.status_code == 201 and r.json()["media_type"] == "image"
    r2 = c.post(base, files={"file": ("copy.png", io.BytesIO(PNG))}, headers=h)
    assert r2.json()["id"] == r.json()["id"]  # dedupe
    assert c.post(base, files={"file": ("evil.mp4", io.BytesIO(b"MZ" + b"\0" * 50))}, headers=h).status_code == 415
    assert c.post(base, files={"file": ("v.mp4", io.BytesIO(MP4))}, headers=h).status_code == 201
    got = c.get(f"{base}/{r.json()['id']}/content", headers=h)
    assert got.content == PNG
    assert len(c.get(base, headers=h).json()) == 2


def test_quota_and_viewer_role(c):
    from app.db import SessionLocal
    from app.models import Membership, Plan, Workspace
    h, w = signup(c, "q@x.com")
    with SessionLocal() as db:
        db.add(Plan(key="tiny", name="Tiny", limits={"storage_mb": 0, "max_upload_mb": 1}))
        db.commit()
        db.get(Workspace, w).plan_key = "tiny"
        db.commit()
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("a.png", io.BytesIO(PNG))}, headers=h)
    assert r.status_code == 402
    with SessionLocal() as db:
        from sqlalchemy import select
        m = db.scalar(select(Membership).where(Membership.workspace_id == w))
        m.role = "viewer"
        db.commit()
    assert c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "x"}, headers=h).status_code == 403


def test_media_token_scope_and_range(c):
    h, w = signup(c, "mt@x.com")
    a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("a.png", io.BytesIO(PNG))}, headers=h).json()
    tok = c.get("/api/v1/auth/media-token", headers=h).json()["access_token"]
    url = f"/api/v1/workspaces/{w}/assets/{a['id']}/content"
    assert c.get(url, params={"t": tok}).content == PNG
    r = c.get(url, params={"t": tok}, headers={"Range": "bytes=0-7"})
    assert r.status_code == 206 and r.content == PNG[:8]
    # media token must not authenticate the normal API
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    # and an API token must not work as a media token
    assert c.get(url, params={"t": h["Authorization"].split()[1]}).status_code == 401
    assert c.get(url).status_code == 401
