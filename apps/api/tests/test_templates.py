"""Project templates: a copy kept as a starting point; using one makes a normal, independent project."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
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


DOC = {"version": 1, "width": 1080, "height": 1920, "fps": 30, "markers": [{"t": 0, "label": "Hook"}],
       "tracks": [{"id": "T1", "kind": "text", "clips": [{"id": "t", "start": 0, "duration": 3, "asset_id": "", "text": {"content": "Episode title"}}]}]}


def test_save_as_template_and_use_it(c):
    h, w = account(c, "tpl1@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "Weekly show", "folder": "Shows"}, headers=h).json()
    assert p["is_template"] is False
    p = c.patch(f"{base}/{p['id']}", json={"document": DOC, "base_revision": 1}, headers=h).json()

    t = c.post(f"{base}/{p['id']}/duplicate", json={"template": True}, headers=h)
    assert t.status_code == 201, t.text
    t = t.json()
    assert t["is_template"] is True and t["name"] == "Weekly show" and t["folder"] == "", "a template keeps the name and sits outside folders"
    assert t["document"]["markers"] == DOC["markers"] and t["document"]["height"] == 1920
    orig = c.get(f"{base}/{p['id']}", headers=h).json()
    assert orig["is_template"] is False and orig["folder"] == "Shows", "saving as a template leaves the project alone"
    listed = {x["id"]: x["is_template"] for x in c.get(base, headers=h).json()}
    assert listed == {p["id"]: False, t["id"]: True}

    new = c.post(f"{base}/{t['id']}/duplicate", json={"name": "Episode 13"}, headers=h).json()
    assert new["is_template"] is False and new["name"] == "Episode 13" and new["revision"] == 1
    assert new["document"]["tracks"][0]["clips"][0]["text"]["content"] == "Episode title"
    default = c.post(f"{base}/{t['id']}/duplicate", headers=h).json()
    assert default["name"] == "Weekly show" and default["is_template"] is False, "using a template keeps its name, without (copy)"

    # editing the new project does not change the template
    c.patch(f"{base}/{new['id']}", json={"document": {**DOC, "markers": []}, "base_revision": 1}, headers=h)
    assert c.get(f"{base}/{t['id']}", headers=h).json()["document"]["markers"] == DOC["markers"]
    # templates can be edited, renamed and trashed like projects
    assert c.patch(f"{base}/{t['id']}", json={"name": "Weekly show template", "base_revision": t["revision"]}, headers=h).status_code == 200
    assert c.delete(f"{base}/{t['id']}", headers=h).status_code == 204
    assert t["id"] not in {x["id"] for x in c.get(base, headers=h).json()}
    trash = c.get(f"{base}/trash", headers=h).json()
    assert [x["id"] for x in trash] == [t["id"]]
    assert c.post(f"{base}/{t['id']}/restore", headers=h).json()["is_template"] is True, "restored still a template"


def test_templates_stay_in_their_workspace(c):
    h, w = account(c, "tpl2@x.com")
    h2, w2 = account(c, "tpl3@x.com")
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Mine"}, headers=h).json()
    t = c.post(f"/api/v1/workspaces/{w}/projects/{p['id']}/duplicate", json={"template": True}, headers=h).json()
    assert c.post(f"/api/v1/workspaces/{w2}/projects/{t['id']}/duplicate", headers=h2).status_code in (403, 404)
    assert c.post(f"/api/v1/workspaces/{w}/projects/{t['id']}/duplicate", headers=h2).status_code in (403, 404)
