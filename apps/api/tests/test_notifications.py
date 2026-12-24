"""In-app notifications: who gets them, reading them, privacy and what never breaks because of them."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import jobs, mailer, notify, privacy, transcribe
from app.db import SessionLocal
from app.models import Asset, Job, Notification, Transcript, User
from tests.test_stage import c, setup  # noqa: F401
from tests.test_webinars import make

N = "/api/v1/notifications"


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    from app import ratelimit
    ratelimit._hits.clear()
    monkeypatch.setattr(mailer, "send", lambda *a, **k: None)


def uid(email):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


def test_webinar_registration_notifies_the_host_and_reading_clears_it(c):  # noqa: F811
    h, w, s, _ = setup(c, "notif1@x.com")
    assert c.get(N, headers=h).json() == {"unread": 0, "items": []}
    ev, _ = make(c, h, w, s, title="Launch")
    pub = f"/api/v1/events/{ev['slug']}"
    c.post(pub + "/register", json={"name": "Ada", "email": "ada@n.com"})
    c.post(pub + "/register", json={"name": "Ada", "email": "ada@n.com"})   # signing up again: no second notice
    c.post(pub + "/register", json={"name": "Bo", "email": "bo@n.com"})
    r = c.get(N, headers=h).json()
    assert r["unread"] == 2 and [i["text"] for i in r["items"]] == ["Bo registered for “Launch”", "Ada registered for “Launch”"]
    assert r["items"][0]["kind"] == "webinar.registration" and r["items"][0]["workspace"] and not r["items"][0]["read"]
    assert "bo@n.com" not in str(r), "emails are not put in notifications"
    assert c.post(N + "/read", headers=h, json={"ids": [r["items"][1]["id"]]}).json() == {"marked": 1}
    assert c.get(N, headers=h).json()["unread"] == 1
    assert c.post(N + "/read", headers=h, json={}).json() == {"marked": 1}
    assert c.get(N, headers=h).json()["unread"] == 0
    # someone else sees none of it and can't mark it
    o, *_ = setup(c, "notif1-other@x.com")
    assert c.get(N, headers=o).json()["items"] == []
    assert c.post(N + "/read", headers=o, json={"ids": [r["items"][0]["id"]]}).json() == {"marked": 0}
    assert c.get(N).status_code == 401


def test_exports_and_transcripts_notify_the_person_who_started_them(c):  # noqa: F811
    h, w, s, _ = setup(c, "notif2@x.com")
    me = uid("notif2@x.com")
    with SessionLocal() as db:
        ok = Job(workspace_id=w, user_id=me, project_id="p1", params={"title": "Intro"}); bad = Job(workspace_id=w, user_id=me, params={})
        gone = Job(workspace_id=w, user_id=me, params={"title": "X"})
        a = Asset(workspace_id=w, uploader_id=me, filename="talk.wav", media_type="audio", mime="audio/wav", size=1, sha256="n2", storage_key="n2.wav", meta={})
        db.add_all([ok, bad, gone, a]); db.flush()
        t = Transcript(asset_id=a.id, workspace_id=w)
        db.add(t); db.commit()
        jobs._finish(db, ok, "done"); jobs._finish(db, bad, "failed", "FFmpeg failed: boom"); jobs._finish(db, gone, "cancelled")
        transcribe._set(db, t, status="running")
        transcribe._set(db, t, status="ready")
    items = c.get(N, headers=h).json()["items"]
    texts = {i["kind"]: (i["text"], i["link"]) for i in items}
    assert len(items) == 3, "running and cancelled send nothing"
    assert texts["export.done"] == ("Export of “Intro” is ready in the media library", f"/editor/{w}/p1")
    assert texts["export.failed"] == ("Export of “your project” failed: FFmpeg failed: boom", "/dashboard")
    assert texts["transcript.ready"][0] == "Transcript of “talk.wav” is ready"


def test_only_members_are_notified_and_leaving_hides_them(c):  # noqa: F811
    h, w, s, _ = setup(c, "notif3@x.com")
    me = uid("notif3@x.com")
    with SessionLocal() as db:
        notify.add(db, me, w, "x", "kept")
        notify.add(db, me, "not-my-workspace", "x", "dropped")
        notify.add(db, None, w, "x", "nobody")
        assert [n.text for n in db.scalars(select(Notification).where(Notification.user_id == me))] == ["kept"]


def test_old_ones_are_pruned_and_data_is_deleted_with_the_account(c):  # noqa: F811
    h, w, s, _ = setup(c, "notif4@x.com")
    me = uid("notif4@x.com")
    with SessionLocal() as db:
        old = datetime.now(timezone.utc) - timedelta(days=notify.KEEP_DAYS + 1)
        db.add_all([Notification(user_id=me, workspace_id=w, kind="x", text="old", created_at=old)] +
                   [Notification(user_id=me, workspace_id=w, kind="x", text=f"n{i}", created_at=datetime.now(timezone.utc) - timedelta(seconds=i))
                    for i in range(notify.KEEP_MAX + 5)])
        db.commit()
    r = c.get(N + "?limit=100", headers=h).json()
    assert len(r["items"]) == 100 and r["unread"] == notify.KEEP_MAX and r["items"][0]["text"] == "n0"
    with SessionLocal() as db:
        privacy.delete_user_data(db, db.get(User, me)); db.commit()
        assert not db.scalars(select(Notification).where(Notification.user_id == me)).first()


def test_a_person_can_turn_kinds_of_notification_off_but_failures_still_come(c):  # noqa: F811
    h, w, s, _ = setup(c, "notifoff@x.com")
    st = c.get(N + "/settings", headers=h).json()
    assert st["off"] == [] and {k["key"] for k in st["kinds"]} == set(notify.GROUPS)
    assert c.put(N + "/settings", headers=h, json={"off": ["webinar", "export", "webinar"]}).json()["off"] == ["export", "webinar"]
    assert c.put(N + "/settings", headers=h, json={"off": ["nonsense"]}).status_code == 422
    ev, _ = make(c, h, w, s, title="Quiet launch")
    c.post(f"/api/v1/events/{ev['slug']}/register", json={"name": "Ada", "email": "ada@q.com"})
    me = uid("notifoff@x.com")
    with SessionLocal() as db:
        notify.add(db, me, w, "export.done", "An export finished")
        notify.add(db, me, w, "export.failed", "An export failed")
        notify.add(db, me, w, "transcript.done", "A transcript is ready")
        notify.add(db, me, w, "voice.ready", "A voice is ready")
    texts = [i["text"] for i in c.get(N, headers=h).json()["items"]]
    assert texts == ["A voice is ready", "A transcript is ready", "An export failed"], texts
    c.put(N + "/settings", headers=h, json={"off": ["ai"]})
    with SessionLocal() as db:
        notify.add(db, me, w, "image.ready", "A picture is ready")
        notify.add(db, me, w, "export.done", "Another export finished")
    assert [i["text"] for i in c.get(N, headers=h).json()["items"]][0] == "Another export finished", "ai covers pictures; exports are back on"
    assert c.get(N + "/settings", headers=h).json()["off"] == ["ai"]


def test_group_of_puts_ai_kinds_together():
    assert [notify.group_of(k) for k in ("image.ready", "voice.failed", "clean.ready", "export.done", "project.approved")] == ["ai", "ai", "ai", "export", "project"]
    assert notify.wanted(["export"], "export.failed") and not notify.wanted(["export"], "export.done") and notify.wanted(None, "export.done")
