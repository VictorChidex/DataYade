import hashlib

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Membership, StudioInvite
from app.routers import studio as studio_router
from tests.signup import register


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _reset_limiter():
    studio_router._hits.clear()


def signup(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-1", "name": "Host"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def mk(c, email):
    h, w = signup(c, email)
    s = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Sunday show"}, headers=h).json()
    return h, w, s


def invite(c, h, w, s, **kw):
    r = c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/invites", json=kw, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def join(c, token, name="Guest One"):
    return c.post("/api/v1/guest/join", json={"token": token, "name": name})


def claims(tok):
    return jwt.decode(tok, settings.livekit_secret, algorithms=["HS256"], options={"verify_aud": False})


def test_host_token_is_admin_and_room_is_unguessable(c):
    h, w, s = mk(c, "h1@x.com")
    assert len(s["room_name"]) > 20 and s["room_name"].startswith("st-")
    r = c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/host-token", headers=h)
    assert r.status_code == 200
    cl = claims(r.json()["token"])
    assert cl["video"]["roomAdmin"] is True and cl["video"]["room"] == s["room_name"] and cl["iss"] == "testkey"


def test_guest_gets_limited_token_and_secret_is_not_stored(c):
    h, w, s = mk(c, "h2@x.com")
    inv = invite(c, h, w, s)
    r = join(c, inv["token"], "  Ana   Lopez ")
    assert r.status_code == 200, r.text
    body = r.json()
    cl = claims(body["token"])
    g = cl["video"]
    assert g["roomAdmin"] is False and g["room"] == s["room_name"] and g["canPublish"] is True
    assert g["canPublishSources"] == ["camera", "microphone"], "screen share is opt-in"
    assert cl["sub"].startswith("guest-") and cl["name"] == "Ana Lopez"
    assert cl["exp"] - cl["nbf"] <= 3 * 3600 + 5
    with SessionLocal() as db:
        row = db.get(StudioInvite, inv["id"])
        assert row.token_hash == hashlib.sha256(inv["token"].encode()).hexdigest()
        assert inv["token"] not in str(row.__dict__), "plaintext link secret must never be stored"


def test_invite_permissions_matrix(c):
    h, w, s = mk(c, "h3@x.com")
    a = claims(join(c, invite(c, h, w, s, allow_video=False)["token"]).json()["token"])["video"]
    assert a["canPublishSources"] == ["microphone"]
    b = claims(join(c, invite(c, h, w, s, allow_screen=True)["token"]).json()["token"])["video"]
    assert "screen_share" in b["canPublishSources"]
    n = claims(join(c, invite(c, h, w, s, allow_video=False, allow_audio=False)["token"]).json()["token"])["video"]
    assert n["canPublish"] is False, "watch-only guest"


def test_invalid_expired_revoked_and_full_links_look_identical(c):
    h, w, s = mk(c, "h4@x.com")
    wrong = join(c, "x" * 43)
    assert wrong.status_code == 403
    inv = invite(c, h, w, s, max_uses=1)
    assert join(c, inv["token"]).status_code == 200
    full = join(c, inv["token"])
    assert full.status_code == 403 and full.json() == wrong.json(), "no oracle for which links exist"
    rev = invite(c, h, w, s)
    assert c.delete(f"/api/v1/workspaces/{w}/studios/{s['id']}/invites/{rev['id']}", headers=h).status_code == 204
    assert join(c, rev["token"]).status_code == 403
    exp = invite(c, h, w, s)
    with SessionLocal() as db:
        from datetime import datetime, timedelta, timezone
        row = db.get(StudioInvite, exp["id"]); row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1); db.commit()
    assert join(c, exp["token"]).status_code == 403


def test_authorization_boundaries(c):
    h, w, s = mk(c, "h5@x.com")
    h2, w2 = signup(c, "outsider@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}"
    assert c.post(base + "/host-token", headers=h2).status_code == 404
    assert c.post(base + "/invites", json={}, headers=h2).status_code == 404
    assert c.get(f"/api/v1/workspaces/{w}/studios", headers=h2).status_code == 404
    assert c.post(base + "/host-token").status_code == 401
    with SessionLocal() as db:  # demote to viewer
        from sqlalchemy import select
        m = db.scalar(select(Membership).where(Membership.workspace_id == w)); m.role = "viewer"; db.commit()
    assert c.post(base + "/invites", json={}, headers=h).status_code == 403
    assert c.post(base + "/host-token", headers=h).status_code == 403
    assert c.post(base + "/participants/host-abc/remove", headers=h).status_code == 403


def test_guest_endpoint_is_rate_limited(c):
    codes = [join(c, "y" * 43).status_code for _ in range(12)]
    assert codes[:10] == [403] * 10 and codes[10:] == [429, 429]


def test_unconfigured_livekit_is_a_clear_503(c, monkeypatch):
    h, w, s = mk(c, "h6@x.com")
    monkeypatch.setattr(settings, "livekit_secret", "")
    r = c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/host-token", headers=h)
    assert r.status_code == 503 and "LiveKit" in r.json()["detail"]


def test_name_validation(c):
    h, w, s = mk(c, "h7@x.com")
    inv = invite(c, h, w, s, max_uses=10)
    assert join(c, inv["token"], "").status_code == 422
    assert join(c, inv["token"], "x" * 61).status_code == 422
