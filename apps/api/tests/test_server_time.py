from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app


def test_server_time_is_public_fresh_and_uncached():
    with TestClient(app) as c:
        r = c.get("/api/v1/system/time")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        t = datetime.fromisoformat(r.json()["now"])
        assert t.tzinfo is not None and abs((datetime.now(timezone.utc) - t).total_seconds()) < 5
