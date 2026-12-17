import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import livekit
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Membership, StreamDestination
from app.routers import broadcast as bc

KEY = "live_123456_SuperSecretStreamKey"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


class FakeEgress:
    """Stands in for LiveKit Egress so these tests need no Docker."""
    def __init__(self):
        self.started, self.stopped, self.status, self.fail = [], [], "EGRESS_ACTIVE", None

    def start(self, room, urls, layout, preset, custom_base_url=""):
        self.base_url = custom_base_url
        if self.fail:
            raise self.fail
        self.started.append((room, urls, layout, preset))
        return {"egress_id": f"EG_{len(self.started)}"}

    def stop(self, room, eid):
        self.stopped.append(eid)

    def lst(self, room, eid):
        return [{"egress_id": eid, "status": self.status}]


@pytest.fixture()
def fake(monkeypatch):
    f = FakeEgress()
    monkeypatch.setattr(livekit, "start_stream", f.start)
    monkeypatch.setattr(livekit, "stop_stream", f.stop)
    monkeypatch.setattr(livekit, "list_egress", f.lst)
    return f


def setup(c, email):
    r = c.post("/api/v1/auth/register", json={"email": email, "password": "correct-horse-1", "name": "H"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    s = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "S"}, headers=h).json()
    return h, w, s


def dest(c, h, w, **kw):
    body = {"name": "YT", "platform": "youtube", "stream_key": KEY} | kw
    return c.post(f"/api/v1/workspaces/{w}/destinations", json=body, headers=h)


def test_key_is_encrypted_at_rest_and_never_returned(c, fake):
    h, w, s = setup(c, "b1@x.com")
    r = dest(c, h, w)
    assert r.status_code == 201 and KEY not in r.text and r.json()["key_hint"] == KEY[-4:]
    assert KEY not in c.get(f"/api/v1/workspaces/{w}/destinations", headers=h).text
    with SessionLocal() as db:
        row = db.get(StreamDestination, r.json()["id"])
        assert KEY not in row.key_encrypted and KEY not in str(row.__dict__)
        assert KEY not in str([a.detail for a in db.scalars(select(AuditLog))]), "key must not reach the audit log"


def test_start_sends_full_url_to_egress_but_response_and_audit_do_not_leak_it(c, fake):
    h, w, s = setup(c, "b2@x.com")
    d = dest(c, h, w).json()
    r = c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast/start", json={"destination_ids": [d["id"]], "layout": "speaker", "quality": "1080p"}, headers=h)
    assert r.status_code == 201 and KEY not in r.text
    room, urls, layout, preset = fake.started[0]
    assert room == s["room_name"] and urls == [f"rtmp://a.rtmp.youtube.com/live2/{KEY}"] and layout == "speaker" and preset == "H264_1080P_30"
    with SessionLocal() as db:
        assert KEY not in str([a.detail for a in db.scalars(select(AuditLog))])


def test_only_one_broadcast_at_a_time_then_stop_then_restart(c, fake):
    h, w, s = setup(c, "b3@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    go = lambda: c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    assert go().status_code == 201
    assert go().status_code == 409
    assert c.post(base + "/stop", headers=h).json()["status"] == "ended" and fake.stopped == ["EG_1"]
    assert c.post(base + "/stop", headers=h).status_code == 409, "stopping twice is a clear error"
    assert go().status_code == 201


def test_status_reconciles_when_egress_ends_by_itself(c, fake):
    h, w, s = setup(c, "b4@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    assert c.get(base, headers=h).json()["status"] == "live"
    fake.status = "EGRESS_FAILED"
    st = c.get(base, headers=h).json()
    assert st["status"] == "failed" and "unexpectedly" in st["error"]
    fake.status = "EGRESS_ACTIVE"
    assert c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h).status_code == 201


def test_egress_failure_is_reported_without_leaking(c, fake):
    h, w, s = setup(c, "b5@x.com")
    d = dest(c, h, w).json()
    fake.fail = livekit.EgressError(500)
    r = c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast/start", json={"destination_ids": [d["id"]]}, headers=h)
    assert r.status_code == 502 and KEY not in r.text
    fake.fail = None
    assert c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast/start", json={"destination_ids": [d["id"]]}, headers=h).status_code == 201


def test_destination_validation(c, fake):
    h, w, s = setup(c, "b6@x.com")
    for bad in ("http://x.com/live", "rtmp://user:pw@host/app", "ftp://host/x", "rtmp:///app", "javascript:alert(1)"):
        assert dest(c, h, w, platform="custom", rtmp_url=bad).status_code == 422, bad
    assert dest(c, h, w, stream_key="has space").status_code == 422
    assert dest(c, h, w, platform="nope").status_code == 422
    assert dest(c, h, w, platform="custom", rtmp_url="rtmp://localhost:1935/live/").json()["rtmp_url"] == "rtmp://localhost:1935/live"


def test_private_hosts_are_refused_outside_dev(c, monkeypatch):
    h, w, s = setup(c, "b7@x.com")
    monkeypatch.setattr(settings, "env", "prod")
    for url in ("rtmp://127.0.0.1/live", "rtmp://localhost/live", "rtmp://10.0.0.5/live", "rtmp://192.168.1.2/x", "rtmp://169.254.169.254/x"):
        assert dest(c, h, w, platform="custom", rtmp_url=url).status_code == 422, url


def test_permissions_and_tenant_isolation(c, fake):
    h, w, s = setup(c, "b8@x.com")
    d = dest(c, h, w).json()
    h2, w2, s2 = setup(c, "b8-other@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    assert c.get(f"/api/v1/workspaces/{w}/destinations", headers=h2).status_code == 404
    assert c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h2).status_code == 404
    # another workspace's destination cannot be used on my studio, nor can mine on theirs
    d2 = dest(c, h2, w2).json()
    assert c.post(base + "/start", json={"destination_ids": [d2["id"]]}, headers=h).status_code == 404
    assert c.delete(f"/api/v1/workspaces/{w}/destinations/{d['id']}", headers=h2).status_code == 404
    with SessionLocal() as db:
        m = db.scalar(select(Membership).where(Membership.workspace_id == w)); m.role = "viewer"; db.commit()
    assert c.get(f"/api/v1/workspaces/{w}/destinations", headers=h).status_code == 403
    assert c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h).status_code == 403
    assert fake.started == []


def test_bad_options_and_limits(c, fake):
    h, w, s = setup(c, "b9@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast/start"
    assert c.post(base, json={"destination_ids": [d["id"]], "layout": "weird"}, headers=h).status_code == 422
    assert c.post(base, json={"destination_ids": [d["id"]], "quality": "8k"}, headers=h).status_code == 422
    assert c.post(base, json={"destination_ids": []}, headers=h).status_code == 422
    assert c.post(base, json={"destination_ids": ["a", "b", "c", "d"]}, headers=h).status_code == 422


def test_stop_tolerates_an_egress_that_no_longer_exists(c, fake, monkeypatch):
    h, w, s = setup(c, "b10@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    def gone(room, eid): raise livekit.EgressError(404)
    monkeypatch.setattr(livekit, "stop_stream", gone)
    assert c.post(base + "/stop", headers=h).json()["status"] == "ended"
    monkeypatch.setattr(livekit, "stop_stream", lambda r, e: (_ for _ in ()).throw(livekit.EgressError(500)))
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    assert c.post(base + "/stop", headers=h).status_code == 502, "a real failure must not be reported as stopped"
