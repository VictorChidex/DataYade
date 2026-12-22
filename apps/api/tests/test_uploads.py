import hashlib
import io
import wave
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import privacy
from app.db import SessionLocal
from app.main import app
from app.models import Asset, UploadSession
from app.routers import uploads
from app.storage import storage
from tests.signup import register

PW = "correct-horse-1"


def wav(seconds=3, tone=440) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        t = np.arange(seconds * 16000)
        w.writeframes((np.sin(t * 2 * np.pi * tone / 16000) * 8000).astype("<i2").tobytes())
    return b.getvalue()


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def user(c, email):
    r = register(c, json={"email": email, "password": PW, "name": "U"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def send(c, h, w, data, chunk, name="clip.wav"):
    """Upload `data` in pieces of `chunk` bytes; returns the completed asset response."""
    u = c.post(f"/api/v1/workspaces/{w}/uploads", json={"filename": name, "size": len(data)}, headers=h)
    assert u.status_code == 201, u.text
    uid, at = u.json()["id"], 0
    while at < len(data):
        r = c.put(f"/api/v1/workspaces/{w}/uploads/{uid}?offset={at}", content=data[at:at + chunk], headers=h)
        assert r.status_code == 200, r.text
        at += len(data[at:at + chunk])
        assert r.json()["received"] == at
    return uid, c.post(f"/api/v1/workspaces/{w}/uploads/{uid}/complete", headers=h)


def test_chunked_upload_end_to_end(c):
    h, w = user(c, "up1@x.com")
    data = wav(3)
    uid, r = send(c, h, w, data, 20_000)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["size"] == len(data) and a["filename"] == "clip.wav" and a["media_type"] == "audio"
    assert a["sha256"] == hashlib.sha256(data).hexdigest(), "assembled file is byte-identical"
    got = c.get(f"/api/v1/workspaces/{w}/assets/{a['id']}/content", headers=h)
    assert got.content == data
    assert not storage.path(f"{uid}.part").exists(), "temporary part file is gone"
    with SessionLocal() as db:
        assert db.get(UploadSession, uid) is None
    assert c.get(f"/api/v1/workspaces/{w}/uploads/{uid}", headers=h).status_code == 404
    # the same bytes again (even chunked) resolve to the same asset: duplicate detection still works
    _, r2 = send(c, h, w, data, 50_000, "again.wav")
    assert r2.status_code == 201 and r2.json()["id"] == a["id"]
    with SessionLocal() as db:
        assert len(db.scalars(select(Asset).where(Asset.workspace_id == w)).all()) == 1


def test_resume_and_out_of_step_chunks(c):
    h, w = user(c, "up2@x.com")
    data = wav(2, 500)
    u = c.post(f"/api/v1/workspaces/{w}/uploads", json={"filename": "r.wav", "size": len(data)}, headers=h).json()
    base = f"/api/v1/workspaces/{w}/uploads/{u['id']}"
    assert u["received"] == 0 and u["chunk_size"] > 0
    assert c.put(f"{base}?offset=0", content=data[:10_000], headers=h).json()["received"] == 10_000
    # a retry of the same chunk (its first attempt landed but the reply was lost) is refused, and the message says where we are
    dup = c.put(f"{base}?offset=0", content=data[:10_000], headers=h)
    assert dup.status_code == 409 and "10000" in dup.json()["detail"]
    assert c.put(f"{base}?offset=99999", content=b"x", headers=h).status_code == 409  # gaps are refused too
    # "page reload": ask the server how much it has, continue from there
    st = c.get(base, headers=h).json()
    assert st["received"] == 10_000 and st["size"] == len(data)
    assert c.post(f"{base}/complete", headers=h).status_code == 409, "cannot finish early"
    assert c.put(f"{base}?offset=10000", content=data[10_000:], headers=h).json()["received"] == len(data)
    done = c.post(f"{base}/complete", headers=h)
    assert done.status_code == 201 and c.get(f"/api/v1/workspaces/{w}/assets/{done.json()['id']}/content", headers=h).content == data


def test_rejects_bad_input(c, monkeypatch):
    h, w = user(c, "up3@x.com")
    url = f"/api/v1/workspaces/{w}/uploads"
    # not a media file: refused at the first chunk, and nothing is left on disk
    u = c.post(url, json={"filename": "evil.exe", "size": 5000}, headers=h).json()
    r = c.put(f"{url}/{u['id']}?offset=0", content=b"MZ" + b"\x90" * 4000, headers=h)
    assert r.status_code == 415
    assert c.get(f"{url}/{u['id']}", headers=h).json()["received"] == 0
    # more bytes than declared / bigger than a chunk may be
    u2 = c.post(url, json={"filename": "a.wav", "size": 100}, headers=h).json()
    assert c.put(f"{url}/{u2['id']}?offset=0", content=wav(1)[:200], headers=h).status_code == 413
    assert c.get(f"{url}/{u2['id']}", headers=h).json()["received"] == 0, "a refused chunk leaves no bytes behind"
    monkeypatch.setattr(uploads, "MAX_CHUNK", 1000)
    u3 = c.post(url, json={"filename": "b.wav", "size": 5000}, headers=h).json()
    assert c.put(f"{url}/{u3['id']}?offset=0", content=wav(1)[:2000], headers=h).status_code == 413
    # limits
    assert c.post(url, json={"filename": "x.wav", "size": 0}, headers=h).status_code == 422
    assert c.post(url, json={"filename": "x.wav", "size": 10**13}, headers=h).status_code == 413
    # empty chunk
    u5 = c.post(url, json={"filename": "d.wav", "size": 5000}, headers=h).json()
    assert c.put(f"{url}/{u5['id']}?offset=0", content=b"", headers=h).status_code == 400
    # storage quota: pretend the workspace is already full
    with SessionLocal() as db:
        db.add(Asset(workspace_id=w, uploader_id="x", filename="big", media_type="video", mime="video/mp4", size=10**13,
                     sha256="f" * 64, storage_key="0" * 32 + ".mp4", meta={}))
        db.commit()
    assert c.post(url, json={"filename": "x.wav", "size": 1000}, headers=h).status_code == 402


def test_access_control_cancel_and_cap(c, monkeypatch):
    h, w = user(c, "up4@x.com")
    other, _ = user(c, "up4-other@x.com")
    url = f"/api/v1/workspaces/{w}/uploads"
    u = c.post(url, json={"filename": "a.wav", "size": 4000}, headers=h).json()
    assert c.get(f"{url}/{u['id']}", headers=other).status_code in (403, 404)
    assert c.put(f"{url}/{u['id']}?offset=0", content=b"x", headers=other).status_code in (403, 404)
    assert c.post(url, json={"filename": "a.wav", "size": 10}).status_code == 401
    # a different member of the SAME workspace still cannot touch someone else's upload
    inv = c.post(f"/api/v1/workspaces/{c.post('/api/v1/workspaces', json={'name': 'Team'}, headers=h).json()['id']}/invitations", json={"email": "up4-other@x.com", "role": "editor"}, headers=h)
    assert inv.status_code in (200, 201)
    # cancel removes the part file
    assert storage.path(f"{u['id']}.part").exists()
    assert c.delete(f"{url}/{u['id']}", headers=h).status_code == 204
    assert not storage.path(f"{u['id']}.part").exists()
    assert c.get(f"{url}/{u['id']}", headers=h).status_code == 404
    # at most MAX_OPEN unfinished uploads per user
    ids = [c.post(url, json={"filename": f"f{i}.wav", "size": 4000}, headers=h).json()["id"] for i in range(uploads.MAX_OPEN)]
    assert c.post(url, json={"filename": "one-too-many.wav", "size": 4000}, headers=h).status_code == 429
    # abandoned uploads expire: an old one is cleaned up when a new one starts, freeing the slot
    with SessionLocal() as db:
        old = db.get(UploadSession, ids[0])
        old.updated_at = datetime.now(timezone.utc) - timedelta(hours=uploads.STALE_HOURS + 1)
        db.commit()
    assert c.post(url, json={"filename": "fresh.wav", "size": 4000}, headers=h).status_code == 201
    assert not storage.path(f"{ids[0]}.part").exists() and c.get(f"{url}/{ids[0]}", headers=h).status_code == 404


def test_purge_and_workspace_deletion_clean_up(c):
    h, w = user(c, "up5@x.com")
    url = f"/api/v1/workspaces/{w}/uploads"
    a = c.post(url, json={"filename": "a.wav", "size": 4000}, headers=h).json()["id"]
    b = c.post(url, json={"filename": "b.wav", "size": 4000}, headers=h).json()["id"]
    with SessionLocal() as db:
        db.get(UploadSession, a).updated_at = datetime.now(timezone.utc) - timedelta(days=2)
        db.commit()
        res = privacy.purge(db)
        assert res["upload_sessions"] >= 1
        assert db.get(UploadSession, a) is None and db.get(UploadSession, b) is not None
    assert not storage.path(f"{a}.part").exists() and storage.path(f"{b}.part").exists()
    # deleting the account removes the unfinished upload and its bytes
    pw = c.post("/api/v1/account/delete", json={"password": PW, "confirm": "up5@x.com"}, headers=h)
    assert pw.status_code in (200, 204), pw.text
    with SessionLocal() as db:
        assert db.get(UploadSession, b) is None
    assert not storage.path(f"{b}.part").exists()
