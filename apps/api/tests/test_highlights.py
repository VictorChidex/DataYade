"""Highlight finder: rule-based scoring of transcript stretches, and turning one into a project."""
from app import highlights
from app.db import SessionLocal
from app.models import Asset, Transcript
from tests.test_transcripts import c, setup  # noqa: F401  (module-scoped client fixture)


def seg(start, end, text):
    return {"start": start, "end": end, "text": text}


# a talk: a rambly intro, a strong 3-tips stretch, filler talk, and a question-led ending
TALK = [
    seg(0, 8, "and so um we were uh kind of um talking about"), seg(8, 16, "uh the thing um that we uh mentioned"),
    seg(16, 24, "um yeah so anyway uh."), seg(24, 30, "Here are three tips nobody tells you about editing."),
    seg(30, 38, "The biggest mistake is cutting too late, honestly it's the worst habit."),
    seg(38, 46, "Always cut on the action, and never leave dead air at the start."),
    seg(46, 52, "That's the secret."), seg(52, 60, "but then uh we um went to lunch and"),
    seg(60, 70, "um it was uh fine I guess um and"), seg(70, 78, "uh yeah."),
    seg(78, 86, "Why do some videos keep people watching?"), seg(86, 96, "Because the first three seconds make a promise and the rest keeps it."),
    seg(96, 104, "That's it, that's the whole trick."),
]


def test_scores_explain_themselves():
    good, why = highlights.score(TALK[3:7])
    bad, _ = highlights.score(TALK[0:3])
    assert good > bad + 5
    assert "promises a list" in why and "starts cleanly" in why and "ends on a full sentence" in why and "no um or uh" in why
    assert any(r.startswith("hook words:") for r in why)
    q, why_q = highlights.score(TALK[10:13])
    assert "asks a question" in why_q


def test_find_picks_the_strong_parts_without_overlap():
    found = highlights.find(TALK, count=3)
    assert len(found) == 2   # the rambly parts score below zero and aren't suggested
    top = found[0]
    assert top["start"] == 24 and 46 <= top["end"] <= 52 and top["text"].startswith("Here are three tips")
    assert any(h["start"] == 78 for h in found)  # the question-led ending is found too
    for a in found:
        assert 15 <= a["end"] - a["start"] <= 60
        assert all(a is b or a["end"] <= b["start"] or a["start"] >= b["end"] for b in found)
    assert all(h["start"] != 0 for h in found)  # the rambly intro isn't suggested first... or at all
    assert highlights.find([], count=3) == [] and highlights.find([seg(0, 5, "Too short.")]) == []


def test_sentences_from_word_timings_split_long_segments():
    words = [[0, 0.4, "So,"], [0.4, 0.8, "um,"], [0.8, 1.2, "anyway."], [1.5, 2.0, "Here"], [2.0, 2.4, "are"], [2.4, 3.0, "tips."],
             [3.2, 3.6, "Why"], [3.6, 4.0, "not?"], [4.1, 4.5, "trailing"], [4.5, 4.5, "bad"]]
    assert highlights.sentences(words) == [
        {"start": 0, "end": 1.2, "text": "So, um, anyway."}, {"start": 1.5, "end": 3.0, "text": "Here are tips."},
        {"start": 3.2, "end": 4.0, "text": "Why not?"}, {"start": 4.1, "end": 4.5, "text": "trailing"}]
    assert [x["text"] for x in highlights.sentences([[0, 1, "no"], [1, 2, "stop"], [3, 4, "here"]])] == ["no stop", "here"]  # pause
    # one 104 s caption segment, but word timings: the strong part is still found on its own
    flat = [[s["start"] + k * (s["end"] - s["start"]) / len(s["text"].split()), s["start"] + (k + 1) * (s["end"] - s["start"]) / len(s["text"].split()), w]
            for s in TALK for k, w in enumerate(s["text"].split())]
    found = highlights.find([seg(0, 104, " ".join(s["text"] for s in TALK))], words=flat)
    assert found and found[0]["start"] == 24 and found[0]["text"].startswith("Here are three tips")


def test_phrases_are_short_and_trimmed_to_the_clip():
    words = [[0, 0.5, "Before"], [0.5, 1, "it."], [2, 2.3, "One"], [2.3, 2.6, "two"], [2.6, 2.9, "three"], [2.9, 3.2, "four"],
             [3.2, 3.5, "five"], [3.5, 3.8, "six"], [3.8, 4.1, "seven."], [5.5, 6, "After"], [6, 6.5, "pause"], [9, 9.5, "outside"]]
    got = highlights.phrases(words, 1.5, 7)
    assert [g["text"] for g in got] == ["One two three four five six", "seven.", "After pause"]
    assert got[0]["start"] == 2 and got[-1]["end"] == 6.5
    assert highlights.phrases(words, 0.7, 2.1)[0] == {"start": 0.7, "end": 1, "text": "it."}  # clipped to the range


def test_wrap():
    assert highlights.wrap("Here are three tips nobody tells", 20) == "Here are three tips\nnobody tells"
    assert highlights.wrap("short", 20) == "short" and highlights.wrap("", 20) == ""


def test_highlights_endpoint_and_project(c):  # noqa: F811
    h, w, aid, url = setup(c, "hl1@x.com", "talk.mp4.wav")
    with SessionLocal() as db:   # a finished transcript and a long video, without running a real engine
        a = db.get(Asset, aid)
        a.media_type, a.meta = "video", {"duration": 104.0, "width": 1280, "height": 720}
        db.add(Transcript(asset_id=aid, workspace_id=w, status="ready", segments=TALK, words=[], language="en", engine="fake"))
        db.commit()
    r = c.get(url + "/highlights", headers=h)
    assert r.status_code == 200 and r.json()["highlights"][0]["start"] == 24
    hl = r.json()["highlights"][0]
    assert set(hl["copy"]) == {"titles", "description", "hashtags"} and hl["copy"]["titles"], "each highlight carries title ideas"
    whole = c.get(url + "/copy", headers=h).json()
    assert whole["titles"] and whole["description"] and isinstance(whole["hashtags"], list)
    part = c.get(url + "/copy", headers=h, params={"start": hl["start"], "end": hl["end"]}).json()
    assert part["description"] != whole["description"] or len(TALK) == 1
    assert c.get(url + "/copy", headers=h, params={"start": 9999}).json() == {"titles": [], "description": "", "hashtags": []}
    p = c.post(url + "/highlights/project", headers=h, json={"start": hl["start"], "end": hl["end"]})
    assert p.status_code == 201, p.text
    doc = c.get(f"/api/v1/workspaces/{w}/projects/{p.json()['id']}", headers=h).json()["document"]
    assert (doc["width"], doc["height"]) == (1080, 1920)
    v = doc["tracks"][0]["clips"][0]
    assert v["in_point"] == 24 and v["duration"] == hl["end"] - 24 and v["fx"]["fit"] == "cover"
    caps = next(t for t in doc["tracks"] if t["kind"] == "text")["clips"]
    assert caps[0]["start"] == 0 and caps[0]["text"]["content"].startswith("Here are three tips\n") and len(caps) == 4
    assert "highlight 0:24 (vertical)" in p.json()["name"]
    same = c.post(url + "/highlights/project", headers=h, json={"start": 78, "end": 104, "shape": "original", "captions": False}).json()
    doc2 = c.get(f"/api/v1/workspaces/{w}/projects/{same['id']}", headers=h).json()["document"]
    assert (doc2["width"], doc2["height"]) == (1280, 720) and len(doc2["tracks"]) == 2 and "fx" not in doc2["tracks"][0]["clips"][0]
    # bad ranges, outsiders, no transcript
    assert c.post(url + "/highlights/project", headers=h, json={"start": 10, "end": 10.5}).status_code == 422
    other, _, aid2, url2 = setup(c, "hl2@x.com")
    assert c.get(url + "/highlights", headers=other).status_code in (403, 404)
    assert c.get(url2 + "/highlights", headers=other).status_code == 404
    assert c.get(url + "/copy", headers=other).status_code in (403, 404)
    assert c.get(url2 + "/copy", headers=other).status_code == 404
