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
