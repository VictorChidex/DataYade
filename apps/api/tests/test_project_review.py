"""Approval stage: editors ask for a review, owners/admins approve or ask for changes, both sides are notified."""
from sqlalchemy import select

from app import ratelimit
from app.db import SessionLocal
from app.models import AuditLog, Membership, User
from tests.test_stage import c, setup  # noqa: F401
from tests.signup import register

N = "/api/v1/notifications"


def join(c, w, email, role):  # noqa: F811
    r = register(c, json={"email": email, "password": "correct-horse-battery-1", "name": email.split("@")[0].title()})
    with SessionLocal() as db:
        db.add(Membership(workspace_id=w, user_id=db.scalar(select(User.id).where(User.email == email)), role=role)); db.commit()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_review_flow(c):  # noqa: F811
    ratelimit._hits.clear()
    own, w, s, _ = setup(c, "rev-owner@x.com")
    ed = join(c, w, "rev-ed@x.com", "editor")
    view = join(c, w, "rev-view@x.com", "viewer")
    P = f"/api/v1/workspaces/{w}/projects"
    p = c.post(P, headers=ed, json={"name": "Teaser"}).json()
    assert p["review_status"] == "" and p["review_revision"] is None
    R = f"{P}/{p['id']}/review"
    assert c.post(R, headers=view, json={"action": "request"}).status_code == 403
    assert c.post(R, headers=ed, json={"action": "approve"}).status_code == 403, "editors can't approve"
    assert c.post(R, headers=own, json={"action": "approve"}).status_code == 409, "nothing asked yet"
    r = c.post(R, headers=ed, json={"action": "request", "note": "first cut"}).json()
    assert r["review_status"] == "review" and r["review_revision"] == 1 and r["review_note"] == "first cut"
    n = c.get(N, headers=own).json()["items"][0]
    assert n["text"] == "Rev-Ed asked for a review of “Teaser”: first cut" and n["link"] == f"/editor/{w}/{p['id']}"
    assert c.get(N, headers=ed).json()["items"] == [], "you aren't told about your own request"
    assert c.post(R, headers=own, json={"action": "changes"}).status_code == 422, "changes need a note"
    r = c.post(R, headers=own, json={"action": "changes", "note": "shorter intro"}).json()
    assert r["review_status"] == "changes"
    assert c.get(N, headers=ed).json()["items"][0]["text"] == "Host asked for changes to “Teaser”: shorter intro"
    # edit, ask again, approve; then an edit after approval shows in the revision
    c.patch(f"{P}/{p['id']}", headers=ed, json={"name": "Teaser v2", "base_revision": 1})
    assert c.post(R, headers=ed, json={"action": "request"}).json()["review_revision"] == 2
    r = c.post(R, headers=own, json={"action": "approve"}).json()
    assert r["review_status"] == "approved" and r["review_revision"] == 2
    assert c.get(N, headers=ed).json()["items"][0]["text"] == "Host approved “Teaser v2”"
    after = c.patch(f"{P}/{p['id']}", headers=ed, json={"name": "Teaser v3", "base_revision": 2}).json()
    assert after["review_status"] == "approved" and after["revision"] == 3 and after["review_revision"] == 2
    # withdraw only from "review"; other workspaces can't touch it
    assert c.post(R, headers=ed, json={"action": "withdraw"}).status_code == 409
    c.post(R, headers=ed, json={"action": "request"})
    assert c.post(R, headers=ed, json={"action": "withdraw"}).json()["review_status"] == ""
    other, *_ = setup(c, "rev-other@x.com")
    assert c.post(R, headers=other, json={"action": "request"}).status_code == 404
    assert c.post(R, headers=ed, json={"action": "nope"}).status_code == 422
    with SessionLocal() as db:
        acts = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.workspace_id == w, AuditLog.action.like("project.%")))]
    assert {"project.review_requested", "project.changes_requested", "project.approved", "project.review_withdrawn"} <= set(acts)


def test_a_workspace_can_export_approved_projects_only(c):  # noqa: F811
    ratelimit._hits.clear()
    own, w, s, _ = setup(c, "rev-gate@x.com")
    ed = join(c, w, "rev-gate-ed@x.com", "editor")
    W = f"/api/v1/workspaces/{w}"
    assert c.get("/api/v1/workspaces", headers=own).json()[0]["require_approval"] is False
    assert c.patch(W + "/settings", headers=ed, json={"require_approval": True}).status_code == 403, "owners and admins decide"
    assert c.patch(W + "/settings", headers=own, json={"require_approval": True}).json()["require_approval"] is True
    p = c.post(W + "/projects", headers=ed, json={"name": "Gated"}).json()
    render = lambda: c.post(f"{W}/projects/{p['id']}/render", headers=ed, json={})  # noqa: E731
    r = render()
    assert r.status_code == 409 and "Ask for review" in r.json()["detail"]
    R = f"{W}/projects/{p['id']}/review"
    c.post(R, headers=ed, json={"action": "request"})
    assert render().status_code == 409, "asked is not approved"
    c.post(R, headers=own, json={"action": "approve"})
    assert render().status_code == 422, "approved: on to the usual checks (this timeline is empty)"
    c.patch(f"{W}/projects/{p['id']}", headers=ed, json={"name": "Gated v2", "base_revision": 1})
    r = render()
    assert r.status_code == 409 and "edited after it was approved" in r.json()["detail"]
    c.patch(W + "/settings", headers=own, json={"require_approval": False})
    assert render().status_code == 422, "switched off: anything exports again"


def test_review_history(c):  # noqa: F811
    ratelimit._hits.clear()
    own, w, s, _ = setup(c, "rev-hist@x.com")
    ed = join(c, w, "rev-hist-ed@x.com", "editor")
    view = join(c, w, "rev-hist-view@x.com", "viewer")
    P = f"/api/v1/workspaces/{w}/projects"
    p = c.post(P, headers=ed, json={"name": "History"}).json()
    other = c.post(P, headers=ed, json={"name": "Other"}).json()
    R, H = f"{P}/{p['id']}/review", f"{P}/{p['id']}/review-history"
    assert c.get(H, headers=view).json() == {"steps": []}
    c.post(R, headers=ed, json={"action": "request", "note": "first cut"})
    c.post(R, headers=own, json={"action": "changes", "note": "shorter intro"})
    c.patch(f"{P}/{p['id']}", headers=ed, json={"name": "History v2", "base_revision": 1})
    c.post(R, headers=ed, json={"action": "request"})
    c.post(R, headers=own, json={"action": "approve", "note": "ship it"})
    c.post(f"{P}/{other['id']}/review", headers=ed, json={"action": "request"})
    steps = c.get(H, headers=view).json()["steps"]
    assert [(x["step"], x["by"], x["note"], x["revision"]) for x in steps] == [
        ("approve", "Host", "ship it", 2), ("request", "Rev-Hist-Ed", "", 2),
        ("changes", "Host", "shorter intro", 1), ("request", "Rev-Hist-Ed", "first cut", 1)], "newest first; only this project"
    assert steps[0]["at"].endswith("+00:00")
