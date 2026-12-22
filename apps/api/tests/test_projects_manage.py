import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def reg(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


DOC = {"width": 1280, "height": 720, "fps": 30, "tracks": [{"id": "V1", "kind": "video", "clips": []}]}


def test_duplicate_copies_the_timeline_and_is_independent(c):
    h, w = reg(c, "pm1@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "Original"}, headers=h).json()
    c.patch(f"{base}/{p['id']}", json={"document": DOC, "base_revision": p["revision"]}, headers=h)
    d = c.post(f"{base}/{p['id']}/duplicate", headers=h)
    assert d.status_code == 201, d.text
    d = d.json()
    assert d["id"] != p["id"] and d["name"] == "Original (copy)" and d["revision"] == 1 and d["document"] == DOC
    # editing the copy leaves the original alone, and the other way round
    c.patch(f"{base}/{d['id']}", json={"document": {**DOC, "width": 1920}, "name": "Renamed", "base_revision": d["revision"]}, headers=h)
    orig = c.get(f"{base}/{p['id']}", headers=h).json()
    assert orig["document"]["width"] == 1280 and orig["name"] == "Original"
    assert c.get(f"{base}/{d['id']}", headers=h).json()["document"]["width"] == 1920
    assert {x["id"] for x in c.get(base, headers=h).json()} == {p["id"], d["id"]}
    # custom name; a copy of a copy; long names are shortened instead of failing
    assert c.post(f"{base}/{p['id']}/duplicate", json={"name": "Take 2"}, headers=h).json()["name"] == "Take 2"
    long = c.post(base, json={"name": "x" * 160}, headers=h).json()
    ok = c.post(f"{base}/{long['id']}/duplicate", headers=h)
    assert ok.status_code == 201 and len(ok.json()["name"]) <= 160 and ok.json()["name"].endswith("(copy)")
    assert c.post(f"{base}/{p['id']}/duplicate", json={"name": ""}, headers=h).status_code == 422


def test_duplicate_respects_roles_and_workspaces(c):
    h, w = reg(c, "pm2@x.com")
    other, w2 = reg(c, "pm2-other@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "Mine"}, headers=h).json()
    assert c.post(f"{base}/{p['id']}/duplicate").status_code == 401
    assert c.post(f"{base}/{p['id']}/duplicate", headers=other).status_code in (403, 404), "not a member of this workspace"
    # the project id from one workspace cannot be duplicated through another workspace the user belongs to
    assert c.post(f"/api/v1/workspaces/{w2}/projects/{p['id']}/duplicate", headers=other).status_code == 404
    assert c.post(f"{base}/{'0' * 32}/duplicate", headers=h).status_code == 404


def test_rename_and_delete_still_work_after_duplicating(c):
    h, w = reg(c, "pm3@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "A"}, headers=h).json()
    d = c.post(f"{base}/{p['id']}/duplicate", headers=h).json()
    r = c.patch(f"{base}/{p['id']}", json={"name": "B", "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "B" and r.json()["revision"] == 2
    assert c.delete(f"{base}/{p['id']}", headers=h).status_code == 204
    assert c.get(f"{base}/{d['id']}", headers=h).status_code == 200, "deleting the original keeps the copy"
    assert c.get(f"{base}/{p['id']}", headers=h).status_code == 404


def test_in_out_marks_are_saved_with_the_document_and_copied_by_duplicate(c):
    h, w = reg(c, "pm-marks@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "Marks"}, headers=h).json()
    doc = {**DOC, "mark_in": 2.5, "mark_out": 8.0}
    r = c.patch(f"{base}/{p['id']}", json={"document": doc, "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200, r.text
    got = c.get(f"{base}/{p['id']}", headers=h).json()["document"]
    assert got["mark_in"] == 2.5 and got["mark_out"] == 8.0
    d = c.post(f"{base}/{p['id']}/duplicate", headers=h).json()
    assert d["document"]["mark_in"] == 2.5 and d["document"]["mark_out"] == 8.0
    # cleared marks are stored as null and an out-of-range mark is refused
    r = c.patch(f"{base}/{p['id']}", json={"document": {**DOC, "mark_in": None, "mark_out": None}, "base_revision": r.json()["revision"]}, headers=h)
    assert r.status_code == 200 and r.json()["document"]["mark_in"] is None
    bad = c.patch(f"{base}/{p['id']}", json={"document": {**DOC, "mark_in": -1}, "base_revision": r.json()["revision"]}, headers=h)
    assert bad.status_code == 422, bad.text


def test_marks_do_not_change_what_renders():
    from app.timeline import Timeline
    a = Timeline.model_validate(DOC)
    b = Timeline.model_validate({**DOC, "mark_in": 1, "mark_out": 3})
    assert a.total_duration() == b.total_duration() and a.tracks == b.tracks


def test_markers_are_saved_with_the_timeline_and_validated(c):
    h, w = reg(c, "pm-markers@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "M"}, headers=h).json()
    doc = {**DOC, "markers": [{"t": 3.5, "label": "intro ends"}, {"t": 10, "label": ""}]}
    r = c.patch(f"{base}/{p['id']}", json={"document": doc, "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200, r.text
    assert c.get(f"{base}/{p['id']}", headers=h).json()["document"]["markers"] == doc["markers"], "come back as saved"
    rev = r.json()["revision"]
    for bad in ([{"t": -1, "label": ""}], [{"t": 4000, "label": ""}], [{"t": 1, "label": "x" * 61}], [{"t": 1, "label": ""}] * 201, [{"label": "no time"}]):
        assert c.patch(f"{base}/{p['id']}", json={"document": {**DOC, "markers": bad}, "base_revision": rev}, headers=h).status_code == 422
    assert c.patch(f"{base}/{p['id']}", json={"document": {**DOC, "markers": [{"t": 1}]}, "base_revision": rev}, headers=h).status_code == 200, "a marker without a label is fine"


def test_marker_colours_are_validated_and_default_to_yellow(c):
    h, w = reg(c, "pm-markcol@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "C"}, headers=h).json()
    doc = {**DOC, "markers": [{"t": 1, "label": "a", "color": "#4ade80"}, {"t": 2}]}
    r = c.patch(f"{base}/{p['id']}", json={"document": doc, "base_revision": p["revision"]}, headers=h)
    assert r.status_code == 200, r.text
    got = c.get(f"{base}/{p['id']}", headers=h).json()["document"]["markers"]
    assert got[0]["color"] == "#4ade80" and "color" not in got[1], "the document is stored as sent (the editor shows a missing colour as yellow)"
    from app.timeline import Timeline
    assert [m.color for m in Timeline.model_validate(doc).markers] == ["#4ade80", "#facc15"], "the model's default is yellow"
    for bad in ("red", "#12345", "#gggggg", "javascript:alert(1)"):
        assert c.patch(f"{base}/{p['id']}", json={"document": {**DOC, "markers": [{"t": 1, "color": bad}]}, "base_revision": r.json()["revision"]}, headers=h).status_code == 422
