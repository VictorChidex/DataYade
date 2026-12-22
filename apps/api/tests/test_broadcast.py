import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import livekit
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Membership, StreamDestination
from app.routers import broadcast as bc
from tests.signup import register

KEY = "live_123456_SuperSecretStreamKey"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


class FakeEgress:
    """Stands in for LiveKit Egress so these tests need no Docker."""
    def __init__(self):
        self.started, self.stopped, self.status, self.fail = [], [], "EGRESS_ACTIVE", None
        self.per = {}  # status of one egress id, when it differs from self.status
        self.results = {}  # stream_results of one egress id

    def start(self, room, urls, layout, preset, custom_base_url=""):
        self.base_url = custom_base_url
        if self.fail:
            raise self.fail
        self.started.append((room, urls, layout, preset))
        return {"egress_id": f"EG_{len(self.started)}"}

    def stop(self, room, eid):
        self.stopped.append(eid)

    def lst(self, room, eid):
        return [{"egress_id": eid, "status": self.per.get(eid, self.status), "stream_results": self.results.get(eid, [])}]


@pytest.fixture()
def fake(monkeypatch):
    f = FakeEgress()
    monkeypatch.setattr(livekit, "start_stream", f.start)
    monkeypatch.setattr(livekit, "stop_stream", f.stop)
    monkeypatch.setattr(livekit, "list_egress", f.lst)
    return f


def setup(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-1", "name": "H"})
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
    fake.status = "EGRESS_COMPLETE"   # ended normally (e.g. the room emptied): no restart
    st = c.get(base, headers=h).json()
    assert st["status"] == "ended" and len(fake.started) == 1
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


def small_plan(w, minutes):
    from app.models import Plan, Workspace
    with SessionLocal() as db:
        key = f"b-{w[:8]}"
        db.add(Plan(key=key, name="Test", limits={**db.get(Plan, "free").limits, "broadcast_minutes": minutes}))
        db.get(Workspace, w).plan_key = key
        db.commit()


def backdate(bid, minutes, ended=None):
    from datetime import datetime, timedelta, timezone
    from app.models import Broadcast
    with SessionLocal() as db:
        b = db.get(Broadcast, bid)
        now = datetime.now(timezone.utc)
        b.started_at = now - timedelta(minutes=minutes)
        if ended is not None:
            b.ended_at = now - timedelta(minutes=ended)
        db.commit()


def test_broadcast_minutes_are_counted_and_reported(c, fake):
    from datetime import datetime, timedelta, timezone
    from app import usage
    from app.models import Broadcast
    h, w, s = setup(c, "bm1@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    u = c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()
    assert u["broadcast_minutes_used"] == 0 and u["broadcast_minutes_limit"] == 120
    b1 = c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h).json()
    backdate(b1["id"], 10)
    assert 9.9 <= c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()["broadcast_minutes_used"] <= 10.1, "a live stream counts up to now"
    c.post(base + "/stop", headers=h)
    backdate(b1["id"], 30, ended=20)  # streamed 10 minutes
    with SessionLocal() as db:  # a stream that never reached the output service is free; one from last month does not count
        db.add(Broadcast(studio_id=s["id"], status="failed", started_by="x", destination_ids=[]))
        last = usage.month_start() - timedelta(days=1)
        db.add(Broadcast(studio_id=s["id"], egress_id="EG_old", status="ended", started_by="x", destination_ids=[],
                         started_at=last - timedelta(hours=5), ended_at=last))
        db.commit()
    assert c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()["broadcast_minutes_used"] == 10.0
    # a stream that crosses into this month counts only from the 1st
    with SessionLocal() as db:
        m = usage.month_start()
        db.add(Broadcast(studio_id=s["id"], egress_id="EG_x", status="ended", started_by="x", destination_ids=[],
                         started_at=m - timedelta(minutes=30), ended_at=m + timedelta(minutes=5)))
        db.commit()
    assert c.get(f"/api/v1/workspaces/{w}/usage", headers=h).json()["broadcast_minutes_used"] == 15.0
    assert usage.month_start(datetime(2026, 5, 9, tzinfo=timezone.utc)).day == 1


def test_going_live_is_refused_when_the_minutes_are_used_up(c, fake):
    h, w, s = setup(c, "bm2@x.com")
    small_plan(w, 5)
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    b = c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h).json()
    c.post(base + "/stop", headers=h)
    backdate(b["id"], 6, ended=1.5)  # 4.5 of 5 minutes used: under a minute left
    n = len(fake.started)
    r = c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    assert r.status_code == 402 and "Monthly broadcast limit" in r.json()["detail"] and "5 minutes" in r.json()["detail"]
    assert len(fake.started) == n, "nothing was sent to the output service"


def test_a_stream_is_ended_when_the_minutes_run_out_on_air(c, fake):
    h, w, s = setup(c, "bm3@x.com")
    small_plan(w, 5)
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    b = c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h).json()
    assert c.get(base, headers=h).json()["status"] == "live"
    backdate(b["id"], 4)
    assert c.get(base, headers=h).json()["status"] == "live", "still a minute left"
    backdate(b["id"], 5.2)
    real = livekit.stop_stream
    def down(*a):
        raise ConnectionError("unreachable")
    livekit.stop_stream = down
    try:  # the output service cannot be reached: do not mark a stream ended that may still be running
        assert c.get(base, headers=h).json()["status"] == "live"
    finally:
        livekit.stop_stream = real
    r = c.get(base, headers=h).json()
    assert r["status"] == "ended" and "minutes are used up" in r["error"]
    notes = c.get("/api/v1/notifications", headers=h).json()["items"]   # the host is told, once, with a link to the studio
    assert [n["kind"] for n in notes] == ["broadcast.limit"] and "minutes are used up" in notes[0]["text"]
    assert notes[0]["link"] == f"/studio/{w}/{s['id']}"
    c.get(base, headers=h)
    assert len(c.get("/api/v1/notifications", headers=h).json()["items"]) == 1
    assert fake.stopped[-1] == f"EG_{len(fake.started)}", "the output service was told to stop"
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "broadcast.limit"))
    assert c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h).status_code == 402


def test_server_check_ends_streams_with_nobody_watching(c, fake):
    """The studio page does not need to be open: the server's periodic check ends a stream that ran out of minutes,
    records one that stopped on its own, and leaves the rest on air."""
    from app.models import Broadcast
    h1, w1, s1 = setup(c, "bw1@x.com")
    small_plan(w1, 5)
    h2, w2, s2 = setup(c, "bw2@x.com")
    h3, w3, s3 = setup(c, "bw3@x.com")
    ids = []
    for h, w, s in ((h1, w1, s1), (h2, w2, s2), (h3, w3, s3)):
        d = dest(c, h, w).json()
        ids.append(c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast/start", json={"destination_ids": [d["id"]]}, headers=h).json()["id"])
    backdate(ids[0], 6)  # over its 5 minutes
    statuses = {f"EG_{len(fake.started) - 1}": "EGRESS_COMPLETE"}  # the second stream ended by itself
    import app.livekit as lk
    lk.list_egress = lambda room, eid: [{"egress_id": eid, "status": statuses.get(eid, "EGRESS_ACTIVE")}]
    stopped_before = list(fake.stopped)
    with SessionLocal() as db:
        r = bc.check_all(db)
    assert r["checked"] >= 3 and r["ended"] >= 2
    with SessionLocal() as db:
        b1, b2, b3 = (db.get(Broadcast, i) for i in ids)
        assert b1.status == "ended" and "minutes are used up" in b1.error
        assert b2.status == "ended" and b2.error == ""
        assert b3.status in ("starting", "live"), "a stream with minutes left keeps going"
    assert fake.stopped[len(stopped_before):] == [f"EG_{len(fake.started) - 2}"], "only the over-limit stream was told to stop"


def test_server_check_runs_on_a_timer(c, fake, monkeypatch):
    import time
    calls = []
    monkeypatch.setattr(settings, "broadcast_check_seconds", 0)
    assert bc.start_watch() is None, "0 turns the check off"
    monkeypatch.setattr(settings, "broadcast_check_seconds", 0.05)
    monkeypatch.setattr(bc, "check_all", lambda db: calls.append(1) or {"checked": 0, "ended": 0})
    stop = bc.start_watch()
    time.sleep(0.4)
    stop.set()
    n = len(calls)
    assert n >= 2
    time.sleep(0.2)
    assert len(calls) <= n + 1, "stops when asked"


def test_a_dropped_stream_reconnects_up_to_three_times(c, fake, monkeypatch):
    monkeypatch.setattr(bc, "RETRY_DELAYS", (0, 0, 0))   # attempts counted here; the waiting is tested below
    h, w, s = setup(c, "b-drop@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]], "quality": "1080p", "layout": "speaker"}, headers=h)
    assert c.get(base, headers=h).json()["status"] == "live"
    fake.status = "EGRESS_FAILED"                       # the platform dropped the connection
    st = c.get(base, headers=h).json()
    assert st["status"] == "starting" and st["restarts"] == 1 and "attempt 1 of 3" in st["error"], st
    assert c.get("/api/v1/notifications", headers=h).json()["items"] == [], "a reconnect isn't worth a notification"
    assert len(fake.started) == 2 and fake.started[1] == fake.started[0], "same room, destinations (with the key), layout and quality"
    assert fake.started[1][3] == "H264_1080P_30"
    fake.status = "EGRESS_ACTIVE"                       # back on air: the note stays so the host knows it happened
    st = c.get(base, headers=h).json()
    assert st["status"] == "live" and st["restarts"] == 1
    fake.status = "EGRESS_ABORTED"
    for n in (2, 3):
        st = c.get(base, headers=h).json()
        assert st["status"] == "starting" and st["restarts"] == n, st
    st = c.get(base, headers=h).json()                   # a fourth drop: give up
    assert st["status"] == "failed" and "dropped 4 times" in st["error"] and KEY not in str(st), st
    notes = c.get("/api/v1/notifications", headers=h).json()["items"]
    assert [n["kind"] for n in notes] == ["broadcast.failed"] and "dropped 4 times" in notes[0]["text"] and KEY not in str(notes)
    assert len(fake.started) == 4
    with SessionLocal() as db:
        acts = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.action.in_(("broadcast.reconnect", "broadcast.failed")))).all()
                if a.detail.get("studio") == s["id"]]
    assert acts.count("broadcast.reconnect") == 3 and acts.count("broadcast.failed") == 1
    fake.status = "EGRESS_ACTIVE"


def test_a_restart_that_is_refused_ends_the_stream_and_one_drop_restarts_once(c, fake, monkeypatch):
    monkeypatch.setattr(bc, "RETRY_DELAYS", (0, 0, 0))   # attempts counted here; the waiting is tested below
    h, w, s = setup(c, "b-drop2@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    room, first = fake.started[-1][0], f"EG_{len(fake.started)}"
    mine = lambda: [x for x in fake.started if x[0] == room]
    fake.per[first] = "EGRESS_FAILED"                    # only this stream dropped; its replacement stays up
    with SessionLocal() as db:                           # the background check and the studio's poll see the same drop
        bc.check_all(db)
    st = c.get(base, headers=h).json()
    assert len(mine()) == 2 and st["restarts"] == 1, "one drop, one restart"
    fake.per[f"EG_{len(fake.started)}"] = "EGRESS_FAILED"
    fake.fail = livekit.EgressError(500)                 # the output service refuses the next restart
    st = c.get(base, headers=h).json()
    assert st["status"] == "failed" and "could not be restarted" in st["error"] and KEY not in str(st), st
    fake.fail, fake.status = None, "EGRESS_ACTIVE"


def test_stopping_by_hand_clears_the_reconnect_note(c, fake):
    h, w, s = setup(c, "b-drop3@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    fake.per[f"EG_{len(fake.started)}"] = "EGRESS_FAILED"
    assert c.get(base, headers=h).json()["restarts"] == 1
    st = c.post(base + "/stop", headers=h).json()
    assert st["status"] == "ended" and st["error"] == "" and st["restarts"] == 1


def test_reconnect_attempts_wait_longer_each_time(c, fake, monkeypatch):
    from datetime import datetime, timedelta, timezone
    clock = [datetime.now(timezone.utc)]
    real = bc.datetime

    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            return clock[0]
    monkeypatch.setattr(bc, "datetime", Clock)
    h, w, s = setup(c, "b-backoff@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    room = fake.started[-1][0]
    mine = lambda: [x for x in fake.started if x[0] == room]
    drop = lambda: fake.per.__setitem__(f"EG_{len(fake.started)}", "EGRESS_FAILED")
    drop()
    st = c.get(base, headers=h).json()
    assert len(mine()) == 2 and st["restarts"] == 1 and st["retry_in"] == 0, "the first attempt is immediate"
    drop()
    st = c.get(base, headers=h).json()
    assert len(mine()) == 2 and st["status"] == "starting" and st["restarts"] == 2 and st["retry_in"] == 10, st
    clock[0] += timedelta(seconds=9)
    assert c.get(base, headers=h).json()["retry_in"] == 1 and len(mine()) == 2, "not yet"
    clock[0] += timedelta(seconds=1)
    with SessionLocal() as db:                           # the background check starts it when it is due
        bc.check_all(db)
    assert len(mine()) == 3 and c.get(base, headers=h).json()["retry_in"] == 0
    drop()
    assert c.get(base, headers=h).json()["retry_in"] == 30
    st = c.post(base + "/stop", headers=h).json()       # stopping while waiting: nothing starts later
    assert st["status"] == "ended" and st["error"] == ""
    clock[0] += timedelta(seconds=60)
    with SessionLocal() as db:
        bc.check_all(db)
    assert len(mine()) == 3


def test_an_output_that_egress_had_to_retry_is_restarted(c, fake, monkeypatch):
    """Egress keeps saying ACTIVE after it lost a destination (it retries once, then stops sending): we restart it."""
    monkeypatch.setattr(bc, "RETRY_DELAYS", (0, 10, 30))
    h, w, s = setup(c, "b-silent@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    first = f"EG_{len(fake.started)}"
    fake.results[first] = [{"status": "ACTIVE", "retries": 0}]
    assert c.get(base, headers=h).json()["status"] == "live", "healthy output: nothing happens"
    fake.results[first] = [{"status": "ACTIVE", "retries": 1, "url": "rtmp://x/" + KEY}]
    st = c.get(base, headers=h).json()
    assert first in fake.stopped and st["restarts"] == 1 and st["status"] == "starting" and KEY not in str(st), st
    fake.results[f"EG_{len(fake.started)}"] = [{"status": "FAILED", "retries": "0"}]   # a failed output counts too
    st = c.get(base, headers=h).json()
    assert st["restarts"] == 2 and st["retry_in"] == 10, st
    c.post(base + "/stop", headers=h)



def test_one_dead_destination_does_not_take_down_the_others(c, fake, monkeypatch):
    """Seen live: a second destination with nothing listening made us restart the whole stream, cutting off the first."""
    monkeypatch.setattr(bc, "RETRY_DELAYS", (0, 10, 30))
    h, w, s = setup(c, "b-partial@x.com")
    good = dest(c, h, w, name="Main", platform="custom", rtmp_url="rtmp://good.example/live").json()
    bad = dest(c, h, w, name="Backup", platform="custom", rtmp_url="rtmp://bad.example/live").json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [good["id"], bad["id"]]}, headers=h)
    eid = f"EG_{len(fake.started)}"
    # Egress hides the key in its urls ("{d...y}"), so matching is on the server address
    fake.results[eid] = [{"status": "ACTIVE", "retries": 0, "url": "rtmp://good.example/live/{l...y}"},
                         {"status": "FAILED", "retries": 0, "url": "rtmp://bad.example/live/{l...y}"}]
    st = c.get(base, headers=h).json()
    assert st["status"] == "live" and st["restarts"] == 0 and eid not in fake.stopped, st
    assert st["error"].startswith("Not reaching: Backup.") and "Main" not in st["error"] and KEY not in st["error"]
    # results without urls: fall back to the order the destinations were sent in
    fake.results[eid] = [{"status": "FAILED", "retries": 0}, {"status": "ACTIVE", "retries": 0}]
    assert c.get(base, headers=h).json()["error"].startswith("Not reaching: Main.")
    # every destination down: the whole stream reconnects as before
    fake.results[eid] = [{"status": "FAILED", "retries": 0}, {"status": "FAILED", "retries": 0}]
    st = c.get(base, headers=h).json()
    assert eid in fake.stopped and st["restarts"] == 1, st
    c.post(base + "/stop", headers=h)


def test_a_stream_stopped_for_lack_of_cpu_is_explained_and_not_restarted(c, fake, monkeypatch):
    """Seen live: Egress ended the stream with "End reason: CPU exhausted" while a recording also ran."""
    monkeypatch.setattr(bc, "RETRY_DELAYS", (0, 10, 30))
    h, w, s = setup(c, "b-cpu@x.com")
    d = dest(c, h, w).json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    eid = f"EG_{len(fake.started)}"
    n = len(fake.started)
    monkeypatch.setattr(bc.livekit, "list_egress", lambda room, e: [{"egress_id": e, "status": "EGRESS_COMPLETE", "details": "End reason: CPU exhausted"}])
    st = c.get(base, headers=h).json()
    assert st["status"] == "failed" and "processing power" in st["error"] and st["restarts"] == 0 and len(fake.started) == n, st


def test_broadcast_history(c, fake):
    from datetime import datetime, timedelta, timezone
    from app.models import Broadcast
    h, w, s = setup(c, "b-hist@x.com")
    d = dest(c, h, w, name="My channel").json()
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/broadcast"
    empty = c.get(f"/api/v1/workspaces/{w}/broadcasts", headers=h).json()
    assert empty["items"] == [] and empty["more"] is False and empty["this_month"] == {"count": 0, "minutes": 0}
    assert empty["studios"] == [{"id": s["id"], "name": "S"}]
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)
    c.post(base + "/stop", headers=h)
    with SessionLocal() as db:   # make the finished one 12 minutes long
        b = db.scalars(select(Broadcast).where(Broadcast.studio_id == s["id"])).one()
        b.ended_at = b.started_at + timedelta(minutes=12)
        db.commit()
    c.post(base + "/start", json={"destination_ids": [d["id"]]}, headers=h)   # still live
    c.delete(f"/api/v1/workspaces/{w}/destinations/{d['id']}", headers=h)    # removed later: still listed, by name only
    r = c.get(f"/api/v1/workspaces/{w}/broadcasts", headers=h).json()
    live, done = r["items"]
    assert live["status"] in ("starting", "live") and live["ended_at"] is None and live["studio"] == "S" and live["started_by"] == "H"
    assert done["status"] == "ended" and done["minutes"] == 12.0
    assert done["destinations"] == [{"name": "a removed destination", "platform": ""}]
    assert r["this_month"]["count"] == 2 and r["this_month"]["minutes"] >= 12.0
    assert KEY not in str(r)
    other, w2, _ = setup(c, "b-hist2@x.com")
    assert c.get(f"/api/v1/workspaces/{w}/broadcasts", headers=other).status_code == 404
    c.post(base + "/stop", headers=h)


def test_broadcast_history_pages_and_filters(c, fake):
    from datetime import datetime, timedelta, timezone
    from app.models import Broadcast
    h, w, s = setup(c, "b-hist3@x.com")
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Another"}, headers=h).json()
    t0 = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)
    with SessionLocal() as db:   # 5 past broadcasts in S (the 2nd failed) and 1 in Another; two share a start time
        starts = [t0, t0 + timedelta(hours=1), t0 + timedelta(hours=2), t0 + timedelta(hours=2), t0 + timedelta(hours=3)]
        for i, st in enumerate(starts):
            db.add(Broadcast(studio_id=s["id"], started_by="", status="failed" if i == 1 else "ended", started_at=st,
                             ended_at=st + timedelta(minutes=5), destination_ids=[]))
        db.add(Broadcast(studio_id=s2["id"], started_by="", status="ended", started_at=t0 + timedelta(hours=4),
                         ended_at=t0 + timedelta(hours=5), destination_ids=[]))
        db.commit()
    url = f"/api/v1/workspaces/{w}/broadcasts"
    seen, before = [], None
    while True:   # 2 at a time: every broadcast exactly once, newest first, even with equal start times
        r = c.get(url, params={"limit": 2, **({"before": before} if before else {})}, headers=h).json()
        seen += r["items"]
        if not r["more"]:
            break
        before = r["items"][-1]["id"]
    assert len(seen) == 6 and len({x["id"] for x in seen}) == 6
    assert [x["started_at"] for x in seen] == sorted([x["started_at"] for x in seen], reverse=True)
    only_s = c.get(url, params={"studio": s["id"]}, headers=h).json()
    assert len(only_s["items"]) == 5 and {x["studio"] for x in only_s["items"]} == {"S"} and only_s["more"] is False
    bad = c.get(url, params={"failed": True}, headers=h).json()["items"]
    assert [x["status"] for x in bad] == ["failed"]
    assert [x["name"] for x in only_s["studios"]] == ["Another", "S"]
    assert c.get(url, params={"studio": "nope"}, headers=h).status_code == 404
    assert c.get(url, params={"before": "nope"}, headers=h).status_code == 422
    other, w2, s3 = setup(c, "b-hist4@x.com")   # another workspace's broadcast can't be used as a place in the list
    assert c.get(url, params={"before": seen[0]["id"]}, headers=other).status_code == 404
    assert c.get(f"/api/v1/workspaces/{w2}/broadcasts", params={"before": seen[0]["id"]}, headers=other).status_code == 422


def test_broadcast_history_search_and_time_range(c, fake):
    from datetime import datetime, timedelta, timezone
    from app.models import Broadcast, StreamDestination
    h, w, s = setup(c, "b-hist5@x.com")
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Morning Show"}, headers=h).json()
    t0 = datetime(2026, 5, 10, 9, tzinfo=timezone.utc)
    with SessionLocal() as db:
        yt = StreamDestination(workspace_id=w, name="Main channel", platform="youtube", rtmp_url="rtmp://x/live", key_encrypted="x", created_by="")
        tw = StreamDestination(workspace_id=w, name="Gaming", platform="twitch", rtmp_url="rtmp://x/live", key_encrypted="x", created_by="")
        db.add_all([yt, tw]); db.flush()
        rows = [(s["id"], t0, "ended", "", [yt.id]),                                      # 10 May, S, YouTube
                (s["id"], t0 + timedelta(days=1), "failed", "Stopped: the server refused the key", [tw.id]),
                (s2["id"], t0 + timedelta(days=2), "ended", "", [yt.id, tw.id]),          # 12 May, Morning Show, both
                (s2["id"], t0 + timedelta(days=20), "ended", "", [])]                     # 30 May
        for sid, st, status, err, dests in rows:
            db.add(Broadcast(studio_id=sid, started_by="", status=status, error=err, started_at=st, ended_at=st + timedelta(minutes=30), destination_ids=dests))
        db.commit()
    url = f"/api/v1/workspaces/{w}/broadcasts"
    get = lambda **p: c.get(url, params=p, headers=h).json()
    assert get()["matching"] is None                                   # no filter: no separate total
    assert [x["studio"] for x in get(q="morning")["items"]] == ["Morning Show", "Morning Show"]
    tw_only = get(q="twitch")
    assert len(tw_only["items"]) == 2 and tw_only["matching"] == {"count": 2, "minutes": 60.0}
    assert [x["status"] for x in get(q="refused")["items"]] == ["failed"]                  # words in the error
    assert len(get(q="main morning")["items"]) == 1                                        # every word must match
    assert get(q="nothing-like-this")["items"] == [] and get(q="nothing-like-this")["matching"]["count"] == 0
    may = get(start="2026-05-10T00:00:00+00:00", end="2026-05-12T00:00:00+00:00")
    assert len(may["items"]) == 2 and may["matching"]["minutes"] == 60.0
    assert len(get(start="2026-05-11T09:00:00Z")["items"]) == 3                             # start is inclusive
    assert len(get(end="2026-05-11T09:00:00Z")["items"]) == 1                               # end is not
    assert len(get(start="2026-05-12T10:00:00+01:00", end="2026-05-13T00:00:00Z")["items"]) == 1   # zones are respected
    assert c.get(url, params={"start": "2026-05-12T00:00:00Z", "end": "2026-05-11T00:00:00Z"}, headers=h).status_code == 422
    assert c.get(url, params={"q": "x" * 81}, headers=h).status_code == 422
    paged, before = [], None   # paging still sees each match once
    while True:
        r = get(q="youtube", limit=1, **({"before": before} if before else {}))
        paged += r["items"]
        if not r["more"]:
            break
        before = r["items"][-1]["id"]
    assert len(paged) == 2 and len({x["id"] for x in paged}) == 2
