"""A studio's rundown: steps saved with ids, a shared "where are we" marker, and edits that don't lose the place."""
from tests.test_stage import c, pushed, setup  # noqa: F401


def test_rundown_steps_and_position(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "rd1@x.com")
    empty = c.get(base + "/rundown", headers=h).json()
    assert {k: empty[k] for k in ("steps", "at", "max_steps", "show_started", "step_started")} == {"steps": [], "at": -1, "max_steps": 40, "show_started": None, "step_started": None}
    steps = [{"label": "Opening", "command": "roll the intro"}, {"label": "Welcome", "command": "grid;   banner  Welcome!"},
             {"label": "Guest", "command": "focus on Alice"}]
    r = c.put(base + "/rundown", json={"steps": steps}, headers=h).json()
    assert [x["label"] for x in r["steps"]] == ["Opening", "Welcome", "Guest"] and r["at"] == -1
    assert r["steps"][1]["command"] == "grid; banner Welcome!", "spaces tidied"
    ids = [x["id"] for x in r["steps"]]
    assert len(set(ids)) == 3 and all(len(i) == 12 for i in ids)
    assert c.post(base + "/rundown/at", json={"at": 1}, headers=h).json()["at"] == 1
    assert c.post(base + "/rundown/at", json={"at": 3}, headers=h).status_code == 422
    # adding a step after the marker, or editing a later one, keeps the place
    kept = r["steps"] + [{"label": "Close", "command": "roll the outro"}]
    kept[2] = {**kept[2], "command": "solo Alice"}
    r2 = c.put(base + "/rundown", json={"steps": kept}, headers=h).json()
    assert r2["at"] == 1 and len(r2["steps"]) == 4 and r2["steps"][3]["id"]
    # changing what was already run (here: swapping the first two) starts over
    swapped = [r2["steps"][1], r2["steps"][0]] + r2["steps"][2:]
    assert c.put(base + "/rundown", json={"steps": swapped}, headers=h).json()["at"] == -1
    # limits
    assert c.put(base + "/rundown", json={"steps": [{"command": "grid"}] * 41}, headers=h).status_code == 422
    assert c.put(base + "/rundown", json={"steps": [{"command": ""}]}, headers=h).status_code == 422
    assert c.put(base + "/rundown", json={"steps": [{"id": "x", "command": "grid"}, {"id": "x", "command": "solo"}]}, headers=h).status_code == 422
    # another account can't see or change it
    h2, w2, s2, base2 = setup(c, "rd2@x.com")
    assert c.get(base + "/rundown", headers=h2).status_code in (403, 404)
    assert c.put(base + "/rundown", json={"steps": []}, headers=h2).status_code in (403, 404)


def test_saved_scenes_never_replay_a_clip(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "rd3@x.com")
    st = c.get(base + "/stage", headers=h).json()["state"]
    st["clip"] = {"visible": False}
    c.put(base + "/stage", json=st, headers=h)
    sc = c.post(base + "/scenes", json={"name": "Look"}, headers=h).json()
    assert all(x["state"]["clip"]["visible"] is False for x in sc["scenes"])


def test_step_lengths_notes_and_the_show_clock(c, pushed):  # noqa: F811
    import time
    from datetime import datetime
    h, w, s, base = setup(c, "rd4@x.com")
    steps = [{"label": "Open", "command": "roll the intro", "minutes": 0.5, "notes": "  Smile, then welcome everyone  "},
             {"label": "Talk", "command": "grid", "minutes": 10}, {"command": "roll the outro"}]
    r = c.put(base + "/rundown", json={"steps": steps}, headers=h).json()
    assert [x["minutes"] for x in r["steps"]] == [0.5, 10, None] and r["steps"][0]["notes"] == "Smile, then welcome everyone"
    assert r["steps"][2]["notes"] == "" and r["show_started"] is None
    for bad in ({"command": "grid", "minutes": 0.1}, {"command": "grid", "minutes": 241}, {"command": "grid", "notes": "x" * 501}):
        assert c.put(base + "/rundown", json={"steps": [bad]}, headers=h).status_code == 422, bad
    one = c.post(base + "/rundown/at", json={"at": 0}, headers=h).json()
    assert one["show_started"] and one["show_started"] == one["step_started"] and one["now"]
    time.sleep(0.05)
    again = c.post(base + "/rundown/at", json={"at": 0}, headers=h).json()
    assert again["step_started"] == one["step_started"], "running the same step again keeps its clock"
    two = c.post(base + "/rundown/at", json={"at": 1}, headers=h).json()
    assert two["show_started"] == one["show_started"] and datetime.fromisoformat(two["step_started"]) > datetime.fromisoformat(one["step_started"])
    # editing a later step keeps the clock; going back to the top resets it
    kept = two["steps"]; kept[2] = {**kept[2], "minutes": 2}
    ed = c.put(base + "/rundown", json={"steps": kept}, headers=h).json()
    assert ed["at"] == 1 and ed["step_started"] == two["step_started"] and ed["steps"][2]["minutes"] == 2
    top = c.post(base + "/rundown/at", json={"at": -1}, headers=h).json()
    assert top["show_started"] is None and top["step_started"] is None
    # a template keeps lengths and notes
    t = c.post(base + "/templates", json={"name": "Timed"}, headers=h).json()[0]
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "B", "template_id": t["id"]}, headers=h).json()
    got = c.get(f"/api/v1/workspaces/{w}/studios/{s2['id']}/rundown", headers=h).json()["steps"]
    assert [x["minutes"] for x in got] == [0.5, 10, 2] and got[0]["notes"] == "Smile, then welcome everyone"


def test_steps_that_move_on_by_themselves(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "rd5@x.com")
    steps = [{"label": "Open", "command": "roll the intro", "minutes": 0.5, "auto": True}, {"label": "Talk", "command": "grid"}]
    r = c.put(base + "/rundown", json={"steps": steps}, headers=h).json()
    assert [x["auto"] for x in r["steps"]] == [True, False]
    # moving on by itself needs a length, and the last step has nowhere to go
    assert c.put(base + "/rundown", json={"steps": [{"command": "grid", "auto": True}, {"command": "solo"}]}, headers=h).status_code == 422
    assert c.put(base + "/rundown", json={"steps": [{"command": "grid", "minutes": 1, "auto": True}]}, headers=h).status_code == 422
    # two screens move the show on from step 1 at the same moment: the first wins, the second is told it already moved
    c.post(base + "/rundown/at", json={"at": 0}, headers=h)
    first = c.post(base + "/rundown/at", json={"at": 1, "expect": 0}, headers=h)
    second = c.post(base + "/rundown/at", json={"at": 1, "expect": 0}, headers=h)
    assert first.status_code == 200 and first.json()["at"] == 1 and second.status_code == 409
    # a template keeps the setting
    t = c.post(base + "/templates", json={"name": "Auto"}, headers=h).json()[0]
    s2 = c.post(f"/api/v1/workspaces/{w}/studios", json={"name": "B", "template_id": t["id"]}, headers=h).json()
    assert [x["auto"] for x in c.get(f"/api/v1/workspaces/{w}/studios/{s2['id']}/rundown", headers=h).json()["steps"]] == [True, False]
