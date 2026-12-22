import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import livekit, privacy, recorder
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.mediatools import find_bin
from app.models import Asset, Plan, Recording, Workspace
from tests.signup import register

FFMPEG = find_bin("ffmpeg")


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


class Fake:
    """Stands in for Egress: 'records' a real one-second MP4 into the shared folder."""
    def __init__(self):
        self.calls, self.status, self.fail, self.write_file = [], "EGRESS_ACTIVE", None, True
        self.size = "320x180"

    def start(self, room, filepath, preset, custom_base_url=""):
        if self.fail:
            raise self.fail
        self.calls.append((room, filepath, preset))
        if self.write_file:
            dst = settings.recordings_dir / Path(filepath).name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if FFMPEG:
                subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={self.size}:d=1:r=30", "-pix_fmt", "yuv420p", str(dst)], check=True)
            else:
                dst.write_bytes(b"\0" * 2048)
        return {"egress_id": f"EG_R{len(self.calls)}"}

    def stop(self, room, eid):
        self.status = "EGRESS_COMPLETE"

    def lst(self, room, eid):
        return [{"egress_id": eid, "status": self.status}]


@pytest.fixture()
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(livekit, "start_recording", f.start)
    monkeypatch.setattr(livekit, "stop_stream", f.stop)
    monkeypatch.setattr(livekit, "list_egress", f.lst)
    return f


def setup(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-1", "name": "R"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    s = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Show"}, headers=h).json()
    return h, w, s, f"/api/v1/workspaces/{w}/studios/{s['id']}/recordings"


def test_record_stop_lands_in_library_and_becomes_a_project(c, fake):
    h, w, s, base = setup(c, "rec1@x.com")
    r = c.post(f"{base}/start", json={}, headers=h)
    assert r.status_code == 201
    room, path, preset = fake.calls[0]
    assert room == s["room_name"] and path == f"/out/{r.json()['id']}.mp4" and preset == "H264_720P_30"
    assert c.post(f"{base}/start", json={}, headers=h).status_code == 409, "one recording at a time"
    assert c.get(base, headers=h).json()[0]["status"] == "recording"
    done = c.post(f"{base}/stop", headers=h).json()
    assert done["status"] == "ready" and done["asset_id"]
    assert not (settings.recordings_dir / f"{done['id']}.mp4").exists(), "raw file moved out of the shared folder"
    a = next(x for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if x["id"] == done["asset_id"])
    assert a["media_type"] == "video" and a["filename"].startswith("Show recording ") and a["source"] == "recording"
    assert c.get(f"/api/v1/workspaces/{w}/assets/{a['id']}/content", headers=h).status_code == 200
    if FFMPEG:
        assert a["meta"]["duration"] > 0.5
        p = c.post(f"/api/v1/workspaces/{w}/recordings/{done['id']}/project", headers=h)
        assert p.status_code == 201
        doc = c.get(f"/api/v1/workspaces/{w}/projects/{p.json()['id']}", headers=h).json()["document"]
        assert doc["tracks"][0]["clips"][0]["asset_id"] == a["id"] and doc["tracks"][0]["clips"][0]["duration"] > 0.5
    assert c.post(f"{base}/stop", headers=h).status_code == 409


def test_missing_file_is_reported_not_faked(c, fake, monkeypatch):
    h, w, s, base = setup(c, "rec2@x.com")
    fake.write_file = False
    c.post(f"{base}/start", json={}, headers=h)
    done = c.post(f"{base}/stop", headers=h).json()
    assert done["status"] == "processing", "a late-appearing file gets a grace period before we give up"
    monkeypatch.setattr(settings, "recording_import_wait_s", 0)
    done = c.get(base, headers=h).json()[0]
    assert done["status"] == "failed" and "not found" in done["error"] and done["asset_id"] is None
    assert c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() == []


def test_egress_failures_and_permissions(c, fake):
    h, w, s, base = setup(c, "rec3@x.com")
    fake.fail = livekit.EgressError(500)
    r = c.post(f"{base}/start", json={}, headers=h)
    assert r.status_code == 502 and "refused" in r.json()["detail"]
    assert c.get(base, headers=h).json()[0]["status"] == "failed"
    fake.fail = None
    other = register(c, json={"email": "rec3b@x.com", "password": "correct-horse-1", "name": "O"}).json()["access_token"]
    assert c.post(f"{base}/start", json={}, headers={"Authorization": f"Bearer {other}"}).status_code == 404
    assert c.post(f"{base}/start", json={"quality": "4k"}, headers=h).status_code == 422
    with SessionLocal() as db:  # full storage refuses to start rather than silently losing the recording later
        ws = db.get(Workspace, w)
        db.get(Plan, ws.plan_key).limits = {**db.get(Plan, ws.plan_key).limits, "storage_mb": 0}
        db.commit()
    try:
        assert c.post(f"{base}/start", json={}, headers=h).status_code == 402
    finally:
        with SessionLocal() as db:
            p = db.get(Plan, db.get(Workspace, w).plan_key)
            p.limits = {**p.limits, "storage_mb": 1024}
            db.commit()


def test_restart_recovery_imports_finished_recording(c, fake):
    h, w, s, base = setup(c, "rec4@x.com")
    rid = c.post(f"{base}/start", json={}, headers=h).json()["id"]
    with SessionLocal() as db:
        db.get(Recording, rid).status = "processing"  # the API died after Stop but before importing
        db.commit()
    fake.status = "EGRESS_COMPLETE"
    recorder.recover()
    with SessionLocal() as db:
        assert db.get(Recording, rid).status == "ready"


def test_account_deletion_erases_recordings_and_raw_files(c, fake):
    h, w, s, base = setup(c, "rec5@x.com")
    done = c.post(f"{base}/start", json={}, headers=h).json()
    raw = settings.recordings_dir / f"{done['id']}.mp4"
    assert raw.exists()  # still recording: raw file in the shared folder
    r = c.post("/api/v1/account/delete", json={"password": "correct-horse-1", "confirm": "rec5@x.com"}, headers=h)
    assert r.status_code == 204
    assert not raw.exists()
    with SessionLocal() as db:
        assert db.scalar(select(Recording).where(Recording.id == done["id"])) is None


def test_file_that_appears_late_is_still_imported(c, fake, monkeypatch):
    h, w, s, base = setup(c, "rec6@x.com")
    fake.write_file = False
    rid = c.post(f"{base}/start", json={}, headers=h).json()["id"]
    assert c.post(f"{base}/stop", headers=h).json()["status"] == "processing"
    settings.recordings_dir.mkdir(parents=True, exist_ok=True)
    (settings.recordings_dir / f"{rid}.mp4").write_bytes(b"\0" * 4096)  # the share catches up
    done = c.get(base, headers=h).json()[0]
    assert done["status"] == "ready" and done["asset_id"]


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg to make a real recording file")
def test_large_recordings_get_a_preview_copy(c, fake, monkeypatch):
    from app import proxies
    made = []
    monkeypatch.setattr(proxies, "schedule", lambda aid: made.append(aid))
    fake.size = "1280x800"
    h, w, s, base = setup(c, "rec-px@x.com")
    c.post(f"{base}/start", json={}, headers=h)
    done = c.post(f"{base}/stop", headers=h).json()
    a = next(x for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if x["id"] == done["asset_id"])
    assert a["meta"]["height"] == 800 and a["meta"]["proxy"] == "pending" and made == [a["id"]]


def test_pause_resume_joins_pieces_and_leaves_pauses_out(c, fake):
    h, w, s, base = setup(c, "rec-pause@x.com")
    rid = c.post(f"{base}/start", json={}, headers=h).json()["id"]
    assert c.post(f"{base}/pause", headers=h).status_code == 200
    with SessionLocal() as db:
        assert db.get(Recording, rid).status == "paused"
    assert c.post(f"{base}/pause", headers=h).status_code == 409, "already paused"
    assert c.post(f"{base}/start", json={}, headers=h).status_code == 409, "a paused recording is still this studio's recording"
    assert c.get(base, headers=h).json()[0]["status"] == "paused", "listing doesn't import a paused recording"
    time.sleep(1.1)
    fake.status = "EGRESS_ACTIVE"
    r = c.post(f"{base}/resume", headers=h).json()
    assert r["status"] == "starting" and r["parts"] == 2 and r["paused_at"] is None and r["paused_s"] >= 1.0
    assert fake.calls[-1][1] == f"/out/{rid}_1.mp4", "the second piece is its own file"
    assert c.post(f"{base}/resume", headers=h).status_code == 409, "not paused"
    assert c.get(base, headers=h).json()[0]["status"] == "recording"
    # a second pause, then Stop while paused: no Egress left to stop; the two pieces are joined
    assert c.post(f"{base}/pause", headers=h).json()["status"] == "paused"
    done = c.post(f"{base}/stop", headers=h).json()
    assert done["status"] == "ready" and done["parts"] == 2 and done["paused_at"] is None
    left = [p.name for p in settings.recordings_dir.glob(f"{rid}*")]
    assert left == [], f"pieces and the join list are cleaned up: {left}"
    if FFMPEG:
        a = next(x for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if x["id"] == done["asset_id"])
        assert 1.8 < a["meta"]["duration"] < 2.3, "two one-second pieces joined into one file"
    # paused time isn't counted as recorded time
    from datetime import datetime, timedelta, timezone
    from app import costs
    with SessionLocal() as db:
        rec = db.get(Recording, rid)
        whole = (rec.ended_at - rec.started_at).total_seconds()
        now = datetime.now(timezone.utc)
        got = costs.recording_seconds(db, now - timedelta(hours=1), now + timedelta(hours=1), now, workspace_id=w)
        assert abs(got - (whole - rec.paused_s)) < 0.01 and rec.paused_s > 1.0


def test_resume_failure_keeps_it_paused(c, fake):
    h, w, s, base = setup(c, "rec-pause2@x.com")
    c.post(f"{base}/start", json={}, headers=h)
    assert c.post(f"{base}/pause", headers=h).status_code == 200
    fake.fail = livekit.EgressError(500)
    r = c.post(f"{base}/resume", headers=h)
    assert r.status_code == 502 and "still paused" in r.json()["detail"]
    assert c.get(base, headers=h).json()[0]["status"] == "paused"
    fake.fail = None
    # the emergency stop imports a paused recording too (its piece already ended, so there is no Egress to stop)
    from app import guard
    rid = c.get(base, headers=h).json()[0]["id"]
    with SessionLocal() as db:
        try:
            assert guard.stop_everything(db, "", "test")["recordings"] >= 1
        finally:
            guard.resume(db, "")
    for _ in range(40):
        with SessionLocal() as db:
            rec = db.get(Recording, rid)
            if rec.status not in recorder.OPEN + ("ingesting",):
                break
        time.sleep(0.25)
    assert rec.status == "ready" and rec.paused_at is None and rec.paused_s > 0
