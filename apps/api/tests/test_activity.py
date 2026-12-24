import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import AuditLog
from tests.signup import register

PW = "correct-horse-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def reg(c, email, name=None):
    r = register(c, json={"email": email, "password": PW, **({"name": name} if name else {})})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def test_workspace_activity_lists_what_happened_newest_first(c):
    h, w = reg(c, "act1@x.com", "Ada Owner")
    base = f"/api/v1/workspaces/{w}"
    p = c.post(base + "/projects", json={"name": "Launch video"}, headers=h).json()
    c.delete(f"{base}/projects/{p['id']}", headers=h)
    c.post(f"{base}/projects/{p['id']}/restore", headers=h)
    s = c.post(base + "/studios", json={"name": "Main stage"}, headers=h).json()
    c.post(f"{base}/studios/{s['id']}/invites", json={}, headers=h)   # a studio action: tagged through the studio
    items = c.get(base + "/activity", headers=h).json()["items"]
    acts = [i["action"] for i in items]
    assert acts.index("project.restored") < acts.index("project.trashed") < acts.index("project.created"), "newest first"
    created = next(i for i in items if i["action"] == "project.created")
    assert created["detail"] == {"name": "Launch video"} and {k: v for k, v in created["actor"].items() if k != "id"} == {"name": "Ada Owner", "email": "act1@x.com"}
    inv = next(i for i in items if i["action"] == "studio.invite_created")
    assert inv["detail"] == {"studio": "Main stage", "cohost": False}, "names, not ids"


def test_activity_is_private_to_the_workspace_and_its_admins(c):
    h, w = reg(c, "act2@x.com")
    h2, w2 = reg(c, "act3@x.com")
    c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Secret plan"}, headers=h)
    assert c.get(f"/api/v1/workspaces/{w}/activity", headers=h2).status_code == 404, "another workspace's history"
    assert all(i["detail"].get("name") != "Secret plan" for i in c.get(f"/api/v1/workspaces/{w2}/activity", headers=h2).json()["items"])
    # an editor of the workspace can't read it
    from app.models import Membership, User
    from sqlalchemy import select
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "act3@x.com"))
        db.add(Membership(user_id=u.id, workspace_id=w, role="editor"))
        db.commit()
    assert c.get(f"/api/v1/workspaces/{w}/activity", headers=h2).status_code == 403
    # sign-ins and other account events are not workspace activity
    assert not any(i["action"].startswith("auth.") for i in c.get(f"/api/v1/workspaces/{w}/activity", headers=h).json()["items"])


def test_activity_pages_and_member_changes_name_the_member(c):
    h, w = reg(c, "act4@x.com", "Boss")
    base = f"/api/v1/workspaces/{w}"
    for n in range(7):
        c.post(base + "/projects", json={"name": f"P{n}"}, headers=h)
    first = c.get(base + "/activity?limit=5", headers=h).json()
    assert len(first["items"]) == 5 and first["more"] is True
    rest = c.get(base + "/activity", params={"limit": 5, "before": first["items"][-1]["at"]}, headers=h).json()
    names = [i["detail"]["name"] for i in first["items"] + rest["items"] if i["action"] == "project.created"]
    assert names == [f"P{n}" for n in range(6, -1, -1)], "no gaps or repeats across pages"
    # role change: the member is named, their id isn't shown
    with SessionLocal() as db:
        from app.models import Membership, User
        from sqlalchemy import select
        hm, _ = reg(c, "act5@x.com", "Mia Member")
        m = db.scalar(select(User).where(User.email == "act5@x.com"))
        db.add(Membership(user_id=m.id, workspace_id=w, role="viewer"))
        db.commit()
        mid = m.id
    assert c.patch(f"{base}/members/{mid}", json={"role": "editor"}, headers=h).status_code == 200
    e = next(i for i in c.get(base + "/activity", headers=h).json()["items"] if i["action"] == "workspace.role_changed")
    assert e["detail"] == {"from": "viewer", "to": "editor", "member": {"name": "Mia Member", "email": "act5@x.com"}}


def test_entries_find_their_workspace_from_a_studio_or_file(c):
    h, w = reg(c, "act6@x.com")
    s = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "S"}, headers=h).json()
    with SessionLocal() as db:
        e = AuditLog(actor_id=None, action="studio.settings", detail={"studio": s["id"]})
        f = AuditLog(actor_id=None, action="auth.login", detail={"ip": "1.2.3.4"})
        db.add_all([e, f])
        db.commit()
        assert e.workspace_id == w and f.workspace_id is None


def test_activity_can_be_narrowed_to_a_kind_and_a_person(c):
    h, w = reg(c, "actf1@x.com", "Fay Owner")
    base = f"/api/v1/workspaces/{w}"
    c.post(base + "/projects", json={"name": "Teaser"}, headers=h)
    s = c.post(base + "/studios", json={"name": "Booth"}, headers=h).json()
    c.post(f"{base}/studios/{s['id']}/invites", json={}, headers=h)
    h2, _ = reg(c, "actf2@x.com", "Gil Admin")
    with SessionLocal() as db:
        from app.models import Membership, User
        from sqlalchemy import select
        g = db.scalar(select(User).where(User.email == "actf2@x.com"))
        db.add(Membership(user_id=g.id, workspace_id=w, role="admin"))
        db.add(AuditLog(action="workspace.invite_accepted", actor_id=g.id, workspace_id=w, detail={}))
        db.commit()
    c.post(base + "/projects", json={"name": "Gil's cut"}, headers=h2)
    every = c.get(base + "/activity", headers=h).json()["items"]
    projects = c.get(base + "/activity?kind=projects", headers=h).json()["items"]
    assert {i["action"].split(".")[0] for i in projects} == {"project"} and len(projects) == 2
    studios = c.get(base + "/activity?kind=studios", headers=h).json()["items"]
    assert [i["action"] for i in studios] == ["studio.invite_created"]
    members = c.get(base + "/activity?kind=members", headers=h).json()["items"]
    assert all(i["action"].startswith("workspace.") for i in members) and members
    gil = next(i["actor"]["id"] for i in every if i["actor"] and i["actor"]["name"] == "Gil Admin")
    mine = c.get(f"{base}/activity?actor={gil}", headers=h).json()["items"]
    assert mine and all(i["actor"]["name"] == "Gil Admin" for i in mine)
    both = c.get(f"{base}/activity?actor={gil}&kind=projects", headers=h).json()["items"]
    assert [i["detail"]["name"] for i in both] == ["Gil's cut"]
    assert c.get(base + "/activity?kind=nonsense", headers=h).status_code == 422


def test_renames_and_uploads_are_listed(c):
    import io
    import subprocess
    from app.mediatools import find_bin
    h, w = reg(c, "actr1@x.com", "Ren Owner")
    base = f"/api/v1/workspaces/{w}"
    p = c.post(base + "/projects", json={"name": "Draft"}, headers=h).json()
    assert c.patch(f"{base}/projects/{p['id']}", json={"name": "Launch video", "base_revision": p["revision"]}, headers=h).status_code == 200
    p2 = c.get(f"{base}/projects/{p['id']}", headers=h).json()
    c.patch(f"{base}/projects/{p['id']}", json={"name": "Launch video", "base_revision": p2["revision"]}, headers=h)   # same name: nothing to list
    png = subprocess.run([find_bin("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=16x16", "-frames:v", "1", "-f", "image2", "-c:v", "png", "-"],
                         capture_output=True, check=True).stdout
    assert c.post(base + "/assets", files={"file": ("logo.png", io.BytesIO(png))}, headers=h).status_code in (200, 201)
    c.post(base + "/assets", files={"file": ("again.png", io.BytesIO(png))}, headers=h)   # the same file again: a duplicate, not a new upload
    items = c.get(base + "/activity", headers=h).json()["items"]
    renames = [i for i in items if i["action"] == "project.renamed"]
    assert [i["detail"] for i in renames] == [{"from": "Draft", "to": "Launch video"}]
    ups = [i["detail"]["name"] for i in items if i["action"] == "asset.uploaded"]
    assert ups == ["logo.png"]
    assert [i["action"] for i in c.get(base + "/activity?kind=files", headers=h).json()["items"]] == ["asset.uploaded"]
