"""Thumbnails: one still frame of the composed timeline (all tracks, effects and titles), optionally with a big title on top.

Method: shift the timeline so the chosen moment becomes time 0, keep only what is on screen right then, render a fraction of a
second with the normal renderer, and keep its first frame as a JPEG. That is fast even at the end of a long timeline. A clip
whose look at that moment depends on how long it has been showing (reverse playback, keyframes, coming in or going out right
then, a title's loop, angle keyframes or spoken-word times) cannot be shifted safely, so then we render from the start and seek."""
import subprocess
from pathlib import Path

from .renderer import AssetRef, build_command, prepare_reversed
from .timeline import Clip, TextSpec, Timeline, Track

SPAN = 0.4          # seconds of timeline rendered around the chosen moment
EPS = 1e-6
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _clocked(c: Clip, t: float) -> bool:
    """Whether clip `c`, on screen at timeline time t, looks different when its own clock is restarted there: in the middle
    of coming in or going out, or a title that loops, turns on keyframes or highlights words at set times."""
    local, tx = t - c.start, c.text
    return (local < c.fade_in - EPS or (c.fade_out > 0 and local > c.duration - c.fade_out + EPS)
            or bool(tx and (tx.loop != "none" or tx.spin or tx.words))
            or bool(c.fx and c.fx.fit == "cover" and (c.fx.focus_x_end is not None or c.fx.focus_y_end is not None)))   # a panning fill


def window_timeline(tl: Timeline, t: float, span: float = SPAN) -> Timeline | None:
    """The part of `tl` between t and t+span, moved to start at 0. None if a clip on screen at t can't be shifted exactly."""
    tracks = []
    for tr in tl.tracks:
        keep = []
        for c in tr.clips:
            end = c.start + c.duration
            if end <= t + EPS or c.start >= t + span:
                continue
            if c.reverse or c.keys or (c.start < t - EPS and _clocked(c, t)):
                return None
            d = max(0.0, t - c.start)                      # how much of the clip lies before t
            new_dur = min(end, t + span) - max(c.start, t)
            keep.append(c.model_copy(update={
                "start": max(0.0, c.start - t), "duration": new_dur, "in_point": c.in_point + d * c.speed,
                "fade_in": max(0.0, c.fade_in - d), "fade_out": 0.0 if end > t + span else min(c.fade_out, new_dur)}))
        tracks.append(tr.model_copy(update={"clips": keep}))
    return tl.model_copy(update={"tracks": tracks})


TITLE_SIZE, SUBTITLE_SIZE = 120, 64
MIN_TITLE, MIN_SUBTITLE = 56, 36      # long text shrinks down to these sizes (1080-high units) before it is cut short
MAX_LINES = {"title": 3, "subtitle": 2}
LINE = 1.2                            # line height, in font sizes
GAP = 0.04                            # between the title block and the subtitle block, fraction of the picture height
EDGE = 0.04                           # text blocks keep this far from the top and bottom edges
WIDTH = 0.88                          # text lines use at most this much of the picture width
SIDE = (1 - WIDTH) / 2                # left- or right-placed text keeps this far from that side
# how the text stands out from the picture: on a dark box, with a thick black outline, or with a soft shadow
LOOKS = {"box": {"box": True}, "outline": {"box": False, "outline": 8, "outline_color": "#000000"},
         "shadow": {"box": False, "shadow": 8, "shadow_blur": 6, "shadow_color": "#000000"}}

# Approximate advance widths of the server font (Arial-like sans), in font sizes, so lines can be wrapped without a
# font-measuring library. Rounded up a little: a line estimated to fit really fits.
_NARROW, _WIDE = set("iljtfrI.,;:'!|()[] "), set("MWmw@%")
def text_width(s: str) -> float:
    """Estimated width of `s` in font sizes."""
    w = 0.0
    for ch in s:
        w += (0.32 if ch in _NARROW else 0.98 if ch in _WIDE else 0.74 if ch.isupper() else 0.6 if ch.isdigit() else 0.58)
    return w


def font_width(font_file: str | None):
    """Width of a string in font sizes, measured from `font_file`'s letter widths, or estimated (text_width) without one."""
    if not font_file:
        return text_width
    from .renderer import advances
    adv, upem, _ = advances(font_file)
    return lambda s: sum(adv.get(ord(ch), adv.get(-1, upem // 2)) for ch in s) / upem


def wrap(text: str, size: float, width: float, text_width=text_width) -> list[str]:
    """Greedy word wrap of `text` at font `size` into lines at most `width` wide (same units); over-long words are split.
    `text_width` measures a string in font sizes."""
    lines, cur = [], ""
    for word in text.split():
        while text_width(word) * size > width:           # a word wider than a line: break it where it fills the line
            n = max(1, max(i for i in range(1, len(word) + 1) if text_width(word[:i]) * size <= width) if text_width(word[0]) * size <= width else 1)
            if cur:
                lines.append(cur); cur = ""
            lines.append(word[:n]); word = word[n:]
        cand = f"{cur} {word}" if cur else word
        if text_width(cand) * size <= width:
            cur = cand
        else:
            lines.append(cur); cur = word
    if cur:
        lines.append(cur)
    return lines


def fit(text: str, size: int, smallest: int, max_lines: int, width: float, text_width=text_width) -> tuple[str, int]:
    """Wrap `text` onto at most `max_lines` lines, shrinking the size (down to `smallest`) until it fits; if it still
    does not, the last line ends with an ellipsis. Returns the text with line breaks, and the size used."""
    s = size
    while True:
        lines = wrap(text, s, width, text_width)
        if len(lines) <= max_lines:
            return "\n".join(lines), s
        if s <= smallest:
            break
        s = max(smallest, int(s * 0.88))
    keep = lines[:max_lines]
    last = keep[-1]
    while last and text_width(last + "…") * s > width:
        last = last[:-1].rstrip()
    keep[-1] = last + "…"
    return "\n".join(keep), s


def edged(look: str, color: str) -> dict:
    """A LOOKS entry with its outline or shadow in `color` (a validated #rrggbb)."""
    d = dict(LOOKS[look])
    for k in ("outline_color", "shadow_color"):
        if k in d:
            d[k] = color
    return d


def title_specs(title: str, subtitle: str = "", position: str = "bottom", color: str = "#ffffff",
                width: int = 1920, height: int = 1080, font: str = "", bold: bool = False, subtitle_color: str = "",
                side: str = "center", look: str = "box", edge_color: str = "#000000") -> list[TextSpec]:
    """The thumbnail's text: a bold title and, if given, a smaller subtitle below it, both on a dark box. Long text wraps
    to fit the picture (title up to 3 lines, subtitle up to 2) and shrinks if it still does not fit. The block is
    centred on the usual top / middle / bottom line, nudged inwards when it would run off the picture. `font` is a title
    font key (GET /fonts, the font library or an uploaded font); lines are wrapped with its real letter widths.
    `subtitle_color` colours the subtitle under a title (empty: the title's colour). `side` (center / left / right) lines
    the block up against that side, keeping SIDE from the edge. `look` is a LOOKS name; `edge_color` colours its
    outline or shadow (not the box)."""
    title, subtitle = " ".join(title.split()), " ".join(subtitle.split())
    if not title and not subtitle:
        return []
    avail = WIDTH * width / height * 1080           # usable line width, in the 1080-high units text sizes use
    from . import fonts
    measure = font_width(fonts.path(font, bold) if font else None)
    parts = []                                      # (content, size, block height as a fraction of the picture, colour)
    if title and subtitle:
        for text, size, small, kind, col in ((title, TITLE_SIZE, MIN_TITLE, "title", color),
                                             (subtitle, SUBTITLE_SIZE, MIN_SUBTITLE, "subtitle", subtitle_color or color)):
            body, sz = fit(text, size, small, MAX_LINES[kind], avail, measure)
            parts.append((body, sz, (body.count("\n") + 1) * sz * LINE / 1080, col))
    else:                                           # one line of text: it sits on the usual line, at title size
        body, sz = fit(title or subtitle, TITLE_SIZE, MIN_TITLE, MAX_LINES["title"], avail, measure)
        parts.append((body, sz, (body.count("\n") + 1) * sz * LINE / 1080, color if title else (subtitle_color or color)))
    anchor = {"top": 0.12, "center": 0.5, "bottom": 0.88}[position]
    total = sum(h for _, _, h, _ in parts) + GAP * (len(parts) - 1)
    centre = min(max(anchor, EDGE + total / 2), 1 - EDGE - total / 2)
    out, top = [], centre - total / 2
    for body, sz, h, col in parts:
        out.append(TextSpec(content=body, size=sz, color=col, position=position, offset_y=round(top + h / 2 - anchor, 4),
                            font=font, bold=bold, align=side, **edged(look, edge_color), offset_x={"center": 0.0, "left": SIDE - 0.5, "right": 0.5 - SIDE}[side]))
        top += h + GAP
    return out


def with_title(tl: Timeline, title: str, dur: float, subtitle: str = "", position: str = "bottom", color: str = "#ffffff",
               font: str = "", bold: bool = False, subtitle_color: str = "", side: str = "center", look: str = "box",
               edge_color: str = "#000000") -> Timeline:
    """Add the title (and subtitle) on their own text track on top of everything."""
    specs = title_specs(title, subtitle, position, color, tl.width, tl.height, font, bold, subtitle_color, side, look, edge_color)
    if not specs:
        return tl
    clips = [Clip(id=f"thumb-title-{i + 1}", start=0, duration=max(dur, 0.1), text=s) for i, s in enumerate(specs)]
    return tl.model_copy(update={"tracks": [*tl.tracks, Track(id="thumb-title", kind="text", clips=clips)]})


def make_still(tl: Timeline, refs: dict[str, AssetRef], at: float, out_jpg: Path, workdir: Path, ffmpeg: str, font: str | None,
               encoder: str, enc_args: list[str], title: str = "", quality: int = 3, subtitle: str = "", position: str = "bottom",
               color: str = "#ffffff", font_key: str = "", bold: bool = False, subtitle_color: str = "", side: str = "center",
               look: str = "box", edge_color: str = "#000000", zoom: float = 1.0, zoom_x: float = 0.5, zoom_y: float = 0.5) -> None:
    """Write the frame at `at` seconds to out_jpg. Raises RuntimeError with FFmpeg's message on failure.
    With `zoom` above 1 the picture (not the title) is cropped to 1/zoom of its size around (zoom_x, zoom_y), 0..1 of the
    room to move, and scaled back up; the title is then drawn on that, so it stays sharp and where it was put."""
    if zoom > 1.001:
        frame, pic = workdir / "zoom-frame.jpg", workdir / "zoom.png"
        make_still(tl, refs, at, frame, workdir, ffmpeg, font, encoder, enc_args, quality=2)
        crop = (f"crop=iw/{zoom:.4f}:ih/{zoom:.4f}:(iw-iw/{zoom:.4f})*{zoom_x:.4f}:(ih-ih/{zoom:.4f})*{zoom_y:.4f},"
                f"scale={tl.width}:{tl.height}:flags=lanczos")
        r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(frame), "-vf", crop, str(pic)],
                           capture_output=True, text=True, timeout=60, creationflags=_NOWIN)
        if r.returncode != 0 or not pic.exists():
            raise RuntimeError("Could not zoom the frame: " + r.stderr[-400:])
        if not (title.strip() or subtitle.strip()):
            r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(pic), "-q:v", str(quality), str(out_jpg)],
                               capture_output=True, text=True, timeout=60, creationflags=_NOWIN)
            if r.returncode != 0 or not out_jpg.exists():
                raise RuntimeError("Could not save the frame: " + r.stderr[-400:])
            return
        # the zoomed picture as the only clip, with the title over it
        still = Timeline(width=tl.width, height=tl.height, fps=tl.fps, tracks=[Track(id="V1", kind="video", clips=[
            Clip(id="zoomed", asset_id="zoomed", start=0, duration=SPAN)])])
        return make_still(still, {"zoomed": AssetRef(str(pic), "image", False)}, 0.0, out_jpg, workdir, ffmpeg, font, encoder, enc_args,
                          title, quality, subtitle, position, color, font_key, bold, subtitle_color, side, look, edge_color)
    work = window_timeline(tl, at)
    seek = 0.0
    if work is None:                                # fallback: render from the start up to the moment and seek
        work, seek = tl, at
    if title.strip() or subtitle.strip():
        work = with_title(work, title, max(work.total_duration(), SPAN), subtitle, position, color, font_key, bold, subtitle_color, side, look, edge_color)
    if work.total_duration() <= 0:
        # nothing on screen at that moment and no title: a plain black frame at the project's size
        r = subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={tl.width}x{tl.height}", "-frames:v", "1",
                            "-q:v", str(quality), str(out_jpg)], capture_output=True, text=True, timeout=60, creationflags=_NOWIN)
        if r.returncode != 0 or not out_jpg.exists():
            raise RuntimeError("Could not create the frame: " + r.stderr[-400:])
        return
    tmp = workdir / "still.mp4"
    work, refs = prepare_reversed(work, refs, ffmpeg, str(workdir))
    cmd, dur = build_command(work, refs, str(tmp), encoder, enc_args, ffmpeg, font, str(workdir), None)
    if seek > 0:                                    # stop the render shortly after the moment we want
        i = cmd.index("-t")
        cmd[i + 1] = f"{min(dur, seek + 0.5):.3f}"
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, creationflags=_NOWIN)
    if r.returncode != 0 or not tmp.exists():
        raise RuntimeError("FFmpeg failed: " + r.stderr[-600:])
    r = subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{seek:.3f}", "-i", str(tmp), "-frames:v", "1", "-q:v", str(quality), str(out_jpg)],
                       capture_output=True, text=True, timeout=120, creationflags=_NOWIN)
    if r.returncode != 0 or not out_jpg.exists():
        raise RuntimeError("Could not extract the frame: " + r.stderr[-400:])
