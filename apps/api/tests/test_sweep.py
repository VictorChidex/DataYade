"""Disk sweep: orphaned files go, files in use stay, the rebuildable cache is capped. Runs on private folders."""
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import subprocess

from app import mediatools, privacy, sweep as sweep_mod
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Job, UploadSession, User
from app.storage import storage
from sqlalchemy import select
from tests.signup import register

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
HOUR = 3600


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    d = {k: tmp_path / k for k in ("media", "cache", "renders")}
    for p in d.values():
        p.mkdir()
    monkeypatch.setattr(settings, "media_dir", d["media"])
    monkeypatch.setattr(storage, "root", d["media"].resolve())  # the storage layer fixes its folder at import
    monkeypatch.setattr(settings, "cache_dir", d["cache"])
    monkeypatch.setattr(settings, "render_dir", d["renders"])
    return d


def put(path, data=b"x" * 100, age_h=5):
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        path.mkdir()
        (path / "graph.txt").write_bytes(b"g" * 10)
    else:
        path.write_bytes(data)
    t = datetime.now(timezone.utc).timestamp() - age_h * HOUR
    os.utime(path, (t, t))
    return path


def hexid():
    return uuid.uuid4().hex


@pytest.fixture(scope="module")
def ctx():
    with TestClient(app) as c:
        r = register(c, json={"email": "sweep@x.com", "password": "correct-horse-1"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
        a = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("p.png", PNG, "image/png")}, headers=h).json()
        with SessionLocal() as db:
            uid = db.scalar(select(User.id).where(User.email == "sweep@x.com"))
            key = db.get(__import__("app.models", fromlist=["Asset"]).Asset, a["id"]).storage_key
        yield {"c": c, "h": h, "w": w, "a": a, "key": key, "uid": uid}


def test_orphans_go_and_everything_in_use_stays(dirs, ctx):
    stem = ctx["key"].split(".")[0]
    with SessionLocal() as db:
        up = UploadSession(workspace_id=ctx["w"], user_id=ctx["uid"], filename="big.mp4", size=10)
        run = Job(workspace_id=ctx["w"], user_id=ctx["uid"], status="running")
        done = Job(workspace_id=ctx["w"], user_id=ctx["uid"], status="failed")
        db.add_all([up, run, done]); db.commit()
        part, run_id, done_id = up.part_key, run.id, done.id
    keep = [put(dirs["media"] / ctx["key"]), put(dirs["media"] / part), put(dirs["cache"] / f"{stem}.thumb.jpg"),
            put(dirs["cache"] / f"{stem}.proxy.mp4"), put(dirs["renders"] / f"{run_id}.mp4"), put(dirs["renders"] / f"{run_id}-work", None),
            put(dirs["media"] / f"{hexid()}.mp4", age_h=0), put(dirs["cache"] / "exports" / "dy-export-1.zip")]
    gone = [put(dirs["media"] / f"{hexid()}.mp4", b"y" * 1000), put(dirs["cache"] / f"{hexid()}.thumb.jpg"),
            put(dirs["cache"] / f"{hexid()}.proxy.mp4"), put(dirs["renders"] / f"{done_id}.mp4"), put(dirs["renders"] / f"{done_id}-work", None),
            put(dirs["renders"] / f"{hexid()}.wav")]
    with SessionLocal() as db:
        dry = sweep_mod.sweep(db, apply=False)
        assert dry["orphans"] == len(gone) and all(p.exists() for p in gone), "a dry run deletes nothing"
        assert sorted(dry["paths"]) == sorted(str(p) for p in gone)
        assert dry["orphan_bytes"] == 1000 + 100 * 4 + 10
        res = sweep_mod.sweep(db)
    assert res["orphans"] == len(gone)
    assert not any(p.exists() for p in gone)
    assert all(p.exists() for p in keep), [str(p) for p in keep if not p.exists()]
    with SessionLocal() as db:
        assert sweep_mod.sweep(db)["orphans"] == 0, "a second run finds nothing"


def test_cache_cap_trims_oldest_rebuildable_files_and_they_come_back(dirs, ctx, monkeypatch):
    stem = ctx["key"].split(".")[0]
    pic = dirs["media"] / ctx["key"]  # a real 320x180 picture so the thumbnail can be rebuilt
    subprocess.run([mediatools.find_bin("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=teal:s=320x180",
                    "-frames:v", "1", "-f", "image2", "-c:v", "png", str(pic)], check=True)
    oldest = put(dirs["cache"] / f"{stem}.peaks.json", b"[" + b"1," * 300_000 + b"1]", age_h=9)
    thumb = put(dirs["cache"] / f"{stem}.thumb.jpg", b"t" * 400_000, age_h=3)
    proxy = put(dirs["cache"] / f"{stem}.proxy.mp4", b"p" * 500_000, age_h=10)
    monkeypatch.setattr(settings, "cache_limit_mb", 1)  # 1 MiB: proxy + thumb fit once the peaks file goes
    with SessionLocal() as db:
        res = sweep_mod.sweep(db)
    assert res["trimmed"] == 1 and not oldest.exists() and thumb.exists() and proxy.exists()
    monkeypatch.setattr(settings, "cache_limit_mb", 0)
    with SessionLocal() as db:
        res = sweep_mod.sweep(db)
    assert res["trimmed"] == 1 and not thumb.exists() and proxy.exists(), "proxies are never trimmed"
    c, h, w, a = ctx["c"], ctx["h"], ctx["w"], ctx["a"]
    r = c.get(f"/api/v1/workspaces/{w}/assets/{a['id']}/thumb", headers=h)
    assert r.status_code == 200 and thumb.exists(), "a trimmed thumbnail is rebuilt on request"


def test_purge_runs_the_sweep(dirs, ctx):
    f = put(dirs["media"] / f"{hexid()}.mp4")
    with SessionLocal() as db:
        res = privacy.purge(db)
    assert res["swept_files"] >= 1 and res["swept_bytes"] >= 100 and not f.exists()
    with SessionLocal() as db:
        res = privacy.purge(db, datetime.now(timezone.utc) + timedelta(hours=1))
    assert res["swept_files"] == 0
