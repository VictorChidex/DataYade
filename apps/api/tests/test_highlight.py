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


def test_captions_animate_frame_by_frame_with_the_caption_styles():
    from app.renderer import caption_motion
    # slide up over 0.4 s at 10 frames a second: one event per frame while it comes in, then the word events as before
    ass = highlight_ass([cap(fade_in=0.4, in_style="slide-up")], 1920, 1080, "Arial", 1.117, fps=10)
    ev = [l for l in ass.splitlines() if l.startswith("Dialogue:")]
    starts = [l.split(",")[1] for l in ev]
    assert starts[:4] == ["0:00:01.10", "0:00:01.20", "0:00:01.30", "0:00:01.40"], "the first frame is fully clear and left out"
    ys = [float(l.split("\\pos(")[1].split(",")[1].split(")")[0]) for l in ev[:4]]
    assert ys[0] > ys[1] > ys[2] and ys[3] == 950.4, "comes up from below and lands on its line"
    assert "\\1a&H" in ev[0] and "\\1a" not in ev[3], "see-through while coming in, solid once in"
    # a box keeps its own see-through-ness, scaled by the fade
    boxed = highlight_ass([cap(fade_in=0.4, text={"box": True, "box_color": "#112233", "box_opacity": 0.5})], 1920, 1080, "Arial", 1.117, fps=10)
    half = next(l for l in boxed.splitlines() if l.startswith("Dialogue: 3,0:00:01.20,"))   # the caption sits on layer 3, over room for a glow and 3D sides
    assert "\\1a&H80&" in half and "\\3a&HFF&" in half and "\\4a&HC0&" in half   # letters 50%, invisible outline stays, box 25%
    # styles captions don't have fade instead; flicker leaves out the frames it is off
    assert caption_motion(cap(fade_in=1, in_style="typewriter"), 0.5) == caption_motion(cap(fade_in=1, in_style="fade"), 0.5)
    assert caption_motion(cap(fade_in=1, in_style="flicker"), 0.05)[0] == 0 and caption_motion(cap(fade_in=1, in_style="flicker"), 0.12)[0] == 1
    op, dx, dy, sc, blur = caption_motion(cap(fade_in=1, in_style="zoom"), 0.5)
    assert 0.6 < sc < 1.1 and op == 1
    assert caption_motion(cap(fade_out=0.5, out_style="blur", duration=2), 1.75)[4] == pytest.approx(0.25 * 0.25)
    assert caption_motion(cap(fade_in=0.5, fade_out=0.5, duration=2), 1.0) == (1.0, 0.0, 0.0, 1.0, 0.0)
    plain = highlight_ass([cap()], 1920, 1080, "Arial", 1.117)
    assert "\\1a" not in plain and "\\fscx" not in plain, "no motion: no extra codes"


def test_real_export_slides_a_caption_in_and_fades_it_out(tmp_path):
    ff = mediatools.find_bin("ffmpeg")
    tl = Timeline(width=640, height=360, fps=25, tracks=[Track(id="T1", kind="text", clips=[
        cap(start=0, duration=2, fade_in=0.6, in_style="slide-up", fade_out=0.6, out_style="fade",
            text={"content": "Local first", "size": 120, "words": [(0.0, 0.9), (1.0, 1.9)], "outline": 0, "shadow": 0})])])
    out = tmp_path / "hl.mp4"
    cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                           workdir=str(tmp_path), chapters=False)
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)

    def lit(t):
        raw = subprocess.run([ff, "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        img = np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)
        mask = img.max(axis=2) > 60
        rows = np.nonzero(mask.any(axis=1))[0]
        return (rows.min() + rows.max()) / 2 if len(rows) else None, img[mask].max(axis=1).mean() if mask.any() else 0

    (y_mid, b_mid), (y_rest, b_rest), (_, b_out) = lit(0.2), lit(1.0), lit(1.85)
    assert y_rest == pytest.approx(0.88 * 360, abs=14)
    assert y_mid > y_rest + 20, "still coming up from below a third of the way in"
    assert b_mid < b_rest - 30 and b_out < b_rest - 60, "see-through while coming in and going out"


def test_glowing_captions_get_a_glow_layer_under_each_event():
    lines = lambda spec: [l for l in highlight_ass([cap(text=spec)], 1920, 1080, "Arial", 1.117).splitlines() if l.startswith("Dialogue:")]  # noqa: E731
    plain, glow = lines({}), lines({"glow": 20, "glow_color": "#00e5ff"})
    assert len(glow) == 2 * len(plain), "one glow event per caption event"
    under = [l for l in glow if l.startswith("Dialogue: 1,")]
    assert under and all("\\1c&H00FFE500&" in l and "\\blur10.00" in l and "\\shad0" in l for l in under)
    assert all("0000E6FF" not in l.split("}", 1)[1] for l in under), "the spoken word glows in the glow colour, not its highlight"
    duo = lines({"glow": 20, "glow_color": "#00e5ff", "glow_outer": "#ff0000"})
    assert len(duo) == 3 * len(plain) and all("\\blur20.00" in l for l in duo if l.startswith("Dialogue: 0,"))
    boxed = lines({"glow": 20, "box": True})
    assert len(boxed) == 3 * len(plain), "a box keeps its glow (since v1.247.0): the box alone, the glow, the caption"
    assert [l.split(",")[3] for l in boxed[:3]] == ["c0", "c0n", "c0n"] and "\\1a&HFF&" in boxed[0], "the box first, with see-through letters"
    assert [l.split(",")[0] for l in duo[:3]] == ["Dialogue: 0", "Dialogue: 1", "Dialogue: 3"], "lowest layer first"


def test_3d_captions_get_side_copies_farthest_first():
    lines = lambda spec: [l for l in highlight_ass([cap(text=spec)], 1920, 1080, "Arial", 1.117).splitlines() if l.startswith("Dialogue:")]  # noqa: E731
    plain = lines({})
    deep = lines({"extrude": 4, "extrude_color": "#ff0000", "extrude_dir": "down-right", "glow": 10})
    first = [l for l in deep if ",0:00:01.00," in l]
    assert [l.split(",")[0] for l in first] == ["Dialogue: 1"] + ["Dialogue: 2"] * 4 + ["Dialogue: 3"], "glow, 4 sides, then the caption"
    pos = lambda l: tuple(float(v) for v in l.split("\\pos(")[1].split(")")[0].split(","))  # noqa: E731
    cx, cy = pos(first[-1])
    assert [round(pos(l)[0] - cx, 1) for l in first[1:5]] == [4.0, 3.0, 2.0, 1.0], "stepped out to the full depth, farthest first"
    assert all("\\1c&H000000FF&" in l and "0000E6FF" not in l for l in first[1:5]), "every side all in the side colour"
    assert len(deep) == 6 * len(plain)
    assert len(lines({"extrude": 4, "box": True})) == 6 * len(plain), "the box, 4 sides and the caption"
    assert len(lines({"box": True})) == len(plain), "a plain boxed caption stays one event"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_draws_3d_sides_on_a_highlighted_caption_like_a_title(tmp_path):
    ff = mediatools.find_bin("ffmpeg")

    def frame(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)

    look = {"content": "Local first", "size": 90, "color": "#ffffff", "box": False, "outline": 0, "shadow": 0,
            "extrude": 18, "extrude_color": "#ff0000", "extrude_dir": "down-right"}
    words = {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    title, caption = frame(look, "title"), frame(look | words, "caption")
    red = lambda img: (img[..., 0] > 150) & (img[..., 1] < 90) & (img[..., 2] < 90)  # noqa: E731
    print("red pixels: title", int(red(title).sum()), "caption", int(red(caption).sum()))
    assert red(caption).sum() > 500
    assert 0.8 < red(caption).sum() / red(title).sum() < 1.25, "about as much side as the same title drawn by drawtext"
    (ty, tx), (cy, cx) = np.argwhere(red(title)).mean(axis=0), np.argwhere(red(caption)).mean(axis=0)
    print("red centre: title", round(tx, 1), round(ty, 1), "caption", round(cx, 1), round(cy, 1))
    assert abs(tx - cx) < 4 and abs(ty - cy) < 6, "the sides sit where the title's do (libass places the line a few px higher)"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_glows_a_highlighted_caption_like_a_title(tmp_path):
    ff = mediatools.find_bin("ffmpeg")

    def frame(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)

    look = {"content": "Local first", "size": 90, "color": "#ffffff", "box": False, "outline": 0, "shadow": 0, "glow": 30, "glow_color": "#00e5ff"}
    words = {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    title, caption, bare = frame(look, "title"), frame(look | words, "caption"), frame(look | words | {"glow": 0}, "bare")
    cyan = lambda img: int(((img[..., 2] > 60) & (img[..., 1] > 60) & (img[..., 0] < 0.6 * img[..., 2])).sum())   # noqa: E731
    print("cyan pixels: title", cyan(title), "caption", cyan(caption), "no glow", cyan(bare))
    assert cyan(bare) == 0 and cyan(caption) > 1000
    assert 0.7 < cyan(caption) / cyan(title) < 1.4, "about as much glow as the same title drawn by drawtext (measured 1700 / 1606)"
    yellow = (caption[..., 0] > 180) & (caption[..., 1] > 170) & (caption[..., 2] < 110)
    assert yellow.sum() > 200, "the spoken word is still coloured on top"


def test_spaced_captions_put_each_line_in_its_own_place():
    def lines(spec):
        return [l for l in highlight_ass([cap(text={"content": "Local\nfirst", "outline": 0, "shadow": 0} | spec)], 1920, 1080, "Arial", 1.0).splitlines()
                if l.startswith("Dialogue:")]
    ys = lambda ev: [float(l.split("\\pos(")[1].split(",")[1].split(")")[0]) for l in ev]  # noqa: E731
    one = lines({})
    assert len(one) == 4 and all("\\N" in l for l in one), "no spacing: one event per moment, as before"
    spaced = lines({"line_spacing": 40})
    assert len(spaced) == 8 and not any("\\N" in l for l in spaced), "a line each"
    first = [l for l in spaced if ",0:00:01.00," in l]
    assert "Local" in first[0] and "first" not in first[0] and first[1].endswith("first")
    assert "0000E6FF" in first[0] and "0000E6FF" not in first[1], "the highlight stays on the word being said"
    (y0, y1), mid = ys(first), ys(one)[0]
    assert y1 - y0 == pytest.approx(60 + 40) and (y0 + y1) / 2 == pytest.approx(mid), "a font size plus the spacing apart, about the same middle"
    assert len(lines({"line_spacing": 40, "box": True})) == 4, "a boxed caption keeps one box: no split"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_spaces_caption_lines_like_a_title(tmp_path):
    ff = mediatools.find_bin("ffmpeg")

    def gaps(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        rows = np.nonzero((np.frombuffer(raw, np.uint8).reshape(360, 640, 3).max(axis=2) > 120).any(axis=1))[0]
        breaks = [b for a, b in zip(rows, rows[1:]) if b > a + 1]
        assert len(breaks) == 1, breaks           # two lines of text, one gap
        return int(breaks[0] - rows[0])          # from the top of line 1 to the top of line 2

    look = {"content": "HIGH\nHIGH", "size": 90, "color": "#ffffff", "box": False, "outline": 0, "shadow": 0, "position": "center"}
    words = {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    for ls, grow in ((60, 20), (-30, -9)):       # 60 and -30 px on a 1080-high canvas, at 360 high
        title = gaps(look | {"line_spacing": ls}, f"t{ls}") - gaps(look, f"t0{ls}")
        caption = gaps(look | words | {"line_spacing": ls}, f"c{ls}") - gaps(look | words, f"c0{ls}")
        print("spacing", ls, "title grows", title, "caption grows", caption)
        assert abs(title - grow) <= 1 and abs(caption - grow) <= 1, "the lines move apart (or together) as much as a title's"


def test_captions_move_sideways_and_turn():
    from app.renderer import angle_at
    lines = lambda spec, **kw: [l for l in highlight_ass([cap(text=spec, **kw)], 1920, 1080, "Arial", 1.117, fps=10).splitlines() if l.startswith("Dialogue:")]  # noqa: E731
    side = lines({"offset_x": -0.25})
    assert all("\\pos(480.0," in l for l in side) and not any("\\frz" in l for l in side), "a quarter left, not turned"
    tilted = lines({"rotate": 30, "extrude": 3, "glow": 8})
    assert all("\\frz-30.00" in l and "\\org(960.0,950.4)" in l for l in tilted), "every copy turns about the caption's middle"
    spun = lines({"spin": [{"t": 0, "angle": 0, "curve": "out"}, {"t": 0.5, "angle": 90}]})
    starts = [l.split(",")[1] for l in spun]
    assert starts[:6] == ["0:00:01.00", "0:00:01.10", "0:00:01.20", "0:00:01.30", "0:00:01.40", "0:00:01.50"], "an event per frame while it turns"
    turns = [float(l.split("\\frz")[1].split("}")[0].split("\\")[0]) if "\\frz" in l else 0.0 for l in spun]
    assert turns[0] == 0 and turns[1] == pytest.approx(-90 * (1 - 0.8 ** 3), abs=0.01) and turns[-1] == -90.0, "with its curve, held at the end"
    sp = TextSpec(content="x", spin=[{"t": 1, "angle": 10}, {"t": 2, "angle": 50, "curve": "back"}, {"t": 3, "angle": 0}])
    assert (angle_at(sp, 0), angle_at(sp, 1.5), angle_at(sp, 9)) == (10, 30, 0)


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_turns_and_moves_a_caption_like_a_title(tmp_path):
    ff = mediatools.find_bin("ffmpeg")

    def shape(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        ys, xs = np.nonzero(np.frombuffer(raw, np.uint8).reshape(360, 640, 3).max(axis=2) > 120)
        return (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2, xs.max() - xs.min(), ys.max() - ys.min()

    look = {"content": "Local first", "size": 60, "color": "#ffffff", "box": False, "outline": 0, "shadow": 0, "position": "center",
            "offset_x": 0.2, "rotate": 90}
    words = {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    (tx, ty, tw, th), (cx, cy, cw, ch) = shape(look, "title"), shape(look | words, "caption")
    print("title", tx, ty, tw, th, "caption", cx, cy, cw, ch)
    assert ch > 3 * cw, "turned a quarter: taller than wide"
    assert abs(cx - tx) < 4 and abs(cy - ty) < 6, "in the same place as the title (a fifth right of the middle)"
    assert abs(ch - th) < 8 and abs(cw - tw) < 6, "the same size"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_draws_coloured_soft_shadows_on_titles_and_captions(tmp_path):
    ff = mediatools.find_bin("ffmpeg")

    def frame(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)

    look = {"content": "Local first", "size": 90, "color": "#ffffff", "box": False, "outline": 0, "position": "center",
            "shadow": 12, "shadow_color": "#ff0000"}
    words = {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    reddish = lambda img: (img[..., 0] > 40) & (img[..., 0] > img[..., 1] + 25) & (img[..., 0] > img[..., 2] + 25)  # noqa: E731
    sharp, soft, cap_soft = frame(look, "sharp"), frame(look | {"shadow_blur": 24}, "soft"), frame(look | words | {"shadow_blur": 24}, "cap")
    black = frame(look | {"shadow_color": "#000000"}, "black")
    peak = lambda img: int(np.percentile(img[..., 0][reddish(img)], 90))  # noqa: E731   (most of a thin shadow is edges)
    print("red pixels: sharp", int(reddish(sharp).sum()), "soft", int(reddish(soft).sum()), "caption", int(reddish(cap_soft).sum()),
          "peaks", peak(sharp), peak(soft), peak(cap_soft))
    assert reddish(black).sum() == 0 and reddish(sharp).sum() > 300, "the shadow takes its colour"
    assert 170 < peak(sharp) < 215, "75% solid red (191) on black (measured 189)"
    assert reddish(soft).sum() > 1.3 * reddish(sharp).sum() and peak(soft) < peak(sharp), "softness spreads it wider and fainter"
    assert 0.6 < reddish(cap_soft).sum() / reddish(soft).sum() < 1.6, "a caption's soft shadow is about the same"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_keeps_a_boxed_captions_glow_over_its_box(tmp_path):
    ff = mediatools.find_bin("ffmpeg")

    def frame(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)

    look = {"content": "Local first", "size": 90, "color": "#ffffff", "box": True, "box_color": "#404040", "box_opacity": 1.0,
            "outline": 0, "shadow": 0, "position": "center", "glow": 30, "glow_color": "#00e5ff",
            "highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    img, plain = frame(look, "glow"), frame(look | {"glow": 0}, "plain")
    grey = lambda im: int(((abs(im[..., 0] - 64) < 10) & (abs(im[..., 1] - 64) < 10) & (abs(im[..., 2] - 64) < 10)).sum())  # noqa: E731
    cyan = lambda im: int(((im[..., 2] > 100) & (im[..., 1] > 100) & (im[..., 0] < 0.6 * im[..., 2])).sum())  # noqa: E731
    print("box pixels", grey(plain), grey(img), "cyan", cyan(plain), cyan(img))
    lit = lambda im: im.max(axis=2) > 40  # noqa: E731
    assert grey(plain) > 5000 and grey(img) > 1000, "the box is still there (the glow tints much of it)"
    assert (lit(img) & lit(plain)).sum() > 0.97 * lit(plain).sum(), "all of the box's area is still drawn"
    assert cyan(plain) == 0 and cyan(img) > 800, "and the glow shows over it"
    yellow = (img[..., 0] > 180) & (img[..., 1] > 170) & (img[..., 2] < 110)
    assert yellow.sum() > 200, "with the spoken word coloured on top"


@pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not installed")
def test_real_export_points_the_shadow_any_way_and_at_any_strength(tmp_path):
    """shadow_dir moves the drop shadow: the red shadow's middle sits up-left of the white letters' middle with
    "up-left" and down-right by default (in captions: moved the same amount between the two), for titles and highlighted captions, sharp and soft. shadow_opacity 1 draws it
    solid (red near 255 where it shows) instead of 75%."""
    ff = mediatools.find_bin("ffmpeg")

    def frame(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)

    look = {"content": "Local first", "size": 90, "color": "#ffffff", "box": False, "outline": 0, "position": "center",
            "shadow": 12, "shadow_color": "#ff0000"}
    words = {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]}
    reddish = lambda img: (img[..., 0] > 40) & (img[..., 0] > img[..., 1] + 25) & (img[..., 0] > img[..., 2] + 25)  # noqa: E731
    white = lambda img: (img > 200).all(axis=-1)  # noqa: E731

    def offset(img):
        ry, rx = np.nonzero(reddish(img))
        wy, wx = np.nonzero(white(img))
        return float(rx.mean() - wx.mean()), float(ry.mean() - wy.mean())

    for kind, extra in (("title", {}), ("caption", words)):
        for soft in (0, 12):
            base = look | extra | {"shadow_blur": soft}
            dr, ul = offset(frame(base, f"{kind}{soft}dr")), offset(frame(base | {"shadow_dir": "up-left"}, f"{kind}{soft}ul"))
            print(kind, "soft" if soft else "sharp", "down-right", dr, "up-left", ul)
            # (in a caption the highlighted word is yellow, so "white" is only part of the line: compare the two ways)
            assert dr[0] - ul[0] > 6 and dr[1] - ul[1] > 6, (kind, soft, dr, ul)
            if kind == "title":
                assert dr[0] > 2 and dr[1] > 2 and ul[0] < -2 and ul[1] < -2, (dr, ul)
    solid, usual = frame(look | {"shadow_opacity": 1.0}, "solid"), frame(look, "usual")
    peak = lambda img: int(np.percentile(img[..., 0][reddish(img)], 90))  # noqa: E731
    print("red peaks: solid", peak(solid), "usual", peak(usual))
    assert peak(solid) > 235 and peak(usual) < 215
    with pytest.raises(Exception):
        TextSpec(content="x", shadow_opacity=0)


def test_real_export_points_the_shadow_at_any_angle(tmp_path):
    """shadow_angle 0 puts the red shadow right of the white letters (not below), 90 below (not beside), 180 left and
    270 above, for a sharp title, a soft title and a caption; 45 matches the down-right direction; it overrides shadow_dir."""
    from app.timeline import TextSpec
    t = TextSpec(content="x", shadow=10, shadow_angle=45, shadow_dir="up")
    assert t.shadow_xy() == TextSpec(content="x", shadow=10).shadow_xy() and TextSpec(content="x", shadow=10, shadow_angle=90).shadow_xy()[0] == 0
    ff = mediatools.find_bin("ffmpeg")

    def frame(text, name):
        (tmp_path / name).mkdir()
        tl = Timeline(width=640, height=360, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=2, text=text)])])
        out = tmp_path / f"{name}.mp4"
        cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], ffmpeg=ff, font=mediatools.find_font(),
                               workdir=str(tmp_path / name), chapters=False)
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        raw = subprocess.run([ff, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(360, 640, 3).astype(int)

    look = {"content": "Local first", "size": 90, "color": "#ffffff", "box": False, "outline": 0, "position": "center",
            "shadow": 12, "shadow_color": "#ff0000", "shadow_opacity": 1.0}
    reddish = lambda img: (img[..., 0] > 40) & (img[..., 0] > img[..., 1] + 25) & (img[..., 0] > img[..., 2] + 25)  # noqa: E731
    white = lambda img: (img > 200).all(axis=-1)  # noqa: E731

    def offset(img):
        ry, rx = np.nonzero(reddish(img))
        wy, wx = np.nonzero(white(img))
        return float(rx.mean() - wx.mean()), float(ry.mean() - wy.mean())

    for kind, extra in (("sharp", {}), ("soft", {"shadow_blur": 10}), ("caption", {"highlight": "#ffe600", "words": [(0.0, 0.9), (1.0, 1.9)]})):
        got = {a: offset(frame(look | extra | {"shadow_angle": a}, f"{kind}{a}")) for a in (0, 90, 180, 270)}
        print(kind, got)
        if kind == "caption":   # the yellow word skews "white": compare opposite angles
            assert got[0][0] - got[180][0] > 8 and got[90][1] - got[270][1] > 8, got
            continue
        assert got[0][0] > 4 and abs(got[0][1]) < 2, got
        assert got[90][1] > 4 and abs(got[90][0]) < 2, got
        assert got[180][0] < -4 and got[270][1] < -4, got
