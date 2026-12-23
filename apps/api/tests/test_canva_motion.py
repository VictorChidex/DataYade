"""Wipes for clips (line, circle, colour) and the extra title animations (line by line, stomp, bounce, tumble, flicker,
wipe) and while-showing motion (breathe), measured on real exports."""
import subprocess
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import mediatools
from app.main import app
from app.timeline import Timeline
from tests.signup import register

pytestmark = pytest.mark.skipif(not mediatools.available(), reason="FFmpeg not here")
FF = mediatools.find_bin("ffmpeg")
W, H = 320, 180


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    d = tmp_path_factory.mktemp("cm")
    with TestClient(app) as c:
        h = {"Authorization": f"Bearer {register(c, json={'email': 'canva-motion@x.com', 'password': 'correct-horse-1'}).json()['access_token']}"}
        w = c.get("/api/v1/workspaces", headers=h).json()[0]["id"]
        ids = {}
        for col in ("red", "blue"):
            p = d / f"{col}.mp4"
            subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={col}:s={W}x{H}:r=25:d=3", "-pix_fmt", "yuv420p", str(p)], check=True)
            ids[col] = c.post(f"/api/v1/workspaces/{w}/assets", files={"file": (f"{col}.mp4", open(p, "rb"))}, headers=h).json()["id"]
        yield c, h, w, ids


def _export(ctx, tracks, at):
    c, h, w, _ = ctx
    p = c.post(f"/api/v1/workspaces/{w}/projects", json={"name": "Cm"}, headers=h).json()
    url = f"/api/v1/workspaces/{w}/projects/{p['id']}"
    r = c.patch(url, json={"document": {"width": W, "height": H, "fps": 25, "tracks": tracks}, "base_revision": 1}, headers=h)
    assert r.status_code == 200, r.text
    jid = c.post(url + "/render", json={"hardware": False}, headers=h).json()["id"]
    end = time.time() + 180
    while (j := c.get(f"/api/v1/workspaces/{w}/jobs/{jid}", headers=h).json())["status"] not in ("done", "failed") and time.time() < end:
        time.sleep(0.3)
    assert j["status"] == "done", j
    data = c.get(f"/api/v1/workspaces/{w}/assets/{j['result_asset_id']}/content", headers=h).content
    return [subprocess.run([FF, "-v", "error", "-i", "pipe:0", "-ss", f"{s:.3f}", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           input=data, capture_output=True, check=True).stdout for s in at]


def _px(frame, x, y):
    i = (y * W + x) * 3
    return frame[i], frame[i + 1], frame[i + 2]


def _kind(p):
    r, g, b = p
    return "red" if r > 150 and g < 100 and b < 100 else "blue" if b > 150 and r < 100 and g < 100 else \
        "green" if g > 150 and r < 100 and b < 100 else "other"


def _row(frame, y=H // 2):
    return [_kind(_px(frame, x, y)) for x in range(W)]


def _box(frame, lo=60):
    xs, ys = [], []
    for i in range(0, len(frame), 3):
        if frame[i] > lo and frame[i + 1] > lo and frame[i + 2] > lo:
            xs.append((i // 3) % W); ys.append((i // 3) // W)
    return (max(xs) - min(xs), max(ys) - min(ys), (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, len(xs)) if xs else (0, 0, 0, 0, 0)


def test_title_only_styles():
    doc = {"tracks": [{"id": "v", "kind": "video", "clips": [{"id": "a", "asset_id": "x", "start": 0, "duration": 2, "fade_in": 1, "in_style": "bounce"}]}]}
    with pytest.raises(ValidationError):
        Timeline.model_validate(doc)
    doc["tracks"][0]["clips"][0]["in_style"] = "circle"
    Timeline.model_validate(doc)


def test_clip_wipes(ctx):
    ids = ctx[3]
    red = lambda cid, start, **k: {"id": cid, "asset_id": ids["red"], "start": start, "duration": 1, "fade_in": 1, **k}   # noqa: E731
    tracks = [{"id": "b", "kind": "video", "clips": [{"id": "B", "asset_id": ids["blue"], "start": 0, "duration": 3}]},
              {"id": "r", "kind": "video", "clips": [red("L", 0, in_style="wipe-right"), red("C", 1, in_style="circle"),
                                                    red("K", 2, in_style="color-right", wipe_color="#00ff00")]}]
    line, circle, colour = _export(ctx, tracks, at=(0.5, 1.5, 2.5))
    row = _row(line)   # halfway: the edge (smoothstep 0.5 → 53% with its soft part) has crossed half the frame from the left
    assert row[:int(W * 0.44)].count("red") > W * 0.42 and row[int(W * 0.56):].count("blue") > W * 0.42, row.count("red")
    # the circle has opened to about half of the half-diagonal: the middle is the new clip, the corners are not yet
    assert _kind(_px(circle, W // 2, H // 2)) == "red" and _kind(_px(circle, W // 2 + 40, H // 2)) == "red"
    assert _kind(_px(circle, 5, 5)) == "blue" and _kind(_px(circle, W - 5, H - 5)) == "blue"
    # colour wipe: green band leading (0.38 → 0.68 of the width), the new clip behind it, the old one ahead
    row = _row(colour)
    assert row[int(W * 0.2)] == "red" and row[int(W * 0.53)] == "green" and row[int(W * 0.85)] == "blue", (row[64], row[170], row[272])


def test_colour_wipe_band_stays_on_the_title(ctx):
    """A title's colour band crosses only the title: never above or below it, and gone once the wipe is done (it used
    to rest past the title's right edge, the full height of the picture, for the rest of the title)."""
    ids = ctx[3]
    tracks = [{"id": "b", "kind": "video", "clips": [{"id": "B", "asset_id": ids["blue"], "start": 0, "duration": 2}]},
              {"id": "t", "kind": "text", "clips": [{"id": "T", "start": 0, "duration": 2, "fade_in": 0.6, "in_style": "color-right", "wipe_color": "#00ff00",
                                                     "text": {"content": "HHHH", "size": 120, "position": "bottom", "box": False}}]}]
    mid, done = _export(ctx, tracks, at=(0.3, 1.2))
    greens = lambda fr: [(x, y) for y in range(H) for x in range(W) if _kind(_px(fr, x, y)) == "green"]   # noqa: E731
    g = greens(mid)
    assert g, "the band shows while the title wipes in"
    assert min(y for _, y in g) > H * 0.55, "only at the title's height (near the bottom), not up the picture"
    assert not greens(done), "no band left once the wipe is done"


def test_title_animations(ctx):
    def t(cid, start, content="HHHH", dur=1, **k):
        return {"id": cid, "start": start, "duration": dur, "fade_in": k.pop("fade_in", 1),
                "text": {"content": content, "size": 160, "position": "center", "box": False, **k.pop("text", {})}, **k}
    clips = [t("Li", 0, "HH\nHH", in_style="lines"), t("St", 1, in_style="stomp", fade_in=0.5), t("Fl", 2, in_style="flicker"),
             t("Tu", 3, in_style="tumble"), t("Wi", 4, in_style="wipe-right"),
             t("Br", 5, dur=3, fade_in=0, text={"loop": "breathe"}), t("Bo", 8, in_style="bounce")]
    f = _export(ctx, [{"id": "t", "kind": "text", "clips": clips}],
                at=(0.25, 0.9, 1.25, 1.9, 2.22, 2.31, 3.5, 3.95, 4.5, 4.95, 5.6, 6.8, 8.12, 8.95))
    lines_early, lines_done, stomp, stomp_done, fl_off, fl_on, tumble, tumble_done, wipe, wipe_done, big, small, bounce, bounce_done = (_box(x) for x in f)
    assert lines_early[1] < 0.6 * lines_done[1] and lines_early[3] < lines_done[3], (lines_early, lines_done)   # only the top line yet
    assert 1.8 < stomp[0] / stomp_done[0] < 2.4 or stomp[0] >= W - 2, (stomp, stomp_done)   # 2.1x (or wider than the frame)
    assert fl_off[4] == 0 and fl_on[4] > 50                                               # neon: off, then on
    assert tumble[1] > 1.5 * tumble_done[1] and tumble[2] < tumble_done[2], (tumble, tumble_done)   # turned, coming from the left
    assert wipe[0] < 0.75 * wipe_done[0] and wipe[2] < wipe_done[2] - 5, (wipe, wipe_done)  # revealed from the left
    assert 1.05 < big[0] / small[0] < 1.12, (big, small)                                  # breathing: 104% then 96%
    assert bounce[3] < bounce_done[3] - 20 and abs(bounce_done[3] - H / 2) < 6, (bounce, bounce_done)   # dropping in from above


def _box_in(frame, x0, x1, lo=60):
    ys, n = [], 0
    for y in range(H):
        for x in range(int(x0), int(x1)):
            i = (y * W + x) * 3
            if frame[i] > lo and frame[i + 1] > lo and frame[i + 2] > lo:
                ys.append(y); n += 1
    return ((min(ys) + max(ys)) / 2, n) if ys else (None, 0)


def test_rise_word_by_word(ctx):
    from app.renderer import rise_tiles, rise_times
    assert rise_times(3, 2.0) == [(0.0, 0.8), (0.6, 0.8), (1.2, 0.8)] and rise_times(1, 1.0) == [(0.0, 1.0)]
    tiles = rise_tiles("ab cd\n\nef", lambda s: 10 * len(s), lambda line: 50 - 5 * len(line), [20, 40, 60], 100, 80)
    assert [t[:4] for t in tiles] == [(0, 0, 50, 30), (50, 0, 50, 30), (0, 30, 100, 20), (0, 50, 100, 30)]   # cut in the space; covers it all
    assert [t[4] for t in tiles] == [True, True, False, True]
    clip = {"id": "R", "start": 0, "duration": 3, "fade_in": 2, "in_style": "rise",
            "text": {"content": "HH HH HH", "size": 160, "position": "center", "box": False}}
    early, mid, done = _export(ctx, [{"id": "t", "kind": "text", "clips": [clip]}], at=(0.3, 0.8, 2.5))
    full = _box(done)
    a, b = full[2] - full[0] / 2, full[2] + full[0] / 2
    third = [(a + (b - a) * i / 3, a + (b - a) * (i + 1) / 3) for i in range(3)]
    w = [[_box_in(fr, *third[i], lo=30) for i in range(3)] for fr in (early, mid, done)]
    assert w[0][0][1] > 30 and w[0][1][1] == 0 and w[0][2][1] == 0, w[0]          # only the first word yet
    assert w[1][1][1] > 30 and w[1][2][1] == 0, w[1]                                # the second is on its way, the third not yet
    assert w[1][1][0] > w[1][0][0] + 4, w[1]                                        # ... and still lower than the first (about 7 px)
    assert abs(w[2][0][0] - w[2][2][0]) < 1 and abs(w[2][0][0] - H / 2) < 6, w[2]   # all landed on one line


def _height_in(frame, x0, x1, lo=30):
    """How many rows have a bright pixel between columns x0 and x1, and the middle row of them."""
    rows = [y for y in range(H) if any(min(_px(frame, x, y)) > lo for x in range(int(x0), int(x1)))]
    return (len(rows), (rows[0] + rows[-1]) / 2) if rows else (0, None)


def test_burst_words_pop_in_one_by_one(ctx):
    from app.renderer import burst_scale, word_centres
    assert abs(burst_scale(0)) < 1e-9 and abs(burst_scale(1) - 1) < 1e-9
    assert 1.08 < max(burst_scale(i / 100) for i in range(101)) < 1.12          # overshoots about 10%, then settles
    assert word_centres("ab cd\n\nef", lambda s: 10 * len(s), lambda line: 50 - 5 * len(line), [20, 40, 60], 80) == [(35.0, 20), (65.0, 20), (50.0, 60)]
    clip = {"id": "B", "start": 0, "duration": 3, "fade_in": 2, "in_style": "burst",
            "text": {"content": "HH HH HH", "size": 160, "position": "center", "box": False}}
    # word 2 starts at 0.6 s and takes 0.8 s: small at 0.7 s, past full size at 0.95 s
    small, big, done = _export(ctx, [{"id": "t", "kind": "text", "clips": [clip]}], at=(0.7, 0.95, 2.5))
    full = _box(done)
    a, b = full[2] - full[0] / 2, full[2] + full[0] / 2
    third = [(a + (b - a) * i / 3, a + (b - a) * (i + 1) / 3) for i in range(3)]
    mid = (third[1][0] + 3, third[1][1] - 3)                                      # inside word 2, clear of its neighbours
    h_small, h_big, h_done = (_height_in(fr, *mid) for fr in (small, big, done))
    print("word 2 heights", h_small, h_big, h_done)
    assert 0 < h_small[0] < 0.75 * h_done[0], (h_small, h_done)                  # growing in
    assert h_big[0] > h_done[0], (h_big, h_done)                                  # past full size
    assert abs(h_small[1] - h_done[1]) <= 1.5 and abs(h_big[1] - h_done[1]) <= 1.5   # growing about its middle
    assert _height_in(small, third[2][0] + 3, third[2][1] - 3)[0] == 0           # word 3 not yet
    assert abs(_height_in(big, third[0][0] + 3, third[0][1] - 3)[0] - _height_in(done, third[0][0] + 3, third[0][1] - 3)[0]) <= 1   # word 1 settled


def test_blur_in_and_out(ctx):
    from app.renderer import blur_commands, blur_sigma
    from app.timeline import Clip
    c = Clip.model_validate({"id": "b", "start": 0, "duration": 3, "fade_in": 1, "fade_out": 1, "in_style": "blur", "out_style": "blur",
                             "text": {"content": "x"}})
    assert blur_sigma(c, 0, 100) == 25 and blur_sigma(c, 0.5, 100) == 25 * 0.25 and blur_sigma(c, 1.5, 100) == 0
    assert blur_sigma(c, 2.5, 100) == 25 * 0.25 and blur_sigma(c, 3, 100) == 25
    cmds = blur_commands(c, 100, 10, "gblur@t3").split(";")
    assert cmds[0] == "0.0000 gblur@t3 sigma 25.00" and "1.0000 gblur@t3 sigma 0.00" in cmds and cmds[-1].endswith("sigma 25.00")
    clip = {"id": "B", "start": 0, "duration": 3, "fade_in": 1, "out_style": "blur", "fade_out": 1, "in_style": "blur",
            "text": {"content": "HH", "size": 160, "position": "center", "box": False}}
    fuzzy, sharp, going = _export(ctx, [{"id": "t", "kind": "text", "clips": [clip]}], at=(0.3, 1.5, 2.8))
    peak = lambda fr: max(fr[i] for i in range(0, len(fr), 3))   # noqa: E731
    def soft(fr):   # how spread out the letters are, whatever their brightness: faint fringe over solid middle
        p, g = peak(fr), [fr[i] for i in range(0, len(fr), 3)]
        return sum(v > 0.1 * p for v in g) / max(1, sum(v > 0.6 * p for v in g))
    assert peak(sharp) > 200 and peak(fuzzy) < 0.75 * peak(sharp), (peak(fuzzy), peak(sharp))   # fading in
    assert soft(fuzzy) > 1.5 * soft(sharp), (soft(fuzzy), soft(sharp))                              # ... out of focus
    assert peak(going) < 0.75 * peak(sharp) and soft(going) > 1.5 * soft(sharp), (soft(going), soft(sharp))


def test_letters_fade_one_by_one(ctx):
    from app.renderer import letter_time
    assert letter_time(0, 5, 1.0) == 0 and abs(letter_time(4, 5, 1.0) - 0.7) < 1e-9 and letter_time(0, 1, 1.0) == 0
    clip = {"id": "L", "start": 0, "duration": 3, "fade_in": 1, "in_style": "letters", "fade_out": 1, "out_style": "letters",
            "text": {"content": "HHHHHH", "size": 160, "position": "center", "box": False}}
    early, done, going = _export(ctx, [{"id": "t", "kind": "text", "clips": [clip]}], at=(0.5, 1.5, 2.5))
    full = _box(done)
    a, b = full[2] - full[0] / 2, full[2] + full[0] / 2
    left, right = (a, a + (b - a) / 3), (b - (b - a) / 3, b)
    assert _box_in(early, *left, lo=150)[1] > 30 and _box_in(early, *right, lo=30)[1] == 0, (_box_in(early, *left), _box_in(early, *right))
    assert _box_in(going, *left, lo=30)[1] == 0 and _box_in(going, *right, lo=150)[1] > 30   # first in, first out
    assert _box_in(done, *left, lo=150)[1] > 30 and _box_in(done, *right, lo=150)[1] > 30


def test_titles_move_sideways(ctx):
    def t(cid, start, x, **k):
        return {"id": cid, "start": start, "duration": 1, **k,
                "text": {"content": "HH", "size": 120, "position": "center", "box": False, "offset_x": x, **k.pop("text", {})}}
    clips = [t("still", 0, 0.25), t("moving", 1, -0.25, fade_in=0.2, in_style="rise"), t("turned", 2, 0.3, text={"rotate": 90, "offset_y": 0.2})]
    still, moving, turned = (_box(fr) for fr in _export(ctx, [{"id": "t", "kind": "text", "clips": clips}], at=(0.5, 1.6, 2.5)))
    assert abs(still[2] - 0.75 * W) < 3 and abs(still[3] - H / 2) < 4, still
    assert abs(moving[2] - 0.25 * W) < 3, moving
    assert abs(turned[2] - 0.8 * W) < 3 and abs(turned[3] - 0.7 * H) < 4 and turned[1] > turned[0], turned   # standing up, right and low


def test_spacing_alignment_and_coloured_boxes(ctx):
    """Premium title styling on real exports: letters spaced out (drawn one at a time, still and moving), a title
    lined up left or right of its place, the lines of a left-aligned title starting at the same x, and a coloured,
    solid box (round a spaced title too)."""
    def t(cid, start, content="HHHH", **k):
        clip = {"id": cid, "start": start, "duration": 1, "fade_in": k.pop("fade_in", 0), "in_style": "fade",
                "text": {"content": content, "size": 240, "position": "center", "box": False, **k}}
        return clip
    clips = [t("P", 0), t("S", 1, letter_spacing=60), t("L", 2, align="left", offset_x=-0.3), t("R", 3, align="right", offset_x=0.3),
             t("M", 4, letter_spacing=60, align="left", offset_x=-0.3, fade_in=0.2), t("Two", 5, "HHHH\nHH", size=120, align="left", offset_x=-0.3),
             t("B", 6, "HH", box=True, box_color="#00ff00", box_opacity=1, box_pad=60), t("SB", 7, "HH", letter_spacing=60, box=True, box_color="#00ff00", box_opacity=1, box_pad=60),
             t("SBm", 8, "HH", letter_spacing=60, box=True, box_color="#00ff00", box_opacity=1, box_pad=60, fade_in=0.2)]   # on a moving title's clear layer too
    frames = _export(ctx, [{"id": "t", "kind": "text", "clips": clips}], at=[i + 0.6 for i in range(9)])
    plain, spaced, left, right, moving, two = (_box(x) for x in frames[:6])
    assert 22 < spaced[0] - plain[0] < 38, (plain, spaced)           # three gaps of 10 px between four letters
    assert abs(spaced[2] - (plain[2] - 5)) < 4, (plain, spaced)       # centred with the trailing space (as CSS letter-spacing)
    assert 58 < left[2] - left[0] / 2 < 72, left                     # left edge at 0.2 of the width (64 px)
    assert 248 < right[2] + right[0] / 2 < 262, right                # right edge at 0.8 (256 px)
    assert 58 < moving[2] - moving[0] / 2 < 72 and moving[0] > plain[0] + 20, moving   # spaced, moving, lined up left
    bright = lambda fr, y0, y1: [x for y in range(y0, y1) for x in range(W) if min(_px(fr, x, y)) > 60]   # noqa: E731
    top, bottom = bright(frames[5], 0, int(two[3])), bright(frames[5], int(two[3]), H)
    assert abs(min(top) - min(bottom)) <= 3 and max(top) > max(bottom) + 20, (min(top), min(bottom))   # both lines start at the same x
    for fr in frames[6:]:
        greens = [(x, y) for y in range(H) for x in range(W) if _kind(_px(fr, x, y)) == "green"]
        assert len(greens) > 2000, len(greens)                       # a solid green box round the letters
        gx = [x for x, _ in greens]
        assert min(gx) < W / 2 - 30 and max(gx) > W / 2 + 30


def test_a_template_layer_keeps_the_title_it_came_with():
    from app.timeline import Timeline
    doc = {"tracks": [{"id": "t1", "kind": "text", "clips": [
        {"id": "main", "start": 0, "duration": 3, "text": {"content": "Ada Obi"}},
        {"id": "role", "group": "main", "start": 0.2, "duration": 2.8, "text": {"content": "CHIEF EXECUTIVE OFFICER"}}]}]}
    tl = Timeline.model_validate(doc)
    back = tl.model_dump()["tracks"][0]["clips"]
    assert back[1]["group"] == "main" and back[0]["group"] == ""
    import pytest
    with pytest.raises(Exception):
        Timeline.model_validate({"tracks": [{"id": "t1", "kind": "text", "clips": [{"id": "x", "group": "g" * 65, "start": 0, "duration": 1, "text": {"content": "a"}}]}]})


def test_the_editor_fills_a_titles_left_out_settings_as_the_server_does():
    """TEXT_DEFAULTS in the editor's timeline.ts must name every non-empty TextSpec default, with the same value."""
    import json, re
    from pathlib import Path
    from app.timeline import TextSpec
    src = (Path(__file__).resolve().parents[2] / "web" / "lib" / "timeline.ts").read_text(encoding="utf-8")
    body = re.search(r"export const TEXT_DEFAULTS[^=]*=\s*\{(.*?)\};", src, re.S).group(1)
    editor = {k: json.loads(v) for k, v in re.findall(r'(\w+):\s*("[^"]*"|[\d.]+|true|false)', body)}
    server = {n: f.get_default(call_default_factory=True) for n, f in TextSpec.model_fields.items() if not f.is_required()}
    wanted = {n: v for n, v in server.items() if v not in (0, 0.0, "", False, None, [])}
    assert editor == wanted
