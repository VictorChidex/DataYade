import io
import json
import zipfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import privacy, ratelimit
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import (Asset, AuditLog, EmailToken, Job, Membership, RefreshToken, StreamDestination, Studio,
                        UsageEvent, User, Workspace)
from tests.signup import register

PW = "correct-horse-battery-1"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _clean():
    ratelimit.reset()


def signup(c, email, name="Person"):
    r = register(c, json={"email": email, "password": PW, "name": name})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def personal(c, h):
    return next(w["id"] for w in c.get("/api/v1/workspaces", headers=h).json() if w["kind"] == "personal")


def upload(c, h, w, name="a.png", data=PNG):
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, io.BytesIO(data))}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def count(model, *where):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where))


def files(a_id):
    with SessionLocal() as db:
        a = db.get(Asset, a_id)
        stem = a.storage_key.split(".")[0]
        return [settings.media_dir / a.storage_key] + [settings.cache_dir / f"{stem}.{s}" for s in privacy.CACHE_SUFFIXES]


def test_export_contains_my_data_and_no_secrets(c):
    h = signup(c, "exp1@x.com", "Exporter"); w = personal(c, h)
    a = upload(c, h, w)
    c.post(f"/api/v1/workspaces/{w}/destinations", json={"name": "d", "platform": "custom", "rtmp_url": "rtmp://localhost:1935/live", "stream_key": "supersecretkey123"}, headers=h)
    r = c.get("/api/v1/account/export?media=true", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and r.headers["cache-control"] == "no-store"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    raw = z.read("data.json").decode()
    data = json.loads(raw)
    assert data["account"]["email"] == "exp1@x.com" and data["account"]["name"] == "Exporter"
    assert [x["id"] for x in data["assets"]] == [a["id"]]
    assert any(n.startswith("media/") for n in z.namelist())
    for secret in ("password_hash", "token_hash", "key_encrypted", "supersecretkey123"):
        assert secret not in raw, secret
    assert not list((settings.cache_dir / "exports").glob("*.zip")), "temp export removed after sending"
    no_media = zipfile.ZipFile(io.BytesIO(c.get("/api/v1/account/export", headers=h).content))
    assert not any(n.startswith("media/") for n in no_media.namelist())


def test_export_requires_login_and_never_includes_other_peoples_data(c):
    assert c.get("/api/v1/account/export").status_code == 401
    a = signup(c, "exp2a@x.com"); b = signup(c, "exp2b@x.com", "Bee")
    upload(c, a, personal(c, a), "private.png")
    data = json.loads(zipfile.ZipFile(io.BytesIO(c.get("/api/v1/account/export", headers=b).content)).read("data.json"))
    assert data["assets"] == [] and "exp2a@x.com" not in json.dumps(data)


def test_profile_update(c):
    h = signup(c, "prof@x.com")
    assert c.patch("/api/v1/account/profile", json={"name": "  New Name "}, headers=h).json()["name"] == "New Name"
    assert c.patch("/api/v1/account/profile", json={"name": ""}, headers=h).status_code == 422


def test_delete_account_removes_rows_and_files(c):
    h = signup(c, "del1@x.com"); w = personal(c, h)
    a = upload(c, h, w)
    st = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "S"}, headers=h).json()
    c.get(f"/api/v1/workspaces/{w}/assets/{a['id']}/thumbnail", headers=h)  # may create a cache file
    paths = files(a["id"])
    paths[1].parent.mkdir(parents=True, exist_ok=True); paths[3].write_bytes(b"x")  # simulated proxy
    assert paths[0].exists()
    uid = c.get("/api/v1/auth/me", headers=h).json()["id"]
    # guard rails
    assert c.post("/api/v1/account/delete", json={"password": "wrong-password-1", "confirm": "del1@x.com"}, headers=h).status_code == 403
    assert c.post("/api/v1/account/delete", json={"password": PW, "confirm": "someone@else.com"}, headers=h).status_code == 422
    assert paths[0].exists(), "nothing deleted by failed attempts"
    r = c.post("/api/v1/account/delete", json={"password": PW, "confirm": "DEL1@x.com"}, headers=h)
    assert r.status_code == 204
    assert not any(p.exists() for p in paths), "original + proxy + cache files gone"
    assert c.get("/api/v1/auth/me", headers=h).status_code == 401, "old access token is dead"
    assert c.post("/api/v1/auth/login", json={"email": "del1@x.com", "password": PW}).status_code in (401, 403)
    assert count(User, User.email == "del1@x.com") == 0
    assert count(Workspace, Workspace.id == w) == 0 and count(Asset, Asset.workspace_id == w) == 0
    assert count(Studio, Studio.id == st["id"]) == 0
    assert count(Membership, Membership.user_id == uid) == 0 and count(RefreshToken, RefreshToken.user_id == uid) == 0
    assert count(AuditLog, AuditLog.actor_id == uid) == 0
    assert count(AuditLog, AuditLog.action == "account.deleted") >= 1


def test_deleting_account_keeps_team_work_but_removes_the_person(c):
    owner = signup(c, "tm-own@x.com"); mate = signup(c, "tm-mate@x.com")
    t = c.post("/api/v1/workspaces", json={"name": "Crew"}, headers=owner).json()["id"]
    inv = c.post(f"/api/v1/workspaces/{t}/invitations", json={"email": "tm-mate@x.com", "role": "editor"}, headers=owner).json()
    assert c.post("/api/v1/invitations/accept", json={"token": inv["path"].rsplit("/", 1)[1]}, headers=mate).status_code == 200
    a = upload(c, mate, t, "team.png")
    mate_id = c.get("/api/v1/auth/me", headers=mate).json()["id"]
    chk = c.get("/api/v1/account/deletion-check", headers=mate).json()
    assert [x["id"] for x in chk["leave"]] == [t] and chk["blockers"] == []
    assert c.post("/api/v1/account/delete", json={"password": PW, "confirm": "tm-mate@x.com"}, headers=mate).status_code == 204
    with SessionLocal() as db:
        asset = db.get(Asset, a["id"])
        assert asset is not None and asset.uploader_id != mate_id and db.get(User, asset.uploader_id).email == "tm-own@x.com"
    assert files(a["id"])[0].exists(), "team file stays with the team"
    assert c.get(f"/api/v1/workspaces/{t}/assets", headers=owner).status_code == 200


def test_sole_owner_of_team_with_members_is_blocked_until_handover(c):
    owner = signup(c, "blk-own@x.com"); mate = signup(c, "blk-mate@x.com")
    t = c.post("/api/v1/workspaces", json={"name": "Blocked"}, headers=owner).json()["id"]
    inv = c.post(f"/api/v1/workspaces/{t}/invitations", json={"email": "blk-mate@x.com", "role": "admin"}, headers=owner).json()
    c.post("/api/v1/invitations/accept", json={"token": inv["path"].rsplit("/", 1)[1]}, headers=mate)
    r = c.post("/api/v1/account/delete", json={"password": PW, "confirm": "blk-own@x.com"}, headers=owner)
    assert r.status_code == 409 and "Blocked" in r.json()["detail"]
    assert count(User, User.email == "blk-own@x.com") == 1
    mate_id = c.get("/api/v1/auth/me", headers=mate).json()["id"]
    assert c.patch(f"/api/v1/workspaces/{t}/members/{mate_id}", json={"role": "owner"}, headers=owner).status_code == 200
    assert c.post("/api/v1/account/delete", json={"password": PW, "confirm": "blk-own@x.com"}, headers=owner).status_code == 204


def test_delete_team_needs_owner_password_and_name_and_erases_files(c):
    owner = signup(c, "dt-own@x.com"); other = signup(c, "dt-ed@x.com")
    t = c.post("/api/v1/workspaces", json={"name": "Doomed"}, headers=owner).json()["id"]
    inv = c.post(f"/api/v1/workspaces/{t}/invitations", json={"email": "dt-ed@x.com", "role": "editor"}, headers=owner).json()
    c.post("/api/v1/invitations/accept", json={"token": inv["path"].rsplit("/", 1)[1]}, headers=other)
    a = upload(c, owner, t); p = files(a["id"])[0]
    url = f"/api/v1/account/workspaces/{t}/delete"
    assert c.post(url, json={"password": PW, "confirm": "Doomed"}, headers=other).status_code == 403, "editors can't"
    assert c.post(url, json={"password": "nope-nope-nope1", "confirm": "Doomed"}, headers=owner).status_code == 403
    assert c.post(url, json={"password": PW, "confirm": "doomed?"}, headers=owner).status_code == 422
    assert p.exists()
    assert c.post(url, json={"password": PW, "confirm": "Doomed"}, headers=owner).status_code == 204
    assert not p.exists() and count(Workspace, Workspace.id == t) == 0
    assert c.get(f"/api/v1/workspaces/{t}/assets", headers=other).status_code == 404
    pw = personal(c, owner)
    assert c.post(f"/api/v1/account/workspaces/{pw}/delete", json={"password": PW, "confirm": "x"}, headers=owner).status_code == 422


def test_retention_purge_removes_old_operational_records_only(c):
    h = signup(c, "ret@x.com"); w = personal(c, h)
    a = upload(c, h, w)
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "ret@x.com"))
        old = privacy._now() - timedelta(days=4000)
        db.add_all([AuditLog(actor_id=u.id, action="old", created_at=old), AuditLog(actor_id=u.id, action="fresh"),
                    UsageEvent(workspace_id=w, user_id=u.id, kind="k", created_at=old),
                    EmailToken(user_id=u.id, purpose="verify", token_hash="h-old", expires_at=old),
                    EmailToken(user_id=u.id, purpose="reset", token_hash="h-new", expires_at=privacy._now() + timedelta(hours=1)),
                    Job(workspace_id=w, user_id=u.id, status="done", finished_at=old),
                    Job(workspace_id=w, user_id=u.id, status="done", finished_at=privacy._now())])
        db.commit()
        res = privacy.purge(db)
    assert res["audit_log"] >= 1 and res["usage_events"] >= 1 and res["email_tokens"] >= 1 and res["jobs"] >= 1
    assert count(AuditLog, AuditLog.action == "old") == 0 and count(AuditLog, AuditLog.action == "fresh") == 1
    assert count(EmailToken, EmailToken.token_hash == "h-new") == 1 and count(EmailToken, EmailToken.token_hash == "h-old") == 0
    assert count(Job, Job.workspace_id == w) == 1
    assert files(a["id"])[0].exists(), "user content is never purged by retention"
