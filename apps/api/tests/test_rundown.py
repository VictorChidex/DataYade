"""A studio's rundown: steps saved with ids, a shared "where are we" marker, and edits that don't lose the place."""
from tests.test_stage import c, pushed, setup  # noqa: F401


def test_rundown_steps_and_position(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "rd1@x.com")
    assert c.get(base + "/rundown", headers=h).json() == {"steps": [], "at": -1, "max_steps": 40}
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
