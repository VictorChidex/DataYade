"""Highlight finder: suggests stretches of a transcript that could stand alone as short clips.

Rule-based and explainable (no AI model, nothing leaves this computer): every candidate is a run of whole caption
segments 15-60 s long, scored on things that make a clip work on its own:
- it opens cleanly (not mid-thought: "and", "but", "so", "because" ...) and ends on a finished sentence;
- a hook: a question, a number ("3 things"), or words people stop scrolling for ("mistake", "secret", "never" ...);
- energy: how fast the person is talking, and strong or emotional words;
- few hesitations (um / uh);
- a length near the sweet spot for short-form video (about 30 s).
The best non-overlapping ones with a positive score are returned, each with the reasons that scored it.
"""
import re

MIN_S, MAX_S, IDEAL_S = 15.0, 60.0, 30.0
PAUSE_S = 0.7
HOOKS = {"secret", "mistake", "mistakes", "never", "always", "best", "worst", "truth", "biggest", "nobody", "everyone",
         "why", "how", "stop", "important", "key", "tip", "tips", "lesson", "lessons", "problem", "surprising", "actually"}
STRONG = {"love", "hate", "amazing", "incredible", "crazy", "insane", "huge", "terrible", "awesome", "wow", "favourite",
          "favorite", "brilliant", "shocking", "honestly", "literally", "absolutely", "definitely"}
WEAK_START = {"and", "but", "so", "because", "or", "then", "also", "which", "that", "um", "uh", "like"}
from .transcribe import FILLERS as FILLER  # noqa: E402  (same list the filler remover uses)
NUMBER_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
NUMBER = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b\s+(things|ways|reasons|steps|tips|mistakes|lessons|ideas|rules)\b", re.I)
WORD = re.compile(r"[a-zA-Z']+")


def _words(text: str) -> list[str]:
    return [w.lower() for w in WORD.findall(text)]


def score(segs: list[dict]) -> tuple[float, list[str]]:
    text = " ".join(s["text"].strip() for s in segs).strip()
    dur = segs[-1]["end"] - segs[0]["start"]
    ws = _words(text)
    if not ws or dur <= 0:
        return 0.0, []
    pts, why = 0.0, []
    if ws[0] in WEAK_START:
        pts -= 2.0
    else:
        pts += 1.0
        why.append("starts cleanly")
    if re.search(r"[.!?]\s*$", text):
        pts += 1.0
        why.append("ends on a full sentence")
    else:
        pts -= 1.0
    if "?" in text:
        pts += 1.5
        why.append("asks a question")
    if NUMBER.search(text):
        pts += 2.0
        why.append("promises a list")
    hooks = sorted({w for w in ws if w in HOOKS})
    if hooks:
        pts += min(3, len(hooks)) * 0.8
        why.append("hook words: " + ", ".join(hooks[:3]))
    strong = sorted({w for w in ws if w in STRONG})
    if strong:
        pts += min(3, len(strong)) * 0.7
        why.append("strong words: " + ", ".join(strong[:3]))
    rate = len(ws) / dur  # words per second; ~2.5 is lively speech
    pts += max(-1.5, min(1.5, (rate - 2.0) * 1.5))
    if rate >= 2.6:
        why.append("lively pace")
    fillers = sum(1 for w in ws if w in FILLER)
    pts -= min(3.0, fillers * 60 / dur * 0.3)
    if fillers == 0:
        why.append("no um or uh")
    pts -= abs(dur - IDEAL_S) / 15  # 15 s or 45 s cost 1 point against 30 s
    return round(pts, 2), why


def sentences(words: list) -> list[dict]:
    """Word timings ([start, end, word], ...) grouped into sentences. Speech recognition often makes one caption segment
    out of half a minute of fluent speech, which is too coarse to start a clip on the right sentence."""
    out, cur = [], []
    for w in words:
        if len(w) != 3 or w[1] <= w[0] or not str(w[2]).strip():
            continue
        if cur and w[0] - cur[-1][1] > PAUSE_S:   # a long pause ends a sentence even without punctuation
            out.append({"start": cur[0][0], "end": cur[-1][1], "text": " ".join(str(x[2]).strip() for x in cur)})
            cur = []
        cur.append(w)
        if re.search(r"[.!?][\"')\]]*$", str(w[2]).strip()):
            out.append({"start": cur[0][0], "end": cur[-1][1], "text": " ".join(str(x[2]).strip() for x in cur)})
            cur = []
    if cur:
        out.append({"start": cur[0][0], "end": cur[-1][1], "text": " ".join(str(x[2]).strip() for x in cur)})
    return out


def phrases(words: list, start: float, end: float, max_words: int = 6, max_s: float = 3.0) -> list[dict]:
    """Short caption lines for a clip from start to end, from word timings: at most max_words words or max_s seconds a
    line, a new line after a sentence ends or a pause. Times are in the source."""
    out, cur = [], []

    def flush():
        if cur:
            out.append({"start": cur[0][0], "end": cur[-1][1], "text": " ".join(str(x[2]).strip() for x in cur)})
            cur.clear()
    for w in words:
        if len(w) != 3 or w[1] <= w[0] or not str(w[2]).strip() or w[1] <= start or w[0] >= end:
            continue
        if cur and (len(cur) >= max_words or w[1] - cur[0][0] > max_s or w[0] - cur[-1][1] > PAUSE_S):
            flush()
        cur.append([max(w[0], start), min(w[1], end), w[2]])
        if re.search(r"[.!?][\"')\]]*$", str(w[2]).strip()):
            flush()
    flush()
    return out


def wrap(text: str, width: int) -> str:
    """Line breaks so no line is much longer than width characters (the export draws text without wrapping it)."""
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def find(segments: list[dict], count: int = 5, min_s: float = MIN_S, max_s: float = MAX_S, words: list | None = None) -> list[dict]:
    """Best stretches, built from sentences when word timings exist (else from caption segments)."""
    units = sentences(words) if words else []
    segs = [s for s in (units or segments) if s.get("end", 0) > s.get("start", 0) and str(s.get("text", "")).strip()]
    segs.sort(key=lambda s: s["start"])
    cands = []
    for i in range(len(segs)):
        for j in range(i, len(segs)):
            dur = segs[j]["end"] - segs[i]["start"]
            if dur > max_s:
                break
            if dur >= min_s:
                sc, why = score(segs[i:j + 1])
                cands.append({"start": round(segs[i]["start"], 2), "end": round(segs[j]["end"], 2), "score": sc, "reasons": why,
                              "text": " ".join(s["text"].strip() for s in segs[i:j + 1])})
    cands.sort(key=lambda c: (-c["score"], c["start"]))
    picked: list[dict] = []
    for c in cands:
        if len(picked) >= count or c["score"] <= 0:   # nothing worth suggesting is left
            break
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
    return sorted(picked, key=lambda c: -c["score"])
