"""Project and media folders (folders can hold folders), filing does not count as editing."""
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


def test_filing_projects_in_folders(c):
    h, w = account(c, "fold1@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    a = c.post(base, json={"name": "A"}, headers=h).json()
    b = c.post(base, json={"name": "B", "folder": "  Client   work "}, headers=h).json()
    assert a["folder"] == "" and b["folder"] == "Client work"
    order = [p["id"] for p in c.get(base, headers=h).json()]
    assert order == [b["id"], a["id"]]

    r = c.put(f"{base}/{a['id']}/folder", json={"folder": "Client work"}, headers=h)
    assert r.status_code == 200 and r.json()["folder"] == "Client work"
    assert r.json()["revision"] == a["revision"], "filing is not an edit: an open editor keeps its revision"
    assert [p["id"] for p in c.get(base, headers=h).json()] == order, "and it does not jump to the top of Recently edited"
    # an edit with the old revision still goes through
    assert c.patch(f"{base}/{a['id']}", json={"name": "A2", "base_revision": a["revision"]}, headers=h).status_code == 200

    dup = c.post(f"{base}/{b['id']}/duplicate", headers=h).json()
    assert dup["folder"] == "Client work", "a copy lands next to the original"

    r = c.post(f"{base}/folders/rename", json={"old": "Client work", "new": "Clients"}, headers=h)
    assert r.json() == {"moved": 3}
    assert {p["folder"] for p in c.get(base, headers=h).json()} == {"Clients"}
    assert c.put(f"{base}/{a['id']}/folder", json={"folder": ""}, headers=h).json()["folder"] == ""
    assert c.post(f"{base}/folders/rename", json={"old": "Clients", "new": ""}, headers=h).json() == {"moved": 2}
    assert {p["folder"] for p in c.get(base, headers=h).json()} == {""}
    assert c.post(f"{base}/folders/rename", json={"old": " ", "new": "x"}, headers=h).status_code == 422
    assert c.put(f"{base}/{a['id']}/folder", json={"folder": "x" * 81}, headers=h).status_code == 422
    c.put(f"{base}/{a['id']}/folder", json={"folder": "Clients / Acme"}, headers=h)
    c.put(f"{base}/{b['id']}/folder", json={"folder": "Clients"}, headers=h)
    order = [p["id"] for p in c.get(base, headers=h).json()]
    assert c.post(f"{base}/folders/rename", json={"old": "Clients", "new": "Work"}, headers=h).json() == {"moved": 2}
    assert {p["id"]: p["folder"] for p in c.get(base, headers=h).json()}[a["id"]] == "Work / Acme", "the subfolder moves along"
    assert [p["id"] for p in c.get(base, headers=h).json()] == order, "renaming isn't editing either"


def test_only_editors_file_projects(c):
    h, w = account(c, "fold2@x.com")
    base = f"/api/v1/workspaces/{w}/projects"
    p = c.post(base, json={"name": "P"}, headers=h).json()
    h2, _ = account(c, "fold3@x.com")
    assert c.put(f"{base}/{p['id']}/folder", json={"folder": "Mine"}, headers=h2).status_code in (403, 404)
    assert c.post(f"{base}/folders/rename", json={"old": "", "new": "x"}, headers=h2).status_code in (403, 404)


def test_media_folders(c):
    import io
    h, w = account(c, "fold4@x.com")
    base = f"/api/v1/workspaces/{w}/assets"
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    a = c.post(base, files={"file": ("a.png", io.BytesIO(png + b"a"))}, headers=h).json()
    b = c.post(base, files={"file": ("b.png", io.BytesIO(png + b"bb"))}, headers=h).json()
    assert a["folder"] == ""
    r = c.put(f"{base}/{a['id']}/folder", json={"folder": "  B-roll  shots "}, headers=h)
    assert r.status_code == 200 and r.json()["folder"] == "B-roll shots"
    c.put(f"{base}/{b['id']}/folder", json={"folder": "B-roll shots"}, headers=h)
    assert {x["folder"] for x in c.get(base, headers=h).json()} == {"B-roll shots"}
    assert c.post(f"{base}/folders/rename", json={"old": "B-roll shots", "new": "Broll"}, headers=h).json() == {"moved": 2}
    assert c.post(f"{base}/folders/rename", json={"old": "Broll", "new": ""}, headers=h).json() == {"moved": 2}
    assert {x["folder"] for x in c.get(base, headers=h).json()} == {""}
    assert c.post(f"{base}/folders/rename", json={"old": "", "new": "x"}, headers=h).status_code == 422
    assert c.put(f"{base}/nope/folder", json={"folder": "x"}, headers=h).status_code == 404
    h2, _ = account(c, "fold5@x.com")
    assert c.put(f"{base}/{a['id']}/folder", json={"folder": " Clients//Acme /  Raw  "}, headers=h).json()["folder"] == "Clients / Acme / Raw"
    c.put(f"{base}/{b['id']}/folder", json={"folder": "Clients / Acme"}, headers=h)
    assert c.post(f"{base}/folders/rename", json={"old": "Clients/Acme", "new": "Old clients / Acme"}, headers=h).json() == {"moved": 2}
    assert {x["folder"] for x in c.get(base, headers=h).json()} == {"Old clients / Acme / Raw", "Old clients / Acme"}, "subfolders move along"
    assert c.post(f"{base}/folders/rename", json={"old": "Old clients / Acme", "new": ""}, headers=h).json() == {"moved": 2}
    assert {x["folder"] for x in c.get(base, headers=h).json()} == {"Raw", ""}, "with no name, the subfolder moves up a level"
    assert c.put(f"{base}/{a['id']}/folder", json={"folder": "a/b/c/d/e"}, headers=h).json()["folder"] == "a / b / c / d", "4 levels at most"
    assert c.post(f"{base}/folders/rename", json={"old": "a / b / c / d", "new": ""}, headers=h).json() == {"moved": 1}
    assert c.post(f"{base}/folders/rename", json={"old": "Ra", "new": "x"}, headers=h).json() == {"moved": 0}, "only whole folder names match"
    assert c.put(f"{base}/{a['id']}/folder", json={"folder": "x"}, headers=h2).status_code in (403, 404)
