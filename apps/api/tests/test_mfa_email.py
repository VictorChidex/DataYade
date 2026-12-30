import base64
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import mfa, ratelimit
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, EmailToken, LoginThrottle, User
from tests.signup import register

PW = "correct-horse-battery-1"
NEWPW = "another-long-passphrase-7"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def _clean():
    ratelimit.reset()


@pytest.fixture()
def clock(monkeypatch):
    t = [1_900_000_000.0]
    monkeypatch.setattr(mfa, "_now", lambda: t[0])
    return t


def reg(c, email):
    r = register(c, json={"email": email, "password": PW, "name": "Tester"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def code(secret, clock):
    return mfa.code_at(secret, int(clock[0] // 30))


def enroll(c, h, clock, email):
    s = c.post("/api/v1/auth/2fa/setup", json={"password": PW}, headers=h).json()
    r = c.post("/api/v1/auth/2fa/enable", json={"code": code(s["secret"], clock)}, headers=h)
    assert r.status_code == 200, r.text
    clock[0] += 30  # the next step: a used code can't be reused
    return s["secret"], r.json()["recovery_codes"]


def login(c, email, pw=PW):
    return c.post("/api/v1/auth/login", json={"email": email, "password": pw})


def mails(to):
    out = []
    for f in sorted(settings.outbox_dir.glob("*.json")):
        m = json.loads(f.read_text())
        if m["to"] == to:
            out.append(m)
    return out


# ------------------------------------------------------------------ TOTP primitives
def test_totp_matches_rfc6238_vectors():
    secret = base64.b32encode(b"12345678901234567890").decode()
    for t, want in [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"), (1234567890, "89005924"), (2000000000, "69279037")]:
        assert mfa.code_at(secret, t // 30, digits=8) == want
    assert mfa.code_at(secret, 59 // 30) == "287082"


def test_match_window_replay_and_junk():
    s = mfa.new_secret()
    now = 1_900_000_000.0
    st = int(now // 30)
    assert mfa.match(s, mfa.code_at(s, st), 0, now) == st
    assert mfa.match(s, " " + mfa.code_at(s, st)[:3] + " " + mfa.code_at(s, st)[3:], 0, now) == st, "spaces are fine"
    assert mfa.match(s, mfa.code_at(s, st - 1), 0, now) == st - 1 and mfa.match(s, mfa.code_at(s, st + 1), 0, now) == st + 1
    assert mfa.match(s, mfa.code_at(s, st - 2), 0, now) is None and mfa.match(s, mfa.code_at(s, st + 2), 0, now) is None
    assert mfa.match(s, mfa.code_at(s, st), st, now) is None, "replay of the same step"
    assert mfa.match(s, "12345", 0, now) is None and mfa.match(s, "abcdef", 0, now) is None and mfa.match(s, "", 0, now) is None


# ------------------------------------------------------------------ enrolment + login
def test_enrol_login_replay_and_recovery(c, clock):
    h = reg(c, "mfa1@x.com")
    assert c.post("/api/v1/auth/2fa/setup", json={"password": "wrong-password-1"}, headers=h).status_code == 403
    s = c.post("/api/v1/auth/2fa/setup", json={"password": PW}, headers=h).json()
    assert s["uri"].startswith("otpauth://totp/DataYade:mfa1%40x.com?secret=" + s["secret"])
    assert c.get("/api/v1/auth/2fa/status", headers=h).json() == {"enabled": False, "recovery_left": 0}
    assert login(c, "mfa1@x.com").json().get("access_token"), "pending setup does not change sign-in"
    assert c.post("/api/v1/auth/2fa/enable", json={"code": "000000"}, headers=h).status_code == 401
    ok = c.post("/api/v1/auth/2fa/enable", json={"code": code(s["secret"], clock)}, headers=h)
    codes = ok.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10 and re.fullmatch(r"[a-z2-9]{5}-[a-z2-9]{5}", codes[0])
    assert c.get("/api/v1/auth/me", headers=h).json()["two_factor"] is True
    assert c.post("/api/v1/auth/2fa/setup", json={"password": PW}, headers=h).status_code == 409
    clock[0] += 30

    r = login(c, "mfa1@x.com")
    assert r.status_code == 200 and r.json()["mfa_required"] is True and "access_token" not in r.json()
    assert "dy_refresh" not in r.cookies, "no session before the second step"
    tok = r.json()["mfa_token"]
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401, "the 2FA token is not an API token"
    assert c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": "111111"}).status_code == 401
    good = code(s["secret"], clock)
    done = c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": good})
    assert done.status_code == 200 and done.json()["access_token"] and "dy_refresh" in done.cookies
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {done.json()['access_token']}"}).status_code == 200
    again = c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": good})
    assert again.status_code == 401, "the same code can't be used twice"
    # recovery code: works once, then is gone, and the owner is emailed
    rc = c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": codes[0]})
    assert rc.status_code == 200
    assert c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": codes[0].upper()}).status_code == 401
    assert any("recovery code" in m["subject"] for m in mails("mfa1@x.com"))
    assert c.get("/api/v1/auth/2fa/status", headers={"Authorization": f"Bearer {rc.json()['access_token']}"}).json()["recovery_left"] == 9
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "mfa1@x.com"))
        assert u.totp_secret and s["secret"] not in u.totp_secret, "secret is encrypted at rest"
        assert not any(codes[1].replace("-", "") in str(x) for x in u.recovery_hashes), "recovery codes are stored hashed"


def test_wrong_codes_lock_the_second_step(c, clock):
    h = reg(c, "mfa2@x.com")
    secret, _ = enroll(c, h, clock, "mfa2@x.com")
    tok = login(c, "mfa2@x.com").json()["mfa_token"]
    for _ in range(5):
        assert c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": "000000"}).status_code == 401
    ratelimit.reset()
    r = c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": code(secret, clock)})
    assert r.status_code == 429, "locked even for the right code"
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == "mfa2@x.com"))
        th = db.get(LoginThrottle, f"mfa:{uid}")
        th.locked_until = None
        db.commit()
    assert c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": code(secret, clock)}).status_code == 200


def test_mfa_token_expires_and_dies_with_password_change(c, clock):
    h = reg(c, "mfa3@x.com")
    secret, _ = enroll(c, h, clock, "mfa3@x.com")
    tok = login(c, "mfa3@x.com").json()["mfa_token"]
    code_now = code(secret, clock)
    assert c.post("/api/v1/auth/login/2fa", json={"mfa_token": "garbage", "code": code_now}).status_code == 401
    # changing the password (needs a code too) invalidates login attempts already in flight
    assert c.post("/api/v1/auth/change-password", json={"current_password": PW, "new_password": NEWPW}, headers=h).status_code == 403
    r = c.post("/api/v1/auth/change-password", json={"current_password": PW, "new_password": NEWPW, "code": code_now}, headers=h)
    assert r.status_code == 200, r.text
    clock[0] += 30
    assert c.post("/api/v1/auth/login/2fa", json={"mfa_token": tok, "code": code(secret, clock)}).status_code == 401


def test_sensitive_actions_need_a_code_and_disable_works(c, clock):
    h = reg(c, "mfa4@x.com")
    secret, codes = enroll(c, h, clock, "mfa4@x.com")
    body = {"password": PW, "confirm": "mfa4@x.com"}
    assert c.post("/api/v1/account/delete", json=body, headers=h).status_code == 403, "delete needs the code"
    assert c.post("/api/v1/account/email", json={"new_email": "new4@x.com", "password": PW}, headers=h).status_code == 403
    assert c.post("/api/v1/auth/2fa/disable", json={"password": PW}, headers=h).status_code == 403
    assert c.post("/api/v1/auth/2fa/disable", json={"password": PW, "code": "000000"}, headers=h).status_code == 401
    assert c.post("/api/v1/auth/2fa/recovery-codes", json={"password": PW, "code": codes[1]}, headers=h).json()["recovery_codes"], "regenerate"
    assert c.post("/api/v1/auth/2fa/disable", json={"password": PW, "code": codes[2]}, headers=h).status_code == 401, "old codes are dead after regenerating"
    assert c.post("/api/v1/auth/2fa/disable", json={"password": PW, "code": code(secret, clock)}, headers=h).status_code == 204
    assert login(c, "mfa4@x.com").json().get("access_token"), "plain sign-in again"
    assert c.get("/api/v1/auth/me", headers=h).json()["two_factor"] is False
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "mfa4@x.com"))
        assert u.totp_secret is None and u.recovery_hashes == []
        assert {"auth.2fa_enabled", "auth.2fa_disabled"} <= {a.action for a in db.scalars(select(AuditLog).where(AuditLog.actor_id == u.id))}


def test_account_deletion_with_2fa(c, clock):
    h = reg(c, "mfa5@x.com")
    secret, _ = enroll(c, h, clock, "mfa5@x.com")
    r = c.post("/api/v1/account/delete", json={"password": PW, "confirm": "mfa5@x.com", "code": code(secret, clock)}, headers=h)
    assert r.status_code == 204


def test_export_never_contains_2fa_secrets(c, clock):
    import io, zipfile
    h = reg(c, "mfa6@x.com")
    secret, _ = enroll(c, h, clock, "mfa6@x.com")
    raw = zipfile.ZipFile(io.BytesIO(c.get("/api/v1/account/export", headers=h).content)).read("data.json").decode()
    assert "totp_secret" not in raw and "recovery_hashes" not in raw and secret not in raw


# ------------------------------------------------------------------ email change
def link_token(to, path="confirm-email"):
    m = [x for x in mails(to) if f"/{path}/" in x["body"]][-1]
    return re.search(rf"/{path}/([\w-]+)", m["body"]).group(1)


def test_email_change_flow(c):
    h = reg(c, "ec1@x.com")
    other = reg(c, "ec1-taken@x.com")
    assert c.post("/api/v1/account/email", json={"new_email": "ec1new@x.com", "password": "nope-nope-nope1"}, headers=h).status_code == 403
    assert c.post("/api/v1/account/email", json={"new_email": "EC1@x.com", "password": PW}, headers=h).status_code == 422
    assert c.post("/api/v1/account/email", json={"new_email": "not-an-email", "password": PW}, headers=h).status_code == 422
    assert c.post("/api/v1/account/email", json={"new_email": "ec1new@x.com", "password": PW}, headers=h).status_code == 202
    assert c.get("/api/v1/auth/me", headers=h).json()["email"] == "ec1@x.com", "nothing changes until the link is opened"
    old_notice = [m for m in mails("ec1@x.com") if "asked to change" in m["subject"]][-1]
    assert "ec1new" not in old_notice["body"] and "e***@x.com" in old_notice["body"], "old address gets a masked notice"
    tok = link_token("ec1new@x.com")
    # a newer request replaces the older link
    assert c.post("/api/v1/account/email", json={"new_email": "ec1newer@x.com", "password": PW}, headers=h).status_code == 202
    assert c.post("/api/v1/auth/confirm-email-change", json={"token": tok}).status_code == 400, "superseded link is dead"
    tok2 = link_token("ec1newer@x.com")
    assert c.post("/api/v1/auth/confirm-email-change", json={"token": tok2}).status_code == 204
    assert c.post("/api/v1/auth/confirm-email-change", json={"token": tok2}).status_code == 400, "single use"
    assert login(c, "ec1@x.com").status_code == 401, "old address no longer signs in"
    r = login(c, "ec1newer@x.com")
    assert r.status_code == 200 and r.json()["access_token"]
    me = c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert me["email"] == "ec1newer@x.com" and me["email_verified"] is True
    assert any("was changed" in m["subject"] for m in mails("ec1@x.com"))


def test_email_change_signs_out_other_devices(c):
    h = reg(c, "ec2@x.com")
    other_device = TestClient(app)
    with other_device:
        assert other_device.post("/api/v1/auth/login", json={"email": "ec2@x.com", "password": PW}).status_code == 200
        c.post("/api/v1/account/email", json={"new_email": "ec2new@x.com", "password": PW}, headers=h)
        c.post("/api/v1/auth/confirm-email-change", json={"token": link_token("ec2new@x.com")})
        assert other_device.post("/api/v1/auth/refresh").status_code == 401, "other device's session was revoked"


def test_taken_address_looks_identical_and_sends_nothing(c):
    h = reg(c, "ec3@x.com")
    reg(c, "ec3-owner@x.com")
    r1 = c.post("/api/v1/account/email", json={"new_email": "ec3-owner@x.com", "password": PW}, headers=h)
    r2 = c.post("/api/v1/account/email", json={"new_email": "ec3-free@x.com", "password": PW}, headers=h)
    assert r1.status_code == r2.status_code == 202 and r1.json() == r2.json()
    assert mails("ec3-owner@x.com") == [] or all("/confirm-email/" not in m["body"] for m in mails("ec3-owner@x.com"))
    # race: the address gets registered between request and confirmation
    tok = link_token("ec3-free@x.com")
    reg(c, "ec3-free@x.com")
    assert c.post("/api/v1/auth/confirm-email-change", json={"token": tok}).status_code == 409
    assert login(c, "ec3@x.com").status_code == 200


def test_expired_link_and_rate_limit(c):
    h = reg(c, "ec4@x.com")
    c.post("/api/v1/account/email", json={"new_email": "ec4new@x.com", "password": PW}, headers=h)
    tok = link_token("ec4new@x.com")
    from datetime import datetime, timedelta, timezone
    with SessionLocal() as db:
        for t in db.scalars(select(EmailToken).where(EmailToken.purpose == "email_change", EmailToken.data == "ec4new@x.com")):
            t.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert c.post("/api/v1/auth/confirm-email-change", json={"token": tok}).status_code == 400
    codes = [c.post("/api/v1/account/email", json={"new_email": f"ec4-{i}@x.com", "password": PW}, headers=h).status_code for i in range(6)]
    assert codes[-1] == 429


def test_two_step_sign_in_works_right_after_a_password_change(c, clock):
    """SQLite gives the password-change time back without a timezone; read as local time it lay hours in the future on
    a computer west of UTC, so every second-step sign-in said "Sign in again" for hours after a password change."""
    email = "tz-after-change@example.com"
    h = reg(c, email)
    secret, _ = enroll(c, h, clock, email)
    r = c.post("/api/v1/auth/change-password", json={"current_password": PW, "new_password": NEWPW, "code": code(secret, clock)}, headers=h)
    assert r.status_code == 200, r.text
    clock[0] += 30
    first = login(c, email, NEWPW).json()
    assert first.get("mfa_token")
    r = c.post("/api/v1/auth/login/2fa", json={"mfa_token": first["mfa_token"], "code": code(secret, clock)})
    assert r.status_code == 200, r.text
