import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import ratelimit
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import User, WorkspaceInvite
from tests.signup import register

PW = "correct-horse-battery-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _clean():
    ratelimit.reset()


def user(c, email):
    r = register(c, json={"email": email, "password": PW, "name": "Person"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h


def team(c, h, name="Crew"):
    return c.post("/api/v1/workspaces", json={"name": name}, headers=h).json()["id"]


def invite(c, h, w, email, role="editor"):
    return c.post(f"/api/v1/workspaces/{w}/invitations", json={"email": email, "role": role}, headers=h)


def accept(c, h, path):
    return c.post("/api/v1/invitations/accept", json={"token": path.rsplit("/", 1)[1]}, headers=h)


def role_of(c, h, w, email):
    m = {x["email"]: x["role"] for x in c.get(f"/api/v1/workspaces/{w}/members", headers=h).json()}
    return m.get(email)


def uid_of(email):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def test_invite_accept_flow_and_single_use(c):
    o = user(c, "own1@x.com"); w = team(c, o)
    g = user(c, "guest1@x.com")
    r = invite(c, o, w, "Guest1@X.com", "editor")
    assert r.status_code == 201 and r.json()["email"] == "guest1@x.com"
    mail = [json.loads(f.read_text()) for f in settings.outbox_dir.glob("*.json")]
    assert any(m["to"] == "guest1@x.com" and r.json()["path"] in m["body"] for m in mail), "emailed too"
    a = accept(c, g, r.json()["path"])
    assert a.status_code == 200 and a.json()["role"] == "editor"
    assert role_of(c, o, w, "guest1@x.com") == "editor"
    assert accept(c, g, r.json()["path"]).status_code == 404, "single use"
    assert c.get(f"/api/v1/workspaces/{w}/invitations", headers=o).json() == []


def test_wrong_account_expired_revoked_and_garbage_are_indistinguishable(c):
    o = user(c, "own2@x.com"); w = team(c, o)
    other = user(c, "other2@x.com"); target = user(c, "target2@x.com")
    p = invite(c, o, w, "target2@x.com").json()
    wrong = accept(c, other, p["path"])
    garbage = accept(c, other, "/invite/" + "z" * 43)
    assert wrong.status_code == garbage.status_code == 404 and wrong.json() == garbage.json()
    iid = p["id"]
    assert c.delete(f"/api/v1/workspaces/{w}/invitations/{iid}", headers=o).status_code == 204
    assert accept(c, target, p["path"]).json() == garbage.json()
    p2 = invite(c, o, w, "target2@x.com").json()
    with SessionLocal() as db:
        db.get(WorkspaceInvite, p2["id"]).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1); db.commit()
    assert accept(c, target, p2["path"]).status_code == 404
    assert c.post("/api/v1/invitations/accept", json={"token": "z" * 43}).status_code == 401, "must be signed in"
    assert role_of(c, o, w, "target2@x.com") is None


def test_invite_rules(c, monkeypatch):
    o = user(c, "own3@x.com"); w = team(c, o)
    member = user(c, "m3@x.com")
    accept(c, member, invite(c, o, w, "m3@x.com", "viewer").json()["path"])
    assert invite(c, o, w, "m3@x.com").status_code == 409, "already a member"
    assert invite(c, o, w, "not-an-email").status_code == 422
    assert invite(c, o, w, "a@x.com", "owner").status_code == 422
    personal = c.get("/api/v1/workspaces", headers=o).json()
    pid = next(x["id"] for x in personal if x["kind"] == "personal")
    assert invite(c, o, pid, "a@x.com").status_code == 409
    assert invite(c, member, w, "a@x.com").status_code == 403, "viewers cannot invite"
    stranger = user(c, "stranger3@x.com")
    assert invite(c, stranger, w, "a@x.com").status_code == 404
    monkeypatch.setattr(settings, "require_verified_email", True)
    assert invite(c, o, w, "b@x.com").status_code == 201, "the sign-up link already confirmed the address"
    with SessionLocal() as db:  # an account from before sign-up links, never confirmed
        db.scalar(select(User).where(User.email == c.get("/api/v1/auth/me", headers=o).json()["email"])).email_verified_at = None
        db.commit()
    assert invite(c, o, w, "b2@x.com").status_code == 403, "inviter must have a verified email"


def test_admins_cannot_escalate_and_owners_can(c):
    o = user(c, "own4@x.com"); w = team(c, o)
    ad, ed, v = user(c, "ad4@x.com"), user(c, "ed4@x.com"), user(c, "v4@x.com")
    # only an owner may mint an admin
    assert accept(c, ad, invite(c, o, w, "ad4@x.com", "admin").json()["path"]).status_code == 200
    accept(c, ed, invite(c, o, w, "ed4@x.com", "editor").json()["path"])
    accept(c, v, invite(c, o, w, "v4@x.com", "viewer").json()["path"])
    assert invite(c, ad, w, "x4@x.com", "admin").status_code == 403
    assert invite(c, ad, w, "x4@x.com", "editor").status_code == 201
    url = lambda email: f"/api/v1/workspaces/{w}/members/{uid_of(email)}"
    assert c.patch(url("ed4@x.com"), json={"role": "admin"}, headers=ad).status_code == 403, "admin can't promote to admin"
    assert c.patch(url("ed4@x.com"), json={"role": "viewer"}, headers=ad).status_code == 200
    assert c.patch(url("own4@x.com"), json={"role": "viewer"}, headers=ad).status_code == 403, "admin can't touch owner"
    assert c.patch(url("ad4@x.com"), json={"role": "owner"}, headers=ad).status_code == 403, "nor self-promote"
    assert c.delete(url("own4@x.com"), headers=ad).status_code == 403
    assert c.patch(url("v4@x.com"), json={"role": "editor"}, headers=ed).status_code == 403, "editors manage nobody"
    assert c.patch(url("ed4@x.com"), json={"role": "admin"}, headers=o).status_code == 200
    assert role_of(c, o, w, "ed4@x.com") == "admin"


def test_last_owner_is_protected_and_leaving_works(c):
    o = user(c, "own5@x.com"); w = team(c, o)
    co = user(c, "co5@x.com")
    accept(c, co, invite(c, o, w, "co5@x.com", "editor").json()["path"])
    me = f"/api/v1/workspaces/{w}/members/{uid_of('own5@x.com')}"
    assert c.patch(me, json={"role": "admin"}, headers=o).status_code == 409
    assert c.delete(me, headers=o).status_code == 409
    assert c.patch(f"/api/v1/workspaces/{w}/members/{uid_of('co5@x.com')}", json={"role": "owner"}, headers=o).status_code == 200
    assert c.patch(me, json={"role": "admin"}, headers=o).status_code == 200, "fine once there are two owners"
    assert c.delete(f"/api/v1/workspaces/{w}/members/{uid_of('co5@x.com')}", headers=co).status_code == 409, "co is now the last owner"
    assert c.delete(me, headers=o).status_code == 204, "an admin can leave"
    assert c.get(f"/api/v1/workspaces/{w}/members", headers=o).status_code == 404, "and then has no access"


def test_cross_workspace_isolation_of_member_management(c):
    o1 = user(c, "own6@x.com"); w1 = team(c, o1)
    o2 = user(c, "own7@x.com"); w2 = team(c, o2)
    v = user(c, "v7@x.com")
    accept(c, v, invite(c, o2, w2, "v7@x.com", "viewer").json()["path"])
    tgt = uid_of("v7@x.com")
    assert c.patch(f"/api/v1/workspaces/{w1}/members/{tgt}", json={"role": "editor"}, headers=o1).status_code == 404
    assert c.delete(f"/api/v1/workspaces/{w1}/members/{tgt}", headers=o1).status_code == 404
    assert c.get(f"/api/v1/workspaces/{w2}/members", headers=o1).status_code == 404
    inv = invite(c, o2, w2, "z@x.com").json()
    assert c.delete(f"/api/v1/workspaces/{w1}/invitations/{inv['id']}", headers=o1).status_code == 404
    assert role_of(c, o2, w2, "v7@x.com") == "viewer"


def test_invite_secret_not_stored_in_plaintext(c):
    o = user(c, "own8@x.com"); w = team(c, o)
    p = invite(c, o, w, "q@x.com").json()
    raw = p["path"].rsplit("/", 1)[1]
    with SessionLocal() as db:
        assert raw not in str(db.get(WorkspaceInvite, p["id"]).__dict__)
