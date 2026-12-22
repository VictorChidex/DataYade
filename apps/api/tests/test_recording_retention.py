"""Opt-in recording retention: owners can have studio recordings deleted after N days; ones used in a project stay."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import privacy
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Asset, AuditLog, Project, Recording, Studio, Transcript
from tests.signup import register

PW = "correct-horse-1"
KEYS: dict[str, str] = {}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def acct(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def recording(db, ws, name, days_old):
    import uuid
    key = f"{uuid.uuid4().hex}.mp4"          # storage keys are 32 hex characters
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    (settings.media_dir / key).write_bytes(b"x" * 1000)
    KEYS[name] = key
    a = Asset(workspace_id=ws, uploader_id="u", filename=f"{name}.mp4", media_type="video", mime="video/mp4", size=1000,
              sha256=f"ret-{name}-{ws}", storage_key=key, source="recording",
              created_at=datetime.now(timezone.utc) - timedelta(days=days_old))
    db.add(a)
    db.flush()
    return a


def test_setting_is_owner_only_partial_and_limited(c):
    h, w = acct(c, "ret-owner@x.com")
    url = f"/api/v1/workspaces/{w}/settings"
    assert c.patch(url, json={"auto_captions": True}, headers=h).json()["recording_retention_days"] == 0, "off by default"
    r = c.patch(url, json={"recording_retention_days": 30}, headers=h).json()
    assert r["recording_retention_days"] == 30 and r["auto_captions"] is True, "only what was sent changes"
    assert c.patch(url, json={"recording_retention_days": 3}, headers=h).status_code == 422
    other, _ = acct(c, "ret-other@x.com")
    assert c.patch(url, json={"recording_retention_days": 0}, headers=other).status_code in (403, 404)
    listed = next(x for x in c.get("/api/v1/workspaces", headers=h).json() if x["id"] == w)
    assert listed["recording_retention_days"] == 30


def test_old_unused_recordings_go_and_the_rest_stay(c):
    h, w = acct(c, "ret-a@x.com")
    _, keep_ws = acct(c, "ret-b@x.com")        # never opted in: nothing of theirs is touched
    c.patch(f"/api/v1/workspaces/{w}/settings", json={"recording_retention_days": 30}, headers=h)
    with SessionLocal() as db:
        old = recording(db, w, "old", 45)
        used = recording(db, w, "used", 45)
        fresh = recording(db, w, "fresh", 5)
        upload = Asset(workspace_id=w, uploader_id="u", filename="up.mp4", media_type="video", mime="video/mp4", size=1,
                       sha256="ret-up", storage_key="ret-up.mp4", source="upload",
                       created_at=datetime.now(timezone.utc) - timedelta(days=400))
        db.add(upload)
        other = recording(db, keep_ws, "other", 400)
        s = Studio(workspace_id=w, name="S", room_name="ret-room", created_by="u")
        db.add(s)
        db.flush()
        rec = Recording(studio_id=s.id, workspace_id=w, status="ready", started_by="u", asset_id=old.id)
        db.add(rec)
        db.add(Transcript(asset_id=old.id, workspace_id=w, status="ready", segments=[]))
        db.add(Project(workspace_id=w, name="Uses it", deleted_at=datetime.now(timezone.utc),
                       document={"tracks": [{"id": "v", "clips": [{"id": "c", "asset_id": used.id}]}]}))
        db.commit()
        ids = {k: a.id for k, a in (("old", old), ("used", used), ("fresh", fresh), ("upload", upload), ("other", other))}
        rec_id = rec.id

    with SessionLocal() as db:
        r = privacy.purge(db)
    assert r["expired_recordings"] >= 1
    with SessionLocal() as db:
        assert db.get(Asset, ids["old"]) is None and not (settings.media_dir / KEYS["old"]).exists(), "old and unused: deleted"
        assert db.get(Recording, rec_id).asset_id is None, "the recording row no longer points at it"
        assert db.scalars(select(Transcript).where(Transcript.asset_id == ids["old"])).first() is None
        for k in ("used", "fresh", "upload", "other"):
            assert db.get(Asset, ids[k]) is not None, f"{k} must stay"
        assert (settings.media_dir / KEYS["used"]).exists()
        log = db.scalars(select(AuditLog).where(AuditLog.action == "recording.expired")).all()
        assert any(e.detail["workspace"] == w and "old.mp4" in e.detail["files"] for e in log)


def test_project_documents_are_searched_at_any_depth():
    doc = {"tracks": [{"clips": [{"asset_id": "a"}, {"nested": {"asset_id": "b"}}]}], "asset_id": 3}
    assert privacy._asset_ids(doc) == {"a", "b"}
