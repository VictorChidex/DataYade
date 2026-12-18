"""Spoken-word highlight in captions: the ASS file libass draws, and a real export frame."""
import subprocess

import numpy as np
import pytest

from app import mediatools
from app.renderer import build_command, highlight_ass, _ass_text
from app.timeline import Clip, TextSpec, Timeline, Track


def cap(**kw):
    spec = {"content": "Local first", "size": 60, "color": "#ffffff", "box": False, "outline": 4, "shadow": 2,
            "highlight": "#ffe600", "words": [(0.0, 0.4), (0.5, 0.9)]} | kw.pop("text", {})
    return Clip(id=kw.pop("id", "t0"), start=kw.pop("start", 1.0), duration=kw.pop("duration", 1.2), text=spec, **kw)


def test_highlighted_needs_a_colour_and_one_timing_per_word():
    assert TextSpec(content="a b", highlight="#ffe600", words=[(0, 1), (1, 2)]).highlighted()
    assert not TextSpec(content="a b c", highlight="#ffe600", words=[(0, 1), (1, 2)]).highlighted(), "text edited to more words"
    assert not TextSpec(content="a b", words=[(0, 1), (1, 2)]).highlighted()
    with pytest.raises(ValueError):
        TextSpec(content="a", highlight="red; drawbox", words=[(0, 1)])   # goes into a subtitle file: only #rrggbb


def test_ass_has_one_event_per_stretch_with_the_spoken_word_coloured():
    ass = highlight_ass([cap()], 1920, 1080, "Arial", 1.117)
    ev = [l for l in ass.splitlines() if l.startswith("Dialogue:")]
    times = [l.split(",")[1:3] for l in ev]
    assert times == [["0:00:01.00", "0:00:01.40"], ["0:00:01.40", "0:00:01.50"], ["0:00:01.50", "0:00:01.90"], ["0:00:01.90", "0:00:02.20"]]
    assert "{\\c&H0000E6FF&}Local{\\c&H00FFFFFF&} first" in ev[0], "first word yellow (ASS colours are blue-green-red)"
    assert "{\\c" not in ev[1].split("}", 1)[1] and "Local first" in ev[1], "between words: plain"
    assert "Local {\\c&H0000E6FF&}first" in ev[2]
    assert "\\an5\\pos(960.0,950.4)" in ev[0], "centred on the position line (no shift given)"
    shifted = highlight_ass([cap()], 1920, 1080, "Arial", 1.117, 0.1)
    assert "\\pos(960.0,944.4)" in shifted, "moved up by the shift, in em of the text size"
    style = next(l for l in ass.splitlines() if l.startswith("Style: c0"))
    assert style.split(",")[1:3] == ["Arial", "67.0"], "size scaled from em to the cell height libass uses"
    assert style.split(",")[15:18] == ["1", "4.0", "2.0"], "outline and shadow kept"


def test_ass_follows_trims_speed_and_clip_edges():
    trimmed = highlight_ass([cap(start=3.0, in_point=0.5, duration=0.6)], 1280, 720, "Arial", 1.117)   # starts at the 2nd word
    ev = [l.split(",")[1:3] for l in trimmed.splitlines() if l.startswith("Dialogue:")]
    assert ev == [["0:00:03.00", "0:00:03.40"], ["0:00:03.40", "0:00:03.60"]], "1st word's time is before the clip: clipped away"
    boxed = highlight_ass([cap(text={"box": True})], 1280, 720, "Arial", 1.117)
    style = next(l for l in boxed.splitlines() if l.startswith("Style: c0")).split(",")
    assert style[15:18] == ["4", "10.0", "0.0"], "one box per line (style 4), padded like drawtext's box"
    assert style[5:7] == ["&HFF000000", "&H73000000"], "no visible glyph outline; the box is black at 55%"


def test_font_metrics_reads_arial():
    from app.renderer import font_metrics
    fam, cell, shift = font_metrics(mediatools.find_font() or "missing.ttf")
    assert fam and 1.0 < cell < 1.5 and 0 < shift < 0.2
    assert font_metrics("missing.ttf") == ("Arial", 1.117, 0.0945)


def test_ass_text_cannot_inject_style_codes():
    assert _ass_text("a{\\pos(0,0)}b\\Nc\nd") == "a(\u2216pos(0,0))b\u2216Nc\\Nd"


def test_export_uses_libass_only_for_highlighted_titles(tmp_path):
    tl = Timeline(width=320, height=180, tracks=[Track(id="T1", kind="text", clips=[
        cap(), Clip(id="t1", start=3, duration=1, text={"content": "plain"}),
        Clip(id="t2", start=5, duration=1, text={"content": "was three words", "highlight": "#ffe600", "words": [(0, 0.3), (0.3, 0.6)]})])])
    cmd, _ = build_command(tl, {}, "x.mp4", "libx264", [], font=mediatools.find_font(), workdir=str(tmp_path), chapters=False)
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert graph.count("drawtext") == 2 and graph.count("subtitles=") == 1, "edited caption falls back to plain drawtext"
    assert (tmp_path / "highlight.ass").read_text(encoding="utf-8").count("Dialogue:") == 4
    assert any(p.suffix.lower() in (".ttf", ".otf", ".ttc") for p in (tmp_path / "fonts").iterdir()), "only the export font is given to libass"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_colours_the_word_being_said(tmp_path):
    ff = mediatools.find_bin("ffmpeg")
    tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[
        cap(start=0, duration=2, text={"content": "Local first", "size": 120, "words": [(0.0, 0.9), (1.0, 1.9)], "outline": 0, "shadow": 0})])])
    out = tmp_path / "hl.mp4"
    cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                           workdir=str(tmp_path), chapters=False)
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)

    def yellow_columns(t):
        raw = subprocess.run([ff, "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        img = np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)
        mask = (img[..., 0] > 180) & (img[..., 1] > 170) & (img[..., 2] < 110)          # yellow: not white, not black
        return np.nonzero(mask.any(axis=0))[0]

    first, second, gap = yellow_columns(0.4), yellow_columns(1.4), yellow_columns(0.95)
    assert len(first) > 40 and len(second) > 40 and len(gap) == 0
    assert first.max() < second.min(), "the yellow moves from the first word to the second"
    assert first.min() > 40 and second.max() < 600, "the line sits inside the frame"
