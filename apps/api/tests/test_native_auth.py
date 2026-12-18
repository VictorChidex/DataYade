"""Native apps (mobile, desktop) keep the refresh token in the OS keychain: it comes back in the body and is sent in
a header, never as a cookie. Browsers can't opt into that."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import ratelimit
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog

PW = "correct-horse-battery-1"
NATIVE = {"X-DY-Client": "native"}


@pytest.fixture(scope="module", autouse=True)
def _started():
    with TestClient(app):  # runs start-up (migrations) once
        yield


@pytest.fixture(autouse=True)
def _clean():
    ratelimit.reset()
    yield
    ratelimit.reset()


def app_client():
    return TestClient(app)


def test_native_register_returns_refresh_token_and_sets_no_cookie():
    a = app_client()
    r = a.post("/api/v1/auth/register", json={"email": "n1@x.com", "password": PW, "name": "N"}, headers=NATIVE)
    assert r.status_code == 201
    body = r.json()
    assert body["refresh_token"] and body["access_token"]
    assert "set-cookie" not in r.headers
    assert a.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}).status_code == 200


def test_native_refresh_rotates_and_replay_ends_the_session():
    a = app_client()
    rt = a.post("/api/v1/auth/register", json={"email": "n2@x.com", "password": PW}, headers=NATIVE).json()["refresh_token"]
    r = a.post("/api/v1/auth/refresh", headers={**NATIVE, "X-DY-Refresh": rt})
    assert r.status_code == 200 and "set-cookie" not in r.headers
    rt2 = r.json()["refresh_token"]
    assert rt2 and rt2 != rt
    from datetime import timedelta
    from app.models import RefreshToken
    from app.security import hash_secret
    with SessionLocal() as db:  # push the first token's rotation past the grace window, then replay it
        row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_secret(rt)))
        row.rotated_at = row.rotated_at - timedelta(minutes=5)
        db.commit()
    assert a.post("/api/v1/auth/refresh", headers={**NATIVE, "X-DY-Refresh": rt}).status_code == 401
    assert a.post("/api/v1/auth/refresh", headers={**NATIVE, "X-DY-Refresh": rt2}).status_code == 401, "whole family revoked"
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.refresh_reuse"))


def test_native_login_and_logout():
    a = app_client()
    a.post("/api/v1/auth/register", json={"email": "n3@x.com", "password": PW}, headers=NATIVE)
    rt = a.post("/api/v1/auth/login", json={"email": "n3@x.com", "password": PW}, headers=NATIVE).json()["refresh_token"]
    assert a.post("/api/v1/auth/logout", headers={**NATIVE, "X-DY-Refresh": rt}).status_code == 204
    assert a.post("/api/v1/auth/refresh", headers={**NATIVE, "X-DY-Refresh": rt}).status_code == 401


def test_a_browser_cannot_ask_for_the_token_in_the_body():
    b = app_client()
    r = b.post("/api/v1/auth/register", json={"email": "n4@x.com", "password": PW},
               headers={**NATIVE, "Origin": "http://localhost:3000"})
    assert r.status_code == 400
    r = b.post("/api/v1/auth/register", json={"email": "n4@x.com", "password": PW}, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 201 and "refresh_token" not in r.json() and "dy_refresh=" in r.headers["set-cookie"]


def test_the_refresh_header_is_ignored_without_native_mode():
    a = app_client()
    rt = a.post("/api/v1/auth/register", json={"email": "n5@x.com", "password": PW}, headers=NATIVE).json()["refresh_token"]
    assert a.post("/api/v1/auth/refresh", headers={"X-DY-Refresh": rt}).status_code == 401
