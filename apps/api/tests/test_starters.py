"""Built-in starter templates: listed, valid, and a new project from one gets their layout and renders."""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.starters import STARTERS
from app.timeline import Timeline
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def account(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_starters_are_listed_and_valid(c):
    h, _ = account(c, "start1@x.com")
    assert c.get("/api/v1/starters").status_code == 401, "signed-in users only"
    listed = c.get("/api/v1/starters", headers=h).json()
    assert [s["key"] for s in listed] == ["short", "youtube", "podcast", "square"]
    shapes = {s["key"]: (s["width"], s["height"]) for s in listed}
    assert all(s["document"] == STARTERS[s["key"]]["document"] for s in listed), "the timeline comes along, for the preview"
    assert shapes == {"short": (1080, 1920), "youtube": (1920, 1080), "podcast": (1920, 1080), "square": (1080, 1080)}
    for k, s in STARTERS.items():
        tl = Timeline.model_validate(s["document"])
        assert any(t.kind == "video" for t in tl.tracks) and any(t.kind == "audio" for t in tl.tracks), k
        texts = [c for t in tl.tracks if t.kind == "text" for c in t.clips]
        assert texts and tl.markers, f"{k}: placeholder titles and markers"
        assert all(m.t <= max(tl.total_duration(), 60) for m in tl.markers), k


def test_new_project_from_a_starter(c):
    h, w = account(c, "start2@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "My short", "starter": "short", "folder": "Clips"}, headers=h)
    assert p.status_code == 201, p.text
    p = p.json()
    d = p["document"]
    assert (d["width"], d["height"]) == (1080, 1920) and p["folder"] == "Clips" and p["is_template"] is False
    assert [m["label"] for m in d["markers"]] == ["Hook", "Main part", "Call to action"]
    assert d["tracks"][-1]["clips"][0]["text"]["content"] == "Your hook goes here"
    clip = d["tracks"][-1]["clips"][0]
    assert clip["speed"] == 1 and clip["volume"] == 1 and clip["in_point"] == 0, "clips carry every field the editor reads"
    # a project from a starter is an ordinary project: editing it does not change the starter
    d["tracks"][-1]["clips"][0]["text"]["content"] = "Changed"
    assert c.patch(f"{base}/{p['id']}", json={"document": d, "base_revision": 1}, headers=h).status_code == 200
    again = c.post(base, json={"name": "Another", "starter": "short"}, headers=h).json()
    assert again["document"]["tracks"][-1]["clips"][0]["text"]["content"] == "Your hook goes here"

    assert c.post(base, json={"name": "Blank"}, headers=h).json()["document"] == {}
    assert c.post(base, json={"name": "X", "starter": "nope"}, headers=h).status_code == 422


def test_starter_project_renders_without_media(c):
    """Titles on an empty video track export as titles on black."""
    h, w = account(c, "start3@x.com")
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Square", "starter": "square"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    jid = c.post(url + "/render", json={"hardware": False, "preset": "square-1080"}, headers=h).json()["id"]
    end = time.time() + 180
    while time.time() < end:
        j = c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json()
        if j["status"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    assert j["status"] == "done", j
    meta = c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()
    out = [a for a in meta if a["id"] == j["result_asset_id"]][0]["meta"]
    assert (out["width"], out["height"]) == (1080, 1080) and abs(out["duration"] - 15) < 0.5
