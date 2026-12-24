"""The editor's preferences follow the account: saved with PUT /auth/me/editor-prefs, read back from any browser."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/p.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.signup import register

URL = "/api/v1/auth/me/editor-prefs"


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def headers(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_prefs_are_kept_per_account_and_start_empty(c):
    a, b = headers(c, "pa@x.com"), headers(c, "pb@x.com")
    assert c.get(URL, headers=a).json() == {}, "nothing saved yet"
    prefs = {"snap": False, "pps": 120, "captionStyle": "pop", "silenceLeave": 0.4, "artist": "The Show"}
    r = c.put(URL, json=prefs, headers=a)
    assert r.status_code == 200 and r.json() == prefs
    assert c.get(URL, headers=a).json() == prefs, "read back as saved"
    assert c.get(URL, headers=b).json() == {}, "another account doesn't see them"
    assert c.put(URL, json={"snap": True}, headers=a).json() == {"snap": True}, "a save replaces the whole set"
    assert c.get(URL).status_code == 401, "signed-in only"


@pytest.mark.parametrize("bad", [
    [1, 2], "text", {f"k{i}": 1 for i in range(41)}, {"bad name": 1}, {"_x": 1}, {"nested": {"a": 1}},
    {"list": [1]}, {"long": "x" * 201}, {"none": None},
])
def test_prefs_must_be_a_small_flat_object_of_plain_values(c, bad):
    h = headers(c, f"bad{abs(hash(str(bad))) % 10**8}@x.com")
    assert c.put(URL, json=bad, headers=h).status_code == 422
    assert c.get(URL, headers=h).json() == {}, "nothing stored"
