"""Studio templates: a show's scenes, rundown and custom layout saved for the workspace and loaded into another studio."""
from tests.test_stage import c, pushed, setup  # noqa: F401


def test_save_and_load_a_show(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "studio-tpl1@x.com")
    assert c.post(base + "/templates", json={"name": "Empty"}, headers=h).status_code == 422, "nothing to save yet"
    st = c.get(base + "/stage", headers=h).json()["state"]
    pip = [{"x": 0, "y": 0, "w": 100, "h": 100}, {"x": 72, "y": 70, "w": 25, "h": 25}]
    c.put(base + "/stage", json={**st, "layout": "custom", "custom": pip, "banner": {**st["banner"], "visible": True, "text": "Ep 1"}}, headers=h)
    c.post(base + "/scenes", json={"name": "Opening"}, headers=h)
    c.put(base + "/stage", json={**st, "layout": "grid", "custom": pip}, headers=h)   # the studio keeps its boxes when switching
    c.post(base + "/scenes", json={"name": "Panel"}, headers=h)
    c.put(base + "/rundown", json={"steps": [{"label": "Open", "command": "roll the intro"}, {"command": "scene Panel"}]}, headers=h)
    c.post(base + "/rundown/at", json={"at": 1}, headers=h)
    r = c.post(base + "/templates", json={"name": " Weekly   show "}, headers=h)
    assert r.status_code == 201
    t = r.json()[0]
    assert t["name"] == "Weekly show" and t["scenes"] == ["Opening", "Panel"] and t["steps"] == 2 and t["custom_boxes"] == 2
    # same name updates in place
    assert len(c.post(base + "/templates", json={"name": "weekly SHOW"}, headers=h).json()) == 1

    # a second studio in the same workspace loads it
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Episode 2"}, headers=h).json()
    base2 = f"/api/v1/workspaces/{w}/studios/{s2['id']}"
    assert [x["id"] for x in c.get(base2 + "/templates", headers=h).json()] == [t["id"]]
    out = c.post(base2 + f"/templates/{t['id']}/load", headers=h).json()
    assert [x["name"] for x in out["scenes"]] == ["Opening", "Panel"]
    assert out["rundown"]["at"] == -1 and [x["command"] for x in out["rundown"]["steps"]] == ["roll the intro", "scene Panel"]
    assert all(len(x["id"]) == 12 for x in out["rundown"]["steps"]) and out["state"]["custom"][1]["x"] == 72
    assert out["state"]["layout"] == "grid", "what is on the stream now is left alone"
    opening = out["scenes"][0]["state"]
    assert opening["layout"] == "custom" and opening["banner"]["visible"] is False, "scenes never carried a live banner"
    old_ids = {x["id"] for x in c.get(base + "/stage", headers=h).json()["scenes"]}
    assert not old_ids & {x["id"] for x in out["scenes"]}, "fresh scene ids"
    assert c.post(base2 + "/templates/nope/load", headers=h).status_code == 404

    # another workspace can't see, load or delete it
    h3, w3, s3, base3 = setup(c, "studio-tpl2@x.com")
    assert c.get(base3 + "/templates", headers=h3).json() == []
    assert c.post(base3 + f"/templates/{t['id']}/load", headers=h3).status_code == 404
    assert c.get(base + "/templates", headers=h3).status_code in (403, 404)
    assert c.delete(base + f"/templates/{t['id']}", headers=h3).status_code in (403, 404)
    assert c.delete(base + f"/templates/{t['id']}", headers=h).status_code == 204
    assert c.get(base + "/templates", headers=h).json() == []


def test_new_studio_from_a_template(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "studio-tpl3@x.com")
    st = c.get(base + "/stage", headers=h).json()["state"]
    c.put(base + "/stage", json={**st, "layout": "custom", "custom": [{"x": 10, "y": 10, "w": 50, "h": 50}]}, headers=h)
    c.post(base + "/scenes", json={"name": "Intro look"}, headers=h)
    c.put(base + "/rundown", json={"steps": [{"label": "Open", "command": "scene Intro look"}]}, headers=h)
    t = c.post(base + "/templates", json={"name": "Show"}, headers=h).json()[0]
    lst = c.get(f"/api/v1/workspaces/{w}/studio-templates", headers=h).json()
    assert [x["name"] for x in lst] == ["Show"] and lst[0]["scenes"] == ["Intro look"]
    before = len(c.get(f"/api/v1/workspaces/{w}/studios", headers=h).json())
    assert c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Ep 2", "template_id": "nope"}, headers=h).status_code == 404
    assert len(c.get(f"/api/v1/workspaces/{w}/studios", headers=h).json()) == before, "nothing created for a missing template"
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "Ep 2", "template_id": t["id"]}, headers=h)
    assert s2.status_code in (200, 201), s2.text
    base2 = f"/api/v1/workspaces/{w}/studios/{s2.json()['id']}"
    stage = c.get(base2 + "/stage", headers=h).json()
    assert [x["name"] for x in stage["scenes"]] == ["Intro look"] and stage["state"]["custom"][0]["w"] == 50
    assert stage["state"]["layout"] == "grid", "a new studio starts on the default layout"
    rd = c.get(base2 + "/rundown", headers=h).json()
    assert rd["at"] == -1 and rd["steps"][0]["command"] == "scene Intro look"
    # someone from another workspace can't list them or use the id
    h2, w2, _, _ = setup(c, "studio-tpl4@x.com")
    assert c.get(f"/api/v1/workspaces/{w}/studio-templates", headers=h2).status_code in (403, 404)
    assert c.post(f"/api/v1/workspaces/{w2}/studios", json={"name": "X", "template_id": t["id"]}, headers=h2).status_code == 404
