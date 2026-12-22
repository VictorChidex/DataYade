import io
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import livekit
from app.db import SessionLocal
from app.main import app
from app.models import Membership
from tests.signup import register

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201a5f645400000000049454e44ae426082")


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def pushed(monkeypatch):
    calls = []
    monkeypatch.setattr(livekit, "update_room_metadata", lambda room, md: calls.append((room, json.loads(md))) or True)
    return calls


def setup(c, email):
    r = register(c, json={"email": email, "password": "correct-horse-battery-1", "name": "Host"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
    s = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "S"}, headers=h).json()
    return h, w, s, f"/api/v1/workspaces/{w}/studios/{s['id']}"


def upload(c, h, w, name, data, mime):
    r = c.post(f"/api/v1/workspaces/{w}/assets", headers=h, files={"file": (name, io.BytesIO(data), mime)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_default_stage_and_update_pushes_to_room(c, pushed):
    h, w, s, base = setup(c, "st1@x.com")
    g = c.get(base + "/stage", headers=h).json()
    assert g["state"]["layout"] == "grid" and g["scenes"] == []
    r = c.put(base + "/stage", headers=h, json={"layout": "speaker", "focus": "host-1", "offstage": ["guest-9"],
                                                "lower_third": {"visible": True, "title": "Ana López", "subtitle": "Guest"}})
    assert r.status_code == 200 and r.json()["synced"] is True
    room, state = pushed[-1]
    assert room == s["room_name"] and state["layout"] == "speaker" and state["offstage"] == ["guest-9"] and state["lower_third"]["title"] == "Ana López"
    assert c.get(base + "/stage", headers=h).json()["state"]["focus"] == "host-1", "persisted"


def test_validation_rejects_bad_input(c, pushed):
    h, w, s, base = setup(c, "st2@x.com")
    for bad in ({"layout": "carousel"}, {"background": "red"}, {"background": "#12345"}, {"lower_third": {"color": "url(x)"}},
                {"logo": {"size": 99}}, {"logo": {"pos": "center"}}, {"banner": {"text": "x" * 201}}, {"offstage": ["a"] * 51},
                {"lower_third": {"title": "x" * 81}}):
        assert c.put(base + "/stage", headers=h, json=bad).status_code == 422, bad
    assert pushed == []


def test_logo_must_be_an_image_from_this_workspace(c, pushed):
    h, w, s, base = setup(c, "st3@x.com")
    img = upload(c, h, w, "logo.png", PNG, "image/png")
    ok = c.put(base + "/stage", headers=h, json={"logo": {"asset_id": img, "pos": "bl", "size": 15}}).json()["state"]["logo"]
    assert ok["url"].startswith(f"/overlay/{img}/") and ok["pos"] == "bl"
    assert c.put(base + "/stage", headers=h, json={"logo": {"asset_id": "nope"}}).status_code == 422
    h2, w2, s2, base2 = setup(c, "st3b@x.com")
    other = upload(c, h2, w2, "theirs.png", PNG + b"\x00", "image/png")
    assert c.put(base + "/stage", headers=h, json={"logo": {"asset_id": other}}).status_code == 422, "another tenant's image"
    # a client-supplied url is never trusted
    forged = c.put(base + "/stage", headers=h, json={"logo": {"asset_id": img, "url": "http://evil.example/x.png"}}).json()["state"]["logo"]
    assert forged["url"].startswith("/overlay/") and "evil" not in forged["url"]
    c.put(base + "/stage", headers=h, json={"logo": {"asset_id": None, "url": "http://evil.example/x.png"}})
    assert c.get(base + "/stage", headers=h).json()["state"]["logo"]["url"] is None


def test_overlay_capability_url(c, pushed):
    h, w, s, base = setup(c, "st4@x.com")
    img = upload(c, h, w, "l.png", PNG, "image/png")
    url = c.put(base + "/stage", headers=h, json={"logo": {"asset_id": img}}).json()["state"]["logo"]["url"]
    anon = TestClient(app)
    r = anon.get("/api/v1" + url)
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff"
    assert anon.get(f"/api/v1/overlay/{img}/{'0' * 32}").status_code == 404, "wrong signature"
    assert anon.get(f"/api/v1/overlay/{img}/").status_code in (404, 405)


def test_non_image_assets_are_never_served_as_overlays(c, pushed):
    from app.stage import sign
    h, w, s, base = setup(c, "st5@x.com")
    with SessionLocal() as db:
        from app.models import Asset
        a = Asset(workspace_id=w, uploader_id="u", filename="x.mp4", media_type="video", mime="video/mp4", size=1, sha256="a" * 64, storage_key="a" * 32)
        svg = Asset(workspace_id=w, uploader_id="u", filename="x.svg", media_type="image", mime="image/svg+xml", size=1, sha256="b" * 64, storage_key="b" * 32)
        db.add_all([a, svg]); db.commit(); ids = (a.id, svg.id)
    for i in ids:
        assert TestClient(app).get(f"/api/v1/overlay/{i}/{sign(i)}").status_code == 404
        assert c.put(base + "/stage", headers=h, json={"logo": {"asset_id": i}}).status_code == 422


def test_scenes_save_apply_delete_and_keep_backstage_live(c, pushed):
    h, w, s, base = setup(c, "st6@x.com")
    c.put(base + "/stage", headers=h, json={"layout": "side", "background": "#112233", "offstage": ["g1"],
                                            "lower_third": {"visible": True, "title": "T"}, "banner": {"visible": True, "text": "B"}})
    sc = c.post(base + "/scenes", headers=h, json={"name": "  Interview  "}).json()["scenes"][0]
    assert sc["name"] == "Interview" and sc["state"]["offstage"] == [] and sc["state"]["lower_third"]["visible"] is False and sc["state"]["banner"]["visible"] is False
    c.put(base + "/stage", headers=h, json={"layout": "grid", "offstage": ["g2"]})
    r = c.post(base + f"/scenes/{sc['id']}/apply", headers=h).json()
    assert r["state"]["layout"] == "side" and r["state"]["background"] == "#112233"
    assert r["state"]["offstage"] == ["g2"], "who is backstage right now survives a scene change"
    assert pushed[-1][1]["layout"] == "side"
    assert len(c.post(base + "/scenes", headers=h, json={"name": "interview"}).json()["scenes"]) == 1, "same name replaces"
    sid = c.get(base + "/stage", headers=h).json()["scenes"][0]["id"]
    assert c.delete(base + f"/scenes/{sid}", headers=h).status_code == 204
    assert c.delete(base + f"/scenes/{sid}", headers=h).status_code == 404
    assert c.post(base + f"/scenes/{sid}/apply", headers=h).status_code == 404


def test_scene_limit_and_deleted_logo_is_dropped_on_apply(c, pushed):
    h, w, s, base = setup(c, "st7@x.com")
    img = upload(c, h, w, "l.png", PNG, "image/png")
    c.put(base + "/stage", headers=h, json={"logo": {"asset_id": img}})
    sid = c.post(base + "/scenes", headers=h, json={"name": "withlogo"}).json()["scenes"][0]["id"]
    assert c.delete(f"/api/v1/workspaces/{w}/assets/{img}", headers=h).status_code in (200, 204)
    st = c.post(base + f"/scenes/{sid}/apply", headers=h).json()["state"]
    assert st["logo"]["asset_id"] is None and st["logo"]["visible"] is False
    for i in range(11):
        assert c.post(base + "/scenes", headers=h, json={"name": f"s{i}"}).status_code == 201
    assert c.post(base + "/scenes", headers=h, json={"name": "one too many"}).status_code == 409


def test_permissions_and_isolation(c, pushed):
    h, w, s, base = setup(c, "st8@x.com")
    h2, *_ = setup(c, "st8-out@x.com")
    for method, path, kw in (("get", "/stage", {}), ("put", "/stage", {"json": {}}), ("post", "/stage/sync", {}), ("post", "/scenes", {"json": {"name": "x"}})):
        assert getattr(c, method)(base + path, headers=h2, **kw).status_code == 404
        assert getattr(c, method)(base + path, **kw).status_code == 401
    with SessionLocal() as db:
        m = db.scalar(select(Membership).where(Membership.workspace_id == w)); m.role = "viewer"; db.commit()
    assert c.put(base + "/stage", headers=h, json={}).status_code == 403
    assert pushed == []


def test_live_server_down_still_saves(c, monkeypatch):
    h, w, s, base = setup(c, "st9@x.com")
    def boom(room, md): raise RuntimeError("down")
    monkeypatch.setattr(livekit, "update_room_metadata", boom)
    r = c.put(base + "/stage", headers=h, json={"layout": "solo"})
    assert r.status_code == 200 and r.json()["synced"] is False
    assert c.get(base + "/stage", headers=h).json()["state"]["layout"] == "solo"


def test_custom_layout_page_is_used_when_configured(c, monkeypatch):
    from app.config import settings
    from app.routers import broadcast as bc
    h, w, s, base = setup(c, "st10@x.com")
    seen = {}
    monkeypatch.setattr(settings, "egress_layout_url", "http://web.test/egress-layout")
    monkeypatch.setattr(livekit, "update_room_metadata", lambda r, m: True)
    monkeypatch.setattr(livekit, "start_stream", lambda room, urls, layout, preset, custom_base_url="": seen.update(layout=layout, base=custom_base_url) or {"egress_id": "EG_x"})
    d = c.post(f"/api/v1/workspaces/{w}/destinations", headers=h, json={"name": "t", "platform": "youtube", "stream_key": "abcd1234"}).json()
    assert c.post(base + "/broadcast/start", headers=h, json={"destination_ids": [d["id"]]}).status_code == 201
    assert seen == {"layout": "scene", "base": "http://web.test/egress-layout"}


def test_rename_duplicate_and_reorder_scenes(c, pushed):
    from app.routers.stage import copy_name
    h, w, s, base = setup(c, "st-manage@x.com")
    for name, layout in (("Intro", "solo"), ("Talk", "side"), ("Outro", "grid")):
        c.put(base + "/stage", headers=h, json={"layout": layout})
        c.post(base + "/scenes", headers=h, json={"name": name})
    ids = {x["name"]: x["id"] for x in c.get(base + "/stage", headers=h).json()["scenes"]}
    # rename (spaces tidied), but never onto another scene's name
    r = c.patch(base + f"/scenes/{ids['Talk']}", headers=h, json={"name": "  Interview "})
    assert [x["name"] for x in r.json()["scenes"]] == ["Intro", "Interview", "Outro"]
    assert c.patch(base + f"/scenes/{ids['Talk']}", headers=h, json={"name": "intro"}).status_code == 409
    assert c.patch(base + f"/scenes/{ids['Talk']}", headers=h, json={"name": "INTERVIEW"}).status_code == 200, "changing case of its own name"
    assert c.patch(base + "/scenes/nope", headers=h, json={"name": "X"}).status_code == 404
    # duplicate lands right after the original, with its own id and a free name
    r = c.post(base + f"/scenes/{ids['Intro']}/duplicate", headers=h)
    sc = r.json()["scenes"]
    assert r.status_code == 201 and [x["name"] for x in sc] == ["Intro", "Intro copy", "INTERVIEW", "Outro"]
    assert sc[1]["id"] != ids["Intro"] and sc[1]["state"]["layout"] == "solo"
    assert c.post(base + f"/scenes/{ids['Intro']}/duplicate", headers=h).json()["scenes"][1]["name"] == "Intro copy 2"
    # reorder: every scene exactly once
    cur = [x["id"] for x in c.get(base + "/stage", headers=h).json()["scenes"]]
    r = c.put(base + "/scenes/order", headers=h, json={"ids": list(reversed(cur))})
    assert [x["id"] for x in r.json()["scenes"]] == list(reversed(cur))
    assert c.put(base + "/scenes/order", headers=h, json={"ids": cur[:-1]}).status_code == 409
    assert c.put(base + "/scenes/order", headers=h, json={"ids": cur[:-1] + ["zzz"]}).status_code == 409
    # saving under an existing name updates it in place (keeps its position and id)
    c.put(base + "/stage", headers=h, json={"layout": "grid"})
    before = c.get(base + "/stage", headers=h).json()["scenes"]
    after = c.post(base + "/scenes", headers=h, json={"name": "intro"}).json()["scenes"]
    k = next(i for i, x in enumerate(before) if x["name"] == "Intro")
    assert after[k]["id"] == before[k]["id"] and after[k]["state"]["layout"] == "grid" and len(after) == len(before)
    # outsiders can't
    other, _, _, _ = setup(c, "st-manage2@x.com")
    assert c.put(base + "/scenes/order", headers=other, json={"ids": cur}).status_code == 404
    assert copy_name("x" * 40, []) == "x" * 35 + " copy" and len(copy_name("x" * 40, ["x" * 35 + " copy"])) <= 40


def test_duplicate_respects_the_scene_limit(c, pushed):
    from app.routers.stage import MAX_SCENES
    h, w, s, base = setup(c, "st-limit2@x.com")
    for i in range(MAX_SCENES):
        c.post(base + "/scenes", headers=h, json={"name": f"S{i}"})
    sid = c.get(base + "/stage", headers=h).json()["scenes"][0]["id"]
    assert c.post(base + f"/scenes/{sid}/duplicate", headers=h).status_code == 409
    assert c.post(base + "/scenes", headers=h, json={"name": "s0"}).status_code == 201, "updating an existing scene at the limit is fine"


def test_background_image_overlay_and_countdown(c, pushed):
    h, w, s, base = setup(c, "st-media@x.com")
    img = upload(c, h, w, "bg.png", PNG, "image/png")
    st = c.put(base + "/stage", headers=h, json={"bg_image": {"asset_id": img}, "overlay": {"asset_id": img, "url": "http://evil.example/x.png"},
                                                  "countdown": {"visible": True, "title": "Back in", "ends_at": "2030-01-01T12:00:00Z"}}).json()["state"]
    assert st["bg_image"]["url"].startswith(f"/overlay/{img}/") and st["overlay"]["url"].startswith(f"/overlay/{img}/"), "server-signed, input url ignored"
    assert st["countdown"] == {"visible": True, "title": "Back in", "ends_at": "2030-01-01T12:00:00Z"}
    assert pushed[-1][1]["countdown"]["ends_at"] == "2030-01-01T12:00:00Z", "pushed to the stream page as JSON"
    for bad in ({"bg_image": {"asset_id": "nope"}}, {"overlay": {"asset_id": "nope"}}, {"countdown": {"title": "x" * 61}}, {"countdown": {"ends_at": "soon"}}):
        assert c.put(base + "/stage", headers=h, json=bad).status_code == 422, bad
    _, w2, _, _ = setup(c, "st-media2@x.com")
    # a saved scene keeps the pictures but not a running countdown; applying a scene keeps the running countdown
    sc = c.post(base + "/scenes", headers=h, json={"name": "Branded"}).json()["scenes"][0]
    assert sc["state"]["countdown"]["visible"] is False and sc["state"]["bg_image"]["asset_id"] == img
    r = c.post(base + f"/scenes/{sc['id']}/apply", headers=h).json()["state"]
    assert r["countdown"]["visible"] is True and r["countdown"]["title"] == "Back in"
    # an image deleted later is dropped quietly when a scene is applied
    c.delete(f"/api/v1/workspaces/{w}/assets/{img}", headers=h)
    r = c.post(base + f"/scenes/{sc['id']}/apply", headers=h).json()["state"]
    assert r["bg_image"]["asset_id"] is None and r["bg_image"]["url"] is None and r["overlay"]["visible"] is False


def test_brand_kits_save_and_apply_across_studios(c, pushed):
    h, w, s, base = setup(c, "st-kit@x.com")
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Second"}, headers=h).json()
    base2 = f"/api/v1/workspaces/{w}/studios/{s2['id']}"
    img = upload(c, h, w, "brand.png", PNG, "image/png")
    c.put(base + "/stage", headers=h, json={"layout": "side", "background": "#123456", "logo": {"asset_id": img, "pos": "bl", "size": 20},
                                            "lower_third": {"visible": True, "title": "Ada", "color": "#00aa00"}, "banner": {"text": "Hi", "color": "#222222"},
                                            "bg_image": {"asset_id": img}, "countdown": {"visible": True}})
    kits = c.post(base + "/brand-kits", headers=h, json={"name": " Company "}).json()
    look = kits[0]["look"]
    assert kits[0]["name"] == "Company" and look["background"] == "#123456" and look["logo"]["asset_id"] == img and look["logo"]["url"] is None
    assert look["lower_third"] == {"color": "#00aa00"} and "layout" not in look and "countdown" not in look and "offstage" not in look
    # the second studio keeps its own layout, texts and what is showing; only the branding changes
    c.put(base2 + "/stage", headers=h, json={"layout": "solo", "lower_third": {"visible": True, "title": "Bo"}})
    r = c.post(base2 + f"/brand-kits/{kits[0]['id']}/apply", headers=h).json()["state"]
    assert r["layout"] == "solo" and r["lower_third"]["title"] == "Bo" and r["lower_third"]["visible"] is True
    assert r["background"] == "#123456" and r["lower_third"]["color"] == "#00aa00" and r["banner"]["color"] == "#222222"
    assert r["logo"]["pos"] == "bl" and r["logo"]["url"].startswith(f"/overlay/{img}/") and r["bg_image"]["url"]
    assert pushed[-1][1]["background"] == "#123456"
    # same name updates in place; list is shared by every studio in the workspace
    c.put(base + "/stage", headers=h, json={"background": "#654321"})
    assert len(c.post(base + "/brand-kits", headers=h, json={"name": "company"}).json()) == 1
    assert c.get(base2 + "/brand-kits", headers=h).json()[0]["look"]["background"] == "#654321"
    # a deleted image is dropped quietly when applying
    c.delete(f"/api/v1/workspaces/{w}/assets/{img}", headers=h)
    r = c.post(base2 + f"/brand-kits/{kits[0]['id']}/apply", headers=h).json()["state"]
    assert r["logo"]["asset_id"] is None and r["bg_image"]["url"] is None
    # outsiders can't see, save or apply; deleting works once
    other, _, _, _ = setup(c, "st-kit2@x.com")
    assert c.get(base + "/brand-kits", headers=other).status_code == 404
    assert c.post(base + "/brand-kits", headers=other, json={"name": "x"}).status_code == 404
    assert c.post(base2 + f"/brand-kits/{kits[0]['id']}/apply", headers=other).status_code == 404
    assert c.delete(base + f"/brand-kits/{kits[0]['id']}", headers=h).status_code == 204
    assert c.delete(base + f"/brand-kits/{kits[0]['id']}", headers=h).status_code == 404
    assert c.post(base + "/brand-kits/nope/apply", headers=h).status_code == 404


def test_cohosts_can_apply_but_not_save_brand_kits(c, pushed):
    from tests.test_studio import invite, join
    h, w, s, base = setup(c, "st-kit3@x.com")
    kid = c.post(base + "/brand-kits", headers=h, json={"name": "K"}).json()[0]["id"]
    co = join(c, invite(c, h, w, {"id": s["id"]}, cohost=True)["token"]).json()
    k = {"X-Studio-Key": co["cohost_key"]}
    assert c.get(base + "/brand-kits", headers=k).status_code == 200
    assert c.post(base + f"/brand-kits/{kid}/apply", headers=k).status_code == 200
    assert c.post(base + "/brand-kits", headers=k, json={"name": "Mine"}).status_code == 401
    assert c.delete(base + f"/brand-kits/{kid}", headers=k).status_code == 401
