import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import ratelimit
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, LoginThrottle, RefreshToken, StreamDestination, User
from tests.signup import register

PW = "correct-horse-battery-1"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    ratelimit.reset()
    # These tests exercise the real defaults the shared conftest relaxes.
    monkeypatch.setattr(settings, "lockout_threshold", 5)
    monkeypatch.setattr(settings, "refresh_grace_seconds", 10)
    yield
    ratelimit.reset()


def device():
    return TestClient(app)  # its own cookie jar = another browser


def reg(cl, email, pw=PW, name="Tester"):
    r = register(cl, json={"email": email, "password": pw, "name": name})
    return r


def unverify(email):
    """Accounts made before sign-up links (and some edge cases) have an unconfirmed email: recreate that state."""
    from app.models import User
    with SessionLocal() as db:
        db.scalar(select(User).where(User.email == email)).email_verified_at = None
        db.commit()


def auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def mails(to):
    out = []
    for f in sorted(settings.outbox_dir.glob("*.json")):
        d = json.loads(f.read_text())
        if d["to"] == to.lower():
            out.append(d)
    return out


def link_token(to, kind):
    body = mails(to)[-1]["body"]
    return re.search(rf"/{kind}/([A-Za-z0-9_\-]+)", body).group(1)


# ---------------- sessions ----------------
def test_register_sets_httponly_refresh_cookie_and_never_returns_it(c):
    d = device()
    r = reg(d, "s1@x.com")
    assert r.status_code == 201 and set(r.json()) == {"access_token", "token_type"}
    sc = r.headers["set-cookie"].lower()
    assert "dy_refresh=" in sc and "httponly" in sc and "samesite=lax" in sc and "path=/api/v1/auth" in sc
    assert d.get("/api/v1/auth/me", headers=auth(r.json()["access_token"])).status_code == 200


def test_refresh_rotates_and_issues_working_access_token(c):
    d = device()
    reg(d, "s2@x.com")
    first = d.cookies.get("dy_refresh")
    r = d.post("/api/v1/auth/refresh")
    assert r.status_code == 200
    assert d.cookies.get("dy_refresh") != first, "refresh token must rotate on every use"
    assert d.get("/api/v1/auth/me", headers=auth(r.json()["access_token"])).json()["email"] == "s2@x.com"


def test_replaying_an_old_refresh_token_kills_the_whole_session(c, monkeypatch):
    monkeypatch.setattr(settings, "refresh_grace_seconds", 0)
    d = device()
    reg(d, "s3@x.com")
    stolen = d.cookies.get("dy_refresh")
    assert d.post("/api/v1/auth/refresh").status_code == 200  # legit client rotates
    thief = device()
    thief.cookies.set("dy_refresh", stolen, path="/api/v1/auth")
    import time; time.sleep(0.05)
    assert thief.post("/api/v1/auth/refresh").status_code == 401
    assert d.post("/api/v1/auth/refresh").status_code == 401, "legit session is revoked too (theft assumed)"
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.refresh_reuse"))


def test_two_tabs_refreshing_at_once_is_not_treated_as_theft(c):
    d = device()
    reg(d, "s4@x.com")
    old = d.cookies.get("dy_refresh")
    assert d.post("/api/v1/auth/refresh").status_code == 200
    tab2 = device()
    tab2.cookies.set("dy_refresh", old, path="/api/v1/auth")
    assert tab2.post("/api/v1/auth/refresh").status_code == 200, "inside the grace window"
    assert d.post("/api/v1/auth/refresh").status_code == 200, "original session still alive"


def test_refresh_requires_cookie_and_trusted_origin(c):
    assert device().post("/api/v1/auth/refresh").status_code == 401
    d = device()
    reg(d, "s5@x.com")
    assert d.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.example"}).status_code == 403
    assert d.post("/api/v1/auth/refresh", headers={"Origin": "http://localhost:3000"}).status_code == 200


def test_logout_and_logout_all(c):
    a, b = device(), device()
    reg(a, "s6@x.com")
    tok = b.post("/api/v1/auth/login", json={"email": "s6@x.com", "password": PW}).json()["access_token"]
    assert a.post("/api/v1/auth/logout").status_code == 204
    assert a.post("/api/v1/auth/refresh").status_code == 401
    assert b.post("/api/v1/auth/refresh").status_code == 200, "other device unaffected by single logout"
    assert len(b.get("/api/v1/auth/sessions", headers=auth(tok)).json()) == 1
    assert b.post("/api/v1/auth/logout-all", headers=auth(tok)).status_code == 204
    assert b.post("/api/v1/auth/refresh").status_code == 401


def test_expired_and_overlong_sessions_are_refused(c, monkeypatch):
    d = device()
    reg(d, "s7@x.com")
    with SessionLocal() as db:
        row = db.scalar(select(RefreshToken).join(User, User.id == RefreshToken.user_id).where(User.email == "s7@x.com"))
        row.family_started_at = datetime.now(timezone.utc) - timedelta(days=settings.session_max_days + 1)
        db.commit()
    assert d.post("/api/v1/auth/refresh").status_code == 401, "absolute session cap"


def test_refresh_tokens_are_stored_hashed(c):
    d = device()
    reg(d, "s8@x.com")
    raw = d.cookies.get("dy_refresh")
    with SessionLocal() as db:
        assert raw not in str([r.__dict__ for r in db.scalars(select(RefreshToken))])


# ---------------- lockout / rate limits ----------------
def test_lockout_after_repeated_failures_applies_to_unknown_emails_identically(c):
    reg(device(), "l1@x.com")
    for email in ("l1@x.com", "ghost@x.com"):
        d = device()
        for _ in range(5):
            assert d.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password-1"}).status_code == 401
        r = d.post("/api/v1/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 429 and "Retry-After" in r.headers, email  # even the right password is refused while locked
        ratelimit.reset()
    # unlock by time passing, then success clears the counter
    with SessionLocal() as db:
        for t in db.scalars(select(LoginThrottle)):
            t.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    d = device()
    assert d.post("/api/v1/auth/login", json={"email": "l1@x.com", "password": PW}).status_code == 200
    import hashlib
    with SessionLocal() as db:
        assert db.get(LoginThrottle, hashlib.sha256(b"l1@x.com").hexdigest()) is None, "success clears the counter"


def test_ip_rate_limits_on_login_and_register(c, monkeypatch):
    monkeypatch.setattr(settings, "auth_rate_per_min", 3)
    codes = [device().post("/api/v1/auth/login", json={"email": f"nobody{i}@x.com", "password": "x" * 12}).status_code for i in range(5)]
    assert codes == [401, 401, 401, 429, 429]
    ratelimit.reset()
    monkeypatch.setattr(settings, "register_rate_per_hour", 2)
    codes = [reg(device(), f"rl{i}@x.com").status_code for i in range(4)]
    assert codes == [201, 201, 429, 429]


def test_password_policy(c):
    assert reg(device(), "p1@x.com", pw="password1234").status_code == 422
    assert reg(device(), "alexander@x.com", pw="alexander-is-cool-1").status_code == 422
    assert reg(device(), "p3@x.com", pw="aaaaaaaaaaaa").status_code == 422
    assert reg(device(), "p4@x.com", pw="short").status_code == 422
    assert reg(device(), "p5@x.com", pw="a-genuinely-fine-passphrase").status_code == 201


# ---------------- email verification ----------------
def test_email_verification_flow_and_gating(c, monkeypatch):
    monkeypatch.setattr(settings, "require_verified_email", True)
    d = device()
    tok = reg(d, "v1@x.com").json()["access_token"]
    assert d.get("/api/v1/auth/me", headers=auth(tok)).json()["email_verified"] is True, "the sign-up link proves the address"
    unverify("v1@x.com")
    me = d.get("/api/v1/auth/me", headers=auth(tok)).json()
    assert me["email_verified"] is False
    ws = d.get("/api/v1/workspaces", headers=auth(tok)).json()[0]["id"]
    dest = lambda: d.post(f"/api/v1/workspaces/{ws}/destinations", headers=auth(tok),
                          json={"name": "x", "platform": "youtube", "stream_key": "abcd1234"})
    assert dest().status_code == 403 and "verify" in dest().json()["detail"].lower()
    assert d.post("/api/v1/auth/resend-verification", headers=auth(tok)).status_code == 202
    raw = link_token("v1@x.com", "verify-email")
    assert d.post("/api/v1/auth/verify-email", json={"token": raw}).status_code == 204
    assert d.post("/api/v1/auth/verify-email", json={"token": raw}).status_code == 400, "single use"
    assert d.get("/api/v1/auth/me", headers=auth(tok)).json()["email_verified"] is True
    assert dest().status_code == 201
    assert d.post("/api/v1/auth/verify-email", json={"token": "n" * 43}).status_code == 400


def test_verification_token_expires_and_resend_is_limited(c):
    d = device()
    tok = reg(d, "v2@x.com").json()["access_token"]
    unverify("v2@x.com")
    assert d.post("/api/v1/auth/resend-verification", headers=auth(tok)).status_code == 202
    raw = link_token("v2@x.com", "verify-email")
    from app.models import EmailToken
    with SessionLocal() as db:
        for t in db.scalars(select(EmailToken)):
            t.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert d.post("/api/v1/auth/verify-email", json={"token": raw}).status_code == 400
    codes = [d.post("/api/v1/auth/resend-verification", headers=auth(tok)).status_code for _ in range(3)]
    assert codes == [202, 202, 429]


# ---------------- password reset / change ----------------
def test_forgot_password_does_not_reveal_accounts(c):
    reg(device(), "f1@x.com")
    a = device().post("/api/v1/auth/forgot-password", json={"email": "f1@x.com"})
    b = device().post("/api/v1/auth/forgot-password", json={"email": "nobody-here@x.com"})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()
    assert mails("nobody-here@x.com") == [] and any("Reset" in m["subject"] for m in mails("f1@x.com"))


def test_reset_password_flow_revokes_everything(c):
    d = device()
    tok = reg(d, "r1@x.com").json()["access_token"]
    device().post("/api/v1/auth/forgot-password", json={"email": "r1@x.com"})
    raw = link_token("r1@x.com", "reset-password")
    assert d.post("/api/v1/auth/reset-password", json={"token": raw, "password": "password1234"}).status_code == 422
    new = "a-brand-new-passphrase-9"
    assert d.post("/api/v1/auth/reset-password", json={"token": raw, "password": new}).status_code == 204
    assert d.post("/api/v1/auth/reset-password", json={"token": raw, "password": new + "x"}).status_code == 400, "single use"
    assert d.get("/api/v1/auth/me", headers=auth(tok)).status_code == 401, "old access token dies at once"
    assert d.post("/api/v1/auth/refresh").status_code == 401, "old sessions die"
    other = device()
    assert other.post("/api/v1/auth/login", json={"email": "r1@x.com", "password": PW}).status_code == 401
    assert other.post("/api/v1/auth/login", json={"email": "r1@x.com", "password": new}).status_code == 200


def test_a_verify_token_cannot_reset_a_password_and_vice_versa(c):
    d = device()
    tok = reg(d, "r2@x.com").json()["access_token"]
    s = link_token("r2@x.com", "signup")
    unverify("r2@x.com")
    d.post("/api/v1/auth/resend-verification", headers=auth(tok))
    v = link_token("r2@x.com", "verify-email")
    assert device().post("/api/v1/auth/reset-password", json={"token": s, "password": "another-long-passphrase-1"}).status_code == 400, "a sign-up link is not a reset link"
    assert device().post("/api/v1/auth/reset-password", json={"token": v, "password": "another-long-passphrase-1"}).status_code == 400
    device().post("/api/v1/auth/forgot-password", json={"email": "r2@x.com"})
    r = link_token("r2@x.com", "reset-password")
    assert device().post("/api/v1/auth/verify-email", json={"token": r}).status_code == 400


def test_change_password(c):
    a, b = device(), device()
    tok_a = reg(a, "c1@x.com").json()["access_token"]
    b.post("/api/v1/auth/login", json={"email": "c1@x.com", "password": PW})
    assert a.post("/api/v1/auth/change-password", headers=auth(tok_a), json={"current_password": "nope", "new_password": "x" * 14}).status_code == 403
    r = a.post("/api/v1/auth/change-password", headers=auth(tok_a), json={"current_password": PW, "new_password": "fresh-passphrase-numero-2"})
    assert r.status_code == 200
    assert a.get("/api/v1/auth/me", headers=auth(tok_a)).status_code == 401
    assert a.get("/api/v1/auth/me", headers=auth(r.json()["access_token"])).status_code == 200, "this device stays signed in"
    assert b.post("/api/v1/auth/refresh").status_code == 401, "other devices are signed out"


def test_security_headers_and_cors_credentials(c):
    r = c.get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY" and r.headers["referrer-policy"] == "no-referrer"
    assert c.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "x"}).headers["cache-control"] == "no-store"
    pre = c.options("/api/v1/auth/refresh", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert pre.headers.get("access-control-allow-credentials") == "true"
    bad = c.options("/api/v1/auth/refresh", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers
