"""Title, description and hashtag ideas from a transcript (rules, no AI)."""
from app import postcopy

TALK = ("Um, so, today I want to talk about editing. Here are three quick editing tips that save me hours. "
        "First, cut the silence before you add music. Second, keep your captions short. "
        "Have you ever lost a whole edit because you forgot to save? Third, export a test of ten seconds first. "
        "Editing gets faster with captions and music presets.")


def test_titles_description_hashtags():
    r = postcopy.suggest(TALK)
    assert r["titles"][0] == "3 Quick Editing Tips", "the list promise comes first, as a number"
    assert "Have you ever lost a whole edit because you forgot to save?" in r["titles"]
    assert all(len(t) <= postcopy.TITLE_MAX for t in r["titles"]) and len(r["titles"]) <= 3
    assert not any(t.lower().startswith(("um", "so")) for t in r["titles"]), "fillers and false starts are cleaned"
    assert r["description"].startswith("Today I want to talk about editing.") and len(r["description"]) <= postcopy.DESC_MAX + 40
    assert r["hashtags"][:1] == ["#editing"] and "#captions" in r["hashtags"] and "#music" in r["hashtags"]
    assert not any(h in r["hashtags"] for h in ("#want", "#first", "#that"))


def test_long_and_empty_input():
    long = "This sentence about cameras and lenses keeps going " + "and going " * 30 + "until it ends."
    r = postcopy.suggest(long)
    assert all(len(t) <= postcopy.TITLE_MAX for t in r["titles"]) and r["titles"][0].endswith("…")
    assert postcopy.suggest("") == {"titles": [], "description": "", "hashtags": []}
    assert postcopy.suggest("Um. Uh. Hmm.")["titles"] == []
    assert postcopy.clean("so, um, the trick is lighting.") == "The trick is lighting."
    assert postcopy.clean("And then") == "And then", "too short to trim"


def test_hashtags_merge_plurals_and_skip_everyday_words():
    r = postcopy.hashtags("Editing podcasts is fun. A podcast needs captions. Second, save the podcast every week. Captions help.")
    assert r[0] == "#podcast" and "#captions" in r
    assert not any(t in r for t in ("#second", "#save", "#week", "#help"))
