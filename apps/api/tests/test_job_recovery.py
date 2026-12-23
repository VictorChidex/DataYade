"""Exports and a server restart: waiting ones stay queued, a running one starts again once, then fails."""
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app import jobs, mediatools
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Job, UsageEvent
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def _setup(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-1"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    clip = settings.render_dir.parent / f"recovery-{email[:5]}.mp4"
    clip.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([mediatools.find_bin("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=320x180:r=25:d=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
    a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("g.mp4", clip.open("rb"))}, headers=h).json()
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Restart"}, headers=h).json()
    doc = {"width": 320, "height": 180, "fps": 25, "tracks": [{"id": "v", "kind": "video", "clips": [
        {"id": "a", "asset_id": a["id"], "start": 0, "duration": 2}]}]}
    assert c.patch(f"/api/v1/workspaces/{w}/projects/{p['id']}", json={"document": doc, "base_revision": 1}, headers=h).status_code == 200
    return h, w, p["id"], c.get("/api/v1/auth/me", headers=h).json()["id"]


def _job(w, pid, uid, status, **params):
    with SessionLocal() as db:
        j = Job(workspace_id=w, user_id=uid, project_id=pid, kind="render", status=status, progress=0.4,
                params={"preset": "720p", "hardware": False, "title": "Restart", **params})
        db.add(j)
        db.commit()
        return j.id


def test_restart_requeues_once_then_fails(c, monkeypatch):
    h, w, pid, uid = _setup(c, "jobrestart1@x.com")
    woke = []
    monkeypatch.setattr(jobs, "submit", lambda job_id: woke.append(job_id))   # decide only; don't run them here
    waiting, running, again = _job(w, pid, uid, "queued"), _job(w, pid, uid, "running"), _job(w, pid, uid, "running", restarts=1)
    settings.render_dir.mkdir(parents=True, exist_ok=True)
    half = settings.render_dir / f"{running}.mp4"
    half.write_bytes(b"half an export")
    (settings.render_dir / f"{running}-work").mkdir(exist_ok=True)
    assert jobs.recover_stale() >= 2 and woke == [""]
    with SessionLocal() as db:
        a, b, z = db.get(Job, waiting), db.get(Job, running), db.get(Job, again)
        assert a.status == "queued" and "restarts" not in a.params                 # never started: just keeps its place
        assert b.status == "queued" and b.params["restarts"] == 1 and b.progress == 0 and b.error == ""
        assert z.status == "failed" and "again" in z.error and z.finished_at is not None
        for j in (a, b):   # tidy up so the next test's worker doesn't pick these
            db.delete(j)
        db.commit()
    assert not half.exists() and not (settings.render_dir / f"{running}-work").exists()   # the half-made file is gone


def test_interrupted_export_runs_again_after_restart(c):
    h, w, pid, uid = _setup(c, "jobrestart2@x.com")
    first = c.post(f"/api/v1/workspaces/{w}/projects/{pid}/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 120
    while c.get(f"/api/v1/workspaces/{w}/jobs/{first}", headers=h).json()["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    with SessionLocal() as db:   # the same export again, as if the server had stopped in the middle of it
        params = dict(db.get(Job, first).params)
        db.query(UsageEvent).filter(UsageEvent.workspace_id == w).delete()
        db.commit()
    jid = _job(w, pid, uid, "running", **params)
    assert jobs.recover_stale() >= 1         # the real worker is woken
    end = time.time() + 120
    while time.time() < end:
        j = c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json()
        if j["status"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    assert j["status"] == "done", j
    a = next(x for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if x["id"] == j["result_asset_id"])
    assert abs(a["meta"]["duration"] - 2.0) < 0.3
    with SessionLocal() as db:   # charged once, when it finished
        assert db.query(UsageEvent).filter(UsageEvent.workspace_id == w, UsageEvent.kind == "export").count() == 1


def test_a_file_still_in_use_does_not_stop_the_restart():
    settings.render_dir.mkdir(parents=True, exist_ok=True)
    held = settings.render_dir / "lockedjob0000000000000000000001.mp4"
    with held.open("wb") as fh:   # on Windows an open file can't be deleted, like one a left-over FFmpeg still writes
        fh.write(b"x")
        jobs._discard("lockedjob0000000000000000000001")   # no error
    jobs._discard("lockedjob0000000000000000000001")
    assert not held.exists()


def test_a_rerun_writes_to_its_own_file_names():
    j = Job(id="j" * 32, params={})
    assert jobs._stem(j) == "j" * 32
    j.params = {"restarts": 1}
    assert jobs._stem(j) == "j" * 32 + "-r1"
