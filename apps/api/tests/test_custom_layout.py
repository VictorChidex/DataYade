"""Custom layouts: boxes in percent, checked by the server, kept in saved scenes."""
from tests.test_stage import c, pushed, setup  # noqa: F401


def test_custom_layout_boxes(c, pushed):  # noqa: F811
    h, w, s, base = setup(c, "cl1@x.com")
    st = c.get(base + "/stage", headers=h).json()["state"]
    pip = [{"x": 0, "y": 0, "w": 100, "h": 100}, {"x": 72.004, "y": 70, "w": 25, "h": 25, "kind": "person"}, {"x": 5, "y": 5, "w": 40, "h": 40, "kind": "screen"}]
    r = c.put(base + "/stage", json={**st, "layout": "custom", "custom": pip}, headers=h)
    assert r.status_code == 200, r.text
    got = c.get(base + "/stage", headers=h).json()["state"]
    assert got["layout"] == "custom" and [b["kind"] for b in got["custom"]] == ["person", "person", "screen"]
    assert got["custom"][1]["x"] == 72.0, "rounded to 2 places"
    # outside the picture, too small, too many, unknown kind
    for bad in ([{"x": 60, "y": 0, "w": 50, "h": 50}], [{"x": 0, "y": 0, "w": 4, "h": 50}], [{"x": 0, "y": 0, "w": 10, "h": 10}] * 10,
                [{"x": 0, "y": 0, "w": 10, "h": 10, "kind": "logo"}], [{"x": -1, "y": 0, "w": 10, "h": 10}]):
        assert c.put(base + "/stage", json={**st, "layout": "custom", "custom": bad}, headers=h).status_code == 422, bad
    # custom with nothing designed falls back to a grid instead of an empty picture
    r = c.put(base + "/stage", json={**st, "layout": "custom", "custom": []}, headers=h)
    assert r.status_code == 200 and c.get(base + "/stage", headers=h).json()["state"]["layout"] == "grid"
    # a saved scene keeps its boxes
    c.put(base + "/stage", json={**st, "layout": "custom", "custom": pip[:2]}, headers=h)
    sc = c.post(base + "/scenes", json={"name": "PiP"}, headers=h).json()["scenes"]
    look = next(x for x in sc if x["name"] == "PiP")["state"]
    assert look["layout"] == "custom" and len(look["custom"]) == 2
