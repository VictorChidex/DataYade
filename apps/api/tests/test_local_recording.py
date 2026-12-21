"""Local recording: hosts open a take, every participant uploads their own file with their room pass."""
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import privacy, quota
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Asset, LocalTrack
from tests.test_studio import invite, join, mk

# a tiny but real WebM (EBML header + segment) is enough for the type check; FFmpeg may or may not repair it
WEBM = bytes.fromhex("1a45dfa3") + b"\x00" * 60


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def host_pass(c, h, w, s):
    return {"X-Room-Token": c.post(f"/api/v1/workspaces/{w}/studios/{s['id']}/host-token", headers=h).json()["token"]}


def test_take_upload_and_library(c):
    h, w, s = mk(c, "lr1@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    guest = {"X-Room-Token": join(c, invite(c, h, w, s)["token"], "Ada Guest").json()["token"]}
    assert c.get(base + "/active", headers=guest).json() == {"take_id": None}
    # only hosts start; one take at a time
    assert c.post(base, headers=guest).status_code == 401
    take = c.post(base, headers=h).json()
    assert c.post(base, headers=h).status_code == 409
    assert c.get(base + "/active", headers=guest).json() == {"take_id": take["id"]}
    tid = c.post(f"{base}/{take['id']}/tracks", headers=guest, json={}).json()["id"]
    u = f"{base}/{take['id']}/tracks/{tid}"
    assert c.put(u + "?offset=0", headers=guest, content=WEBM[:20]).json() == {"received": 20}
    assert c.put(u + "?offset=0", headers=guest, content=WEBM[:20]).json() == {"received": 20}  # resent chunk: no-op
    assert c.put(u + "?offset=40", headers=guest, content=WEBM[40:]).status_code == 409        # gap
    # someone else in the room can't write to it
    hp = host_pass(c, h, w, s)
    assert c.put(u + "?offset=20", headers=hp, content=WEBM[20:]).status_code == 404
    with SessionLocal() as db:  # bytes in flight count against the quota
        assert quota.used_bytes(db, w) >= 20
    assert c.put(u + "?offset=20", headers=guest, content=WEBM[20:]).json() == {"received": len(WEBM)}
    c.post(f"{base}/{take['id']}/stop", headers=h)
    assert c.get(base + "/active", headers=guest).json() == {"take_id": None}
    assert c.post(f"{base}/{take['id']}/tracks", headers=guest, json={}).status_code == 409  # no new tracks once stopped
    r = c.post(u + "/complete", headers=guest)  # ...but what was recorded still arrives after the stop
    assert r.status_code == 200, r.text
    aid = r.json()["asset_id"]
    a = next(x for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if x["id"] == aid)
    assert a["filename"].startswith("Sunday show - Ada Guest - local ") and a["filename"].endswith(".webm") and a["mime"] == "video/webm"
    assert c.post(u + "/complete", headers=guest).json()["asset_id"] == aid  # idempotent
    with SessionLocal() as db:
        assert db.get(Asset, aid).source == "local-recording"
    listed = c.get(base, headers=h).json()[0]
    assert listed["ended_at"] and listed["tracks"][0]["status"] == "ready" and listed["tracks"][0]["name"] == "Ada Guest"


def test_room_pass_rules(c):
    h, w, s = mk(c, "lr2@x.com")
    _, w2, s2 = mk(c, "lr3@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    assert c.get(base + "/active").status_code == 401
    assert c.get(base + "/active", headers={"X-Room-Token": "nonsense"}).status_code == 401
    # a pass for another studio's room, or one signed with another key, is refused
    other = {"X-Room-Token": c.post(f"/api/v1/workspaces/{w2}/studios/{s2['id']}/host-token", headers=_h(c, "lr3@x.com")).json()["token"]}
    assert c.get(base + "/active", headers=other).status_code == 404
    forged = jwt.encode({"iss": settings.livekit_key, "sub": "x", "video": {"room": s["room_name"]}, "exp": time.time() + 60}, "wrong", algorithm="HS256")
    assert c.get(base + "/active", headers={"X-Room-Token": forged}).status_code == 401
    old = jwt.encode({"iss": settings.livekit_key, "sub": "x", "video": {"room": s["room_name"]}, "exp": time.time() - 7 * 3600},
                     settings.livekit_secret, algorithm="HS256")
    assert c.get(base + "/active", headers={"X-Room-Token": old}).status_code == 401
    # co-hosts can start and stop takes
    co = join(c, invite(c, h, w, s, cohost=True)["token"]).json()
    k = {"X-Studio-Key": co["cohost_key"]}
    take = c.post(base, headers=k)
    assert take.status_code == 201 and c.post(f"{base}/{take.json()['id']}/stop", headers=k).json()["ended_at"]


def test_bad_files_and_stale_uploads(c):
    h, w, s = mk(c, "lr4@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    hp = host_pass(c, h, w, s)
    take = c.post(base, headers=h).json()["id"]
    t1 = c.post(f"{base}/{take}/tracks", headers=hp, json={"name": "Me"}).json()["id"]
    assert c.post(f"{base}/{take}/tracks/{t1}/complete", headers=hp).status_code == 409  # nothing recorded
    c.put(f"{base}/{take}/tracks/{t1}?offset=0", headers=hp, content=b"not a video at all, just text....")
    assert c.post(f"{base}/{take}/tracks/{t1}/complete", headers=hp).status_code == 415
    t2 = c.post(f"{base}/{take}/tracks", headers=hp, json={}).json()["id"]
    c.put(f"{base}/{take}/tracks/{t2}?offset=0", headers=hp, content=WEBM)
    from datetime import datetime, timedelta, timezone
    with SessionLocal() as db:
        r = privacy.purge(db, now=datetime.now(timezone.utc) + timedelta(days=2))
        db.commit()
        assert r["local_tracks"] >= 1 and db.get(LocalTrack, t2).status == "failed"
        assert quota.used_bytes(db, w) == 0


def _h(c, email):
    r = c.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_grid_places_people_inside_the_frame():
    from app.routers.local_rec import grid_place
    assert grid_place(0, 1) == {"t": 0, "scale": 1.0, "x": 0.0, "y": 0.0}
    assert [(p["x"], p["y"], p["scale"]) for p in (grid_place(0, 2), grid_place(1, 2))] == [(-0.25, 0.0, 0.5), (0.25, 0.0, 0.5)]
    three = [grid_place(i, 3) for i in range(3)]
    assert [(p["x"], p["y"]) for p in three] == [(-0.25, -0.25), (0.25, -0.25), (0.0, 0.25)]  # short last row centred
    for n in range(1, 10):
        for i in range(n):
            p = grid_place(i, n)
            half = p["scale"] / 2
            assert -0.5 <= p["x"] - half and p["x"] + half <= 0.5 + 1e-9 and -0.5 <= p["y"] - half and p["y"] + half <= 0.5 + 1e-9


def test_take_opens_as_one_project_lined_up(c, monkeypatch):
    from datetime import timedelta
    from app.models import LocalTrack
    h, w, s = mk(c, "lr5@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    take = c.post(base, headers=h).json()["id"]
    assert c.post(f"{base}/{take}/project", headers=h).status_code == 409  # nothing saved yet
    ids = []
    for who, secs in (("Ada", 30.0), ("Bo", 20.0)):
        g = {"X-Room-Token": join(c, invite(c, h, w, s)["token"], who).json()["token"]}
        tid = c.post(f"{base}/{take}/tracks", headers=g, json={}).json()["id"]
        c.put(f"{base}/{take}/tracks/{tid}?offset=0", headers=g, content=WEBM + who.encode())
        monkeypatch.setattr("app.routers.media.probe", lambda p, d=secs: {"duration": d, "width": 1280, "height": 720})
        assert c.post(f"{base}/{take}/tracks/{tid}/complete", headers=g).status_code == 200
        ids.append(tid)
    with SessionLocal() as db:  # Bo pressed record 1.5 s after Ada
        a, b = db.get(LocalTrack, ids[0]), db.get(LocalTrack, ids[1])
        b.created_at = a.created_at + timedelta(seconds=1.5)
        db.commit()
    other, _, _ = mk(c, "lr6@x.com")
    assert c.post(f"{base}/{take}/project", headers=other).status_code == 404
    r = c.post(f"{base}/{take}/project", headers=h)
    assert r.status_code == 201 and r.json()["people"] == 2 and r.json()["files"] == 2
    doc = c.get(f"/api/v1/workspaces/{w}/projects/{r.json()['id']}", headers=h).json()["document"]
    assert (doc["width"], doc["height"]) == (1920, 1080)
    v = {t["id"]: t["clips"][0] for t in doc["tracks"] if t["kind"] == "video"}
    assert v["V1"]["start"] == 0 and v["V2"]["start"] == 1.5 and v["V1"]["duration"] == 30.0
    assert v["V1"]["keys"][0]["x"] == -0.25 and v["V2"]["keys"][0]["x"] == 0.25
    assert [t["id"] for t in doc["tracks"]][-1] == "A1"


def test_same_file_twice_links_to_the_existing_one(c):
    h, w, s = mk(c, "lr7@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    hp = host_pass(c, h, w, s)
    take = c.post(base, headers=h).json()["id"]
    got = []
    for _ in range(2):
        tid = c.post(f"{base}/{take}/tracks", headers=hp, json={}).json()["id"]
        c.put(f"{base}/{take}/tracks/{tid}?offset=0", headers=hp, content=WEBM + b"same")
        got.append(c.post(f"{base}/{take}/tracks/{tid}/complete", headers=hp).json()["asset_id"])
    assert got[0] == got[1]
    assert [t["status"] for t in c.get(base, headers=h).json()[0]["tracks"]] == ["ready", "ready"]
    with SessionLocal() as db:
        assert db.get(Asset, got[0]).source == "local-recording"



def test_reload_leaves_a_file_the_server_saves(c, monkeypatch):
    """A browser reloads mid-take: its first file stops getting chunks and a new one starts. The server saves the first
    after a while, and Edit together puts both pieces on that person's track, one after the other."""
    from datetime import datetime, timedelta, timezone
    from app.routers import local_rec
    h, w, s = mk(c, "lr8@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    take = c.post(base, headers=h).json()["id"]
    g = {"X-Room-Token": join(c, invite(c, h, w, s)["token"], "Cy").json()["token"]}
    monkeypatch.setattr("app.routers.media.probe", lambda p: {"duration": 10.0, "width": 1280, "height": 720})
    first = c.post(f"{base}/{take}/tracks", headers=g, json={}).json()["id"]
    c.put(f"{base}/{take}/tracks/{first}?offset=0", headers=g, content=WEBM + b"one")
    later = datetime.now(timezone.utc) + timedelta(seconds=100)
    with SessionLocal() as db:   # not replaced yet and the take is still on: left alone
        assert local_rec.save_abandoned(db, now=later) == 0
    second = c.post(f"{base}/{take}/tracks", headers=g, json={}).json()["id"]   # after the reload (same name)
    c.put(f"{base}/{take}/tracks/{second}?offset=0", headers=g, content=WEBM + b"two")
    with SessionLocal() as db:
        db.get(LocalTrack, second).created_at = db.get(LocalTrack, first).created_at + timedelta(seconds=12)
        db.commit()
        assert local_rec.save_abandoned(db, now=datetime.now(timezone.utc) + timedelta(seconds=30)) == 0  # too soon
        assert local_rec.save_abandoned(db, now=later) == 1
        assert db.get(LocalTrack, first).status == "ready" and db.get(LocalTrack, second).status == "uploading"
    # the old tab coming back can't add to a saved file; finishing it again just reports it
    assert c.put(f"{base}/{take}/tracks/{first}?offset=100", headers=g, content=b"x").status_code == 409
    assert c.post(f"{base}/{take}/tracks/{first}/complete", headers=g).json()["status"] == "ready"
    assert c.post(f"{base}/{take}/tracks/{second}/complete", headers=g).status_code == 200
    c.post(f"{base}/{take}/stop", headers=h)
    doc = c.get(f"/api/v1/workspaces/{w}/projects/{c.post(f'{base}/{take}/project', headers=h).json()['id']}", headers=h).json()["document"]
    clips = [t for t in doc["tracks"] if t["kind"] == "video"]
    assert len(clips) == 1 and [x["start"] for x in clips[0]["clips"]] == [0.0, 12.0]


def test_ended_take_and_empty_uploads(c):
    from datetime import datetime, timedelta, timezone
    from app.routers import local_rec
    from app import sweep
    h, w, s = mk(c, "lr9@x.com")
    base = f"/api/v1/workspaces/{w}/studios/{s['id']}/local-takes"
    hp = host_pass(c, h, w, s)
    take = c.post(base, headers=h).json()["id"]
    empty = c.post(f"{base}/{take}/tracks", headers=hp, json={}).json()["id"]
    some = c.post(f"{base}/{take}/tracks", headers=hp, json={"name": "Other"}).json()["id"]
    c.put(f"{base}/{take}/tracks/{some}?offset=0", headers=hp, content=WEBM + b"three")
    with SessionLocal() as db:   # the sweep must not delete a recording that's still arriving
        assert (sweep.settings.media_dir / db.get(LocalTrack, some).part_key).exists()
        r = sweep.sweep(db, now=datetime.now(timezone.utc) + timedelta(days=1), apply=False)
        assert not any(db.get(LocalTrack, some).part_key in str(p) for p in r.get("paths", r.get("orphan_paths", [])))
    c.post(f"{base}/{take}/stop", headers=h)
    with SessionLocal() as db:
        assert local_rec.save_abandoned(db, now=datetime.now(timezone.utc) + timedelta(minutes=2)) == 0   # give late uploads time
        assert local_rec.save_abandoned(db, now=datetime.now(timezone.utc) + timedelta(minutes=6)) == 1
        assert db.get(LocalTrack, some).status == "ready"
        assert db.get(LocalTrack, empty).status == "failed"
