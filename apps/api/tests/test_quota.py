"""Storage quota is checked atomically: uploads running side by side cannot overbook it."""
import io
import threading
import time
import uuid
import wave

import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.main import app
from app.models import Asset, Plan, UploadSession, User, Workspace
from app.routers import media
from app.storage import storage
from tests.signup import register

PW = "correct-horse-1"
MB = 1048576


def wav(seconds, tone) -> bytes:  # 16 kHz mono 16-bit: 32,000 bytes a second
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.sin(np.arange(int(seconds * 16000)) * 2 * np.pi * tone / 16000) * 8000).astype("<i2").tobytes())
    return b.getvalue()


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def account(c, email, storage_mb=1):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    with SessionLocal() as db:
        key = f"q-{w[:8]}"
        db.add(Plan(key=key, name="Tiny", limits={**db.get(Plan, "free").limits, "storage_mb": storage_mb}))
        db.get(Workspace, w).plan_key = key
        db.commit()
    return h, w


def stored(w) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.coalesce(func.sum(Asset.size), 0)).where(Asset.workspace_id == w))


def test_files_finishing_at_the_same_moment_cannot_overbook(c, monkeypatch):
    h, w = account(c, "q1@x.com", storage_mb=1)
    def slow_probe(p):  # widen the window between "is there room?" and "save it"
        time.sleep(0.15)
        return {}
    monkeypatch.setattr(media, "probe", slow_probe)
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == "q1@x.com"))
    size = 300_000  # three fit in 1 MiB, a fourth does not
    results = []

    def one(i):
        key = f"{uuid.uuid4().hex}.wav"
        storage.path(key).write_bytes(b"x" * size)
        with SessionLocal() as db:
            try:
                media.register_asset(db, w, db.get(User, uid), key, f"f{i}.wav", "audio", "audio/wav", size, uuid.uuid4().hex)
                results.append("ok")
            except HTTPException as e:
                results.append(e.status_code)
                assert not storage.path(key).exists(), "a refused file is not left on disk"
    ts = [threading.Thread(target=one, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert results.count("ok") == 3 and results.count(402) == 5, results
    assert stored(w) <= MB


def test_a_chunked_upload_reserves_its_space(c):
    h, w = account(c, "q2@x.com", storage_mb=1)
    big = wav(20, 300)          # ~640 KB
    small = wav(13, 500)        # ~416 KB: fits on its own, not next to the big one
    u = c.post(f"/api/v1/workspaces/{w}/uploads", json={"filename": "big.wav", "size": len(big)}, headers=h)
    assert u.status_code == 201
    uid = u.json()["id"]
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("small.wav", io.BytesIO(small))}, headers=h)
    assert r.status_code == 402, "the space is held for the upload in flight"
    r2 = c.post(f"/api/v1/workspaces/{w}/uploads", json={"filename": "small.wav", "size": len(small)}, headers=h)
    assert r2.status_code == 402, "a second chunked upload cannot overbook either"
    assert c.put(f"/api/v1/workspaces/{w}/uploads/{uid}?offset=0", content=big, headers=h).status_code == 200
    done = c.post(f"/api/v1/workspaces/{w}/uploads/{uid}/complete", headers=h)
    assert done.status_code == 201, "the reservation is handed over to the finished file"
    with SessionLocal() as db:
        assert db.get(UploadSession, uid) is None
    assert stored(w) == len(big)
    assert c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("small.wav", io.BytesIO(small))}, headers=h).status_code == 402


def test_cancelling_an_upload_frees_its_reservation(c):
    h, w = account(c, "q3@x.com", storage_mb=1)
    big, small = wav(20, 310), wav(13, 510)
    uid = c.post(f"/api/v1/workspaces/{w}/uploads", json={"filename": "big.wav", "size": len(big)}, headers=h).json()["id"]
    assert c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("s.wav", io.BytesIO(small))}, headers=h).status_code == 402
    assert c.delete(f"/api/v1/workspaces/{w}/uploads/{uid}", headers=h).status_code == 204
    assert c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("s.wav", io.BytesIO(small))}, headers=h).status_code == 201


def test_a_duplicate_never_counts_twice(c):
    h, w = account(c, "q4@x.com", storage_mb=1)
    data = wav(20, 320)  # ~640 KB: a second copy would not fit, but it is the same file
    a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("a.wav", io.BytesIO(data))}, headers=h)
    b = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("b.wav", io.BytesIO(data))}, headers=h)
    assert a.status_code == 201 and b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert stored(w) == len(data)
