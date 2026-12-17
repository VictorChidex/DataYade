"""Subtitle formatting: split long segments into readable cues, write SRT / WebVTT."""
import re

MAX_CUE_CHARS = 84   # two lines of 42
LINE_CHARS = 42


def split_text(text: str, max_chars: int = MAX_CUE_CHARS) -> list[str]:
    """Break text at word boundaries into pieces of at most max_chars (a single longer word stays whole)."""
    words, out, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def cues(segments: list[dict], max_chars: int = MAX_CUE_CHARS) -> list[tuple[float, float, str]]:
    """One cue per segment; segments longer than max_chars are split with time shared in proportion to length."""
    out = []
    for s in segments:
        text = " ".join(str(s.get("text", "")).split())
        if not text or s["end"] <= s["start"]:
            continue
        parts = split_text(text, max_chars)
        total = sum(len(p) for p in parts) or 1
        t = s["start"]
        for p in parts:
            d = (s["end"] - s["start"]) * len(p) / total
            out.append((t, t + d, p))
            t += d
    return out


def wrap_lines(text: str) -> str:
    return "\n".join(split_text(text, LINE_CHARS)) if len(text) > LINE_CHARS else text


def _ts(sec: float, sep: str) -> str:
    ms = max(0, round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def srt(segments: list[dict]) -> str:
    return "".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{wrap_lines(t)}\n\n" for i, (a, b, t) in enumerate(cues(segments), 1))


def vtt(segments: list[dict]) -> str:
    esc = lambda t: re.sub(r"[&<>]", lambda m: {"&": "&amp;", "<": "&lt;", ">": "&gt;"}[m.group()], t)
    body = "".join(f"{i}\n{_ts(a, '.')} --> {_ts(b, '.')}\n{esc(wrap_lines(t))}\n\n" for i, (a, b, t) in enumerate(cues(segments), 1))
    return "WEBVTT\n\n" + body
