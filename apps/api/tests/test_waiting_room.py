"""Studio waiting room (guests wait until let in) and co-host links (co-hosts can admit guests and run the stage)."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import livekit
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, StudioRequest
from app.routers import studio as studio_router
from tests.test_studio import claims, invite, join, mk


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    studio_router._hits.clear()
    monkeypatch.setattr(livekit, "update_room_metadata", lambda room, md: True)
    monkeypatch.setattr(livekit, "remove_participant", lambda room, identity: None)


def base(w, s):
    return f"/api/v1/workspaces/{w}/studios/{s['id']}"


def wait(c, j):
    return c.post("/api/v1/guest/wait", json={"request_id": j["request_id"], "wait_token": j["wait_token"]}).json()


def test_without_a_waiting_room_guests_join_straight_away(c):
    h, w, s = mk(c, "wr-off@x.com")
    assert s["waiting_room"] is False
    j = join(c, invite(c, h, w, s)["token"]).json()
    assert j["token"] and j["waiting"] is False and j["cohost_key"] == ""


def test_guest_waits_and_is_admitted(c):
    h, w, s = mk(c, "wr-admit@x.com")
    assert c.patch(f"{base(w, s)}/settings", json={"waiting_room": True}, headers=h).json()["waiting_room"] is True
    j = join(c, invite(c, h, w, s)["token"], "Ada").json()
    assert j["waiting"] is True and j["token"] == "" and j["wait_token"]
    assert wait(c, j) == {"status": "waiting"}
    lob = c.get(f"{base(w, s)}/lobby", headers=h).json()
    assert lob["waiting_room"] is True and [x["name"] for x in lob["waiting"]] == ["Ada"]
    assert c.post(f"{base(w, s)}/lobby/{j['request_id']}/admit", headers=h).status_code == 204
    r = wait(c, j)
    assert r["status"] == "admitted" and claims(r["token"])["video"]["roomAdmin"] is False
    assert claims(r["token"])["sub"].startswith("guest-")
    assert c.get(f"{base(w, s)}/lobby", headers=h).json()["waiting"] == []
    assert c.post(f"{base(w, s)}/lobby/{j['request_id']}/admit", headers=h).status_code == 404, "decided once"


def test_denied_wrong_secret_and_expired(c):
    h, w, s = mk(c, "wr-deny@x.com")
    c.patch(f"{base(w, s)}/settings", json={"waiting_room": True}, headers=h)
    tok = invite(c, h, w, s)["token"]
    j = join(c, tok).json()
    assert c.post("/api/v1/guest/wait", json={"request_id": j["request_id"], "wait_token": "x" * 30}).status_code == 404
    c.post(f"{base(w, s)}/lobby/{j['request_id']}/deny", headers=h)
    assert wait(c, j) == {"status": "denied"}
    j2 = join(c, tok).json()
    with SessionLocal() as db:
        db.get(StudioRequest, j2["request_id"]).created_at = datetime.now(timezone.utc) - timedelta(minutes=31)
        db.commit()
    assert wait(c, j2) == {"status": "expired"}
    assert c.get(f"{base(w, s)}/lobby", headers=h).json()["waiting"] == [], "expired guests aren't listed"
    assert c.post(f"{base(w, s)}/lobby/{j2['request_id']}/admit", headers=h).status_code == 404


def test_cohost_skips_the_waiting_room_and_can_run_the_studio(c):
    h, w, s = mk(c, "wr-co@x.com")
    c.patch(f"{base(w, s)}/settings", json={"waiting_room": True}, headers=h)
    co = join(c, invite(c, h, w, s, cohost=True)["token"], "Co").json()
    assert co["waiting"] is False and co["token"] and co["cohost_key"] and co["studio_id"] == s["id"]
    assert claims(co["token"])["sub"].startswith("cohost-")
    k = {"X-Studio-Key": co["cohost_key"]}
    g = join(c, invite(c, h, w, s)["token"], "Guest").json()
    assert [x["name"] for x in c.get(f"{base(w, s)}/lobby", headers=k).json()["waiting"]] == ["Guest"]
    assert c.post(f"{base(w, s)}/lobby/{g['request_id']}/admit", headers=k).status_code == 204
    st = c.get(f"{base(w, s)}/stage", headers=k).json()["state"]
    st["layout"] = "solo"
    assert c.put(f"{base(w, s)}/stage", json=st, headers=k).status_code == 200
    assert c.get(f"{base(w, s)}/stage", headers=h).json()["state"]["layout"] == "solo", "the host sees the co-host's change"
    assert c.post(f"{base(w, s)}/scenes", json={"name": "Co look"}, headers=k).status_code == 201
    assert c.post(f"{base(w, s)}/participants/guest-abc/remove", headers=k).status_code == 204
    assert c.post(f"{base(w, s)}/participants/cohost-abc/remove", headers=k).status_code == 403
    assert c.post(f"{base(w, s)}/participants/host-abc/remove", headers=k).status_code == 400
    with SessionLocal() as db:
        assert db.query(AuditLog).filter(AuditLog.action == "studio.guest_admitted").filter(AuditLog.actor_id.is_(None)).count() >= 1
    # what co-hosts can't do: make links, start recordings, or touch the workspace
    assert c.post(f"{base(w, s)}/invites", json={}, headers=k).status_code == 401
    assert c.get(f"/api/v1/workspaces/{w}/assets", headers=k).status_code == 401


def test_cohost_key_is_tied_to_its_studio_and_its_link(c):
    h, w, s = mk(c, "wr-key@x.com")
    inv = invite(c, h, w, s, cohost=True)
    k = {"X-Studio-Key": join(c, inv["token"]).json()["cohost_key"]}
    h2, w2, s2 = mk(c, "wr-key2@x.com")
    assert c.get(f"{base(w2, s2)}/stage", headers=k).status_code == 404, "another studio"
    assert c.get(f"{base(w, s)}/stage", headers={"X-Studio-Key": "nonsense"}).status_code == 401
    assert c.get(f"{base(w, s)}/stage", headers={"Authorization": f"Bearer {k['X-Studio-Key']}"}).status_code == 401, "not a sign-in token"
    c.delete(f"{base(w, s)}/invites/{inv['id']}", headers=h)
    assert c.get(f"{base(w, s)}/stage", headers=k).status_code == 403, "revoking the link ends co-host access"


def test_plain_guests_and_viewers_cannot_run_the_lobby(c):
    h, w, s = mk(c, "wr-perm@x.com")
    other, _, _ = mk(c, "wr-perm2@x.com")
    assert c.get(f"{base(w, s)}/lobby", headers=other).status_code == 404
    assert c.patch(f"{base(w, s)}/settings", json={"waiting_room": True}, headers=other).status_code == 404
    assert c.get(f"{base(w, s)}/lobby").status_code == 401
