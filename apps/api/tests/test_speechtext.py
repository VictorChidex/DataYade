import wave

import pytest

from app import aiaudio, speechtext as st
from app.config import settings

WORDS = "welcome to data the of and a it's isn't great on creators youtube channel nasa yes is it met team at percent join o'clock".split()


@pytest.fixture
def lex(tmp_path):
    p = tmp_path / "lexicon.txt"
    p.write_text("".join(f"{w} x\n" for w in WORDS), encoding="utf-8")
    st.known_words.cache_clear()
    return p


def test_numbers_money_times_and_years_are_written_out(lex):
    said, _ = st.prepare("Join 1,250 creators: $4.99, or £20, or €1.5m; 100% at 7:30am and 10:00, on the 21st in 2026, 1999 and 2007. 3.5", lex)
    assert said == ("Join one thousand two hundred and fifty creators: four dollars and ninety-nine cents, or twenty pounds, or one point "
                    "five million euros; one hundred percent at seven thirty a m and ten o'clock, on the twenty-first in twenty "
                    "twenty-six, nineteen ninety-nine and two thousand and seven. three point five")
    assert [st.ordinal(n) for n in (1, 2, 3, 5, 12, 20, 40, 100, 1000)] == \
        ["first", "second", "third", "fifth", "twelfth", "twentieth", "fortieth", "one hundredth", "one thousandth"]
    assert st.number(1_000_001) == "one million and one" and st.number(-7) == "minus seven"


def test_punctuation_becomes_plain_and_accents_come_off(lex):
    said, _ = st.prepare("“Great” — it’s café…", lex)
    assert said.isascii() and "it's" in said and "cafe" in said and '"Great"' in said


def test_unknown_words_are_split_spelt_or_given_a_pronunciation(lex):
    said, extra = st.prepare("Welcome to DataYade, the youtubechannel of the CEO, the AI team and Nkechi.", lex)
    assert said == "Welcome to Data yade, the youtube channel of the c e o, the a i team and nkechi."
    assert extra == {"yade": ["j", "ˈ", "ɑ", "d", "ɛ"], "nkechi": ["n", "k", "ˈ", "ɛ", "ʧ", "i"]}
    assert st.extra_lexicon(extra) == "nkechi n k ˈ ɛ ʧ i\nyade j ˈ ɑ d ɛ\n"


def test_name_pronunciations_follow_the_spelling(lex):
    s = lambda w: "".join(st.sounds_like(w))   # noqa: E731
    assert s("Kwame") == "kwˈɑmɛ"       # the final e is said
    assert s("Nkrumah") == "nkɹˈumɑ"    # a final h after a vowel is silent
    assert s("Priyanka") == "pɹˈijɑnkɑ"  # y before a vowel
    assert s("Xochitl") == "zˈOʧitl"
    assert s("Thabo") == "θˈɑbO" and s("Ngozi") == "ŋˈOzi"


def test_every_sound_used_is_one_the_voice_knows():
    tokens = set("A I O W Y ɑ ɛ i u ɔ b d f h j k l m n p s t v w z ɡ ʧ ʃ θ ŋ ʒ ʦ ʣ ɹ ˈ".split())
    for name in ("Oluwaseun", "Chukwuemeka", "Siobhan", "Zhang", "Adaeze", "Aoife", "Tchaikovsky", "Gbenga", "Xavier", "Dhruv", "Bhavna"):
        assert set(st.sounds_like(name)) <= tokens, name


def test_a_leading_dash_is_not_read_as_an_option(lex):
    said, _ = st.prepare("--- yes", lex)
    assert said == "yes"


def test_kokoro_runs_the_sherpa_program_with_the_voice_and_its_word_lists(tmp_path, monkeypatch):
    d, tools = tmp_path / "kokoro", tmp_path / "tools"
    (tools / "sherpa" / "bin").mkdir(parents=True); d.mkdir()
    (tools / "sherpa" / "bin" / "sherpa-onnx-offline-tts.exe").write_bytes(b"MZ")
    for f in ("model.onnx", "voices.bin", "tokens.txt"):
        (d / f).write_bytes(b"x")
    for f in ("lexicon-us-en.txt", "lexicon-gb-en.txt"):
        (d / f).write_text("welcome x\nto x\n", encoding="utf-8")
    monkeypatch.setattr(settings, "voice_model_dir", d)
    monkeypatch.setattr(settings, "tools_dir", tools)
    st.known_words.cache_clear()
    seen = {}

    def run(args, **kw):
        seen["args"] = args
        out = next(a.split("=", 1)[1] for a in args if a.startswith("--output-filename="))
        with wave.open(out, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b"\0\0" * 36000)
        lex = next(a.split("=", 1)[1] for a in args if a.startswith("--kokoro-lexicon="))
        seen["extra"] = open(lex.split(",")[0], encoding="utf-8").read()
        return type("R", (), {"returncode": 0, "stderr": b""})()

    monkeypatch.setattr(aiaudio.subprocess, "run", run)
    e = aiaudio.KokoroEngine()
    assert e.status() == (True, "") and len(e.voices()) == 27
    assert e.speak("Welcome to DataYade", "bm_george", 1.25, tmp_path / "out.wav") == 1.5
    a = seen["args"]
    assert "--sid=26" in a and "--kokoro-length-scale=0.800" in a and a[-1] == "Welcome to data yade"
    lexicons = next(x for x in a if x.startswith("--kokoro-lexicon=")).split("=", 1)[1].split(",")
    assert lexicons[0].endswith("more-words.txt") and lexicons[1].endswith("lexicon-gb-en.txt")   # UK voices use the UK list
    assert seen["extra"] == "data d ˈ ɑ t ɑ\nyade j ˈ ɑ d ɛ\n"   # this test's word list has neither
    e.speak("Welcome to", "af_heart", 1, tmp_path / "out2.wav")
    assert "--sid=3" in seen["args"] and seen["args"][-1] == "Welcome to"
    assert next(x for x in seen["args"] if x.startswith("--kokoro-lexicon=")).endswith("lexicon-us-en.txt")   # no extra list needed
    with pytest.raises(aiaudio.EngineUnavailable):
        e.speak("hi", "p:vctk:p294", 1, tmp_path / "x.wav")


def test_every_kokoro_voice_has_a_description_and_uses():
    ids = [v[1] for v in aiaudio.KOKORO.values()]
    assert len(set(ids)) == 27 and all(0 <= i <= 27 for i in ids)
    for k, info in aiaudio.VOICE_INFO.items():
        if info["engine"] == "kokoro":
            assert info["about"].endswith(".") and info["good_for"]
            assert set(info["good_for"]) <= {"motivation", "story", "calm", "ads", "explainer"}
    assert sum("motivation" in aiaudio.VOICE_INFO[k]["good_for"] for k in aiaudio.KOKORO) >= 6
