"""Project types: video or audio, chosen on creation, set by a starter, changed later without touching the timeline."""
from tests.test_stage import c, setup  # noqa: F401


def test_project_types(c):  # noqa: F811
    h, w, s, _ = setup(c, "kinds@x.com")
    P = f"/api/v1/workspaces/{w}/projects"
    assert c.post(P, headers=h, json={"name": "Plain"}).json()["kind"] == "video", "video by default"
    aud = c.post(P, headers=h, json={"name": "Ep 1", "kind": "audio"}).json()
    assert aud["kind"] == "audio"
    assert c.post(P, headers=h, json={"name": "X", "kind": "design"}).status_code == 422
    assert c.post(P, headers=h, json={"name": "Pod", "starter": "podcast", "kind": "video"}).json()["kind"] == "audio", "the starter decides"
    assert c.post(P, headers=h, json={"name": "Short", "starter": "short"}).json()["kind"] == "video"
    assert {s["key"]: s["kind"] for s in c.get("/api/v1/starters", headers=h).json()}["podcast"] == "audio"
    # change it: revision and timeline untouched
    before = c.get(f"{P}/{aud['id']}", headers=h).json()
    after = c.put(f"{P}/{aud['id']}/kind", headers=h, json={"kind": "video"}).json()
    assert after["kind"] == "video" and after["revision"] == before["revision"]
    assert c.get(f"{P}/{aud['id']}", headers=h).json()["document"] == before["document"]
    assert c.put(f"{P}/{aud['id']}/kind", headers=h, json={"kind": "broadcast"}).status_code == 422
    o, w2, *_ = setup(c, "kinds-other@x.com")
    assert c.put(f"{P}/{aud['id']}/kind", headers=o, json={"kind": "audio"}).status_code == 404
