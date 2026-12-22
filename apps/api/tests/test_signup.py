"""Sign-up never says whether an address already has an account; only the emailed link makes one."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import ratelimit
from app.db import SessionLocal
from app.main import app
from app.models import Membership, SignupRequest, User
from tests.signup import emails_to, register, signup_link

PW = "correct-horse-battery-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _clean():
    ratelimit.reset()
    yield
    ratelimit.reset()


def users(email):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(User).where(User.email == email))


def test_taken_and_new_addresses_get_the_same_reply(c):
    assert register(TestClient(app), json={"email": "su-taken@x.com", "password": PW, "name": "Owner"}).status_code == 201
    old = emails_to("su-taken@x.com")
    a = TestClient(app).post("/api/v1/auth/register", json={"email": "SU-taken@x.com", "password": "another-passphrase-9", "name": "Intruder"})
    b = TestClient(app).post("/api/v1/auth/register", json={"email": "su-new@x.com", "password": PW, "name": "New"})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()
    assert "set-cookie" not in a.headers and "set-cookie" not in b.headers and "access_token" not in a.json()
    # the owner hears about it; nothing about their account changed
    note = emails_to("su-taken@x.com")[len(old):]
    assert len(note) == 1 and "already has one" in note[0]["body"] and "/signup/" not in note[0]["body"]
    assert users("su-taken@x.com") == 1
    ok = c.post("/api/v1/auth/login", json={"email": "su-taken@x.com", "password": PW})
    assert ok.status_code == 200
    assert c.post("/api/v1/auth/login", json={"email": "su-taken@x.com", "password": "another-passphrase-9"}).status_code == 401
    # the new address has no account until its link is opened
    assert users("su-new@x.com") == 0
    assert c.post("/api/v1/auth/login", json={"email": "su-new@x.com", "password": PW}).status_code == 401


def test_link_creates_a_confirmed_account_and_signs_in_once(c):
    d = TestClient(app)
    assert d.post("/api/v1/auth/register", json={"email": "su-link@x.com", "password": PW, "name": "Linda"}).status_code == 202
    tok = signup_link("su-link@x.com")
    r = d.post("/api/v1/auth/register/complete", json={"token": tok})
    assert r.status_code == 201 and r.json()["access_token"] and "httponly" in r.headers["set-cookie"].lower()
    me = d.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + r.json()["access_token"]}).json()
    assert me["email"] == "su-link@x.com" and me["name"] == "Linda" and me["email_verified"] is True
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "su-link@x.com"))
        assert db.scalar(select(func.count()).select_from(Membership).where(Membership.user_id == u.id, Membership.role == "owner")) == 1
    again = TestClient(app).post("/api/v1/auth/register/complete", json={"token": tok})
    assert again.status_code == 400 and users("su-link@x.com") == 1, "single use"
    assert TestClient(app).post("/api/v1/auth/register/complete", json={"token": "n" * 43}).status_code == 400


def test_first_link_wins_and_old_links_die(c):
    for pw in (PW, "second-passphrase-22"):
        TestClient(app).post("/api/v1/auth/register", json={"email": "su-two@x.com", "password": pw})
    links = [m for m in emails_to("su-two@x.com") if "/signup/" in m["body"]]
    assert len(links) == 2
    second = signup_link("su-two@x.com")
    first = links[0]["body"].split("/signup/")[1].split()[0]
    assert TestClient(app).post("/api/v1/auth/register/complete", json={"token": second}).status_code == 201
    assert TestClient(app).post("/api/v1/auth/register/complete", json={"token": first}).status_code == 400
    assert c.post("/api/v1/auth/login", json={"email": "su-two@x.com", "password": "second-passphrase-22"}).status_code == 200


def test_expired_link_and_per_address_limit(c):
    TestClient(app).post("/api/v1/auth/register", json={"email": "su-old@x.com", "password": PW})
    tok = signup_link("su-old@x.com")
    with SessionLocal() as db:
        for s in db.scalars(select(SignupRequest).where(SignupRequest.email == "su-old@x.com")):
            s.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert TestClient(app).post("/api/v1/auth/register/complete", json={"token": tok}).status_code == 400
    assert users("su-old@x.com") == 0
    # a stranger can't flood one inbox, and the limit is the same whether or not the address is taken
    codes = [TestClient(app).post("/api/v1/auth/register", json={"email": "su-flood@x.com", "password": PW}).status_code for _ in range(6)]
    assert codes == [202] * 5 + [429]
    register(TestClient(app), json={"email": "su-flood2@x.com", "password": PW})
    codes = [TestClient(app).post("/api/v1/auth/register", json={"email": "su-flood2@x.com", "password": PW}).status_code for _ in range(5)]
    assert codes == [202] * 4 + [429]
    # a weak password is still refused before anything is sent
    before = len(emails_to("su-weak@x.com"))
    assert TestClient(app).post("/api/v1/auth/register", json={"email": "su-weak@x.com", "password": "password123"}).status_code == 422
    assert len(emails_to("su-weak@x.com")) == before


def test_someone_else_cannot_claim_an_address_first(c):
    """The old flow made the account at once: an attacker could pre-register a victim's email. Now the
    victim's own link is the only way in, and the attacker's pending request is ignored once they finish."""
    TestClient(app).post("/api/v1/auth/register", json={"email": "su-victim@x.com", "password": "attacker-pass-123"})
    victim = register(TestClient(app), json={"email": "su-victim@x.com", "password": PW})
    assert victim.status_code == 201
    assert c.post("/api/v1/auth/login", json={"email": "su-victim@x.com", "password": "attacker-pass-123"}).status_code == 401
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(SignupRequest).where(SignupRequest.email == "su-victim@x.com")) == 0
