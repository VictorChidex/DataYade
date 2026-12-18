import json
import os
import subprocess
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DY_DATABASE_URL"] = f"sqlite:///{_tmp}/ch.db"
os.environ["DY_MEDIA_DIR"] = f"{_tmp}/media"
os.environ["DY_RENDER_DIR"] = f"{_tmp}/renders"

import pytest

from app import mediatools
from app.renderer import build_command, chapters_ffmetadata
from app.timeline import Clip, Marker, TextSpec, Timeline, Track


def M(*pairs):
    return [Marker(t=t, label=l) for t, l in pairs]


def test_chapter_text_starts_at_zero_ends_at_the_next_marker_and_names_unlabelled_ones():
    txt = chapters_ffmetadata(M((5, "Middle"), (2, "Intro"), (8, "")), 0, 10)
    assert txt.startswith(";FFMETADATA1\n")
    starts = [int(l.split("=")[1]) for l in txt.splitlines() if l.startswith("START=")]
    ends = [int(l.split("=")[1]) for l in txt.splitlines() if l.startswith("END=")]
    titles = [l.split("=", 1)[1] for l in txt.splitlines() if l.startswith("title=")]
    assert starts == [0, 2000, 5000, 8000] and ends == [2000, 5000, 8000, 10000]
    assert titles == ["Start", "Intro", "Middle", "Chapter 4"], "an opening chapter is added when the first marker is not at 0"


def test_a_marker_at_zero_needs_no_opening_chapter_and_near_duplicates_collapse():
    txt = chapters_ffmetadata(M((0, "Cold open"), (0.02, "dup"), (4, "Next")), 0, 6)
    assert [l.split("=", 1)[1] for l in txt.splitlines() if l.startswith("title=")] == ["Cold open", "Next"]


def test_no_markers_in_the_exported_part_means_no_chapters():
    assert chapters_ffmetadata([], 0, 10) is None
    assert chapters_ffmetadata(M((20, "late")), 0, 10) is None
    assert chapters_ffmetadata(M((9.99, "too close to the end")), 0, 10) is None


def test_range_export_shifts_times_and_keeps_only_markers_inside():
    txt = chapters_ffmetadata(M((1, "before"), (6, "inside"), (9, "also"), (30, "after")), 5, 12)
    starts = [int(l.split("=")[1]) for l in txt.splitlines() if l.startswith("START=")]
    titles = [l.split("=", 1)[1] for l in txt.splitlines() if l.startswith("title=")]
    assert starts == [0, 1000, 4000] and titles == ["Start", "inside", "also"], "relative to the range start, with an opening chapter"


def test_special_characters_in_labels_cannot_break_the_file():
    txt = chapters_ffmetadata(M((1, "a=b;c#d\\e\nf")), 0, 5)
    title = [l for l in txt.splitlines() if l.startswith("title=a")][0]
    assert title == "title=a\\=b\\;c\\#d\\\\e\\"  # the newline was escaped, the rest of the label continues on the next line
    assert txt.count("[CHAPTER]") == 2


needs_ff = pytest.mark.skipif(not (mediatools.available() and mediatools.find_font()), reason="FFmpeg or a font is not available")


def export(tmp_path, markers, window=None, chapters=True, fmt="mp4"):
    tl = Timeline(width=320, height=180, tracks=[Track(id="T1", kind="text", clips=[Clip(id="t", start=0, duration=6, text=TextSpec(content="x"))])], markers=markers)
    out = tmp_path / f"o.{fmt}"
    cmd, _ = build_command(tl, {}, str(out), "libx264", ["-preset", "ultrafast"], mediatools.find_bin("ffmpeg"), mediatools.find_font(), str(tmp_path), None,
                           "" if fmt == "mp4" else fmt, window=window, chapters=chapters)
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-600:]
    p = subprocess.run([mediatools.find_bin("ffprobe"), "-v", "error", "-show_chapters", "-of", "json", str(out)], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)["chapters"]


@needs_ff
def test_the_exported_mp4_carries_the_chapters(tmp_path):
    ch = export(tmp_path, M((2, "Intro"), (4, "Main point")))
    assert [(c["tags"]["title"], round(float(c["start_time"]), 2), round(float(c["end_time"]), 2)) for c in ch] == [("Start", 0.0, 2.0), ("Intro", 2.0, 4.0), ("Main point", 4.0, 6.0)]


@needs_ff
def test_a_project_without_markers_has_no_chapters_and_a_range_export_is_shifted(tmp_path):
    assert export(tmp_path, []) == []
    ch = export(tmp_path, M((1, "early"), (4, "late")), window=(3, 6))
    assert [(c["tags"]["title"], round(float(c["start_time"]), 2)) for c in ch] == [("Start", 0.0), ("late", 1.0)]


@needs_ff
def test_chapters_can_be_switched_off_for_one_export(tmp_path):
    assert len(export(tmp_path, M((2, "Intro")), chapters=True)) == 2
    assert export(tmp_path, M((2, "Intro")), chapters=False) == [], "the markers stay in the project, the file just has no chapter list"


@needs_ff
def test_mp3_exports_carry_chapters_and_wav_exports_do_not(tmp_path):
    ch = export(tmp_path, M((2, "Intro"), (4, "Main point")), fmt="mp3")
    assert [(c["tags"]["title"], round(float(c["start_time"]), 2), round(float(c["end_time"]), 2)) for c in ch] == [("Start", 0.0, 2.0), ("Intro", 2.0, 4.0), ("Main point", 4.0, 6.0)]
    assert export(tmp_path, M((2, "Intro")), fmt="mp3", chapters=False) == []
    ch = export(tmp_path, M((1, "early"), (4, "late")), window=(3, 6), fmt="mp3")
    assert [(c["tags"]["title"], round(float(c["start_time"]), 2)) for c in ch] == [("Start", 0.0), ("late", 1.0)], "range exports shift MP3 chapters too"
    assert export(tmp_path, M((2, "Intro")), fmt="wav") == [], "WAV has no chapter list, so none is written"
