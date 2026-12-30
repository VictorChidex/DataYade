"""Isolate every test run: nothing may touch the developer's real ./data directory."""
import os
import tempfile

_root = tempfile.mkdtemp(prefix="dy-tests-")
os.environ.setdefault("DY_CACHE_DIR", f"{_root}/cache")
os.environ.setdefault("DY_RENDER_DIR", f"{_root}/renders")
os.environ.setdefault("DY_MEDIA_DIR", f"{_root}/media")
os.environ.setdefault("DY_DATABASE_URL", f"sqlite:///{_root}/test.db")
os.environ.setdefault("DY_LIVEKIT_KEY", "testkey")
os.environ.setdefault("DY_LIVEKIT_SECRET", "test-secret-test-secret-test-secret-0123")
os.environ.setdefault("DY_BROADCAST_CHECK_SECONDS", "0")  # tests call check_all directly; no background timer racing them
# Existing suites create many throwaway accounts from one address and don't verify email;
# the hardening tests switch the real limits/gates back on explicitly.
os.environ.setdefault("DY_REQUIRE_VERIFIED_EMAIL", "false")
os.environ.setdefault("DY_REGISTER_RATE_PER_HOUR", "100000")
os.environ.setdefault("DY_AUTH_RATE_PER_MIN", "100000")
os.environ.setdefault("DY_OUTBOX_DIR", f"{_root}/outbox")
# Tests must not depend on the developer's real .env (environment variables beat the .env file).
os.environ["DY_EGRESS_LAYOUT_URL"] = ""
os.environ["DY_MAIL_BACKEND"] = "console"
os.environ["DY_SMTP_HOST"] = ""   # a real mail server in .env must never receive test emails
os.environ["DY_APP_URL"] = "http://localhost:3000"
os.environ["DY_ENV"] = "dev"
os.environ["DY_FONTS_AUTO_INDEX"] = "false"   # no font list download from the network when the app starts in tests
