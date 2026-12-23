"""Text made ready for the Kokoro voice (run through sherpa-onnx), which reads only words in its word list.

Without this, a number ("100%"), a symbol or a word the list doesn't have ("DataYade") is silently left out, and
on Windows any letter outside the old code page (curly quotes, dashes, é) arrives garbled. So, before speaking:
- punctuation becomes plain ASCII, and accents are taken off letters;
- numbers, money, percentages, ordinals, years and times are written out as words;
- an unknown word is split where its capitals change ("DataYade" -> "Data Yade"), or into known words if it can be
  ("youtubechannel" -> "youtube channel"); abbreviations in capitals are spelt out ("CEO" -> "c e o");
- any word still unknown (most often a name: "Nkechi", "Oluwaseun") is given a pronunciation from its spelling
  (`sounds_like`), written to a small extra word list that is passed to the voice with its own. It is a reading of the
  letters, so it is close but not always right: writing a name as it sounds ("Shivon" for "Siobhan") fixes it."""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
BIG = [(10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand")]
ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
CURRENCY = {"$": ("dollar", "dollars", "cent", "cents"), "£": ("pound", "pounds", "penny", "pence"), "€": ("euro", "euros", "cent", "cents")}


def number(n: int) -> str:
    if n < 0:
        return "minus " + number(-n)
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" and " + number(n % 100) if n % 100 else "")
    for size, name in BIG:
        if n >= size:
            rest = n % size
            return number(n // size) + " " + name + ((" and " if rest < 100 else " ") + number(rest) if rest else "")
    return str(n)


def ordinal(n: int) -> str:
    w = number(n)
    head, sep, last = w.rpartition("-") if "-" in w.split(" ")[-1] else w.rpartition(" ")
    if last in ORD:
        last = ORD[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last += "th"
    return head + sep + last


def year(n: int) -> str:
    if 2000 <= n <= 2009:
        return number(n)
    hi, lo = divmod(n, 100)
    if lo == 0:
        return number(hi) + " hundred"
    return number(hi) + " " + ("oh " + ONES[lo] if lo < 10 else number(lo))


def _digits(s: str) -> int:
    return int(s.replace(",", ""))


def _decimal(whole: str, frac: str) -> str:
    return number(_digits(whole)) + " point " + " ".join(ONES[int(d)] for d in frac)


def _money(m: re.Match) -> str:
    one, many, sub1, subs = CURRENCY[m.group(1)]
    whole, frac, scale = _digits(m.group(2)), m.group(3), (m.group(4) or "").lower()
    if scale:   # $2.5m -> two point five million dollars
        size = {"k": "thousand", "m": "million", "bn": "billion", "b": "billion"}[scale]
        return (_decimal(m.group(2), frac) if frac else number(whole)) + f" {size} {many}"
    out = f"{number(whole)} {one if whole == 1 else many}"
    if frac and int(frac.ljust(2, "0")[:2]):
        c = int(frac.ljust(2, "0")[:2])
        out += f" and {number(c)} {sub1 if c == 1 else subs}"
    return out


def _time(m: re.Match) -> str:
    h, mi, ampm = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower().replace(".", "")
    words = number(h) + (" o'clock" if mi == 0 and not ampm else "" if mi == 0 else " oh " + ONES[mi] if mi < 10 else " " + number(mi))
    return words + (" " + " ".join(ampm) if ampm else "")


def _plain_number(m: re.Match) -> str:
    s, frac = m.group(1), m.group(2)
    if frac:
        return _decimal(s, frac)
    n = _digits(s)
    if "," not in s and len(s) == 4 and 1100 <= n <= 2099:
        return year(n)
    return number(n)


def _numbers(t: str) -> str:
    t = re.sub(r"([$£€])\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?:\s?(k|m|bn|b)\b)?", _money, t, flags=re.I)
    t = re.sub(r"\b(\d{1,2}):(\d{2})\s?([ap]\.?m\.?)?(?![\w:])", _time, t, flags=re.I)
    t = re.sub(r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?%", lambda m: _plain_number(re.match(r"(\d[\d,]*)(?:\.(\d+))?", m.group(1))) + " percent", t)
    t = re.sub(r"\b(\d{1,3}(?:,\d{3})+|\d+)(st|nd|rd|th)\b", lambda m: ordinal(_digits(m.group(1))), t, flags=re.I)
    t = re.sub(r"(\d+(?:,\d{3})+|\d+)(?:\.(\d+))?", _plain_number, t)
    return t


def ascii_text(t: str) -> str:
    t = unicodedata.normalize("NFKC", t)
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("—", ", "), ("–", ", "), ("…", "..."), ("&", " and "), ("@", " at "),
                 ("+", " plus "), ("=", " equals "), ("/", " "), ("•", ", "), ("·", ", ")):
        t = t.replace(a, b)
    t = re.sub(r"(?<=\w)-(?=\w)", " ", t)   # "well-known" reads as two words
    return t


@lru_cache(maxsize=4)
def known_words(lexicon: str) -> frozenset[str]:
    words = set()
    with open(lexicon, encoding="utf-8") as f:
        for line in f:
            w = line.split(" ", 1)[0]
            if w:
                words.add(w)
    return frozenset(words)


def _split_known(w: str, words: frozenset[str], least: int = 3, most: int = 3) -> list[str] | None:
    """The fewest known words (each at least `least` letters, or "a"/"i"; at most `most` of them) that make up w, or None."""
    n = len(w)
    best: list[list[str] | None] = [None] * (n + 1)
    best[0] = []
    for i in range(n):
        if best[i] is None:
            continue
        for j in range(i + 1, n + 1):
            p = w[i:j]
            if (len(p) >= least or p in ("a", "i")) and p in words:
                cand = best[i] + [p]
                if best[j] is None or len(cand) < len(best[j]):
                    best[j] = cand
    return best[n] if best[n] and len(best[n]) <= most else None


def _word(w: str, words: frozenset[str], extra: dict[str, list[str]]) -> str:
    low = w.lower()
    if w.isupper() and len(w) == 2:   # AI, TV, UK: letters, not a word
        return " ".join(low)
    if low in words or low.rstrip("'") in words:
        return w
    for tail in ("'s", "s'"):
        if low.endswith(tail) and low[:-2] in words:
            return w
    parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z']+|\d+", w)   # DataYade -> Data Yade; NASAgov -> NASA gov
    if len(parts) > 1:
        return " ".join(_word(p, words, extra) for p in parts)
    bare = low.replace("'", "")
    if w.isupper() and len(w) <= 6:   # CEO, BBC: an abbreviation the list doesn't have
        return " ".join(bare)
    found = _split_known(bare, words)
    if found:
        return " ".join(found)
    ph = sounds_like(bare)
    if not ph:
        return ""
    extra[bare] = ph
    return bare


# Letters to Kokoro's sound symbols (misaki: A = "ay", I = "eye", O = "oh", W = "ow", Y = "oy"). Vowels are read as in
# most languages' names (a = "ah", e = "eh", i = "ee", o = "oh", u = "oo"); a final e is said, as in Kwame or Adaeze
# (ordinary English words with a silent e are in the word list already).
_CHUNKS = [("tch", "ʧ"), ("sch", "ʃ"), ("ch", "ʧ"), ("sh", "ʃ"), ("th", "θ"), ("ph", "f"), ("ng", "ŋ"), ("ck", "k"), ("qu", "kw"),
           ("gh", "ɡ"), ("kh", "k"), ("dh", "d"), ("bh", "b"), ("zh", "ʒ"), ("wh", "w"), ("ts", "ʦ"), ("dz", "ʣ"), ("gb", "ɡb"), ("kp", "kp"),
           ("oo", "u"), ("ee", "i"), ("ea", "i"), ("ai", "I"), ("ay", "A"), ("ei", "A"), ("ey", "A"), ("oa", "O"), ("oi", "Y"), ("oy", "Y"),
           ("ou", "u"), ("ow", "W"), ("au", "W"), ("aw", "ɔ"), ("ie", "i")]
_ONE = {"a": "ɑ", "b": "b", "c": "k", "d": "d", "e": "ɛ", "f": "f", "g": "ɡ", "h": "h", "i": "i", "j": "ʤ", "k": "k", "l": "l", "m": "m",
        "n": "n", "o": "O", "p": "p", "q": "k", "r": "ɹ", "s": "s", "t": "t", "u": "u", "v": "v", "w": "w", "x": "ks", "y": "j", "z": "z"}
_VOWEL_SOUNDS = set("ɑɛiOuAIYWɔ")


def sounds_like(word: str) -> list[str]:
    """Sound symbols for a word that isn't in the word list, from its letters, with the stress on the first vowel."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if len(w) > 2 and w[-1] == "h" and w[-2] in "aeiou":   # Nkrumah, Sarah
        w = w[:-1]
    if w.startswith("x"):   # Xavier, Xochitl
        w = "z" + w[1:]
    out: list[str] = []
    i = 0
    while i < len(w):
        for a, b in _CHUNKS:
            if w.startswith(a, i):
                out.extend(b) if len(b) > 1 and b not in ("ʦ", "ʣ") else out.append(b)
                i += len(a)
                break
        else:
            c, nxt = w[i], w[i + 1:i + 2]
            if c == "c" and nxt in ("e", "i", "y"):
                out.append("s")
            elif c == "y" and i > 0 and nxt not in ("a", "e", "i", "o", "u"):
                out.append("i")
            elif c in _ONE:
                out.extend(_ONE[c]) if c == "x" else out.append(_ONE[c])
            i += 1
    for k, ph in enumerate(out):
        if ph in _VOWEL_SOUNDS:
            out.insert(k, "ˈ")
            break
    return out


def prepare(text: str, lexicon: Path | str) -> tuple[str, dict[str, list[str]]]:
    """Text ready for the Kokoro voice (plain ASCII, numbers in words, unknown words split or spelt out), and the
    pronunciations of the words still unknown, for an extra word list."""
    extra: dict[str, list[str]] = {}
    words = known_words(str(lexicon))
    t = _numbers(ascii_text(text))
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r"[A-Za-z][A-Za-z']*", lambda m: _word(m.group(0), words, extra), t)
    t = re.sub(r"[<>{}\[\]|\\^~`_*#]", " ", t)
    t = " ".join(t.split()).lstrip("-.,;: ")
    return t, extra


def extra_lexicon(extra: dict[str, list[str]]) -> str:
    """An extra word list in the voice's own format: one word, then its sound symbols, separated by spaces."""
    return "".join(f"{w} {' '.join(ph)}\n" for w, ph in sorted(extra.items()))
