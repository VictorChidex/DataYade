"""Webinars: hosting an event, public registration, live watch tokens, replay, permissions and privacy."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select

from app import livekit, mailer, privacy
from app.config import settings
from app.db import SessionLocal
from app.models import User, Webinar, WebinarRegistration
from tests.test_stage import PNG, c, setup, upload  # noqa: F401  (module-scoped client fixture)

WAV = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") \
    + (8000).to_bytes(4, "little") + (16000).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little") + b"data" + (16000).to_bytes(4, "little") + bytes(16000)


@pytest.fixture(autouse=True)
def _fresh_limits():
    """This file signs up more people than one network may in an hour; each test starts with fresh counters."""
    from app import ratelimit
    ratelimit._hits.clear()


def make(c, h, w, s, **kw):  # noqa: F811
    body = {"studio_id": s["id"], "title": "Editing tips live", "description": "Q&A at the end",
            "starts_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), **kw}
    r = c.post(f"/api/v1/workspaces/{w}/webinars", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json(), f"/api/v1/workspaces/{w}/webinars/{r.json()['id']}"


def test_event_lifecycle_register_watch_replay(c, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    h, w, s, _ = setup(c, "web1@x.com")
    ev, url = make(c, h, w, s)
    assert ev["status"] == "scheduled" and ev["registrations"] == 0 and len(ev["slug"]) >= 12 and ev["path"] == f"/e/{ev['slug']}"
    pub = f"/api/v1/events/{ev['slug']}"
    page = c.get(pub).json()   # no login needed
    assert page["title"] == "Editing tips live" and page["can_register"] and page["status"] == "scheduled" and not page["has_replay"]
    assert "email" not in json.dumps(page) and c.get("/api/v1/events/nope").status_code == 404

    r = c.post(pub + "/register", json={"name": "Ada", "email": "Ada@Example.com"})
    assert r.status_code == 201 and r.json()["name"] == "Ada"
    tok = r.json()["token"]
    assert sent and sent[-1][0] == "ada@example.com" and f"/e/{ev['slug']}?t={tok}" in sent[-1][2]
    with SessionLocal() as db:   # only the hash is kept
        reg = db.scalar(select(WebinarRegistration).where(WebinarRegistration.email == "ada@example.com"))
        assert reg.token_hash == hashlib.sha256(tok.encode()).hexdigest() and tok not in json.dumps([reg.name, reg.email, reg.token_hash])
    assert c.post(pub + "/register", json={"name": "Bad", "email": "not-an-email"}).status_code == 422

    # before it starts: wait; a wrong link is refused
    assert c.post(pub + "/watch", json={"token": tok}).json()["mode"] == "wait"
    assert c.post(pub + "/watch", json={"token": "x" * 20}).status_code == 403

    # live: a hidden, watch-only token for this studio's room
    assert c.patch(url, headers=h, json={"status": "live"}).json()["status"] == "live"
    lv = c.post(pub + "/watch", json={"token": tok}).json()
    assert lv["mode"] == "live"
    claims = jwt.decode(lv["token"], settings.livekit_secret, algorithms=["HS256"], options={"verify_aud": False})
    g = claims["video"]
    assert g["room"] == s["room_name"] and g["canPublish"] is False and g["canPublishData"] is False and g["hidden"] is True
    assert g["roomAdmin"] is False and claims["sub"].startswith("viewer-")

    # signing up again: a new link, the old one stops working; same answer as a new sign-up
    r2 = c.post(pub + "/register", json={"name": "Ada L", "email": "ada@example.com"})
    assert r2.status_code == 201 and r2.json()["token"] != tok
    assert c.post(pub + "/watch", json={"token": tok}).status_code == 403
    tok = r2.json()["token"]

    # ended without a replay: people still watching are sent out; nothing to watch, no new sign-ups
    removed = []
    monkeypatch.setattr(livekit, "list_participants", lambda room: [{"identity": "host-abc"}, {"identity": claims["sub"]}])
    monkeypatch.setattr(livekit, "remove_participant", lambda room, ident: removed.append((room, ident)))
    c.patch(url, headers=h, json={"status": "ended"})
    assert removed == [(s["room_name"], claims["sub"])]   # the host stays
    assert c.post(pub + "/watch", json={"token": tok}).json()["mode"] == "wait"
    assert c.post(pub + "/register", json={"name": "Late", "email": "late@example.com"}).status_code == 409
    assert c.get(pub).json()["can_register"] is False

    # replay: only video/audio from this workspace; served to registered people only
    img = upload(c, h, w, "logo.png", PNG, "image/png")
    assert c.patch(url, headers=h, json={"replay_asset_id": img}).status_code == 422
    aud = upload(c, h, w, "talk.wav", WAV, "audio/wav")
    assert c.patch(url, headers=h, json={"replay_asset_id": aud}).json()["replay_asset_id"] == aud
    assert c.get(pub).json()["has_replay"] is True
    rp = c.post(pub + "/watch", json={"token": tok}).json()
    assert rp["mode"] == "replay"
    got = c.get(rp["src"].replace("/api/v1", "/api/v1", 1))
    assert got.status_code == 200 and got.content[:4] == b"RIFF"
    assert c.get(pub + "/replay?t=" + "y" * 20).status_code == 403
    part = c.get(rp["src"], headers={"Range": "bytes=0-9"})   # seeking in the player
    assert part.status_code == 206 and len(part.content) == 10

    regs = c.get(url + "/registrations", headers=h).json()["registrations"]
    assert regs == [{"name": "Ada L", "email": "ada@example.com", "registered_at": regs[0]["registered_at"], "waitlisted": False, "watched_live": True, "watched_replay": True,
                     "live_minutes": 0.0, "replay_minutes": 0.0}]
    assert c.patch(url, headers=h, json={"replay_asset_id": ""}).json()["replay_asset_id"] is None


def test_capacity_closed_registration_and_csv(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web2@x.com")
    ev, url = make(c, h, w, s, max_attendees=1)
    pub = f"/api/v1/events/{ev['slug']}"
    assert c.post(pub + "/register", json={"name": "=HYPERLINK(1)", "email": "one@example.com"}).status_code == 201
    assert c.post(pub + "/register", json={"name": "Two", "email": "two@example.com"}).json()["waitlisted"] is True
    full = c.post(pub + "/register", json={"name": "Three", "email": "three@example.com"})   # the waiting list holds as many as the seats
    assert full.status_code == 409 and "full" in full.json()["detail"]
    csv_text = c.get(url + "/registrations?format=csv", headers=h).text
    assert csv_text.splitlines()[0] == "name,email,registered_at,waitlisted,watched_live,watched_replay,live_minutes,replay_minutes" and "'=HYPERLINK(1)" in csv_text
    c.patch(url, headers=h, json={"max_attendees": 10, "registration_open": False})
    assert "closed" in c.post(pub + "/register", json={"name": "Four", "email": "four@example.com"}).json()["detail"]
    assert c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json()[0]["registrations"] == 2   # more seats: Two moved up


def test_permissions_and_privacy(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web3@x.com")
    ev, url = make(c, h, w, s)
    other, w2, s2, _ = setup(c, "web4@x.com")
    assert c.get(url + "/registrations", headers=other).status_code in (403, 404)
    assert c.patch(url, headers=other, json={"status": "live"}).status_code in (403, 404)
    assert c.post(f"/api/v1/workspaces/{w}/webinars", headers=h, json={"studio_id": s2["id"], "title": "x",
                  "starts_at": "2027-01-01T10:00:00Z"}).status_code == 404   # someone else's studio
    assert c.post(f"/api/v1/workspaces/{w}/webinars", headers=h, json={"studio_id": s["id"], "title": "",
                  "starts_at": "2027-01-01T10:00:00Z"}).status_code == 422
    c.post(f"/api/v1/events/{ev['slug']}/register", json={"name": "Zed", "email": "zed@example.com"})
    with SessionLocal() as db:   # exported without the link hash; deleted with the account's workspace
        u = db.scalar(select(User).where(User.email == "web3@x.com"))
        assert privacy.delete_user_data(db, u)
        db.commit()
        assert not db.scalars(select(Webinar).where(Webinar.workspace_id == w)).all()
        assert not db.scalars(select(WebinarRegistration).where(WebinarRegistration.email == "zed@example.com")).all()
    assert c.get(f"/api/v1/events/{ev['slug']}").status_code == 404
    # deleting one event removes its sign-ups
    ev2, url2 = make(c, other, w2, s2)
    c.post(f"/api/v1/events/{ev2['slug']}/register", json={"name": "Q", "email": "q@example.com"})
    assert c.delete(url2, headers=other).status_code == 204
    with SessionLocal() as db:
        assert not db.scalars(select(WebinarRegistration).where(WebinarRegistration.email == "q@example.com")).all()


def test_audience_questions(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web5@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a = c.post(pub + "/register", json={"name": "Ada Lovelace", "email": "ada5@example.com"}).json()["token"]
    b = c.post(pub + "/register", json={"name": "Bob Stone", "email": "bob5@example.com"}).json()["token"]

    q1 = c.post(pub + "/questions", json={"token": a, "text": "  How do you   cut on the action? "})
    assert q1.status_code == 201 and q1.json()["text"] == "How do you cut on the action?" and q1.json()["mine"] and q1.json()["name"] == "Ada"
    q2 = c.post(pub + "/questions", json={"token": b, "text": "Which camera do you use?"}).json()
    assert c.post(pub + "/questions", json={"token": "z" * 20, "text": "spam"}).status_code == 403
    assert c.post(pub + "/questions", json={"token": a, "text": "   "}).status_code == 422
    assert c.post(pub + "/questions", json={"token": a, "text": "x" * 501}).status_code == 422

    # votes toggle; most votes first; viewers see first names only
    assert c.post(pub + f"/questions/{q2['id']}/vote", json={"token": a}).json() == {"votes": 1, "voted": True}
    lst = c.get(pub + f"/questions?t={a}").json()
    assert [q["id"] for q in lst["questions"]] == [q2["id"], q1.json()["id"]] and lst["can_ask"]
    assert lst["questions"][0]["voted"] and not lst["questions"][0]["mine"] and lst["questions"][0]["name"] == "Bob"
    assert "Stone" not in str(lst) and "@" not in str(lst)
    assert c.post(pub + f"/questions/{q2['id']}/vote", json={"token": a}).json() == {"votes": 0, "voted": False}
    assert c.get(pub + "/questions?t=" + "z" * 20).status_code == 403

    # host: full names, hide and answer; hidden ones disappear for viewers and can't be voted on
    hq = c.get(url + "/questions", headers=h).json()["questions"]
    assert {q["name"] for q in hq} == {"Ada Lovelace", "Bob Stone"}
    assert c.patch(url + f"/questions/{q2['id']}", headers=h, json={"status": "hidden"}).json()["status"] == "hidden"
    assert c.patch(url + f"/questions/{q1.json()['id']}", headers=h, json={"status": "answered"}).status_code == 200
    seen = c.get(pub + f"/questions?t={b}").json()["questions"]
    assert [(q["id"], q["status"]) for q in seen] == [(q1.json()["id"], "answered")]
    assert c.post(pub + f"/questions/{q2['id']}/vote", json={"token": b}).status_code == 404
    assert len(c.get(url + "/questions", headers=h).json()["questions"]) == 2
    other, *_ = setup(c, "web6@x.com")
    assert c.get(url + "/questions", headers=other).status_code in (403, 404)
    assert c.patch(url + f"/questions/{q2['id']}", headers=other, json={"status": "open"}).status_code in (403, 404)
    assert c.patch(url + f"/questions/{q2['id']}", headers=h, json={"status": "pinned"}).status_code == 422

    # a burst is slowed down (5 per 10 minutes each); after the event, no new questions
    for k in range(4):
        assert c.post(pub + "/questions", json={"token": a, "text": f"more {k}"}).status_code == 201
    assert c.post(pub + "/questions", json={"token": a, "text": "one too many"}).status_code == 429
    c.patch(url, headers=h, json={"status": "ended"})
    assert c.post(pub + "/questions", json={"token": b, "text": "late"}).status_code == 409
    assert c.get(pub + f"/questions?t={b}").json()["can_ask"] is False
    # the studio's webinars can be looked up by studio; deleting the event deletes its questions
    assert [x["id"] for x in c.get(f"/api/v1/workspaces/{w}/webinars?studio_id={s['id']}", headers=h).json()] == [ev["id"]]
    assert c.get(f"/api/v1/workspaces/{w}/webinars?studio_id=nope", headers=h).json() == []
    assert c.delete(url, headers=h).status_code == 204
    with SessionLocal() as db:
        from app.models import WebinarQuestion
        assert not db.scalars(select(WebinarQuestion).where(WebinarQuestion.webinar_id == ev["id"])).all()


def test_reminder_emails(c, monkeypatch):  # noqa: F811
    from app.routers import webinars as wmod
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    h, w, s, _ = setup(c, "web7@x.com")
    start = datetime(2027, 3, 10, 15, 0, tzinfo=timezone.utc)
    ev, url = make(c, h, w, s, starts_at=start.isoformat())
    pub = f"/api/v1/events/{ev['slug']}"
    tok = c.post(pub + "/register", json={"name": "Ada", "email": "ada7@example.com"}).json()["token"]
    c.post(pub + "/register", json={"name": "Bob", "email": "bob7@example.com"})
    with SessionLocal() as db:   # pretend they signed up days ago
        for r in db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == ev["id"])):
            r.created_at = start - timedelta(days=5)
            assert r.token_sealed and tok not in r.token_sealed   # stored encrypted, not in the clear
        db.commit()
    sent.clear()

    def run(at):
        with SessionLocal() as db:
            return wmod.send_reminders(db, at)

    assert run(start - timedelta(hours=30)) == 0                       # too early
    assert run(start - timedelta(hours=20)) == 2                       # the day before
    mine = next(m for m in sent if m[0] == "ada7@example.com")
    assert mine[1] == "Tomorrow: Editing tips live" and f"/e/{ev['slug']}?t={tok}" in mine[2]
    assert run(start - timedelta(hours=10)) == 0                       # once only
    assert run(start - timedelta(minutes=60)) == 0                     # between the two
    assert run(start - timedelta(minutes=10)) == 2                     # starting soon
    assert sent[-1][1] == "Starting soon: Editing tips live" and "in a few minutes" in sent[-1][2]
    assert run(start - timedelta(minutes=5)) == 0 and run(start + timedelta(minutes=20)) == 0

    # moving the start sends them again for the new time; someone who signs up late gets only the "soon" one
    new = start + timedelta(days=2)
    c.patch(url, headers=h, json={"starts_at": new.isoformat()})
    sent.clear()
    with SessionLocal() as db:
        db.add(WebinarRegistration(webinar_id=ev["id"], name="Late", email="late7@example.com", token_hash="x" * 64,
                                   created_at=new - timedelta(minutes=30)))
        db.commit()
    assert run(new - timedelta(hours=6)) == 2 and {m[0] for m in sent} == {"ada7@example.com", "bob7@example.com"}
    assert sent[0][1] == "Later today: Editing tips live"
    assert run(new + timedelta(minutes=2)) == 3 and "starts now" in sent[-1][2]
    assert next(m for m in sent if m[0] == "late7@example.com")[2].strip().endswith(f"/e/{ev['slug']}")   # no secret kept: plain page

    # switched off, or ended: nothing
    third = new + timedelta(days=2)
    c.patch(url, headers=h, json={"starts_at": third.isoformat(), "reminders": False})
    assert run(third - timedelta(hours=20)) == 0
    c.patch(url, headers=h, json={"reminders": True, "status": "ended"})
    assert run(third - timedelta(minutes=10)) == 0
    assert c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json()[0]["reminders"] is True


def test_email_times_in_the_readers_time_zone(c, monkeypatch):  # noqa: F811
    from app.routers.webinars import local_time
    t = datetime(2027, 3, 10, 15, 0, tzinfo=timezone.utc)
    assert local_time(t, None) == "Wednesday 10 March 2027, 15:00 UTC"
    assert local_time(t, -300, "EST") == "Wednesday 10 March 2027, 10:00 EST"
    assert local_time(t, 330, "") == "Wednesday 10 March 2027, 20:30 UTC+05:30"
    assert local_time(t, -570, "<b>x") == "Wednesday 10 March 2027, 05:30 UTC-09:30"   # odd labels aren't trusted
    assert local_time(t, 600, "GMT+10", year=False) == "Thursday 11 March, 01:00 GMT+10"   # the date moves too
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append(body))
    h, w, s, _ = setup(c, "web8@x.com")
    ev, _ = make(c, h, w, s, starts_at=t.isoformat())
    pub = f"/api/v1/events/{ev['slug']}"
    assert c.post(pub + "/register", json={"name": "Ada", "email": "ada8@example.com", "tz_offset": -300, "tz_label": "EST"}).status_code == 201
    assert "Wednesday 10 March 2027, 10:00 EST" in sent[-1]
    assert c.post(pub + "/register", json={"name": "Bob", "email": "bob8@example.com"}).status_code == 201
    assert "15:00 UTC" in sent[-1]
    assert c.post(pub + "/register", json={"name": "Zed", "email": "zed8@example.com", "tz_offset": 5000}).status_code == 422
    from app.routers import webinars as wmod
    with SessionLocal() as db:
        for r in db.scalars(select(WebinarRegistration).where(WebinarRegistration.webinar_id == ev["id"])):
            r.created_at = t - timedelta(days=3)
        db.commit()
        sent.clear()
        assert wmod.send_reminders(db, t - timedelta(hours=20)) == 2
    assert any("Wednesday 10 March, 10:00 EST" in b for b in sent) and any("15:00 UTC" in b for b in sent)


def test_watch_time_and_attendance_stats(c, monkeypatch):  # noqa: F811
    from app.routers import webinars as wmod
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: None)
    clock = [datetime(2027, 5, 1, 12, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(wmod, "_now", lambda: clock[0])
    from app import ratelimit
    real_hit = ratelimit.hit
    monkeypatch.setattr(ratelimit, "hit", lambda *a, **k: None)   # the test's clock runs faster than the real one
    h, w, s, _ = setup(c, "web9@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    toks = [c.post(pub + "/register", json={"name": n, "email": f"{n}9@example.com"}).json()["token"] for n in ("ann", "ben", "cat")]
    info = lambda: next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])  # noqa: E731
    beat = lambda t, mode="live": c.post(pub + "/heartbeat", json={"token": t, "mode": mode})  # noqa: E731
    assert beat(toks[0]).status_code == 204   # before it's live: ignored
    assert info()["stats"] == {"attended_live": 0, "avg_live_minutes": 0, "watched_replay": 0, "avg_replay_minutes": 0, "watching_now": 0, "reactions": {}}
    c.patch(url, headers=h, json={"status": "live"})
    for t in toks[:2]:
        assert c.post(pub + "/watch", json={"token": t}).json()["mode"] == "live"
    for step in range(8):          # ann watches 4 minutes (beats every 30 s), ben 1 minute
        beat(toks[0])
        if step < 3:
            beat(toks[1])
        clock[0] += timedelta(seconds=30)
    beat(toks[0])
    clock[0] += timedelta(minutes=30)   # a laptop asleep for half an hour (or someone coming back later) adds nothing
    beat(toks[0])
    st = info()["stats"]
    assert st["attended_live"] == 2 and st["watching_now"] == 1   # ben's last beat is too old
    clock[0] += timedelta(seconds=20)
    assert c.post(pub + "/heartbeat", json={"token": toks[0], "mode": "live", "left": True}).status_code == 204
    assert info()["stats"]["watching_now"] == 0   # ann left: her last 20 s count, and she's gone at once
    regs = {r["name"]: r for r in c.get(url + "/registrations", headers=h).json()["registrations"]}
    assert regs["ann"]["live_minutes"] == round((240 + 20) / 60, 1) and regs["ben"]["live_minutes"] == 1.0 and regs["cat"]["live_minutes"] == 0
    assert st["avg_live_minutes"] == round((240 + 60) / 2 / 60, 1)   # read before ann left
    assert beat(toks[1], "replay").status_code == 204   # not a replay yet: ignored
    assert c.get(url + "/registrations", headers=h).json()["registrations"][1]["replay_minutes"] == 0
    assert "live_minutes,replay_minutes" in c.get(url + "/registrations?format=csv", headers=h).text
    assert beat("x" * 20).status_code == 403
    c.patch(url, headers=h, json={"status": "ended"})
    assert info()["stats"]["watching_now"] == 0
    assert beat(toks[0]).status_code == 204   # live beats after the end don't count
    assert {r["name"]: r for r in c.get(url + "/registrations", headers=h).json()["registrations"]}["ann"]["live_minutes"] == 4.3
    aud = upload(c, h, w, "talk9.wav", WAV, "audio/wav")
    c.patch(url, headers=h, json={"replay_asset_id": aud})
    for _ in range(3):   # the replay plays for a minute
        assert beat(toks[2], "replay").status_code == 204
        clock[0] += timedelta(seconds=30)
    beat(toks[2], "replay")
    c.post(pub + "/watch", json={"token": toks[2]})
    st = info()["stats"]
    assert st["watched_replay"] == 1 and st["avg_replay_minutes"] == 1.5 and st["attended_live"] == 2
    monkeypatch.setattr(ratelimit, "hit", real_hit)
    for _ in range(8):   # flooding is refused
        r = beat(toks[2])
    assert r.status_code == 429


def test_polls(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: None)
    h, w, s, _ = setup(c, "web10@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n}10@example.com"}).json()["token"] for n in ("amy", "bo"))
    assert c.post(url + "/polls", headers=h, json={"question": "Which tip?", "options": ["Cuts"]}).status_code == 422
    assert c.post(url + "/polls", headers=h, json={"question": "Q", "options": ["Same", " same "]}).status_code == 422
    p = c.post(url + "/polls", headers=h, json={"question": "  Which   tip next? ", "options": ["Cuts", "Colour", "Audio"]}).json()
    assert p["question"] == "Which tip next?" and p["status"] == "draft" and p["counts"] == [0, 0, 0]
    purl = f"{url}/polls/{p['id']}"
    assert c.get(pub + f"/polls?t={a}").json()["polls"] == []            # drafts are hidden
    vote = lambda t, i: c.post(pub + f"/polls/{p['id']}/vote", json={"token": t, "option": i})  # noqa: E731
    assert vote(a, 0).status_code == 404
    c.patch(purl, headers=h, json={"status": "open"})
    seen = c.get(pub + f"/polls?t={a}").json()["polls"][0]
    assert seen["status"] == "open" and seen["my_vote"] is None and "counts" not in seen   # no results before voting
    assert vote(a, 7).status_code == 422 and vote(a, 5).status_code == 422   # out of range; only 3 answers
    assert vote(a, 2).json()["counts"] == [0, 0, 1]
    assert vote(b, 0).json()["counts"] == [1, 0, 1]
    r = vote(a, 0).json()                                                 # changing a vote moves it
    assert r["counts"] == [2, 0, 0] and r["my_vote"] == 0 and r["total"] == 2
    assert vote("x" * 20, 0).status_code == 403
    assert c.get(url + "/polls", headers=h).json()["polls"][0]["counts"] == [2, 0, 0]
    c.patch(purl, headers=h, json={"status": "closed"})
    assert vote(b, 1).status_code == 409
    c2 = c.post(pub + "/register", json={"name": "cy", "email": "cy10@example.com"}).json()["token"]
    assert c.get(pub + f"/polls?t={c2}").json()["polls"][0]["counts"] == [2, 0, 0]   # closed: everyone sees the results
    other = setup(c, "web10b@x.com")[0]
    assert c.get(url + "/polls", headers=other).status_code in (403, 404)
    assert c.delete(purl, headers=h).status_code == 204 and c.get(url + "/polls", headers=h).json()["polls"] == []


def test_quiz_polls(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web11q@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n.lower()}11q@example.com"}).json()["token"] for n in ("Ann", "Bo"))
    new = lambda **kw: c.post(url + "/polls", headers=h, json={"question": "Which codec?", "options": ["H.264", "MP3", "PNG"], **kw})  # noqa: E731
    assert new(correct=[0, 2]).status_code == 422, "one right answer unless viewers may pick several"
    assert new(correct=[5]).status_code == 422
    assert new()  .json()["quiz"] is False
    p = new(correct=[0]).json()
    assert p["quiz"] is True and p["correct"] == [0] and p["right"] == 0, "the host sees the answer"
    P = f"{url}/polls/{p['id']}"
    c.patch(P, headers=h, json={"status": "open"})
    c.post(pub + f"/polls/{p['id']}/vote", json={"token": a, "option": 0})
    c.post(pub + f"/polls/{p['id']}/vote", json={"token": b, "option": 1})
    mine = next(x for x in c.get(pub + f"/polls?t={a}").json()["polls"] if x["id"] == p["id"])
    assert mine["quiz"] is True and "correct" not in mine and "got_it" not in mine, "kept secret while it's open"
    assert c.patch(P, headers=h, json={"status": "closed"}).json()["right"] == 1
    got = {t: next(x for x in c.get(pub + f"/polls?t={t}").json()["polls"] if x["id"] == p["id"]) for t in (a, b)}
    assert got[a]["correct"] == [0] and got[a]["got_it"] is True and got[b]["got_it"] is False
    m = new(multi=True, correct=[2, 0]).json()
    assert m["correct"] == [0, 2]
    assert c.patch(f"{url}/polls/{m['id']}", headers=h, json={"correct": []}).json()["quiz"] is False, "back to an ordinary poll"
    # scores across the closed quizzes: Ann 1 of 1, Bo 0; a second quiz both get right
    assert c.get(pub + f"/polls?t={a}").json()["score"] == {"right": 1, "of": 1}
    q2 = new(correct=[1]).json()
    c.patch(f"{url}/polls/{q2['id']}", headers=h, json={"status": "open"})
    for t in (a, b):
        c.post(pub + f"/polls/{q2['id']}/vote", json={"token": t, "option": 1})
    assert c.get(pub + f"/polls?t={b}").json()["score"] == {"right": 0, "of": 1}, "an open quiz doesn't count yet"
    c.patch(f"{url}/polls/{q2['id']}", headers=h, json={"status": "closed"})
    assert c.get(pub + f"/polls?t={b}").json()["score"] == {"right": 1, "of": 2}
    board = c.get(url + "/quiz-scores", headers=h).json()
    assert next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])["quizzes"] == 2, "the list says how many quizzes have closed"
    assert board == {"quizzes": 2, "players": 2, "top": [{"name": "Ann", "right": 2}, {"name": "Bo", "right": 1}]}
    assert c.get(url + "/quiz-scores").status_code == 401


def test_polls_with_several_answers(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: None)
    h, w, s, _ = setup(c, "web10c@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n}10c@example.com"}).json()["token"] for n in ("amy", "bo"))
    p = c.post(url + "/polls", headers=h, json={"question": "Which do you use?", "options": ["Cuts", "Colour", "Audio"], "multi": True}).json()
    assert p["multi"] is True
    c.patch(f"{url}/polls/{p['id']}", headers=h, json={"status": "open"})
    vote = lambda t, **kw: c.post(pub + f"/polls/{p['id']}/vote", json={"token": t, **kw})  # noqa: E731
    assert vote(a, options=[]).status_code == 422, "at least one answer"
    assert vote(a, options=[0, 3]).status_code == 422, "only answers that exist"
    r = vote(a, options=[2, 0, 0]).json()
    assert r["my_votes"] == [0, 2] and r["my_vote"] is None and r["counts"] == [1, 0, 1] and r["total"] == 1
    assert vote(b, option=0).json()["counts"] == [2, 0, 1], "a single answer counts too"
    r = vote(a, options=[1]).json()                       # changing it replaces the whole set
    assert r["counts"] == [1, 1, 0] and r["total"] == 2 and r["my_votes"] == [1]
    one = c.post(url + "/polls", headers=h, json={"question": "One?", "options": ["Yes", "No"]}).json()
    assert one["multi"] is False
    c.patch(f"{url}/polls/{one['id']}", headers=h, json={"status": "open"})
    v1 = lambda **kw: c.post(pub + f"/polls/{one['id']}/vote", json={"token": a, **kw})  # noqa: E731
    assert v1(options=[0, 1]).status_code == 422, "a single-answer poll takes one"
    r = v1(options=[1]).json()
    assert r["my_vote"] == 1 and r["my_votes"] == [1] and r["counts"] == [0, 1]


def test_replay_ready_emails(c, monkeypatch):  # noqa: F811
    from app.routers import webinars as wmod
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    h, w, s, _ = setup(c, "web11@x.com")
    with SessionLocal() as db:   # earlier tests' ended webinars with replays get theirs first
        wmod.send_reminders(db)
    ev, url = make(c, h, w, s, reminders=False)
    assert ev["replay_email"] is True
    pub = f"/api/v1/events/{ev['slug']}"
    came = c.post(pub + "/register", json={"name": "Came", "email": "came11@example.com"}).json()["token"]
    c.post(pub + "/register", json={"name": "Missed", "email": "missed11@example.com"})
    c.patch(url, headers=h, json={"status": "live"})
    c.post(pub + "/watch", json={"token": came})
    c.patch(url, headers=h, json={"status": "ended"})
    sent.clear()
    with SessionLocal() as db:
        assert wmod.send_reminders(db) == 0          # ended, but no replay yet
    aud = upload(c, h, w, "talk11.wav", WAV, "audio/wav")
    c.patch(url, headers=h, json={"replay_asset_id": aud})
    with SessionLocal() as db:
        assert wmod.send_reminders(db) == 2
        assert wmod.send_reminders(db) == 0          # once each
    by = {to: (subj, body) for to, subj, body in sent}
    assert by["came11@example.com"][0] == "Replay: Editing tips live" and "Thanks for joining" in by["came11@example.com"][1]
    assert f"/e/{ev['slug']}?t={came}" in by["came11@example.com"][1]
    assert "missed you" in by["missed11@example.com"][1] and by["missed11@example.com"][0].startswith("You missed it")
    # switched off, or too long after the end: nothing
    ev2, url2 = make(c, h, w, s, reminders=False)
    c.post(f"/api/v1/events/{ev2['slug']}/register", json={"name": "Z", "email": "z11@example.com"})
    assert c.patch(url2, headers=h, json={"replay_email": False, "status": "ended", "replay_asset_id": aud}).json()["replay_email"] is False
    with SessionLocal() as db:
        assert wmod.send_reminders(db) == 0
        c.patch(url2, headers=h, json={"replay_email": True})
        assert wmod.send_reminders(db, datetime.now(timezone.utc) + timedelta(days=8)) == 0
        assert wmod.send_reminders(db) == 1


def test_cancel_registration(c, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append(body))
    from app import ratelimit
    ratelimit._hits.clear()   # this file signs up more people than one network may in an hour
    h, w, s, _ = setup(c, "web12@x.com")
    ev, url = make(c, h, w, s, max_attendees=1)
    pub = f"/api/v1/events/{ev['slug']}"
    a = c.post(pub + "/register", json={"name": "Ann", "email": "ann12@example.com"}).json()["token"]
    assert "Cancel my registration" in sent[-1]
    assert c.get(pub).json()["waitlist"] is True   # full: new sign-ups would wait
    c.post(pub + "/questions", json={"token": a, "text": "Will there be slides?"})
    p = c.post(url + "/polls", headers=h, json={"question": "Q?", "options": ["x", "y"]}).json()
    c.patch(f"{url}/polls/{p['id']}", headers=h, json={"status": "open"})
    c.post(pub + f"/polls/{p['id']}/vote", json={"token": a, "option": 1})
    assert c.post(pub + "/cancel", json={"token": "x" * 20}).status_code == 403
    assert c.post(pub + "/cancel", json={"token": a}).status_code == 204
    assert c.post(pub + "/watch", json={"token": a}).status_code == 403          # the link is dead
    assert c.post(pub + "/cancel", json={"token": a}).status_code == 403
    assert c.get(url + "/registrations", headers=h).json()["registrations"] == []
    assert c.get(url + "/questions", headers=h).json()["questions"] == []
    assert c.get(url + "/polls", headers=h).json()["polls"][0]["total"] == 0
    assert c.get(pub).json()["can_register"]                                      # the place is free again
    assert c.post(pub + "/register", json={"name": "Bo", "email": "bo12@example.com"}).status_code == 201
    assert ev["cancelled"] == 0
    after = next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])
    assert after["cancelled"] == 1 and after["registrations"] == 1, "the host sees how many cancelled (only the count)"
    assert "cancelled" not in c.get(pub).json(), "not on the public page"


def test_waiting_list(c, monkeypatch):  # noqa: F811
    from app import ratelimit
    from app.routers import webinars as wmod
    ratelimit._hits.clear()
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    h, w, s, _ = setup(c, "web13@x.com")
    ev, url = make(c, h, w, s, max_attendees=1, starts_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat())
    pub = f"/api/v1/events/{ev['slug']}"
    a = c.post(pub + "/register", json={"name": "Ann", "email": "ann13@example.com"}).json()
    assert a["waitlisted"] is False and c.get(pub).json()["waitlist"] is True
    b = c.post(pub + "/register", json={"name": "Bo", "email": "bo13@example.com"}).json()
    assert b["waitlisted"] is True and sent[-1][1].startswith("You're on the waiting list") and b["token"] in sent[-1][2]
    assert c.post(pub + "/watch", json={"token": b["token"]}).json() == {"mode": "waitlist", "status": "scheduled", "name": "Bo", "position": 1}
    c.patch(url, headers=h, json={"status": "live"})
    assert c.post(pub + "/watch", json={"token": b["token"]}).json()["mode"] == "waitlist"   # no live seat while waiting
    c.patch(url, headers=h, json={"status": "scheduled"})
    info = next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])
    assert info["registrations"] == 1 and info["waitlisted"] == 1
    with SessionLocal() as db:   # no reminders while waiting
        sent.clear()
        wmod.send_reminders(db)
        assert [t for t, *_ in sent if t == "bo13@example.com"] == []
    sent.clear()
    assert c.post(pub + "/cancel", json={"token": a["token"]}).status_code == 204   # Ann's seat goes to Bo
    assert [m[:2] for m in sent][-1] == ("ann13@example.com", "Cancelled: Editing tips live")
    bo = next(m for m in sent if m[0] == "bo13@example.com")
    assert bo[1].startswith("You're in") and b["token"] in bo[2]
    assert c.post(pub + "/watch", json={"token": b["token"]}).json()["mode"] == "wait"
    assert c.get(url + "/registrations", headers=h).json()["registrations"][0]["waitlisted"] is False


def test_chat_word_filter(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web14w@x.com")
    ev, url = make(c, h, w, s)
    assert ev["chat_words"] == []
    pub = f"/api/v1/events/{ev['slug']}"
    t = c.post(pub + "/register", json={"name": "Ann", "email": "ann14w@example.com"}).json()["token"]
    c.patch(url, headers=h, json={"status": "live"})
    early = c.post(pub + "/chat", json={"token": t, "text": "Darn, this class is classic"}).json()
    assert early["text"] == "Darn, this class is classic"
    r = c.patch(url, headers=h, json={"chat_words": [" DARN ", "darn", "class", "spam   link", ""]}).json()
    assert r["chat_words"] == ["darn", "class", "spam link"], "tidied: lower-case, no repeats or blanks"
    seen = c.get(pub + f"/chat?t={t}").json()["messages"]
    assert seen[0]["text"] == "****, this ***** is classic", "earlier messages too; whole words only"
    sent = c.post(pub + "/chat", json={"token": t, "text": "Spam  Link here"}).json()
    assert sent["text"] == "********* here", "a phrase across any spacing"
    assert c.get(url + "/chat", headers=h).json()["messages"][1]["text"] == "********* here", "the host sees the same chat"
    assert c.patch(url, headers=h, json={"title": "Renamed"}).json()["chat_words"] == ["darn", "class", "spam link"], "kept when other things change"
    many = c.patch(url, headers=h, json={"chat_words": ["x" * 50] + [f"w{i}" for i in range(150)]}).json()["chat_words"]
    assert many[0] == "x" * 40 and len(many) == 100, "40 characters and 100 words at most"
    c.patch(url, headers=h, json={"chat_words": []})
    assert c.get(pub + f"/chat?t={t}").json()["messages"][0]["text"] == "Darn, this class is classic", "the stored message is unchanged"


def test_word_filter_covers_questions(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web14wq@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    t = c.post(pub + "/register", json={"name": "Ann", "email": "ann14wq@example.com"}).json()["token"]
    early = c.post(pub + "/questions", json={"token": t, "text": "Is the darn export slow?"}).json()
    assert early["text"] == "Is the darn export slow?"
    c.patch(url, headers=h, json={"chat_words": ["darn", "buy now"]})
    assert c.get(pub + f"/questions?t={t}").json()["questions"][0]["text"] == "Is the **** export slow?", "earlier questions too"
    assert c.post(pub + "/questions", json={"token": t, "text": "Buy  now?"}).json()["text"] == "*******?"
    host = [q["text"] for q in c.get(url + "/questions", headers=h).json()["questions"]]
    assert sorted(host) == ["*******?", "Is the **** export slow?"], "the host's list too, so a question put on screen is masked"
    c.patch(url, headers=h, json={"chat_words": []})
    assert c.get(pub + f"/questions?t={t}").json()["questions"][0]["text"] == "Is the darn export slow?", "stored as asked"


def test_chat_replies(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web14r@x.com")
    ev, url = make(c, h, w, s)
    other, ourl = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    t = c.post(pub + "/register", json={"name": "Ann Lee", "email": "ann14r@example.com"}).json()["token"]
    for u in (url, ourl):
        c.patch(u, headers=h, json={"status": "live"})
    q = c.post(pub + "/chat", json={"token": t, "text": "How do I export a short? " + "x" * 120}).json()
    assert "reply_to" not in q
    a = c.post(url + "/chat", headers=h, json={"text": "Use the Shorts preset", "reply_to": q["id"]}).json()
    assert a["reply_to"]["id"] == q["id"] and a["reply_to"]["name"] == "Ann" and a["reply_to"]["host"] is False
    assert len(a["reply_to"]["text"]) == 80 and a["reply_to"]["text"].startswith("How do I export"), "a short quote"
    back = c.post(pub + "/chat", json={"token": t, "text": "Thanks!", "reply_to": a["id"]}).json()
    assert back["reply_to"]["host"] is True and back["reply_to"]["text"] == "Use the Shorts preset"
    seen = {m["id"]: m for m in c.get(pub + f"/chat?t={t}").json()["messages"]}
    assert seen[a["id"]]["reply_to"]["id"] == q["id"] and seen[back["id"]]["reply_to"]["id"] == a["id"]
    assert c.post(pub + "/chat", json={"token": t, "text": "?", "reply_to": 999999}).status_code == 422
    o = c.post(ourl + "/chat", headers=h, json={"text": "other event"}).json()
    assert c.post(pub + "/chat", json={"token": t, "text": "?", "reply_to": o["id"]}).status_code == 422, "only this webinar's messages"
    c.patch(f"{url}/chat/{q['id']}", headers=h, json={"hidden": True})
    seen = {m["id"]: m for m in c.get(pub + f"/chat?t={t}").json()["messages"]}
    assert seen[a["id"]]["reply_to"] == {"id": q["id"], "gone": True}, "a hidden message isn't quoted to viewers"
    assert c.get(url + "/chat", headers=h).json()["messages"][1]["reply_to"]["name"] == "Ann", "the host still sees what it answered"
    assert c.post(pub + "/chat", json={"token": t, "text": "?", "reply_to": q["id"]}).status_code == 422, "no replies to a hidden message"


def test_chat_message_reactions(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web14x@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n.split()[0].lower()}14x@example.com"}).json()["token"] for n in ("Ann Lee", "Bo Wu"))
    c.patch(url, headers=h, json={"status": "live"})
    m = c.post(pub + "/chat", json={"token": a, "text": "Great tip"}).json()
    react = lambda t, e, mid=m["id"]: c.post(f"{pub}/chat/{mid}/react", json={"token": t, "emoji": e})  # noqa: E731
    assert react(a, "👍").json() == {"counts": {"👍": 1}, "mine": ["👍"]}
    assert react(b, "👍").json() == {"counts": {"👍": 2}, "mine": ["👍"]}
    assert react(b, "🎉").json() == {"counts": {"👍": 2, "🎉": 1}, "mine": ["👍", "🎉"]}
    assert react(b, "👍").json() == {"counts": {"👍": 1, "🎉": 1}, "mine": ["🎉"]}, "the same emoji again takes it off"
    assert react(a, "💩").status_code == 422 and react(a, "👍", 999999).status_code == 404
    h_r = c.post(f"{url}/chat/{m['id']}/react", headers=h, json={"emoji": "❤️"}).json()
    assert h_r == {"counts": {"👍": 1, "❤️": 1, "🎉": 1}, "mine": ["❤️"]}
    # a page that already has the message gets the counts with each poll, without asking for old messages again
    later = c.get(pub + f"/chat?t={a}&after={m['id']}").json()
    assert later["messages"] == [] and later["reactions"] == {str(m["id"]): {"counts": {"👍": 1, "❤️": 1, "🎉": 1}, "mine": ["👍"]}}
    assert c.get(pub + f"/chat?t={b}").json()["messages"][0]["reactions"]["mine"] == ["🎉"]
    assert c.get(url + "/chat", headers=h).json()["reactions"][str(m["id"])]["mine"] == ["❤️"]
    c.patch(f"{url}/chat/{m['id']}", headers=h, json={"hidden": True})
    assert c.get(pub + f"/chat?t={a}").json()["reactions"] == {} and react(a, "😂").status_code == 404, "hidden: nothing to react to"
    c.patch(url, headers=h, json={"status": "ended"})
    assert react(a, "👍").status_code == 409


def test_chat(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web14@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n.split()[0].lower()}14@example.com"}).json()["token"] for n in ("Ann Lee", "Bo Wu"))
    say = lambda t, text: c.post(pub + "/chat", json={"token": t, "text": text})  # noqa: E731
    assert say(a, "hi").status_code == 409                       # not live yet
    assert c.get(pub + f"/chat?t={a}").json() == {"messages": [], "removed": [], "open": False, "reactions": {}}
    c.patch(url, headers=h, json={"status": "live"})
    m1 = say(a, "  Hello   from Ann ").json()
    assert m1["name"] == "Ann" and m1["text"] == "Hello from Ann" and m1["mine"] and not m1["host"]
    m2 = c.post(url + "/chat", headers=h, json={"text": "Welcome everyone"}).json()
    assert m2["host"] is True and m2["id"] > m1["id"]
    seen = c.get(pub + f"/chat?t={b}").json()
    assert seen["open"] and [m["text"] for m in seen["messages"]] == ["Hello from Ann", "Welcome everyone"] and not seen["messages"][0]["mine"]
    assert "email" not in json.dumps(seen) and "Lee" not in json.dumps(seen)
    assert [m["text"] for m in c.get(pub + f"/chat?t={b}&after={m1['id']}").json()["messages"]] == ["Welcome everyone"]
    m3 = say(b, "spam").json()
    assert c.patch(f"{url}/chat/{m3['id']}", headers=h, json={"hidden": True}).json()["hidden"] is True
    after = c.get(pub + f"/chat?t={a}").json()
    assert "spam" not in [m["text"] for m in after["messages"]] and m3["id"] in after["removed"]
    assert [m["hidden"] for m in c.get(url + "/chat", headers=h).json()["messages"]] == [False, False, True]   # the host still sees it
    assert say(a, "   ").status_code == 422 and say("x" * 20, "hi").status_code == 403
    for i in range(8):
        r = say(b, f"m{i}")
    assert r.status_code == 429
    assert c.post(pub + "/cancel", json={"token": a}).status_code == 204   # cancelling takes their messages too
    assert all(m["name"] != "Ann" for m in c.get(url + "/chat", headers=h).json()["messages"])
    other = setup(c, "web14b@x.com")[0]
    assert c.get(url + "/chat", headers=other).status_code in (403, 404)
    c.patch(url, headers=h, json={"status": "ended"})
    assert say(b, "late").status_code == 409


def test_reactions(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web15@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n}15@example.com"}).json()["token"] for n in ("ann", "bo"))
    tap = lambda t, e: c.post(pub + "/react", json={"token": t, "emoji": e})  # noqa: E731
    assert tap(a, "👏").status_code == 409                     # not live yet
    c.patch(url, headers=h, json={"status": "live"})
    start = c.get(pub + f"/reactions?t={b}").json()
    assert start["counts"] == {} and start["open"] and "🎉" in start["choices"]
    for e in ("👏", "👏", "🎉"):
        assert tap(a, e).status_code == 204
    assert tap(a, "💩").status_code == 422 and tap("x" * 20, "👏").status_code == 403
    now = c.get(pub + f"/reactions?t={b}&after={start['seq']}").json()
    assert now["counts"] == {"👏": 2, "🎉": 1} and now["seq"] == start["seq"] + 3
    assert c.get(pub + f"/reactions?t={b}&after={now['seq']}").json()["counts"] == {}
    for _ in range(11):   # 10 per 10 s
        r = tap(b, "❤️")
    assert r.status_code == 429
    c.patch(url, headers=h, json={"status": "ended"})
    assert tap(a, "👏").status_code == 409


def test_confirmation_email_has_a_calendar_link_without_the_secret(c, monkeypatch):  # noqa: F811
    from urllib.parse import parse_qs, urlparse
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append(body))
    h, w, s, _ = setup(c, "web16@x.com")
    ev, _ = make(c, h, w, s, starts_at="2027-07-01T16:00:00+00:00", duration_minutes=45)
    tok = c.post(f"/api/v1/events/{ev['slug']}/register", json={"name": "Cal", "email": "cal16@example.com"}).json()["token"]
    link = next(l for l in sent[-1].split() if l.startswith("https://calendar.google.com/"))
    q = parse_qs(urlparse(link).query)
    assert q["dates"] == ["20270701T160000Z/20270701T164500Z"] and q["text"] == ["Editing tips live"]
    assert q["location"][0].endswith(f"/e/{ev['slug']}") and tok not in link


def test_cancelling_sends_a_confirmation_without_the_link(c, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    h, w, s, _ = setup(c, "web17@x.com")
    ev, url = make(c, h, w, s, max_attendees=1)
    pub = f"/api/v1/events/{ev['slug']}"
    a = c.post(pub + "/register", json={"name": "Ann Lee", "email": "ann17@example.com"}).json()["token"]
    b = c.post(pub + "/register", json={"name": "Bo", "email": "bo17@example.com"}).json()["token"]   # waiting
    sent.clear()
    assert c.post(pub + "/cancel", json={"token": b}).status_code == 204
    to, subject, body = sent[-1]
    assert to == "bo17@example.com" and subject == "Cancelled: Editing tips live"
    assert "place on the waiting list" in body and "Hi Bo" in body and b not in body
    assert f"/e/{ev['slug']}" in body and "Register again" in body
    sent.clear()
    assert c.post(pub + "/cancel", json={"token": a}).status_code == 204
    assert [m[:2] for m in sent] == [("ann17@example.com", "Cancelled: Editing tips live")]
    assert "your registration for" in sent[0][2] and a not in sent[0][2]
    # once it has ended there's nothing to register for again
    c2 = c.post(pub + "/register", json={"name": "Cy", "email": "cy17@example.com"}).json()["token"]
    c.patch(url, headers=h, json={"status": "ended"})
    sent.clear()
    c.post(pub + "/cancel", json={"token": c2})
    assert "Register again" not in sent[-1][2]


def test_host_sees_reaction_totals(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web18@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a = c.post(pub + "/register", json={"name": "Ann", "email": "ann18@example.com"}).json()["token"]
    c.patch(url, headers=h, json={"status": "live"})
    start = c.get(url + "/reactions", headers=h).json()
    assert start["totals"] == {} and start["counts"] == {} and "👏" in start["choices"]
    for e in ("👏", "👏", "🔥"):
        assert c.post(pub + "/react", json={"token": a, "emoji": e}).status_code == 204
    r = c.get(url + f"/reactions?after={start['seq']}", headers=h).json()
    assert r["totals"] == {"👏": 2, "🔥": 1} and r["counts"] == {"👏": 2, "🔥": 1}
    again = c.get(url + f"/reactions?after={r['seq']}", headers=h).json()
    assert again["counts"] == {} and again["totals"] == {"👏": 2, "🔥": 1}
    assert c.get(url + "/reactions").status_code == 401            # hosts only
    from app.routers import webinars as wmod
    with wmod._react_lock:                                          # an API restart forgets the recent taps...
        wmod._reactions.clear()
    after = c.get(url + "/reactions", headers=h).json()
    assert after["totals"] == {"👏": 2, "🔥": 1}                    # ...but not the totals
    ev2 = next(x for x in c.get(url.rsplit("/", 1)[0], headers=h).json() if x["id"] == ev["id"])
    assert ev2["stats"]["reactions"] == {"👏": 2, "🔥": 1}           # and they are in the attendance stats
    c.delete(url, headers=h)
    assert ev["id"] not in wmod._reactions
    from app.models import WebinarReaction
    with SessionLocal() as db:
        assert db.query(WebinarReaction).filter_by(webinar_id=ev["id"]).count() == 0


def test_poll_results_csv(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web12r@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    toks = [c.post(pub + "/register", json={"name": n, "email": f"{n.lower()}12r@example.com"}).json()["token"] for n in ("Ann", "Bo", "Cy")]
    quiz = c.post(url + "/polls", headers=h, json={"question": "Which codec?", "options": ["H.264", "=MP3"], "correct": [0]}).json()
    poll = c.post(url + "/polls", headers=h, json={"question": "Which topics?", "options": ["Audio", "Video", "Both"], "multi": True}).json()
    c.post(url + "/polls", headers=h, json={"question": "Draft only", "options": ["a", "b"]})
    for p in (quiz, poll):
        c.patch(f"{url}/polls/{p['id']}", headers=h, json={"status": "open"})
    for t, o in zip(toks, (0, 0, 1)):
        c.post(pub + f"/polls/{quiz['id']}/vote", json={"token": t, "option": o})
    c.post(pub + f"/polls/{poll['id']}/vote", json={"token": toks[0], "options": [0, 1]})
    c.patch(f"{url}/polls/{quiz['id']}", headers=h, json={"status": "closed"})
    assert next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])["polls"] == 2, "drafts aren't counted"
    r = c.get(url + "/poll-results", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert f'poll-results-{ev["slug"]}.csv' in r.headers["content-disposition"]
    import csv as _csv, io as _io
    rows = list(_csv.reader(_io.StringIO(r.text)))
    assert rows[0] == ["poll", "question", "kind", "status", "voters", "answer", "votes", "share_of_voters", "right_answer", "got_it_right"]
    assert rows[1:] == [
        ["1", "Which codec?", "quiz", "closed", "3", "H.264", "2", "67%", "yes", "2"],
        ["1", "Which codec?", "quiz", "closed", "3", "'=MP3", "1", "33%", "no", ""],
        ["2", "Which topics?", "poll, several answers", "open", "1", "Audio", "1", "100%", "", ""],
        ["2", "Which topics?", "poll, several answers", "open", "1", "Video", "1", "100%", "", ""],
        ["2", "Which topics?", "poll, several answers", "open", "1", "Both", "0", "0%", "", ""],
    ], "oldest first, drafts left out, formulas defused, no voter names"
    assert c.get(url + "/poll-results").status_code == 401


def test_questions_csv(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web13q@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n.split()[0].lower()}13q@example.com"}).json()["token"] for n in ("Ann Lee", "Bo Ray"))
    c.patch(url, headers=h, json={"chat_words": ["darn"]})
    q1 = c.post(pub + "/questions", json={"token": a, "text": "Why is the darn export slow?"}).json()
    q2 = c.post(pub + "/questions", json={"token": b, "text": "=SUM(1)"}).json()
    c.post(pub + f"/questions/{q1['id']}/vote", json={"token": b})
    c.patch(f"{url}/questions/{q1['id']}", headers=h, json={"status": "answered"})
    c.patch(f"{url}/questions/{q2['id']}", headers=h, json={"status": "hidden"})
    assert next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])["questions"] == 2
    r = c.get(url + "/questions?format=csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert f'questions-{ev["slug"]}.csv' in r.headers["content-disposition"]
    import csv as _csv, io as _io
    rows = list(_csv.reader(_io.StringIO(r.text)))
    assert rows[0] == ["asked_at", "name", "question", "status", "upvotes"]
    assert [x[1:] for x in rows[1:]] == [["Ann Lee", "Why is the **** export slow?", "answered", "1"],
                                         ["Bo Ray", "'=SUM(1)", "hidden", "0"]], "oldest first, full names, hidden too, filter applied, formulas defused"
    assert rows[1][0].startswith("20")
    assert c.get(url + "/questions?format=csv").status_code == 401


def test_chat_transcript_csv(c, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailer, "send", lambda *a: None)
    h, w, s, _ = setup(c, "web15t@x.com")
    ev, url = make(c, h, w, s)
    pub = f"/api/v1/events/{ev['slug']}"
    a, b = (c.post(pub + "/register", json={"name": n, "email": f"{n.split()[0].lower()}15t@example.com"}).json()["token"] for n in ("Ann Lee", "Bo Wu"))
    c.patch(url, headers=h, json={"status": "live", "chat_words": ["darn"]})
    m1 = c.post(pub + "/chat", json={"token": a, "text": "Hello, darn mic"}).json()
    c.post(f"{pub}/chat/{m1['id']}/react", json={"token": b, "emoji": "👍"})
    c.post(f"{pub}/chat/{m1['id']}/react", json={"token": a, "emoji": "🎉"})
    m2 = c.post(pub + "/chat", json={"token": b, "text": "@everyone spam"}).json()
    c.patch(f"{url}/chat/{m2['id']}", headers=h, json={"hidden": True})
    c.post(url + "/chat", headers=h, json={"text": "Fixed now", "reply_to": m1["id"]})
    assert next(x for x in c.get(f"/api/v1/workspaces/{w}/webinars", headers=h).json() if x["id"] == ev["id"])["chats"] == 3
    r = c.get(url + "/chat-transcript", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert f'chat-{ev["slug"]}.csv' in r.headers["content-disposition"]
    import csv as _csv, io as _io
    rows = list(_csv.reader(_io.StringIO(r.text)))
    assert rows[0] == ["message", "sent_at", "from", "name", "text", "reply_to", "reactions", "removed"]
    body = [[x[0]] + x[2:] for x in rows[1:]]
    assert body[0] == [str(m1["id"]), "viewer", "Ann Lee", "Hello, **** mic", "", "2", "no"], "full name, masked, reactions counted"
    assert body[1] == [str(m2["id"]), "viewer", "Bo Wu", "'@everyone spam", "", "0", "yes"], "removed messages kept and marked, formulas defused"
    assert body[2][1:] == ["host", body[2][2], "Fixed now", str(m1["id"]), "0", "no"] and body[2][2]
    assert c.get(url + "/chat-transcript").status_code == 401
