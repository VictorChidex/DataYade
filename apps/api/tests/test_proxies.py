"""Preview proxies: queued as 'pending', one automatic retry, a manual retry, and recovery at startup."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import proxies
from app.db import SessionLocal
from app.main import app
from app.models import Asset, AuditLog, Membership, User
from app.storage import storage
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def enc(monkeypatch):
    """A fake encoder run synchronously: results are taken from a list (True = success)."""
    calls, results = [], []

    def make(src, dst):
        calls.append(str(src))
        ok = results.pop(0) if results else True
        if ok:
            open(dst, "wb").write(b"proxy")
        return ok
    monkeypatch.setattr(proxies.mediatools, "make_proxy", make)
    monkeypatch.setattr(proxies, "schedule", lambda aid: proxies._run(aid))
    return calls, results


def account(c, email, role=None, owner_ws=None):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    if owner_ws:
        with SessionLocal() as db:
            uid = db.scalar(select(User.id).where(User.email == email))
            db.add(Membership(user_id=uid, workspace_id=owner_ws, role=role)); db.commit()
        return h
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def video(w, height=1080, proxy=None):
    """A video asset row with a placeholder file (the encoder is faked)."""
    key = f"{uuid.uuid4().hex}.mp4"
    storage.path(key).parent.mkdir(parents=True, exist_ok=True)
    storage.path(key).write_bytes(b"x")
    with SessionLocal() as db:
        uid = db.scalar(select(Membership.user_id).where(Membership.workspace_id == w))
        meta = {"height": height, "width": height * 16 // 9, "duration": 2.0} | ({"proxy": proxy} if proxy else {})
        a = Asset(workspace_id=w, uploader_id=uid, filename="v.mp4", media_type="video", mime="video/mp4", size=1,
                  sha256=uuid.uuid4().hex, storage_key=key, meta=meta)
        db.add(a); db.commit()
        return a.id


def meta(aid):
    with SessionLocal() as db:
        return db.get(Asset, aid).meta


def test_a_failed_proxy_is_retried_once_then_marked_failed(c, enc):
    calls, results = enc
    h, w = account(c, "px1@x.com")
    ok_after_one = video(w)
    results[:] = [False, True]
    with SessionLocal() as db:
        assert proxies.request(db, db.get(Asset, ok_after_one))
    assert meta(ok_after_one)["proxy"] == "ready" and len(calls) == 2, "first failure retried automatically"
    bad = video(w)
    results[:] = [False, False, True]
    with SessionLocal() as db:
        proxies.request(db, db.get(Asset, bad))
    m = meta(bad)
    assert m["proxy"] == "failed" and m["proxy_attempts"] == 2 and len(calls) == 4, "no third automatic try"
    small = video(w, height=720)
    with SessionLocal() as db:
        assert not proxies.request(db, db.get(Asset, small)), "small files are previewed directly"
    assert "proxy" not in meta(small)


def test_an_encoder_crash_counts_as_a_failed_attempt(c, monkeypatch):
    monkeypatch.setattr(proxies, "schedule", lambda aid: proxies._run(aid))
    def boom(src, dst):
        raise TimeoutError("ffmpeg hung")
    monkeypatch.setattr(proxies.mediatools, "make_proxy", boom)
    h, w = account(c, "px2@x.com")
    a = video(w)
    with SessionLocal() as db:
        proxies.request(db, db.get(Asset, a))
    assert meta(a)["proxy"] == "failed", "not stuck at pending"


def test_manual_retry(c, enc):
    calls, results = enc
    h, w = account(c, "px3@x.com")
    a = video(w, proxy="failed")
    url = f"/api/v1/workspaces/{w}/assets/{a}/proxy/retry"
    with SessionLocal() as db:
        x = db.get(Asset, a); x.meta = {**x.meta, "proxy_attempts": 2}; db.commit()
    viewer = account(c, "px3v@x.com", "viewer", w)
    assert c.post(url, headers=viewer).status_code == 403
    results[:] = [False, True]
    r = c.post(url, headers=h)
    assert r.status_code == 200 and meta(a)["proxy"] == "ready" and len(calls) == 2, "retry gets its own automatic second try"
    assert c.post(url, headers=h).status_code == 409, "already ready"
    small = video(w, height=480)
    assert c.post(f"/api/v1/workspaces/{w}/assets/{small}/proxy/retry", headers=h).status_code == 422
    other_h, other_w = account(c, "px3o@x.com")
    assert c.post(url, headers=other_h).status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "asset.proxy_retry"))
    got = next(x for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json() if x["id"] == a)
    assert got["meta"]["proxy"] == "ready"


def test_startup_requeues_waiting_proxies(c, enc):
    calls, results = enc
    h, w = account(c, "px4@x.com")
    waiting = video(w, proxy="pending")          # queued when the server stopped
    never = video(w)                              # an older file that never got one
    failed = video(w, proxy="failed")             # left for a manual retry
    done_on_disk = video(w, proxy="pending")      # finished, but the server stopped before recording it
    with SessionLocal() as db:
        proxies.proxy_path(db.get(Asset, done_on_disk).storage_key).parent.mkdir(parents=True, exist_ok=True)
        proxies.proxy_path(db.get(Asset, done_on_disk).storage_key).write_bytes(b"p")
    n = len(calls)
    proxies.recover()
    assert meta(waiting)["proxy"] == "ready" and meta(never)["proxy"] == "ready"
    assert meta(failed)["proxy"] == "failed"
    assert meta(done_on_disk)["proxy"] == "ready"
    mine = {meta(x).get("proxy") for x in (waiting, never)}
    assert mine == {"ready"} and len(calls) - n >= 2
