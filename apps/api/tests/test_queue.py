"""Export queue order: higher plan priority first, oldest first within a priority; the place in the queue is reported."""
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.db import SessionLocal
from app.main import app
from app.models import Job, Workspace
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def acct(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_paid_exports_go_first(c, monkeypatch):
    hf, free = acct(c, "q-free@x.com")
    hb, biz = acct(c, "q-biz@x.com")
    with SessionLocal() as db:
        db.get(Workspace, biz).plan_key = "business"
        db.commit()
    order: list[str] = []

    def fake_run(job_id):           # stands in for FFmpeg: record the order and finish the job
        with SessionLocal() as db:
            j = db.get(Job, job_id)
            order.append(job_id)
            j.status = "done"
            db.commit()
    monkeypatch.setattr(jobs, "_run", fake_run)

    t = datetime.now(timezone.utc)
    with SessionLocal() as db:      # one commit, so the worker sees all three at once
        f1 = Job(workspace_id=free, user_id="u", kind="render", status="queued", created_at=t - timedelta(minutes=3))
        f2 = Job(workspace_id=free, user_id="u", kind="render", status="queued", created_at=t - timedelta(minutes=2))
        b1 = Job(workspace_id=biz, user_id="u", kind="render", status="queued", created_at=t - timedelta(minutes=1))
        db.add_all([f1, f2, b1])
        db.commit()
        ids = [f1.id, f2.id, b1.id]
        assert [j.id for j in jobs.queue(db) if j.id in ids] == [b1.id, f1.id, f2.id], "business first, then oldest free"
    r = c.get(f"/api/v1/workspaces/{free}/jobs/{f2.id}", headers=hf).json()
    assert r["status"] == "queued" and r["ahead"] >= 2, "two exports run before the newer free one"
    assert c.get(f"/api/v1/workspaces/{biz}/jobs/{b1.id}", headers=hb).json()["ahead"] == 0

    jobs.submit(f1.id)              # wakes the worker; it still takes the business export first
    end = time.time() + 15
    while time.time() < end and len([i for i in order if i in ids]) < 3:
        time.sleep(0.1)
    assert [i for i in order if i in ids] == [b1.id, f1.id, f2.id]
    assert c.get(f"/api/v1/workspaces/{free}/jobs/{f2.id}", headers=hf).json()["ahead"] == 0, "not queued any more"


def test_worker_does_not_spin_on_a_job_that_stays_queued(c, monkeypatch):
    calls = []
    monkeypatch.setattr(jobs, "_run", lambda job_id: calls.append(job_id))   # leaves the job queued
    with SessionLocal() as db:
        _, w = acct(c, "q-stuck@x.com")
        j = Job(workspace_id=w, user_id="u", kind="render", status="queued")
        db.add(j)
        db.commit()
        jid = j.id
    jobs.submit(jid)
    time.sleep(1)
    assert 1 <= calls.count(jid) <= 2, calls.count(jid)
    with SessionLocal() as db:
        db.get(Job, jid).status = "cancelled"
        db.commit()
