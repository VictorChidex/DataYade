import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from app import imagegen
from app.db import SessionLocal
from app.main import app
from app.models import Asset, Plan, Workspace
from tests.signup import register

PW = "correct-horse-1"


def png(w=8, h=8, rgb=(200, 30, 90)) -> bytes:
    """A real (tiny) PNG, made without an imaging library."""
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class FakeEngine:
    name = "fake-sd15"

    def __init__(self):
        self.ready, self.why, self.fail, self.calls, self.gate = True, "", None, [], None

    def status(self):
        return self.ready, self.why

    def generate(self, prompt, negative, width, height, steps, seed):
        self.calls.append((prompt, negative, width, height, steps, seed))
        if self.gate:
            self.gate()
        if self.fail:
            raise self.fail
        return png(rgb=(seed % 256, 30, 90))


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def eng(monkeypatch):
    e = FakeEngine()
    monkeypatch.setattr(imagegen, "get_engine", lambda: e)
    monkeypatch.setattr(imagegen, "enqueue", imagegen.run)   # run at once, in the request, for the test
    return e


def setup(c, email):
    r = register(c, json={"email": email, "password": PW, "name": "T"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    return h, w, f"/api/v1/workspaces/{w}/images"


def test_not_set_up_says_why_and_refuses(c, eng):
    h, w, url = setup(c, "img-gen1@x.com")
    eng.ready, eng.why = False, "No image model on this computer yet"
    s = c.get(url, headers=h).json()
    assert s["ready"] is False and "No image model" in s["reason"] and s["licence"] == "CreativeML OpenRAIL-M"
    r = c.post(url, json={"prompt": "a red fox in snow"}, headers=h)
    assert r.status_code == 503 and "No image model" in r.json()["detail"] and eng.calls == []


def test_a_picture_lands_in_the_media_library(c, eng):
    h, w, url = setup(c, "img-gen2@x.com")
    r = c.post(url, json={"prompt": "  a red   fox in snow  ", "negative": "blurry", "size": "landscape", "steps": 20, "seed": 42}, headers=h)
    assert r.status_code == 202, r.text
    j = c.get(f"{url}/{r.json()['id']}", headers=h).json()
    assert j["status"] == "ready" and j["asset_id"] and j["prompt"] == "a red fox in snow"
    assert eng.calls == [("a red fox in snow", "blurry", 768, 512, 20, 42)]
    with SessionLocal() as db:
        a = db.get(Asset, j["asset_id"])
        assert a.media_type == "image" and a.mime == "image/png" and a.source == "ai" and a.tags == ["ai"]
        assert a.filename == "ai-a-red-fox-in-snow-42.png" and a.meta["prompt"] == "a red fox in snow" and a.meta["seed"] == 42
    s = c.get(url, headers=h).json()
    assert s["used"] == 1 and s["jobs"][0]["id"] == j["id"]
    notes = c.get("/api/v1/notifications", headers=h).json()["items"]
    assert notes[0]["kind"] == "image.ready"
    # a random seed when none is given
    r2 = c.post(url, json={"prompt": "a red fox in snow"}, headers=h).json()
    assert 0 <= r2["seed"] < 2**31 and r2["width"] == 512 and r2["steps"] == 25


def test_bad_requests_and_the_monthly_limit(c, eng):
    h, w, url = setup(c, "img-gen3@x.com")
    for bad in ({"prompt": "ab"}, {"prompt": "x" * 501}, {"prompt": "a cat", "size": "huge"}, {"prompt": "a cat", "steps": 80},
                {"prompt": "a cat", "seed": -1}, {"prompt": "a cat", "negative": "x" * 301}):
        assert c.post(url, json=bad, headers=h).status_code == 422, bad
    with SessionLocal() as db:   # a plan allowing 2 a month
        plan = db.get(Plan, db.get(Workspace, w).plan_key)
        old = dict(plan.limits)
        plan.limits = {**old, "ai_generations": 2}
        db.commit()
    try:
        for i in range(2):
            assert c.post(url, json={"prompt": f"a cat number {i}"}, headers=h).status_code == 202
        r = c.post(url, json={"prompt": "a third cat"}, headers=h)
        assert r.status_code == 402 and "allows 2" in r.json()["detail"]
    finally:
        with SessionLocal() as db:
            plan = db.get(Plan, db.get(Workspace, w).plan_key)
            plan.limits = old
            db.commit()
    other, w2, _ = setup(c, "img-gen4@x.com")
    assert c.get(url, headers=other).status_code == 404
    job = c.get(url, headers=h).json()["jobs"][0]["id"]
    assert c.get(f"/api/v1/workspaces/{w2}/images/{job}", headers=other).status_code == 404


def test_blocked_and_crashed_pictures_fail_with_a_reason(c, eng):
    h, w, url = setup(c, "img-gen5@x.com")
    eng.fail = imagegen.Blocked("The picture was blocked by the model's safety filter; try a different prompt")
    j = c.post(url, json={"prompt": "something flagged"}, headers=h).json()
    j = c.get(f"{url}/{j['id']}", headers=h).json()
    assert j["status"] == "failed" and "safety filter" in j["error"] and not j["asset_id"]
    eng.fail = RuntimeError("CUDA out of memory")
    j = c.get(f"{url}/{c.post(url, json={'prompt': 'too big'}, headers=h).json()['id']}", headers=h).json()
    assert j["status"] == "failed" and j["error"] == "The picture could not be made (RuntimeError)"
    s = c.get(url, headers=h).json()
    assert s["used"] == 0, "failed pictures don't count"
    assert [n["kind"] for n in c.get("/api/v1/notifications", headers=h).json()["items"]] == ["image.failed", "image.failed"]


def test_the_real_engine_reports_what_is_missing(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "image_model_dir", tmp_path / "sd15")
    ready, why = imagegen.DiffusersEngine().status()
    assert ready is False and "No image model" in why
    (tmp_path / "sd15" / "unet").mkdir(parents=True)
    (tmp_path / "sd15" / "model_index.json").write_text("{}")
    (tmp_path / "sd15" / "unet" / "diffusion_pytorch_model.fp16.safetensors").write_bytes(b"x")
    ready, why = imagegen.DiffusersEngine().status()
    try:
        import diffusers, torch  # noqa: F401,E401
    except ImportError:
        assert ready is False and "not installed" in why   # this PC: no GPU software
