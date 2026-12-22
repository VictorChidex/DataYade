"""Title, description and hashtag ideas for a clip or a whole recording, written from its transcript by rules.

No AI model and nothing leaves this computer. The ideas are drafts to edit, built from what was actually said:
- titles: a "3 editing tips"-style promise, the strongest question, and the opening hook sentence, each cleaned up
  (fillers and false starts like "so," removed) and cut to a length platforms show in full;
- a description: the first sentences that carry content, to about 250 characters;
- hashtags: the words said most often that aren't everyday words.
"""
import re
from collections import Counter

from .highlights import HOOKS, NUMBER_WORDS, STRONG, WEAK_START, WORD
from .transcribe import FILLERS

TITLE_MAX = 70
DESC_MAX = 250
STOP = set("""a about above after again against all am an and any are aren't as at be because been before being below between both
but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from further get gets got
going gonna had hasn't has have haven't having he he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll
i'm i've if in into is isn't it it's its itself just know let's like lot lots me more most mustn't my myself no nor not now of off
on once only or other ought our ours ourselves out over own really right same say said says see she she'd she'll she's should
shouldn't so some something such than that that's the their theirs them themselves then there there's these they they'd they'll
they're they've thing things think this those through to too under until up very want was wasn't way we we'd we'll we're we've
well were weren't what what's when when's where where's which while who who's whom why why's will with won't would wouldn't
yeah yes you you'd you'll you're you've your yours yourself yourselves okay ok also actually even still much many make makes
made one two three four five six seven eight nine ten first second third fourth fifth next last finally time today kind sort maybe
probably need needs go goes save saves every week hours minutes seconds help helps start keep always never
good better best great short long quick easy easier hard whole little big""".split())
NUMBER_PHRASE = re.compile(r"\b(\d+|" + "|".join(NUMBER_WORDS) + r")\s+((?:[a-z][a-z'-]*\s+){0,2}?)"
                           r"(things|ways|reasons|steps|tips|mistakes|lessons|ideas|rules|tricks|secrets)\b", re.I)
DIGITS = {w: str(i + 1) for i, w in enumerate(NUMBER_WORDS)}


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
    return [p.strip() for p in parts if p.strip()]


def clean(sentence: str) -> str:
    """Fillers out, a leading "so," / "and" / "okay" dropped, first letter capital."""
    s = re.sub(r"\b(" + "|".join(sorted(FILLERS, key=len, reverse=True)) + r")\b[,.]?\s*", "", sentence, flags=re.I)
    s = re.sub(r"\s+([,.!?])", r"\1", re.sub(r"\s+", " ", s)).strip(" ,")
    while True:
        m = re.match(r"(?i)(okay|ok|well|right|now|alright|" + "|".join(WEAK_START) + r")\b[,]?\s+", s)
        if not m or len(s) - m.end() < 12:
            break
        s = s[m.end():]
    return s[:1].upper() + s[1:]


def _cut(s: str, n: int) -> str:
    """At most n characters, ending on a whole word; a trailing full stop is dropped, ? and ! kept."""
    s = s.rstrip(".")
    if len(s) <= n:
        return s
    s = s[:n - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    return s + "…"


def _number_title(text: str) -> str | None:
    m = NUMBER_PHRASE.search(text)
    if not m:
        return None
    n = DIGITS.get(m.group(1).lower(), m.group(1))
    middle = [w for w in m.group(2).split() if w.lower() not in {"the", "a", "my", "your", "our", "of", "really", "very", "some"} | FILLERS]
    return " ".join([n] + [w.capitalize() for w in middle] + [m.group(3).capitalize()])


def _score(s: str) -> int:
    ws = [w.lower() for w in WORD.findall(s)]
    return sum(w in HOOKS for w in ws) * 2 + sum(w in STRONG for w in ws) + (3 if s.endswith("?") else 0) - (2 if len(ws) < 4 else 0)


def _base(w: str) -> str:
    """Plural and singular count together: "podcasts" and "podcast" are one topic."""
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def hashtags(text: str, n: int = 4) -> list[str]:
    """The topic words said most often, in the form said most often; everyday words never."""
    words = [w.lower().strip("'") for w in WORD.findall(text)]
    words = [w for w in words if len(w) >= 4 and w not in STOP and w not in FILLERS and _base(w) not in STOP and not w.endswith("'s")]
    counts, forms = Counter(_base(w) for w in words), Counter(words)
    ranked = [b for b, c in counts.most_common() if c >= 2] or [b for b, _ in counts.most_common(n)]
    shown = lambda b: max((f for f in forms if _base(f) == b), key=lambda f: (forms[f], f == b))
    return ["#" + shown(b) for b in ranked[:n]]


def suggest(text: str) -> dict:
    """{titles: [up to 3, best first], description, hashtags} for this stretch of speech. Empty lists when nothing was said."""
    sents = [clean(s) for s in _sentences(text)]
    sents = [s for s in sents if len(WORD.findall(s)) >= 3]
    if not sents:
        return {"titles": [], "description": "", "hashtags": []}
    titles: list[str] = []

    def add(t: str | None):
        if t and len(t) >= 8 and t.lower() not in {x.lower() for x in titles}:
            titles.append(t)
    add(_number_title(text))
    questions = [s for s in sents if s.endswith("?") and 4 <= len(WORD.findall(s)) <= 16]
    if questions:
        add(_cut(max(questions, key=_score), TITLE_MAX))
    add(_cut(max(sents[:3], key=_score), TITLE_MAX))
    add(_cut(sents[0], TITLE_MAX))
    desc, used = [], 0
    for s in sents:
        if used + len(s) > DESC_MAX and desc:
            break
        desc.append(s if s[-1] in ".!?" else s + ".")
        used += len(s) + 1
    description = _cut(" ".join(desc), DESC_MAX + 40) if used > DESC_MAX + 40 else " ".join(desc)
    return {"titles": titles[:3], "description": description, "hashtags": hashtags(text)}
