import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.media import clean_tags
from tests.signup import register

PW = "correct-horse-1"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def reg(c, email):
    r = register(c, json={"email": email, "password": PW})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    return h, c.get("/api/v1/workspaces", headers=h).json()[0]["id"]


def upload(c, h, w, name="logo.png"):
    r = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (name, PNG, "image/png")}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_clean_tags_normalises_and_rejects():
    assert clean_tags(["  B-Roll ", "b-roll", "Intro   Shot", "", "café_1"]) == ["b-roll", "intro shot", "café_1"]
    for bad in (["a" * 33], ["-leading"], ["semi;colon"], ["<script>"], [f"t{i}" for i in range(21)]):
        with pytest.raises(ValueError):
            clean_tags(bad)


def test_tags_are_saved_listed_and_replaced(c):
    h, w = reg(c, "tags1@x.com")
    a = upload(c, h, w)
    assert a["tags"] == [], "new files have no tags"
    r = c.put(f"/api/v1/workspaces/{w}/assets/{a['id']}/tags", json={"tags": ["Logo", "Brand Kit", "logo"]}, headers=h)
    assert r.status_code == 200 and r.json()["tags"] == ["logo", "brand kit"]
    listed = c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()
    assert listed[0]["tags"] == ["logo", "brand kit"]
    assert c.put(f"/api/v1/workspaces/{w}/assets/{a['id']}/tags", json={"tags": []}, headers=h).json()["tags"] == [], "an empty list clears them"
    assert c.put(f"/api/v1/workspaces/{w}/assets/{a['id']}/tags", json={"tags": ["bad;tag"]}, headers=h).status_code == 422
    assert c.put(f"/api/v1/workspaces/{w}/assets/{a['id']}/tags", json={"tags": "logo"}, headers=h).status_code == 422, "must be a list"


def test_tags_need_editor_rights_and_stay_in_the_workspace(c):
    h1, w1 = reg(c, "tags2@x.com")
    h2, w2 = reg(c, "tags3@x.com")
    a = upload(c, h1, w1, "own.png")
    assert c.put(f"/api/v1/workspaces/{w1}/assets/{a['id']}/tags", json={"tags": ["x"]}, headers=h2).status_code in (403, 404)
    assert c.put(f"/api/v1/workspaces/{w2}/assets/{a['id']}/tags", json={"tags": ["x"]}, headers=h2).status_code == 404
    assert c.put(f"/api/v1/workspaces/{w1}/assets/nope/tags", json={"tags": ["x"]}, headers=h1).status_code == 404


def test_rename_merge_and_remove_a_tag_everywhere(c):
    h, w = reg(c, "tags4@x.com")
    a = upload(c, h, w, "a.png")["id"]
    png2 = PNG + b"\0"  # different bytes so it is not a duplicate
    b = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": ("b.png", png2, "image/png")}, headers=h).json()["id"]
    put = lambda i, t: c.put(f"/api/v1/workspaces/{w}/assets/{i}/tags", json={"tags": t}, headers=h)  # noqa: E731
    put(a, ["b-roll", "city", "broll"]); put(b, ["city", "b-roll"])
    ren = lambda old, new="": c.post(f"/api/v1/workspaces/{w}/assets/tags/rename", json={"old": old, "new": new}, headers=h)  # noqa: E731
    tags = lambda: {x["filename"]: x["tags"] for x in c.get(f"/api/v1/workspaces/{w}/assets", headers=h).json()}  # noqa: E731
    r = ren(" B-Roll ", "BRoll")
    assert r.status_code == 200 and r.json() == {"files": 2, "tag": "broll"}
    assert tags() == {"a.png": ["broll", "city"], "b.png": ["city", "broll"]}, "merged into the existing tag, order kept, no duplicates"
    assert ren("city").json() == {"files": 2, "tag": None}
    assert tags() == {"a.png": ["broll"], "b.png": ["broll"]}
    assert ren("nothing", "x").json()["files"] == 0
    assert ren("broll", "bad;tag").status_code == 422
    assert ren("", "x").status_code == 422
    h2, _ = reg(c, "tags5@x.com")
    assert c.post(f"/api/v1/workspaces/{w}/assets/tags/rename", json={"old": "broll"}, headers=h2).status_code in (403, 404)
    assert tags() == {"a.png": ["broll"], "b.png": ["broll"]}, "a stranger changed nothing"
