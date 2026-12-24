"""Timeline -> FFmpeg command. Pure function (testable without running FFmpeg)."""
import math
import os
import re
import shutil
import struct
import subprocess
from functools import lru_cache
from dataclasses import dataclass

from . import fonts
from .timeline import EXTRUDE_DIRS, Timeline

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PRESETS = {
    "1080p":  {"width": 1920, "height": 1080, "fps": 30},
    "720p":   {"width": 1280, "height": 720,  "fps": 30},
    "vertical-1080": {"width": 1080, "height": 1920, "fps": 30},  # 9:16
    "square-1080":   {"width": 1080, "height": 1080, "fps": 30},  # 1:1
    "portrait-4x5":  {"width": 1080, "height": 1350, "fps": 30},  # 4:5
}


@dataclass
class AssetRef:
    path: str
    media_type: str  # video|audio|image
    has_audio: bool


# a keyframe move's shape as an FFmpeg expression of u (0..1, given as "{u}"); the editor's preview (`curveAt`) matches
CURVES = {
    "smooth": "({u})*({u})*(3-2*({u}))",                                      # slow start and stop (smoothstep)
    "in": "pow({u},3)",                                                         # starts slow, arrives fast
    "out": "(1-pow(1-({u}),3))",                                                # leaves fast, slows to a stop
    "back": "(1+2.70158*pow({u}-1,3)+1.70158*pow({u}-1,2))",                   # past the target by about 10%, then back
    "back_small": "(1+2.1653*pow({u}-1,3)+1.1653*pow({u}-1,2))",               # about 5% past
    "back_big": "(1+3.59239*pow({u}-1,3)+2.59239*pow({u}-1,2))",               # about 20% past
}
BACK = {"back": 1.70158, "back_small": 1.1653, "back_big": 2.59239}   # each overshoot's "ease out back" constant


def curve_at(shape: str, u: float) -> float:
    """The same curves in Python (tests and anything worked out here)."""
    if shape in BACK:
        s = BACK[shape]
        return 1 + (s + 1) * (u - 1) ** 3 + s * (u - 1) ** 2
    return {"smooth": u * u * (3 - 2 * u), "in": u ** 3, "out": 1 - (1 - u) ** 3}.get(shape, u)


def _interp(points: list[tuple[float, float]], var: str, eases: list | None = None) -> str:
    """FFmpeg expression of `var` through (time, value) points; holds the ends. Each segment is linear, or shaped by the
    curve given in `eases[i]` for the point it starts from (a CURVES name; True means smooth, as older callers pass).
    Same maths as the editor preview."""
    if len(points) == 1:
        return f"{points[0][1]:.5f}"
    expr = f"{points[-1][1]:.5f}"
    for i, ((t0, v0), (t1, v1)) in reversed(list(enumerate(zip(points, points[1:])))):
        u = f"({var}-{t0:.4f})/{t1 - t0:.4f}"
        shape = ("smooth" if eases[i] is True else eases[i]) if eases else None
        if shape in CURVES:
            u = CURVES[shape].replace("{u}", f"({u})")
        expr = f"if(lt({var},{t1:.4f}),{v0:.5f}+({v1 - v0:.5f})*{u},{expr})"
    return f"if(lte({var},{points[0][0]:.4f}),{points[0][1]:.5f},{expr})"


def angle_at(sp, t: float) -> float:
    """A title's angle in degrees clockwise at clip time `t` (angle_expr worked out here, for libass captions)."""
    ks = sp.spin
    if not ks:
        return sp.rotate
    if t <= ks[0].t:
        return ks[0].angle
    for a, b in zip(ks, ks[1:]):
        if t < b.t:
            return a.angle + (b.angle - a.angle) * curve_at(a.shape(), (t - a.t) / (b.t - a.t))
    return ks[-1].angle


def angle_expr(sp, t: str = "t") -> str:
    """A title's angle in degrees clockwise at clip time `t`: its keyframes (linear, or smoothstep when eased, held at the
    ends) or its fixed angle. The editor's preview (`titleAngle`) uses the same maths."""
    if not sp.spin:
        return f"{sp.rotate:.3f}"
    return _interp([(k.t, k.angle) for k in sp.spin], t, [k.shape() for k in sp.spin])


def _title_motion(f: list[str], k: int, c, layer: str, under: str, font_file: str, W: int, H: int, FPS: int, yc: float, bounds, xc: float = 0.0) -> str:
    """Animate a title's own layer (title-local time) and lay it over `under`: typewriter / word-by-word reveal, fade,
    turn, zoom (a pop), slide. A turning title was drawn at the layer's centre and is turned about it; `yc` is where its
    centre goes on the frame (0..1 of the height). Returns the new picture's label. Same curves as the editor preview."""
    sp, chain = c.text, []
    if c.fade_in > 0 and c.in_style in ("typewriter", "words", "lines"):
        layer = _reveal(f, k, c, layer, font_file, W, H, FPS)
    if c.fade_in > 0 and c.in_style in ("rise", "burst"):
        layer = _rise(f, k, c, layer, font_file, W, H, FPS)
    if (c.fade_in > 0 and c.in_style == "letters") or (c.fade_out > 0 and c.out_style == "letters"):
        layer = _letters(f, k, c, layer, font_file, W, H, FPS)
    if wiping(c):
        layer = _wipe(f, f"t{k}w", c, layer, bounds, W, H, FPS)
    blur = blur_commands(c, sp.size * H / 1080, FPS, f"gblur@t{k}")
    if blur:   # in and out of focus: the blur's strength changes every frame (sendcmd), the title fades as it goes
        chain.append(f"sendcmd=c='{blur}',gblur@t{k}=sigma=0:steps=2")
    quick = {"zoom": 0.3, "stomp": 0.3, "bounce": 0.25}   # these show themselves early and keep moving
    if c.fade_in > 0 and (c.in_style in ("fade", "tumble", "blur", *quick) or c.in_style in SLIDES):
        chain.append(f"fade=t=in:st=0:d={c.fade_in * quick.get(c.in_style, 1):.3f}:alpha=1")
    if c.fade_out > 0 and (c.out_style in ("fade", "zoom", "tumble", "blur") or c.out_style in SLIDES):
        chain.append(f"fade=t=out:st={max(0.0, c.duration - c.fade_out):.3f}:d={c.fade_out:.3f}:alpha=1")
    turn = title_turns(c)
    lw, lh = W, H
    if turn:   # about the layer's centre (where the title was drawn), onto a square that fits it at any angle
        lw = lh = int(math.ceil(math.hypot(W, H) / 2)) * 2
        chain.append(f"rotate=a='({title_angle_expr(c)})*PI/180':ow={lw}:oh={lh}:c=black@0")
    z = title_scale_expr(c)
    if z != "1":   # scaled about the title's own centre: the layer grows from the title's height on the frame
        chain.append(f"scale=w='trunc({lw}*max(0.05,{z})/2)*2':h='trunc({lh}*max(0.05,{z})/2)*2':eval=frame")
    chain.append(f"setpts=PTS+{c.start:.3f}/TB")
    f.append(f"[{layer}]{','.join(chain)}[t{k}a]")
    sx, sy = _slide_exprs(c, dist=TITLE_SLIDE)
    lt = f"(t-{c.start:.3f})"
    if c.fade_in > 0 and c.in_style == "tumble":   # rolls in from the left
        sx += f"-{TITLE_SLIDE}*pow(1-clip({lt}/{c.fade_in:.3f},0,1),3)*{{S}}"
    if c.fade_out > 0 and c.out_style == "tumble":
        sx += f"+{TITLE_SLIDE}*pow(clip(({lt}-{c.duration - c.fade_out:.3f})/{c.fade_out:.3f},0,1),3)*{{S}}"
    if c.fade_in > 0 and c.in_style == "bounce":   # drops from above and bounces to rest
        sy += f"-0.3*(1-({_bounce(f'clip({lt}/{c.fade_in:.3f},0,1)')}))*{{S}}"
    if sp.loop == "float":
        sy += f"+0.012*sin(2*PI*{lt}/{LOOP_PERIOD['float']})*{{S}}"
    ox = "(main_w-overlay_w)/2" + (f"+{xc:.4f}*main_w" if xc else "") + sx.replace("{S}", "main_w")
    oy = (f"{yc:.4f}*main_h-overlay_h/2" if turn else f"{yc:.4f}*(main_h-overlay_h)") + sy.replace("{S}", "main_h")
    on = ""
    if (c.fade_in > 0 and c.in_style == "flicker") or (c.fade_out > 0 and c.out_style == "flicker"):
        on = f":enable='{flicker_expr(c, lt)}'"
    f.append(f"[{under}][t{k}a]overlay=x='{ox}':y='{oy}':eof_action=pass:repeatlast=0{on}[t{k}m2]")
    return f"t{k}m2"


BLUR = 0.25   # how blurred a title starts (or ends) out of focus: the blur's sigma, times the font size


def blur_sigma(c, lt: float, size: float) -> float:
    """How blurred (gaussian sigma in px) a title coming into or going out of focus is at clip time `lt`: from
    BLUR x the font size, easing out to sharp as it comes in; the same backwards as it goes out. CSS blur() takes the
    same number (`blurAt` in the editor)."""
    s = 0.0
    if c.fade_in > 0 and c.in_style == "blur" and lt < c.fade_in:
        s = max(s, (1 - max(0.0, lt) / c.fade_in) ** 2)
    if c.fade_out > 0 and c.out_style == "blur" and lt > c.duration - c.fade_out:
        s = max(s, (min(1.0, (lt - (c.duration - c.fade_out)) / c.fade_out)) ** 2)
    return BLUR * size * s


def blur_commands(c, size: float, FPS: int, name: str = "gblur") -> str:
    """sendcmd lines setting a title's blur once a frame while it comes into or goes out of focus ("" if it doesn't)."""
    if not ((c.fade_in > 0 and c.in_style == "blur") or (c.fade_out > 0 and c.out_style == "blur")):
        return ""
    times = set()
    if c.fade_in > 0 and c.in_style == "blur":
        times |= {i / FPS for i in range(int(c.fade_in * FPS) + 2)}
    if c.fade_out > 0 and c.out_style == "blur":
        st = c.duration - c.fade_out
        times |= {st + i / FPS for i in range(-1, int(c.fade_out * FPS) + 2)}
    return ";".join(f"{t:.4f} {name} sigma {blur_sigma(c, t, size):.2f}" for t in sorted(times) if t >= 0)


def flicker_expr(c, lt: str) -> str:
    """1 while a flickering title shows, 0 while it's off, at clip time `lt`: on in bursts like a neon sign, and the
    same pattern backwards as it goes out."""
    parts = []
    if c.fade_in > 0 and c.in_style == "flicker":
        u = f"({lt}/{c.fade_in:.3f})"
        parts.append(f"gte({lt},{c.fade_in:.3f})+" + "+".join(f"between({u},{a},{b})" for a, b in FLICKER))
    if c.fade_out > 0 and c.out_style == "flicker":
        v = f"(1-({lt}-{c.duration - c.fade_out:.3f})/{c.fade_out:.3f})"
        parts.append(f"lt({lt},{c.duration - c.fade_out:.3f})+" + "+".join(f"between({v},{a},{b})" for a, b in FLICKER))
    return "*".join(f"gt({p},0)" for p in parts)


def gradient_line(direction: str, left: float, top: float, right: float, bottom: float, angle: int | None = None) -> tuple[tuple[int, int], tuple[int, int]]:
    """Where a gradient starts and ends over the text block, as CSS's linear-gradient lays it out: "down" top to bottom,
    "across" left to right, "diagonal" CSS's "to bottom right" (the line through the middle, square to the diagonal from
    the bottom-left to the top-right corner, long enough that those two corners sit on the middle colour). With an
    `angle` (CSS degrees: 0 up, 90 right, 180 down), the line runs that way through the middle, |w sin| + |h cos| long,
    so the block's corners sit on the first and last colours."""
    cx, cy, w, h = (left + right) / 2, (top + bottom) / 2, right - left, bottom - top
    if angle is not None:
        ux, uy = math.sin(math.radians(angle)), -math.cos(math.radians(angle))
        half = (abs(w * ux) + abs(h * uy)) / 2
        a, b = (cx - ux * half, cy - uy * half), (cx + ux * half, cy + uy * half)
    elif direction == "across":
        a, b = (left, cy), (right, cy)
    elif direction == "diagonal" and w > 0 and h > 0:
        k = w * h / (w * w + h * h)
        a, b = (cx - h * k, cy - w * k), (cx + h * k, cy + w * k)
    else:
        a, b = (cx, top), (cx, bottom)
    return (int(round(a[0])), int(round(a[1]))), (int(round(b[0])), int(round(b[1])))


def gradient_radial(left: float, top: float, right: float, bottom: float, W: int, H: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """A radial gradient over the text block, as CSS's "circle farthest-corner at center": its middle, and a point at
    the block's half-diagonal from it (FFmpeg's radial gradient reaches its last colour at that distance). The point
    must lie inside the frame (FFmpeg mishandles one on or past the edge), so it goes the way with the most room; a
    block bigger than the frame gets a slightly smaller circle."""
    cx, cy = (left + right) / 2, (top + bottom) / 2
    r = math.hypot(right - left, bottom - top) / 2
    cx, cy = min(max(cx, 0), W - 1), min(max(cy, 0), H - 1)
    best = (0.0, (1.0, 0.0))
    for k in range(16):   # the direction with the most room before the frame's edge
        dx, dy = math.cos(k * math.pi / 8), math.sin(k * math.pi / 8)
        room = min((W - 1 - cx) / dx if dx > 1e-9 else cx / -dx if dx < -1e-9 else math.inf,
                   (H - 1 - cy) / dy if dy > 1e-9 else cy / -dy if dy < -1e-9 else math.inf)
        if room > best[0]:
            best = (room, (dx, dy))
    room, (dx, dy) = best
    d = min(r, room)
    return (int(round(cx)), int(round(cy))), (int(round(cx + dx * d)), int(round(cy + dy * d)))


def title_bounds(sp, font_file: str, W: int, H: int) -> tuple[float, float, float, float]:
    """Roughly where a title's letters, box and effects are on its layer (left, top, right, bottom in px): what a wipe
    crosses. Uses the font's own widths and line height."""
    px = H / 1080
    lay = TextLayout(sp, font_file, W, H)
    tall = len(lay.lines) * lay.pitch - sp.line_spacing * px
    pad = (box_pad(sp, H) if sp.box else 0) + (sp.outline + sp.extrude + sp.glow * (2 if sp.glow_outer else 1) + (sp.shadow + 1.5 * sp.shadow_blur if sp.shadow else 0)) * px + 2
    mid = (lay.centres[0] + lay.centres[-1]) / 2
    return W / 2 - lay.block / 2 - pad, mid - tall / 2 - pad, W / 2 + lay.block / 2 + pad, mid + tall / 2 + pad


def reveal_steps(content: str, style: str, dur: float, widths) -> list[list[tuple[float, float]]]:
    """For a title typing on: per line, (time, width) of each piece as it appears: a letter at a time ("typewriter") or
    a word at a time ("words") or a line at a time ("lines"), evenly over `dur` seconds in reading order. `widths(text)` measures a piece in px."""
    lines = content.split("\n")
    pieces: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        if style == "typewriter":
            pieces += [(i, ch) for ch in line]
        elif style == "lines":
            pieces += [(i, line)] if line else []
        else:
            pieces += [(i, w) for w in re.findall(r"\S+\s*|\s+", line)]
    n = len(pieces)
    out: list[list[tuple[float, float]]] = [[] for _ in lines]
    for j, (i, piece) in enumerate(pieces):
        out[i].append((dur * j / n, widths(piece)))
    return out


RISE_SPAN, RISE_DROP, RISE_MAX = 0.4, 0.6, 60   # each word's share of the time; how far below it starts (x the font size); most pieces


def rise_times(n: int, dur: float) -> list[tuple[float, float]]:
    """(start, length) of each of `n` words rising in over `dur` seconds: one after another, overlapping, the last
    landing at `dur`. The editor's preview (`riseWords`) uses the same times."""
    if n <= 1:
        return [(0.0, dur)] * n
    d = dur * RISE_SPAN
    return [((dur - d) * j / (n - 1), d) for j in range(n)]


def rise_tiles(content: str, widths, left_of, centres, W: int, H: int) -> list[tuple[int, int, int, int, bool]]:
    """Cut a title's layer into one tile per word (x, y, w, h, is_word), in reading order: each line's band split
    half-way through the spaces between words, the first word reaching the left edge and the last the right edge, so
    the tiles cover the whole layer. A line with no words is one still tile."""
    lines, out = content.split("\n"), []
    for i, line in enumerate(lines):
        top = 0 if i == 0 else int((centres[i - 1] + centres[i]) / 2)
        bot = H if i == len(lines) - 1 else int((centres[i] + centres[i + 1]) / 2)
        top, bot = top // 2 * 2, (bot + 1) // 2 * 2 if i == len(lines) - 1 else bot // 2 * 2
        if bot <= top:
            continue
        x, cuts = left_of(line), []
        for tok in re.findall(r"\S+\s*|\s+", line):
            core = tok.rstrip()
            if core:
                cuts.append(x + widths(core) + (widths(tok) - widths(core)) / 2)
            x += widths(tok)
        if not cuts:
            out.append((0, top, W, bot - top, False))
            continue
        edges = [0] + [min(W, max(0, int(v) // 2 * 2)) for v in cuts[:-1]] + [W]
        out += [(a, top, b - a, bot - top, True) for a, b in zip(edges, edges[1:]) if b > a]
    return out


def word_centres(content: str, widths, left_of, centres, H: int) -> list[tuple[float, float]]:
    """The middle (x, y) of each word, in reading order (the word tiles of `rise_tiles`, same lines skipped): where a
    bursting word grows from. y is its line's middle."""
    lines, out = content.split("\n"), []
    for i, line in enumerate(lines):
        top = 0 if i == 0 else int((centres[i - 1] + centres[i]) / 2)
        bot = H if i == len(lines) - 1 else int((centres[i] + centres[i + 1]) / 2)
        top, bot = top // 2 * 2, (bot + 1) // 2 * 2 if i == len(lines) - 1 else bot // 2 * 2
        if bot <= top:
            continue
        x = left_of(line)
        for tok in re.findall(r"\S+\s*|\s+", line):
            core = tok.rstrip()
            if core:
                out.append((x + widths(core) / 2, centres[i]))
            x += widths(tok)
    return out


BURST_BACK = 1.70158   # the overshoot of a bursting word's growth ("ease out back", as the title zoom's pop): up to about 110%
BURST_SHOW = 0.3       # the share of a word's time it takes to fade in


def burst_scale(u: float) -> float:
    """A bursting word's size at `u` (0..1) of its time: from nothing, past full size, settling at 1. The preview's
    `riseWords` uses the same curve."""
    v = min(1.0, max(0.0, u)) - 1
    return max(0.0, 1 + (BURST_BACK + 1) * v ** 3 + BURST_BACK * v ** 2)


def _rise(f: list[str], k: int, c, layer: str, font_file: str, W: int, H: int, FPS: int) -> str:
    """Words come in one after another. "rise": each fades in as it comes up from below (Canva's "Ascend"). "burst":
    each pops in, growing from its middle past full size and settling (Canva's "Burst"). The layer is cut into word
    tiles (`rise_tiles`), and each tile is laid back on a clear frame with its own fade and lift or growth."""
    sp = c.text
    lay = TextLayout(sp, font_file, W, H)
    size = lay.size
    tiles = rise_tiles(sp.content, lay.width, lay.left_of, lay.centres, W, H)
    if not tiles or len(tiles) > RISE_MAX:   # too many pieces for one picture: words appear in turn instead
        return _reveal(f, k, c.model_copy(update={"in_style": "words"}), layer, font_file, W, H, FPS)
    times = iter(rise_times(sum(1 for t in tiles if t[4]), c.fade_in))
    burst = c.in_style == "burst"
    mids = iter(word_centres(sp.content, lay.width, lay.left_of, lay.centres, H))
    f.append(f"[{layer}]split={len(tiles)}" + "".join(f"[t{k}q{j}]" for j in range(len(tiles))))
    f.append(f"color=c=black@0:s={W}x{H}:r={FPS}:d={c.duration:.3f},format=yuva420p[t{k}q0b]")
    cur = f"t{k}q0b"
    drop = RISE_DROP * size
    for j, (x, y, w, h, word) in enumerate(tiles):
        chain, ox, oy = f"crop={w}:{h}:{x}:{y}", str(x), str(y)
        if word and burst:   # grows about the word's middle: the tile is scaled, and placed so that point stays put
            st, d = next(times)
            cx, cy = next(mids)
            u = f"clip((t-{st:.3f})/{d:.3f},0,1)"
            s = f"max(0,1+{BURST_BACK + 1:.5f}*pow({u}-1,3)+{BURST_BACK:.5f}*pow({u}-1,2))"
            chain += (f",fade=t=in:st={st:.3f}:d={d * BURST_SHOW:.3f}:alpha=1"
                      f",scale=w='max(2,trunc(iw*{s}/2)*2)':h='max(2,trunc(ih*{s}/2)*2)':eval=frame")
            ox, oy = f"{cx:.1f}-{cx - x:.1f}*w/{w}", f"{cy:.1f}-{cy - y:.1f}*h/{h}"
        elif word:
            st, d = next(times)
            chain += f",fade=t=in:st={st:.3f}:d={d:.3f}:alpha=1"
            oy = f"{y}+{drop:.1f}*pow(1-clip((t-{st:.3f})/{d:.3f},0,1),3)"
        f.append(f"[t{k}q{j}]{chain}[t{k}q{j}c]")
        f.append(f"[{cur}][t{k}q{j}c]overlay=x='{ox}':y='{oy}':eof_action=pass[t{k}q{j + 1}b]")
        cur = f"t{k}q{j + 1}b"
    return cur


LETTER_SPAN = 0.3   # how much of the time each letter takes to fade in or out


def letter_time(j: float, n: int, dur: float) -> float:
    """When letter `j` (of `n`, reading order) starts to fade, over `dur` seconds: evenly, the last ending at `dur`."""
    return (dur - dur * LETTER_SPAN) * j / (n - 1) if n > 1 else 0.0


def _letters(f: list[str], k: int, c, layer: str, font_file: str, W: int, H: int, FPS: int) -> str:
    """Letters fade in (and/or out) one after another in reading order, each over LETTER_SPAN of the time. A mask per
    line band: across the line, the position is turned into a letter number (spread by the letters' widths), and
    that letter's fade is the mask's brightness. The preview (`letterFades`) works per letter on the same times."""
    sp = c.text
    lay = TextLayout(sp, font_file, W, H)
    width, lines, centres = lay.width, lay.lines, lay.centres
    n = sum(len(line) for line in lines)
    if n == 0:
        return layer
    def fade(index: str, start: float, dur: float, going: bool) -> str:   # 0..1 for a letter number (expression)
        d = dur * LETTER_SPAN
        st = f"({dur - d:.4f}*({index})/{max(1, n - 1)})" if n > 1 else "0"
        u = f"clip((T-{start:.3f}-{st})/{d:.4f},0,1)"
        return f"(1-{u})" if going else u
    expr = "1"
    for i in range(len(lines)):   # the last line's test ends up outermost: each band from its top down
        before = sum(len(x) for x in lines[:i])
        line = lines[i]
        if not line:
            continue
        # letter number at X: proportional to the distance through the line (letter centres at j + 0.5)
        left, wide = lay.left_of(line), max(1.0, width(line))
        idx = f"clip({before}+(X-{left:.1f})/{wide:.1f}*{len(line)}-0.5,{before},{before + len(line) - 1})"
        parts = []
        if c.fade_in > 0 and c.in_style == "letters":
            parts.append(fade(idx, 0, c.fade_in, False))
        if c.fade_out > 0 and c.out_style == "letters":
            parts.append(fade(idx, c.duration - c.fade_out, c.fade_out, True))
        top = 0 if i == 0 else (centres[i - 1] + centres[i]) / 2
        expr = f"if(gte(Y,{top:.1f}),{'*'.join(parts)},{expr})"
    return _mask_layer(f, f"t{k}l", layer, f"255*{expr}", W, H, FPS, c.duration)


def _reveal(f: list[str], k: int, c, layer: str, font_file: str, W: int, H: int, FPS: int) -> str:
    """Hide the parts of the title not typed yet: a mask with one band per line, white up to the right edge of the
    last piece shown, multiplied into the layer's transparency. Everything shows once the typing is done."""
    sp = c.text
    lay = TextLayout(sp, font_file, W, H)
    width, lines, centres = lay.width, lay.lines, lay.centres
    steps = reveal_steps(sp.content, c.in_style, c.fade_in, width)
    d = f"r={FPS}:d={c.duration:.3f}"
    f.append(f"color=c=black:s={W}x{H}:{d},format=yuv420p[t{k}r0]")
    cur = f"t{k}r0"
    for i, line in enumerate(lines):
        top = 0 if i == 0 else int((centres[i - 1] + centres[i]) / 2)
        bot = H if i == len(lines) - 1 else int((centres[i] + centres[i + 1]) / 2)
        if bot <= top or not steps[i]:
            continue
        left = lay.left_of(line)
        terms = "".join(f"+gte(t,{t:.3f})*{w:.1f}" for t, w in steps[i])
        # the band's white rectangle ends where the typing has got to (its left edge is at that point minus its width)
        x = f"if(gte(t,{c.fade_in:.3f}),0,if(lt(t,{steps[i][0][0]:.3f}),-{W + 1},{left:.1f}{terms})-{W})"
        f.append(f"color=c=white:s={W}x{bot - top}:{d},format=yuv420p[t{k}rb{i}]")
        f.append(f"[{cur}][t{k}rb{i}]overlay=x='{x}':y={top}:eof_action=pass[t{k}r{i + 1}]")
        cur = f"t{k}r{i + 1}"
    f.append(f"[{cur}]format=gray,lut=y='if(gt(val,128),255,0)'[t{k}rm]")   # full black and white (not video's 16-235)
    return _multiply_alpha(f, f"t{k}r", layer, f"t{k}rm")


@lru_cache(maxsize=32)
def advances(path: str) -> tuple[dict[int, int], int, int]:
    """(character -> advance width, units per em, line height) of a TrueType/OpenType font, from its cmap (formats 4
    and 12), hmtx, hhea and head tables; -1 holds the default width. Kerning is left out (as drawtext does for fonts
    whose kerning is only in GPOS). Falls back to an even half-em when the file can't be read."""
    try:
        data = open(path, "rb").read()
        base = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0
        n = struct.unpack(">H", data[base + 4:base + 6])[0]
        tb = {data[base + 12 + 16 * i:base + 16 + 16 * i]: struct.unpack(">II", data[base + 20 + 16 * i:base + 28 + 16 * i]) for i in range(n)}
        upem = struct.unpack(">H", data[tb[b"head"][0] + 18:tb[b"head"][0] + 20])[0]
        hh = tb[b"hhea"][0]
        asc, desc, gap = struct.unpack(">hhh", data[hh + 4:hh + 10])
        nhm = struct.unpack(">H", data[hh + 34:hh + 36])[0]
        hm = tb[b"hmtx"][0]
        hadv = [struct.unpack(">H", data[hm + 4 * i:hm + 4 * i + 2])[0] for i in range(nhm)]
        cm = tb[b"cmap"][0]
        sub = None
        for i in range(struct.unpack(">H", data[cm + 2:cm + 4])[0]):
            plat, enc, off = struct.unpack(">HHI", data[cm + 4 + 8 * i:cm + 12 + 8 * i])
            fmt = struct.unpack(">H", data[cm + off:cm + off + 2])[0]
            if plat == 3 and enc in (1, 10) and fmt in (4, 12) and (sub is None or fmt == 12):
                sub = (cm + off, fmt)
        glyph: dict[int, int] = {}
        if sub and sub[1] == 4:
            o = sub[0]
            segs = struct.unpack(">H", data[o + 6:o + 8])[0] // 2
            ends = struct.unpack(f">{segs}H", data[o + 14:o + 14 + 2 * segs])
            starts = struct.unpack(f">{segs}H", data[o + 16 + 2 * segs:o + 16 + 4 * segs])
            deltas = struct.unpack(f">{segs}h", data[o + 16 + 4 * segs:o + 16 + 6 * segs])
            ro = o + 16 + 6 * segs
            ranges = struct.unpack(f">{segs}H", data[ro:ro + 2 * segs])
            for s0, e0, dl, rg, si in zip(starts, ends, deltas, ranges, range(segs)):
                for ch in range(s0, min(e0, 0x2FFF) + 1):
                    if ch == 0xFFFF:
                        continue
                    if rg == 0:
                        g = (ch + dl) & 0xFFFF
                    else:
                        a = ro + 2 * si + rg + 2 * (ch - s0)
                        g = struct.unpack(">H", data[a:a + 2])[0]
                        g = (g + dl) & 0xFFFF if g else 0
                    glyph[ch] = g
        elif sub:
            o = sub[0]
            for i in range(struct.unpack(">I", data[o + 12:o + 16])[0]):
                s0, e0, g0 = struct.unpack(">III", data[o + 16 + 12 * i:o + 28 + 12 * i])
                for ch in range(s0, min(e0, s0 + 0x3000) + 1):
                    glyph[ch] = g0 + ch - s0
        adv = {ch: hadv[min(g, nhm - 1)] for ch, g in glyph.items()}
        adv[-1] = hadv[0]
        return adv, upem, asc - desc + gap
    except (OSError, KeyError, struct.error, IndexError, ValueError):
        return {-1: 500}, 1000, 1150


@lru_cache(maxsize=32)
def cap_desc(path: str) -> tuple[float, float]:
    """(capital height, descender depth) in em of a font, from its OS/2 table (Arial's values if it can't be read)."""
    try:
        data = open(path, "rb").read()
        base = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0
        n = struct.unpack(">H", data[base + 4:base + 6])[0]
        tb = {data[base + 12 + 16 * i:base + 16 + 16 * i]: struct.unpack(">II", data[base + 20 + 16 * i:base + 28 + 16 * i]) for i in range(n)}
        upem = struct.unpack(">H", data[tb[b"head"][0] + 18:tb[b"head"][0] + 20])[0]
        o = tb[b"OS/2"][0]
        version, desc = struct.unpack(">H", data[o:o + 2])[0], struct.unpack(">H", data[o + 76:o + 78])[0]
        cap = struct.unpack(">h", data[o + 88:o + 90])[0] if version >= 2 else 0
        return (cap / upem if cap > 0 else 0.716), desc / upem
    except (OSError, KeyError, struct.error, ZeroDivisionError, IndexError):
        return 0.716, 0.212


DESCENDERS = set("gjpqyQ,;()[]{}|@$_")


class TextLayout:
    """Where a title's lines go on a frame-sized layer, with the block centred across it (W/2): each line's width
    (letter spacing included, as CSS letter-spacing: after every letter), its left edge (lined up left, right or
    centred inside the block), its centre height, and for spaced titles where each letter is drawn (baselines)."""

    def __init__(self, sp, font_file: str, W: int, H: int):
        px = H / 1080
        self.size = size = sp.size * px
        adv, upem, line_units = advances(font_file)
        self.ls = ls = getattr(sp, "letter_spacing", 0) * px
        self.adv = lambda ch: adv.get(ord(ch), adv.get(-1, upem // 2)) / upem * size + ls   # noqa: E731
        self.lines = sp.content.split("\n")
        self.block = max(self.width(line) for line in self.lines)
        self.align, self.W = getattr(sp, "align", "center"), W
        self.pitch = line_units / upem * size + sp.line_spacing * px
        mid = H * ({"top": 0.12, "center": 0.5, "bottom": 0.88}[sp.position] + sp.offset_y)
        self.centres = [mid + (i - (len(self.lines) - 1) / 2) * self.pitch for i in range(len(self.lines))]
        self.cap, self.desc = (v * size for v in cap_desc(font_file))

    def width(self, text: str) -> float:
        return sum(self.adv(ch) for ch in text)

    def left_of(self, line: str) -> float:
        spare = self.block - self.width(line)
        return self.W / 2 - self.block / 2 + {"left": 0.0, "right": spare}.get(self.align, spare / 2)

    def shift(self) -> float:
        """How far right of its place (offset_x) the block's centre is: the place is its left or right edge when lined up that way."""
        return {"left": self.block / 2, "right": -self.block / 2}.get(self.align, 0.0)

    def baseline(self, i: int) -> float:
        """Line i's baseline, for letters drawn one at a time: so the line's capitals-to-descenders sit centred on its
        height, as drawtext centres a whole line."""
        d = self.desc if DESCENDERS & set(self.lines[i]) else 0.0
        return self.centres[i] + (self.cap - d) / 2

    def letters(self) -> list[tuple[float, float, str]]:
        """(x, baseline, letter) of every letter drawn (spaces left out), with the block centred at W/2."""
        out = []
        for i, line in enumerate(self.lines):
            x = self.left_of(line)
            for ch in line:
                if not ch.isspace():
                    out.append((x, self.baseline(i), ch))
                x += self.adv(ch)
        return out

    def rows(self) -> tuple[float, float]:
        """Top of the first line's capitals and bottom of the last line's descenders (or baseline)."""
        last = len(self.lines) - 1
        return self.baseline(0) - self.cap, self.baseline(last) + (self.desc if DESCENDERS & set(self.lines[last]) else 0.0)


def box_pad(sp, H: int) -> float:
    """The space between a title's text and its box's edge, in px."""
    bp = getattr(sp, "box_pad", None)
    return bp * H / 1080 if bp is not None else max(4, int(sp.size * H / 1080 * 0.25))


SLIDES = {"slide-left": (-1, 0), "slide-right": (1, 0), "slide-up": (0, -1), "slide-down": (0, 1)}


WIPES = {"wipe-left": (-1, 0), "wipe-right": (1, 0), "wipe-up": (0, -1), "wipe-down": (0, 1)}
COLOR_WIPES = {"color-left": (-1, 0), "color-right": (1, 0), "color-up": (0, -1), "color-down": (0, 1)}
SOFT, BAND = 0.015, 0.3   # a wipe's soft edge and a colour wipe's band, as fractions of what it crosses
FLICKER = ((0.10, 0.16), (0.28, 0.34), (0.45, 0.52), (0.62, 1.01))   # when a title flickering on shows (fractions of its time)
LOOP_PERIOD = {"breathe": 2.4, "sway": 2.4, "float": 3.0}


def wiping(c) -> bool:
    """Whether the clip comes in or goes out with a line, circle or colour wipe."""
    w = lambda s: s in WIPES or s in COLOR_WIPES or s == "circle"   # noqa: E731
    return (c.fade_in > 0 and w(c.in_style)) or (c.fade_out > 0 and w(c.out_style))


def _wipe_masks(c, bounds: tuple[float, float, float, float]) -> tuple[str, str]:
    """geq expressions (0..255, in X/Y of a mask the size of the frame, T = clip time) for how much of the clip shows,
    and for the colour band ("" when there is none), as it wipes in and out across `bounds` (left, top, right, bottom).
    Edges move with a smoothstep. The editor's preview (`clipWipe`) uses the same maths."""
    L, T_, R, B = bounds
    cx, cy, rmax = (L + R) / 2, (T_ + B) / 2, max(1.0, math.hypot(R - L, B - T_) / 2)
    show, band = ["1"], []

    def axis(d):   # 0 → 1 along the direction the edge travels, across the bounds
        dx, dy = d
        return {(1, 0): f"(X-{L:.1f})/{R - L:.1f}", (-1, 0): f"({R:.1f}-X)/{R - L:.1f}",
                (0, 1): f"(Y-{T_:.1f})/{B - T_:.1f}", (0, -1): f"({B:.1f}-Y)/{B - T_:.1f}"}[(dx, dy)]

    sides = []
    if c.fade_in > 0:
        sides.append(("in", c.in_style, f"clip(T/{c.fade_in:.3f},0,1)"))
    if c.fade_out > 0:
        sides.append(("out", c.out_style, f"clip((T-{c.duration - c.fade_out:.3f})/{c.fade_out:.3f},0,1)"))
    for side, st, raw in sides:
        p = f"({raw}*{raw}*(3-2*{raw}))"
        if st in WIPES:
            u, e = axis(WIPES[st]), f"{p}*{1 + SOFT}"
            show.append(f"clip(({e}-{u})/{SOFT},0,1)" if side == "in" else f"clip(({u}-{e}+{SOFT})/{SOFT},0,1)")
        elif st in COLOR_WIPES:
            u, e = axis(COLOR_WIPES[st]), f"{p}*{1 + BAND + SOFT}"
            band.append(f"clip(({e}-{u})/{SOFT},0,1)*clip(({u}-{e}+{BAND})/{SOFT},0,1)")
            show.append(f"clip(({e}-{BAND}+{SOFT}-{u})/{SOFT},0,1)" if side == "in" else f"clip(({u}-{e}+{SOFT})/{SOFT},0,1)")
        elif st == "circle":
            r = f"{p}*{1 + SOFT}" if side == "in" else f"(1-{p})*{1 + SOFT}"
            show.append(f"clip(({r}-hypot(X-{cx:.1f},Y-{cy:.1f})/{rmax:.1f})/{SOFT},0,1)")
    # the band only crosses the clip itself: past the far edge (where it rests once the wipe is done) and above or
    # below a title it would be a stray bar of colour
    inside = f"between(X,{L:.1f},{R:.1f})*between(Y,{T_:.1f},{B:.1f})"
    return "255*" + "*".join(show), (f"255*{inside}*min(1," + "+".join(band) + ")" if band else "")


def _mask_layer(f: list[str], tag: str, layer: str, expr: str, W: int, H: int, FPS: int, dur: float) -> str:
    """Multiply a moving mask (a geq expression worked out on a quarter-size frame, then enlarged smoothly) into the
    layer's transparency. Returns the new layer's label."""
    mw, mh = max(2, W // 4 // 2 * 2), max(2, H // 4 // 2 * 2)
    f.append(f"color=c=black:s={mw}x{mh}:r={FPS}:d={dur:.3f},format=gray,"
             f"geq=lum='{expr.replace('X', f'(X*{W / mw:.4f})').replace('Y', f'(Y*{H / mh:.4f})')}',scale={W}:{H}:flags=bilinear[{tag}mk]")
    return _multiply_alpha(f, tag, layer, f"{tag}mk")


def _multiply_alpha(f: list[str], tag: str, layer: str, mask: str) -> str:
    f.append(f"[{layer}]split[{tag}s1][{tag}s2]")
    f.append(f"[{tag}s1]alphaextract[{tag}al]")
    f.append(f"[{tag}al][{mask}]blend=all_mode=multiply[{tag}am]")
    f.append(f"[{tag}s2][{tag}am]alphamerge[{tag}mm]")
    return f"{tag}mm"


def _wipe(f: list[str], tag: str, c, layer: str, bounds, W: int, H: int, FPS: int) -> str:
    """The clip's layer (frame-sized, clip time from 0) with its wipes: masked, with the colour band laid on top."""
    show, band = _wipe_masks(c, bounds)
    layer = _mask_layer(f, tag, layer, show, W, H, FPS, c.duration)
    if band:
        f.append(f"color=c=0x{c.wipe_color[1:]}:s={W}x{H}:r={FPS}:d={c.duration:.3f},format=yuva420p[{tag}bc]")
        b = _mask_layer(f, tag + "b", f"{tag}bc", band, W, H, FPS, c.duration)
        f.append(f"[{layer}][{b}]overlay=0:0:eof_action=pass[{tag}wb]")
        layer = f"{tag}wb"
    return layer


def _bounce(u: str) -> str:
    """Ease-out bounce (0 → 1, landing with three smaller bounces)."""
    n, d = 7.5625, 2.75
    return (f"if(lt({u},{1 / d:.5f}),{n}*{u}*{u},if(lt({u},{2 / d:.5f}),{n}*pow({u}-{1.5 / d:.5f},2)+0.75,"
            f"if(lt({u},{2.5 / d:.5f}),{n}*pow({u}-{2.25 / d:.5f},2)+0.9375,{n}*pow({u}-{2.625 / d:.5f},2)+0.984375)))")


def title_turns(c) -> bool:
    """Whether a title is turned at some moment: an angle, angle keyframes, tumbling in or out, or swaying."""
    sp = c.text
    return (sp.turning() or sp.loop == "sway" or (c.fade_in > 0 and c.in_style == "tumble")
            or (c.fade_out > 0 and c.out_style == "tumble"))


def title_angle_expr(c, t: str = "t") -> str:
    """A title's angle (degrees clockwise) at clip time `t`: its own angle or keyframes, plus tumbling and swaying."""
    sp, parts = c.text, [angle_expr(c.text, t)]
    if c.fade_in > 0 and c.in_style == "tumble":
        parts.append(f"-180*pow(1-clip({t}/{c.fade_in:.3f},0,1),3)")
    if c.fade_out > 0 and c.out_style == "tumble":
        parts.append(f"180*pow(clip(({t}-{c.duration - c.fade_out:.3f})/{c.fade_out:.3f},0,1),3)")
    if sp.loop == "sway":
        parts.append(f"4*sin(2*PI*{t}/{LOOP_PERIOD['sway']})")
    return "+".join(parts)


def title_scale_expr(c, t: str = "t") -> str:
    """A title's size (1 = as set) at clip time `t`: a pop or zoom, a stomp (slamming down from 2.5 times its size), breathing."""
    parts = [] if _zoom_expr(c, t) == "1" else [_zoom_expr(c, t)]
    if c.fade_in > 0 and c.in_style == "stomp":
        parts.append(f"(1+1.5*(1-pow(clip({t}/{c.fade_in:.3f},0,1),2)))")
    if c.text.loop == "breathe":
        parts.append(f"(1+0.04*sin(2*PI*{t}/{LOOP_PERIOD['breathe']}))")
    return "*".join(parts) or "1"


TITLE_SLIDE = 0.25   # titles slide a quarter of the frame (fading as they go), so they show from the first moment


def _slide_exprs(c, t: str = "t", start: float | None = None, dist: float = 1.0) -> tuple[str, str]:
    """Extra x and y (as "+(...)*{S}", {S} being the frame width or height) for a clip sliding in or out: it comes in
    from the side opposite its direction, slowing down as it arrives (ease-out), and leaves speeding up (ease-in), over
    fade_in / fade_out seconds, over `dist` of the frame (video: all of it; titles: TITLE_SLIDE). `t` is the timeline
    time; empty strings when the clip doesn't slide. The editor's preview
    uses the same curves (lib/timeline.ts clipMotion)."""
    s0 = c.start if start is None else start
    xs, ys = [], []
    if c.fade_in > 0 and c.in_style in SLIDES:
        dx, dy = SLIDES[c.in_style]
        e = f"pow(1-clip(({t}-{s0:.3f})/{c.fade_in:.3f},0,1),3)"   # 1 → 0
        if dx: xs.append(f"{-dx}*{e}")
        if dy: ys.append(f"{-dy}*{e}")
    if c.fade_out > 0 and c.out_style in SLIDES:
        dx, dy = SLIDES[c.out_style]
        e = f"pow(clip(({t}-{s0 + c.duration - c.fade_out:.3f})/{c.fade_out:.3f},0,1),3)"   # 0 → 1
        if dx: xs.append(f"{dx}*{e}")
        if dy: ys.append(f"{dy}*{e}")
    return (f"+({'+'.join(xs)})*{dist}*{{S}}" if xs else ""), (f"+({'+'.join(ys)})*{dist}*{{S}}" if ys else "")


def _zoom_expr(c, t: str = "t") -> str:
    """The clip's size (1 = full) while it zooms in or out, in clip-local time `t`: in, it grows from 60% with a small
    overshoot (a pop); out, it grows to 130% as it fades. 1 when not zooming."""
    parts = []
    if c.fade_in > 0 and c.in_style == "zoom":
        u = f"(clip({t}/{c.fade_in:.3f},0,1)-1)"
        parts.append(f"(0.6+0.4*(1+2.70158*pow({u},3)+1.70158*pow({u},2)))")   # ease-out-back from 0.6 to 1
    if c.fade_out > 0 and c.out_style == "zoom":
        parts.append(f"(1+0.3*pow(clip(({t}-{c.duration - c.fade_out:.3f})/{c.fade_out:.3f},0,1),2))")
    return "*".join(parts) or "1"


def _envelope(c) -> str:
    """Per-frame volume following the clip's gain points (clip-local seconds). Empty when the clip has none."""
    pts: dict[float, float] = {}
    for k in sorted(c.vol_keys, key=lambda k: k.t):
        pts[round(k.t, 3)] = k.gain  # two points at the same instant: the later one wins (avoids a divide by zero)
    if not pts:
        return ""
    return f",volume='{_interp(sorted(pts.items()), 't')}':eval=frame"


# Speech clean-up for the "Enhance audio" clip option: remove rumble below the voice, reduce steady background noise,
# then even out loudness to a streaming-friendly level (about -16 LUFS) without clipping.
# Loudness targets for the whole export (EBU R128 measurement): integrated loudness in LUFS and the true-peak ceiling.
LOUDNESS = {"podcast": (-16.0, -1.5, "Podcasts and Spotify (-16 LUFS)"),
            "youtube": (-14.0, -1.0, "YouTube and social video (-14 LUFS)"),
            "broadcast": (-23.0, -1.0, "TV / EBU R128 (-23 LUFS)")}
ENHANCE_CHAIN = "highpass=f=80,afftdn=nr=14:nf=-45:tn=1,loudnorm=I=-16:TP=-1.5:LRA=11"


# "Duck": dip a clip (music) by roughly 12-14 dB while the voice is above about -34 dB; quick attack, 0.3 s release so it is back up within a short pause.
DUCK_FILTER = "sidechaincompress=threshold=0.02:ratio=6:attack=20:release=300:makeup=1"
DUCK_THRESHOLD = {"high": 0.006, "usual": 0.02, "low": 0.06}   # how loud the voice must be before the music starts to dip
# light ducking keeps this share of the clip un-ducked and mixes it back in: about half the dip in dB (-12 dB -> -6),
# and never more than 9.5 dB
DUCK_LIGHT = 1 / 3


def _atempo(speed: float) -> str:
    parts = []
    while speed > 2.0:
        parts.append("atempo=2.0"); speed /= 2.0
    while speed < 0.5:
        parts.append("atempo=0.5"); speed /= 0.5
    if abs(speed - 1.0) > 1e-6 or parts:
        parts.append(f"atempo={speed:.5f}")
    return ",".join(parts)  # empty at normal speed: atempo=1 is a no-op that also cut delayed audio short on FFmpeg 9


def _fpath(p: str) -> str:
    """Escape a filesystem path for use inside a single-quoted filtergraph option value."""
    return p.replace("\\", "/").replace(":", "\\:").replace("'", "")


@lru_cache
def font_metrics(path: str) -> tuple[str, float, float]:
    """(family name, line cell height in em, vertical shift in em) of a TrueType/OpenType font, from its name, head and
    OS/2 tables. libass sizes text by the cell height (Windows ascent + descent), drawtext by the em: the ratio makes them
    match. libass centres the whole cell, drawtext the glyphs actually drawn (for usual text: capital height down to
    the descenders): the shift, (ascent - capital height) / 2, moves libass lines up to where drawtext puts them.
    Falls back to Arial's values if the file can't be read."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        base = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0   # a collection: its first font
        n = struct.unpack(">H", data[base + 4:base + 6])[0]
        tables = {data[base + 12 + 16 * i:base + 16 + 16 * i]: struct.unpack(">II", data[base + 20 + 16 * i:base + 28 + 16 * i])
                  for i in range(n)}
        name_off = tables[b"name"][0]
        count, str_off = struct.unpack(">HH", data[name_off + 2:name_off + 6])
        family = ""
        for i in range(count):
            plat, enc, lang, nid, ln, off = struct.unpack(">HHHHHH", data[name_off + 6 + 12 * i:name_off + 18 + 12 * i])
            raw = data[name_off + str_off + off:name_off + str_off + off + ln]
            if nid == 1 and plat == 3 and (lang == 0x409 or not family):
                family = raw.decode("utf-16-be", "replace")
            elif nid == 1 and plat == 1 and not family:
                family = raw.decode("latin-1")
        upem = struct.unpack(">H", data[tables[b"head"][0] + 18:tables[b"head"][0] + 20])[0]
        o = tables[b"OS/2"][0]
        asc, desc = struct.unpack(">HH", data[o + 74:o + 78])
        version = struct.unpack(">H", data[o:o + 2])[0]
        cap = struct.unpack(">h", data[o + 88:o + 90])[0] if version >= 2 else 0
        shift = (asc - cap) / 2 / upem if 0 < cap < asc else 0.0945
        return (family or "Arial"), (asc + desc) / upem, shift
    except (OSError, KeyError, struct.error, ZeroDivisionError, IndexError):
        return "Arial", 1.117, 0.0945


def _ass_color(hex6: str, alpha: int = 0) -> str:
    """#rrggbb as an ASS colour (&HAABBGGRR, alpha 0 = opaque)."""
    return f"&H{alpha:02X}{hex6[5:7]}{hex6[3:5]}{hex6[1:3]}".upper()


def _ass_time(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _ass_text(s: str) -> str:
    """Plain text for an ASS event: braces would start style codes and a backslash an escape, so they are swapped for look-alikes."""
    return s.replace("\\", "\u2216").replace("{", "(").replace("}", ")").replace("\n", "\\N")


# Spoken-word captions come in and go out with these (any other style fades); they don't turn or move while they show.
CAPTION_IN = ("fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom", "stomp", "bounce", "flicker", "blur")
CAPTION_OUT = ("fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom", "flicker", "blur")


def _bounce_out(u: float) -> float:
    n, d = 7.5625, 2.75
    if u < 1 / d:
        return n * u * u
    if u < 2 / d:
        return n * (u - 1.5 / d) ** 2 + 0.75
    if u < 2.5 / d:
        return n * (u - 2.25 / d) ** 2 + 0.9375
    return n * (u - 2.625 / d) ** 2 + 0.984375


def caption_motion(c, local: float) -> tuple[float, float, float, float, float]:
    """How a spoken-word caption looks at clip time `local` while it comes in or goes out: (opacity, dx, dy as fractions
    of the frame, size, blur in em). The editor's clipMotion and blurAt on asCaption(c), point for point."""
    fi, fo = c.fade_in or 0, c.fade_out or 0
    ins = c.in_style if c.in_style in CAPTION_IN else "fade"
    outs = c.out_style if c.out_style in CAPTION_OUT else "fade"
    op, dx, dy, scale, blur = 1.0, 0.0, 0.0, 1.0, 0.0
    clamp = lambda v: max(0.0, min(1.0, v))   # noqa: E731
    on = lambda u: any(a <= u <= b for a, b in FLICKER)   # noqa: E731
    if fi > 0:
        u = clamp(local / fi)
        if ins == "fade":
            op *= u
        elif ins == "zoom":
            op *= clamp(local / (0.3 * fi))
            v = u - 1
            if not c.keys:
                scale *= 0.6 + 0.4 * (1 + 2.70158 * v ** 3 + 1.70158 * v ** 2)
        elif ins in SLIDES:
            e = (1 - u) ** 3 * 0.25
            dx -= SLIDES[ins][0] * e
            dy -= SLIDES[ins][1] * e
            op *= u
        elif ins == "stomp":
            op *= clamp(local / (0.3 * fi))
            scale *= 1 + 1.5 * (1 - u * u)
        elif ins == "bounce":
            op *= clamp(local / (0.25 * fi))
            dy -= 0.3 * (1 - _bounce_out(u))
        elif ins == "blur":
            op *= u
        if ins == "flicker" and local < fi and not on(local / fi):
            op = 0.0
        if ins == "blur" and local < fi:
            blur = max(blur, (1 - max(0.0, local) / fi) ** 2)
    if fo > 0:
        v = clamp((local - (c.duration - fo)) / fo)
        if outs in ("fade", "zoom", "blur") or outs in SLIDES:
            op *= 1 - v
        if outs == "zoom" and not c.keys:
            scale *= 1 + 0.3 * v ** 2
        if outs in SLIDES:
            dx += SLIDES[outs][0] * v ** 3 * 0.25
            dy += SLIDES[outs][1] * v ** 3 * 0.25
        if outs == "flicker" and local >= c.duration - fo and not on(1 - (local - (c.duration - fo)) / fo):
            op = 0.0
        if outs == "blur" and local > c.duration - fo:
            blur = max(blur, min(1.0, (local - (c.duration - fo)) / fo) ** 2)
    return op, dx, dy, scale, 0.25 * blur


# libass blur per px of glow, and border per square root of it: measured against drawtext's glow on the same title
# (glow 10, 30 and 60 on a 640x360 export: the glow's total brightness within about 20%; see test_highlight)
GLOW_ASS_BLUR, GLOW_ASS_GROW = 0.5, 0.4


def highlight_ass(clips, W: int, H: int, family: str, cell: float, shift: float = 0.0, metrics=None, fps: int = 30) -> str:
    """Captions with the spoken word highlighted, as an ASS subtitle file for libass. Each clip gets its own style
    (size, colour, box or outline and shadow, as drawtext would draw it) and one event per stretch of time: the line
    with one word coloured while it is said, the plain line between words. While a caption comes in or goes out, its
    events are cut into one per frame, each with that frame's place, size, see-through-ness and blur (caption_motion).
    A glowing caption (without a box) has each event copied onto a layer under it: the line all in the glow colour,
    thickened and blurred as drawtext's glow is; an outer glow colour adds a wider halo under that. 3D sides are
    copies too, moved by each step of the extrusion in its colour, farthest first, on a layer between the glow and the
    caption (layers per clip: outer glow 4k, glow 4k+1, 3D sides 4k+2, the caption 4k+3)."""
    styles, events = [], []
    for k, c in enumerate(clips):
        sp = c.text
        fam, cl, sh = metrics(c) if metrics else (family, cell, shift)   # each clip's own font, when it has one
        px = sp.size * H / 1080
        if sp.box:
            # style 4: one box for the whole line in BackColour (style 3 boxes each colour run, and the overlaps show)
            border, outline, oc, shadow = 4, box_pad(sp, H), _ass_color("#000000", 0xFF), 0.0   # invisible glyph outline: its width pads the box
        else:
            border, outline, oc = 1, (max(1.0, sp.outline * H / 1080) if sp.outline else 0.0), _ass_color(sp.outline_color)
            shadow = max(1.0, sp.shadow * H / 1080) if sp.shadow and not sp.shadow_blur else 0.0   # a soft one is a copy (below)
        b, i = (-1 if getattr(sp, "bold", False) else 0), (-1 if getattr(sp, "italic", False) else 0)
        # the box's colour and see-through-ness (ASS alpha: 0 solid, 255 clear); without a box, the shadow's
        sa = round((1 - sp.shadow_opacity) * 255)   # the shadow's ASS alpha
        back = _ass_color(sp.box_color, round((1 - sp.box_opacity) * 255)) if sp.box else _ass_color(sp.shadow_color, sa)
        styles.append(f"Style: c{k},{fam},{px * cl:.1f},{_ass_color(sp.color)},{_ass_color(sp.color)},{oc},{back},"
                      f"{b},{i},0,0,100,100,{getattr(sp, 'letter_spacing', 0) * H / 1080:.1f},0,{border},{outline:.1f},{shadow:.1f},5,0,0,0,1")
        # a box with a glow, 3D sides or a soft shadow: the box alone (invisible letters, style c{k}) goes under them all,
        # and the caption and its copies are drawn without a box (style c{k}n, outline and shadow as without a box)
        apart = bool(sp.box and (sp.glow or sp.extrude or (sp.shadow and sp.shadow_blur)))
        if apart:
            n_out = max(1.0, sp.outline * H / 1080) if sp.outline else 0.0
            n_shad = max(1.0, sp.shadow * H / 1080) if sp.shadow and not sp.shadow_blur else 0.0
            styles.append(f"Style: c{k}n,{fam},{px * cl:.1f},{_ass_color(sp.color)},{_ass_color(sp.color)},{_ass_color(sp.outline_color)},"
                          f"{_ass_color(sp.shadow_color, sa)},{b},{i},0,0,100,100,{getattr(sp, 'letter_spacing', 0) * H / 1080:.1f},0,1,"
                          f"{n_out:.1f},{n_shad:.1f},5,0,0,0,1")
        y = H * ({"top": 0.12, "center": 0.5, "bottom": 0.88}[sp.position] + sp.offset_y) - sh * px
        parts = [p for p in re.split(r"(\s+)", sp.content) if p]
        speed = c.speed or 1.0
        end = c.start + c.duration

        def line(on: int) -> str:
            out, k_word = [], 0
            for p in parts:
                if p.isspace():
                    out.append(_ass_text(p))
                    continue
                out.append(f"{{\\c{_ass_color(sp.highlight)}&}}{_ass_text(p)}{{\\c{_ass_color(sp.color)}&}}" if k_word == on else _ass_text(p))
                k_word += 1
            return "".join(out)

        mine: list[tuple[float, float, str]] = []
        cur = c.start
        for i, (a, b) in enumerate(sp.words):
            ta = min(max(c.start + (a - c.in_point) / speed, c.start), end)
            tb = min(max(c.start + (b - c.in_point) / speed, c.start), end)
            if ta > cur + 0.005:
                mine.append((cur, ta, line(-1)))
            if tb > max(ta, cur) + 0.005:
                mine.append((max(ta, cur), tb, line(i)))
            cur = max(cur, tb)
        if end > cur + 0.005:
            mine.append((cur, end, line(-1)))
        # moments the look changes: every frame while it comes in or goes out
        step, cuts = 1.0 / max(1, fps), []
        if c.fade_in > 0:
            cuts += [c.start + j * step for j in range(1, int(c.fade_in / step) + 2)]
        if c.fade_out > 0:
            cuts += [end - c.fade_out + j * step for j in range(0, int(c.fade_out / step) + 1)]
        if len(sp.spin) > 1:   # and every frame while it turns between angle keyframes
            k0, k1 = c.start + sp.spin[0].t, min(end, c.start + sp.spin[-1].t)
            cuts += [k0 + j * step for j in range(0, int(max(0.0, k1 - k0) / step) + 2)]
        base = {"1": 0, "3": 0xFF if sp.box else 0, "4": int(back[2:4], 16)}
        own, base_own = (f"c{k}n", {"1": 0, "3": 0, "4": sa}) if apart else (f"c{k}", base)   # the caption's style
        # a sharp shadow falls down-right in ASS; another direction moves it with \xshad / \yshad
        own_shad = (n_shad if apart else shadow) if sp.shadow and not sp.shadow_blur else 0.0
        sdx, sdy = EXTRUDE_DIRS[sp.shadow_dir]
        aim = f"\\xshad{sdx * own_shad:.1f}\\yshad{sdy * own_shad:.1f}" if own_shad and sp.shadow_dir != "down-right" else ""
        # glow layers (layer, colour, blur), under the caption's own (4k+3): the outer halo lowest
        g = sp.glow * H / 1080 if sp.glow else 0.0
        glows = ([(4 * k, sp.glow_outer, g * GLOW_ASS_BLUR * 2)] if g and sp.glow_outer else []) + ([(4 * k + 1, sp.glow_color, g * GLOW_ASS_BLUR)] if g else [])
        sides = list(zip(sp.extrusion(), sp.extrusion_colors()))
        # a soft shadow: one more copy, moved by the shadow, 75% solid and blurred, over the 3D sides (as the preview)
        soft = (sp.shadow_xy(), sp.shadow_color, sp.shadow_blur * H / 1080 * GLOW_ASS_BLUR) if sp.shadow and sp.shadow_blur else None
        grow = (sp.outline * H / 1080 if sp.outline else 0.0) + GLOW_ASS_GROW * g ** 0.5
        # line spacing: ASS has none, so each line becomes its own event, centred on its own place, one font size
        # (libass's own line step: measured) plus the spacing apart. Not with a box: one box per line would differ from
        # the preview's single box, and overlap where the spacing is negative
        n_lines = sp.content.count("\n") + 1
        pitch = px * cl + sp.line_spacing * H / 1080 if sp.line_spacing and n_lines > 1 and not sp.box else 0.0
        for a, b, whole in mine:
            edges = [a, *sorted(x for x in cuts if a + 1e-6 < x < b - 1e-6), b]
            for pa, pb in zip(edges, edges[1:]):
                op, dx, dy, sc, bl = caption_motion(c, pa - c.start)
                if op <= 0.002 or _ass_time(pa) == _ass_time(pb):
                    continue
                cx, cy = W / 2 + (sp.offset_x + dx) * W, y + dy * H
                ang = angle_at(sp, pa - c.start)
                turn = f"\\org({cx:.1f},{cy:.1f})\\frz{-ang:.2f}" if abs(ang) > 0.005 else ""
                looks = boxed = ""
                if op < 0.998:
                    looks += "".join(f"\\{n}a&H{round(255 - (255 - v) * op):02X}&" for n, v in base_own.items())
                    boxed += "".join(f"\\{n}a&H{round(255 - (255 - v) * op):02X}&" for n, v in base.items())
                if abs(sc - 1) > 0.001:
                    looks += f"\\fscx{sc * 100:.1f}\\fscy{sc * 100:.1f}"
                for i, txt in enumerate(whole.split("\\N") if pitch else [whole]):
                    if pitch:   # each line alone: spaces at its ends would shift it off centre
                        txt = txt.strip()
                        if not txt:
                            continue
                    ly = (i - (n_lines - 1) / 2) * pitch * sc if pitch else 0.0
                    # turned (clockwise; ASS turns the other way) about the middle of the whole caption, so its lines, glow
                    # and 3D copies turn together
                    tags = f"\\an5\\pos({cx:.1f},{cy + ly:.1f})" + turn + looks + aim
                    if apart:   # the box alone, lowest: the letters see-through (its padding outline already is)
                        scale = f"\\fscx{sc * 100:.1f}\\fscy{sc * 100:.1f}" if abs(sc - 1) > 0.001 else ""
                        events.append((pa, pb, 4 * k, f"c{k}", "{" + f"\\an5\\pos({cx:.1f},{cy + ly:.1f})" + turn + boxed + scale + "\\1a&HFF&}" + txt))
                    for gl, gcol, sigma in glows:   # the glow under the caption: the whole line in its colour, blurred
                        gc = _ass_color(gcol)
                        gtxt = re.sub(r"\\c&H[0-9A-F]{8}&", f"\\\\c{gc}&", txt)
                        events.append((pa, pb, gl, own, "{" + tags + f"\\1c{gc}&\\3c{gc}&\\bord{grow:.2f}\\shad0\\blur{max(bl * px, sigma):.2f}" + "}" + gtxt))
                    copies = [((sx, sy), scol, "", 0.0) for (sx, sy), scol in sides]
                    if soft:
                        copies.append((soft[0], soft[1], "shadow", soft[2]))
                    for (sx, sy), scol, alpha, sblur in copies:   # the 3D sides (the line in each side's colour, moved by its step), then a soft shadow
                        sc_ = _ass_color(scol)
                        stxt = re.sub(r"\\c&H[0-9A-F]{8}&", f"\\\\c{sc_}&", txt)
                        moved = re.sub(r"\\pos\(([-\d.]+),([-\d.]+)\)", lambda m: f"\\pos({float(m[1]) + sx * sc * H / 1080:.1f},{float(m[2]) + sy * sc * H / 1080:.1f})", tags)
                        so = round(255 * sp.shadow_opacity)
                        half = f"\\1a&H{round(255 - so * op):02X}&\\3a&H{round(255 - so * op):02X}&" if alpha else ""   # the shadow's solidity, faded with the caption
                        sb = max(bl * px, sblur)
                        events.append((pa, pb, 4 * k + 2, own, "{" + moved + f"\\1c{sc_}&\\3c{sc_}&\\shad0" + half + (f"\\blur{sb:.2f}" if sb > 0.0005 else "") + "}" + stxt))
                    if bl > 0.0005:
                        tags += f"\\blur{bl * px:.2f}"
                    events.append((pa, pb, 4 * k + 3, own, "{" + tags + "}" + txt))
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
        "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *styles, "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        *(f"Dialogue: {layer},{_ass_time(a)},{_ass_time(b)},{style},,0,0,0,,{txt}" for a, b, layer, style, txt in sorted(events, key=lambda e: (e[0], e[2]))), ""])


JOIN_FADE = 0.012  # seconds: the usual fade either side of a cut so the waveform jump does not click (Timeline.join_fade)


def _join_edges(t, c) -> tuple[bool, bool]:
    """(start_is_cut, end_is_cut): another clip on this track touches this one's start/end and the sound does not simply
    continue across (different file, speed, or a jump in the source). Continuous joins are left untouched."""
    sp = c.speed or 1
    def touches(o, before: bool) -> bool:
        if o is c or o.text or o.muted or o.freeze or c.freeze:
            return False
        gap = (c.start - (o.start + o.duration)) if before else (o.start - (c.start + c.duration))
        if abs(gap) > 0.002:
            return False
        if o.asset_id == c.asset_id and not o.reverse and not c.reverse:
            first, second = (o, c) if before else (c, o)
            if abs(first.in_point + first.duration * (first.speed or 1) - second.in_point) < 0.005:
                return False  # same source carrying straight on (even if the speed changes here, as in a speed ramp)
        return True
    return any(touches(o, True) for o in t.clips), any(touches(o, False) for o in t.clips)


def _meta_escape(s: str) -> str:
    """ffmetadata values: '=', ';', '#', '\\' and newlines must be escaped."""
    return "".join("\\" + ch if ch in "=;#\\\n" else ch for ch in s.replace("\r", " "))


def chapters_ffmetadata(markers, start: float, end: float) -> str | None:
    """Chapter list (ffmetadata text) for the part of the timeline from `start` to `end` seconds, or None if there are no markers in it.

    Each marker starts a chapter that runs to the next marker (the last one to `end`). Times are relative to the exported part. If the first
    marker is not at the very start, a chapter named "Start" covers the opening so the list begins at 0:00 (players and YouTube expect that).
    """
    pts: list[tuple[float, str]] = []
    for m in sorted(markers, key=lambda m: m.t):
        if start - 1e-6 <= m.t < end - 0.05:
            rel = round(max(0.0, m.t - start), 3)
            if not pts or rel - pts[-1][0] >= 0.05:
                pts.append((rel, m.label.strip()))
    if not pts:
        return None
    if pts[0][0] > 0.05:
        pts.insert(0, (0.0, "Start"))
    length = end - start
    lines = [";FFMETADATA1"]
    for i, (t, label) in enumerate(pts):
        nxt = pts[i + 1][0] if i + 1 < len(pts) else length
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(round(t * 1000))}", f"END={int(round(nxt * 1000))}",
                  f"title={_meta_escape(label or f'Chapter {i + 1}')}"]
    return "\n".join(lines) + "\n"


_UNSAFE_NAME = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


def export_title(name: str) -> str:
    """The project name as an export's title tag: one line, no control characters, at most 160 characters."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", name or "").split())[:160]


def export_filename(name: str, fmt: str, window: tuple[float, float] | None = None, fallback: str = "render") -> str:
    """A download name made from the project name ("Summer vlog.mp4", "Summer vlog 0m10s-0m12s.mp3"): characters Windows
    and macOS refuse are dropped, and an empty or dot-only name falls back to `fallback`."""
    base = " ".join(_UNSAFE_NAME.sub(" ", name or "").split()).strip(" .")[:120].rstrip(" .") or fallback
    if window:
        f = lambda s: f"{int(s // 60)}m{round(s % 60, 1):g}s"
        base += f" {f(window[0])}-{f(window[1])}"
    return f"{base}.{fmt}"


# A clip that ends this long before a range starts can still be heard in it: the ducking compressor lets go over 300 ms.
WINDOW_TAIL = 1.0


def _touches_window(c, start: float, end: float) -> bool:
    """Whether a clip can affect the output of a range export of [start, end): everything a clip draws or plays stays
    inside its own span on the timeline, except the ducking release just after it ends."""
    return c.start < end and c.start + c.duration > start - WINDOW_TAIL


IN_GRAPH_REVERSE = 10.0   # up to this much source is reversed inside the export's graph (FFmpeg keeps every frame in memory)
REVERSE_PIECE = 5.0       # longer clips are reversed on disk in pieces this long, then joined last piece first


def prepare_reversed(tl: Timeline, refs: dict[str, AssetRef], ffmpeg: str, workdir: str,
                     timeout: float = 1800) -> tuple[Timeline, dict[str, AssetRef]]:
    """Reversed clips with more than IN_GRAPH_REVERSE seconds of source are played backwards into a file first, a few
    seconds at a time (so memory stays small whatever the length), and the clip then points at that file, forwards.
    Returns the timeline and asset refs to export; unchanged when nothing needs it."""
    tracks, refs2, n = [], dict(refs), 0
    for t in tl.tracks:
        clips = []
        for c in t.clips:
            src = c.duration * c.speed
            a = refs.get(c.asset_id)
            if not (c.reverse and a and a.media_type in ("video", "audio") and src > IN_GRAPH_REVERSE + 1e-6) or t.hidden:
                clips.append(c)
                continue
            n += 1
            d = os.path.join(workdir, f"rev{n}")
            os.makedirs(d, exist_ok=True)
            video, audio = a.media_type == "video", a.media_type == "audio" or a.has_audio
            ext = "mkv" if video else "wav"
            pieces, at = [], c.in_point + src
            while at > c.in_point + 1e-6:  # from the end of the used part back to its start
                start = max(c.in_point, at - REVERSE_PIECE)
                out = os.path.join(d, f"p{len(pieces):04d}.{ext}")
                cmd = [ffmpeg, "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{at - start:.3f}", "-i", a.path]
                if video:
                    cmd += ["-vf", "reverse", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p"]
                    cmd += ["-af", "areverse", "-c:a", "pcm_s16le", "-ar", "48000"] if audio else ["-an"]
                else:
                    cmd += ["-vn", "-af", "areverse", "-c:a", "pcm_s16le", "-ar", "48000"]
                r = subprocess.run(cmd + [out], capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN)
                if r.returncode != 0 or not os.path.exists(out):
                    raise RuntimeError("Could not reverse a clip: " + r.stderr[-400:])
                pieces.append(out)
                at = start
            listing = os.path.join(d, "pieces.txt")
            with open(listing, "w", encoding="utf-8") as fh:
                fh.writelines(f"file '{os.path.basename(p)}'\n" for p in pieces)
            joined = os.path.join(d, f"reversed.{ext}")
            r = subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", joined],
                               capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN)
            if r.returncode != 0 or not os.path.exists(joined):
                raise RuntimeError("Could not join a reversed clip: " + r.stderr[-400:])
            for p in pieces:
                os.remove(p)
            key = f"reversed-{n}"
            refs2[key] = AssetRef(joined, a.media_type, a.has_audio)
            clips.append(c.model_copy(update={"asset_id": key, "in_point": 0.0, "reverse": False}))
        tracks.append(t.model_copy(update={"clips": clips}))
    return (tl.model_copy(update={"tracks": tracks}), refs2) if n else (tl, refs)


def cover_focus(fx, dur: float) -> tuple[str, str]:
    """The focus point of a filled clip as crop expressions of the clip's own time t: still, or moving from focus_x/y to
    focus_x_end/y_end across the clip (a slow pan), at a steady speed or, with focus_ease, starting and stopping smoothly
    (the keyframes' smooth curve). The editor's preview (`coverFocus`) matches."""
    u = f"clip(t/{max(dur, 0.001):.4f},0,1)"
    if fx.focus_ease:
        u = CURVES["smooth"].format(u=u)
    def one(a: float, b: float | None) -> str:
        return f"{a:.4f}" if b is None or abs(b - a) < 1e-6 else f"({a:.4f}+({b - a:.4f})*{u})"
    return one(fx.focus_x, fx.focus_x_end), one(fx.focus_y, fx.focus_y_end)

def backdrop_tint(color: str, amount: float) -> str:
    """A filter (with its trailing comma) that mixes each pixel towards `color`: out = in * (1 - amount) + colour * amount,
    as a colour laid over at that opacity. `color` is a validated #rrggbb."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    k = 1 - amount
    return f"lutrgb=r=val*{k:.3f}+{r * amount:.2f}:g=val*{k:.3f}+{g * amount:.2f}:b=val*{k:.3f}+{b * amount:.2f},"

def build_command(tl: Timeline, assets: dict[str, AssetRef], out_path: str, encoder: str,
                  enc_args: list[str], ffmpeg: str = "ffmpeg", font: str | None = None,
                  workdir: str | None = None, graph_flag: str | None = None, audio_only: str = "",
                  window: tuple[float, float] | None = None, chapters: bool = True, title: str = "",
                  year: int | None = None, loudness: str = "", cover: str | None = None,
                  artist: str = "", album: str = "") -> tuple[list[str], float]:
    """audio_only: \"\" for a video file, or \"mp3\" / \"wav\" for a sound-only file (no picture is built at all).
    window: (start, end) seconds of the timeline to keep. Clips that cannot reach the window are left out; the rest is composed on the
    timeline's own clock and the output is cut to the window, so reverse, animation and ducking inside the range are exactly as in a full export. Returns the length of what is written."""
    W, H, FPS = tl.width, tl.height, tl.fps
    dur = tl.total_duration()
    if dur <= 0:
        raise ValueError("Timeline is empty")
    full = out_dur = dur
    seek = ""
    if window:
        a0, b0 = max(0.0, window[0]), min(window[1], full)
        if b0 - a0 < 0.05:
            raise ValueError("The chosen range is empty or outside the timeline")
        seek, out_dur = f"{a0:.3f}", b0 - a0
    cmd = [ffmpeg, "-y", "-hide_banner", "-nostdin", "-progress", "pipe:1", "-nostats"]
    inputs: list[tuple] = []  # (clip, asset)
    for t in tl.tracks:
        if t.kind == "text" or t.hidden:
            continue
        for c in sorted(t.clips, key=lambda c: c.start):  # later start = drawn on top
            if window and not _touches_window(c, float(seek), float(seek) + out_dur):
                continue  # cannot be seen or heard in the range: not opened or decoded at all
            a = assets[c.asset_id]
            if t.kind == "video" and a.media_type == "audio":
                raise ValueError("Audio asset placed on a video track")
            if t.kind == "audio" and a.media_type == "image":
                raise ValueError("Image asset placed on an audio track")
            idx = len(inputs)
            if a.media_type == "image":
                cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{c.duration:.3f}", "-i", a.path]
            else:
                cmd += ["-i", a.path]
            inputs.append((t, c, a, idx))

    chapter_idx = None
    if chapters and audio_only in ("", "mp3") and workdir:  # MP4 and MP3 (ID3 CHAP) carry chapters; WAV has no chapter list
        meta = chapters_ffmetadata(tl.markers, float(seek or 0), float(seek or 0) + out_dur)
        if meta:
            mp = os.path.join(workdir, "chapters.txt")
            with open(mp, "w", encoding="utf-8") as fh:
                fh.write(meta)
            chapter_idx = len(inputs)
            cmd += ["-f", "ffmetadata", "-i", mp]
    cover_idx = None
    if cover and audio_only == "mp3":  # an image from the library as the MP3's cover art (podcast apps and players show it)
        cover_idx = len(inputs) + (chapter_idx is not None)
        cmd += ["-i", cover]

    f = [] if audio_only else [f"color=c=black:s={W}x{H}:r={FPS}:d={dur:.3f},format=yuv420p[v0]"]
    last, n = "v0", 0
    audio_labels = []
    duck_labels = []  # music-like clips that dip under the rest of the audio
    duck_depth = {}   # their labels' depths
    for t, c, a, i in inputs:
        if t.kind == "video" and a.media_type in ("video", "image") and not audio_only:
            n += 1
            fx = c.fx
            if a.media_type == "video" and c.freeze:
                trim = (f"trim=start={c.in_point:.3f}:duration=0.2,setpts=PTS-STARTPTS,"
                        f"tpad=stop_mode=clone:stop_duration={c.duration:.3f},trim=duration={c.duration:.3f},setpts=PTS-STARTPTS")
            elif a.media_type == "video":
                src = c.duration * c.speed
                trim = f"trim=start={c.in_point:.3f}:duration={src:.3f},setpts=PTS-STARTPTS"
                if c.reverse:
                    trim += ",reverse,setpts=PTS-STARTPTS"
                trim += f",setpts=PTS/{c.speed}"
            else:
                trim = f"trim=duration={c.duration:.3f},setpts=PTS-STARTPTS"
            pre = []  # geometry + colour, applied at source resolution before fitting to the canvas
            if fx:
                if (fx.crop_x, fx.crop_y, fx.crop_w, fx.crop_h) != (0, 0, 1, 1):
                    pre.append(f"crop=trunc(iw*{fx.crop_w:.4f}/2)*2:trunc(ih*{fx.crop_h:.4f}/2)*2:"
                               f"trunc(iw*{fx.crop_x:.4f}/2)*2:trunc(ih*{fx.crop_y:.4f}/2)*2")
                pre += {0: [], 90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}[fx.rotate]
                if fx.flip_h:
                    pre.append("hflip")
                if fx.flip_v:
                    pre.append("vflip")
                if (fx.brightness, fx.contrast, fx.saturation) != (0, 1, 1):
                    pre.append(f"eq=brightness={fx.brightness:.3f}:contrast={fx.contrast:.3f}:saturation={fx.saturation:.3f}")
                if fx.blur > 0:
                    pre.append(f"gblur=sigma={fx.blur:.2f}")
                if fx.key_color:  # green screen: the key colour becomes transparent, so what is on the tracks below shows through
                    pre.append(f"chromakey=color=0x{fx.key_color[1:]}:similarity={fx.key_similarity:.3f}:blend={fx.key_blend:.3f}")
                    if fx.key_despill > 0:  # pull the screen's colour cast off the subject: green (or blue) is lowered towards the other two channels
                        kg, kb = int(fx.key_color[3:5], 16), int(fx.key_color[5:7], 16)
                        ch = "green" if kg >= kb else "blue"
                        pre.append(f"despill=type={ch}:mix=0.5:expand=0:{ch}={-fx.key_despill:.3f}")
            ks = sorted(c.keys, key=lambda k: k.t)
            animated = len(ks) > 0
            zoom = not animated and ((c.fade_in > 0 and c.in_style == "zoom") or (c.fade_out > 0 and c.out_style == "zoom"))
            fade = ""   # slides move the picture instead of fading it; zoom fades as it grows
            if c.fade_in > 0 and c.in_style in ("fade", "zoom"):   # a zoom shows itself within the first 30% and grows on
                fade += f",fade=t=in:st=0:d={c.fade_in * (0.3 if c.in_style == 'zoom' else 1):.3f}:alpha=1"
            if c.fade_out > 0 and c.out_style in ("fade", "zoom"):
                fade += f",fade=t=out:st={max(0.0, c.duration - c.fade_out):.3f}:d={c.fade_out:.3f}:alpha=1"
            anim_opacity = animated and any(k.opacity != 1 for k in ks)
            keyed = bool(fx and fx.key_color)
            wiped = wiping(c)
            pix = "yuva420p" if (fade or anim_opacity or keyed or wiped) else "yuv420p"  # alpha lets a clip blend with what is beneath
            chain = trim + "".join("," + p for p in pre)
            inlabel = f"[{i}:v]"
            if fx and fx.fit == "blur":  # whole picture centred over a blurred copy that fills the canvas (the usual look for landscape clips on a vertical canvas)
                sw, sh = max(2, W // 8 // 2 * 2), max(2, H // 8 // 2 * 2)  # blur a small copy (fast), then enlarge it smoothly
                f.append(f"{inlabel}{chain},split=2[bgs{n}][fgs{n}]")
                f.append(f"[bgs{n}]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},"
                         + (f"gblur=sigma={fx.bg_blur / 8:.3f}," if fx.bg_blur else "")
                         + (f"colorchannelmixer=rr={1 - fx.bg_dim:.3f}:gg={1 - fx.bg_dim:.3f}:bb={1 - fx.bg_dim:.3f}," if fx.bg_dim else "")   # darker: each colour scaled down
                         + (backdrop_tint(fx.bg_tint, fx.bg_tint_amount) if fx.bg_tint and fx.bg_tint_amount else "")
                         + f"scale={W}:{H}:flags=bilinear[bgb{n}]")   # the copy is 1/8 size: sigma bg_blur/8 there
                f.append(f"[fgs{n}]scale={W}:{H}:force_original_aspect_ratio=decrease[fgb{n}]")
                f.append(f"[bgb{n}][fgb{n}]overlay=(W-w)/2:(H-h)/2[bl{n}]")
                inlabel, chain = f"[bl{n}]", f"null,setsar=1,fps={FPS},format={pix}{fade}"
            elif fx and fx.fit == "cover":  # fill the canvas: scale up until both sides are covered, then keep the chosen part
                fxs, fys = cover_focus(fx, c.duration)
                chain += (f",scale={W}:{H}:force_original_aspect_ratio=increase,"
                          f"crop={W}:{H}:'(in_w-out_w)*{fxs}':'(in_h-out_h)*{fys}',setsar=1,fps={FPS},format={pix}{fade}")
            else:
                chain += (f",scale={W}:{H}:force_original_aspect_ratio=decrease,"
                          f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:{'black@0' if keyed else 'black'},setsar=1,fps={FPS},format={pix}{fade}")
            ox, oy = "(main_w-overlay_w)/2", "(main_h-overlay_h)/2"
            if wiped:   # masked (and the colour band laid on) while still frame-sized, in clip time from 0
                f.append(f"{inlabel}{chain}[c{n}p]")
                inlabel, chain = f"[{_wipe(f, f'c{n}w', c, f'c{n}p', (0, 0, W, H), W, H, FPS)}]", "null"
            if zoom:
                chain += f",scale=w='trunc({W}*({_zoom_expr(c)})/2)*2':h='trunc({H}*({_zoom_expr(c)})/2)*2':eval=frame"
            sx, sy = _slide_exprs(c)
            ox += sx.replace("{S}", "main_w")
            oy += sy.replace("{S}", "main_h")
            if animated:
                ez = [k.shape() for k in ks]
                sc = _interp([(k.t, k.scale) for k in ks], "t", ez)
                chain += f",scale=w='trunc({W}*max(0.05,{sc})/2)*2':h='trunc({H}*max(0.05,{sc})/2)*2':eval=frame"
                if anim_opacity:
                    op = f"clip({_interp([(k.t, k.opacity) for k in ks], 'T', ez)},0,1)"   # an overshoot mustn't pass solid or clear
                    chain += f",geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='alpha(X,Y)*({op})'"
                lt = f"(t-{c.start:.3f})"
                ox += f"+({_interp([(k.t, k.x) for k in ks], lt, ez)})*main_w"
                oy += f"+({_interp([(k.t, k.y) for k in ks], lt, ez)})*main_h"
            chain += f",setpts=PTS+{c.start:.3f}/TB"
            f.append(f"{inlabel}{chain}[c{n}]")
            f.append(f"[{last}][c{n}]overlay=x='{ox}':y='{oy}':eof_action=pass:repeatlast=0[v{n}]")
            last = f"v{n}"
        has_audio = a.has_audio if a.media_type == "video" else a.media_type == "audio"
        if has_audio and not c.muted and not c.freeze:
            src = c.duration * c.speed
            cut_in, cut_out = _join_edges(t, c)
            jf = getattr(tl, "join_fade", JOIN_FADE)
            fin = c.fade_in if c.fade_in > 0 else (min(jf, c.duration / 4) if cut_in else 0)
            fout = c.fade_out if c.fade_out > 0 else (min(jf, c.duration / 4) if cut_out else 0)
            afade = (f",afade=t=in:st=0:d={fin:.3f}" if fin > 0 else "") + \
                (f",afade=t=out:st={max(0.0, c.duration - fout):.3f}:d={fout:.3f}" if fout > 0 else "")
            lbl = f"a{len(audio_labels)}"
            delay = int(round(c.start * 1000))
            f.append(f"[{i}:a]atrim=start={c.in_point:.3f}:duration={src:.3f},asetpts=PTS-STARTPTS,{'areverse,asetpts=PTS-STARTPTS,' if c.reverse else ''}"
                     f"{_atempo(c.speed) + "," if _atempo(c.speed) else ""}{ENHANCE_CHAIN + ',' if c.enhance else ''}volume={c.volume}{_envelope(c)}{afade},aresample=48000,"
                     f"aformat=channel_layouts=stereo,adelay={delay}|{delay}[{lbl}]")
            (duck_labels if c.duck and t.kind == "audio" else audio_labels).append(lbl)
            if c.duck and t.kind == "audio":
                duck_depth[lbl] = (c.duck_depth, c.duck_sense)
    # Burned-in text: content goes through a file (no filtergraph escaping of user text).
    texts = [] if audio_only else [c for t in tl.tracks if t.kind == "text" and not t.hidden for c in t.clips
                                   if not window or _touches_window(c, float(seek), float(seek) + out_dur)]
    if texts:
        if not font or not workdir:
            raise ValueError("Text clips need a font file and a work directory")
        lit = [c for c in texts if c.text.highlighted()]
        for k, c in enumerate(c for c in texts if not c.text.highlighted()):
            yc = {"top": 0.12, "center": 0.5, "bottom": 0.88}[c.text.position] + c.text.offset_y
            xc = c.text.offset_x   # sideways: a still title is drawn there; a moving one is drawn in the middle of its
            # own layer (where its reveals, wipes and masks expect it) and the layer is laid that far over
            if title_turns(c):   # drawn in the middle of its own layer, turned about it, then put back in place
                c = c.model_copy(update={"text": c.text.model_copy(update={"position": "center", "offset_y": 0.0})})
            sp = c.text
            ff = fonts.path(sp.font, sp.bold, sp.italic) if sp.font else None
            ff = ff or font   # the default font when none was chosen, or the chosen one isn't installed here
            px = H / 1080
            lay = TextLayout(sp, ff, W, H)
            xc += lay.shift() / W   # lined up left or right: offset_x is that edge, so the block's centre is half its width over
            tracked = sp.letter_spacing > 0   # spaced-out letters: drawn one at a time where the layout puts them
            tf = os.path.join(workdir, f"text{k}.txt")
            with open(tf, "w", encoding="utf-8", newline="\n") as fh:  # no "\r\n" on Windows: FFmpeg would draw a blank line
                fh.write(sp.content)
            y = {"top": "h*0.12", "center": "h*0.5", "bottom": "h*0.88"}[sp.position]
            if sp.offset_y:
                y = f"({y}+h*{sp.offset_y:.4f})"
            pad = box_pad(sp, H)
            boxc = f"0x{sp.box_color[1:]}@{sp.box_opacity:.2f}"
            box = f":box=1:boxcolor={boxc}:boxborderw={pad:.0f}" if sp.box else ""
            deco = ""
            if sp.outline:
                deco += f":borderw={max(1.0, sp.outline * H / 1080):.1f}:bordercolor=0x{sp.outline_color[1:]}"
            if sp.shadow and not sp.shadow_blur:   # a sharp shadow: drawtext's own (a soft one is a layer of its own, below)
                off = max(1.0, sp.shadow * H / 1080)
                sdx, sdy = EXTRUDE_DIRS[sp.shadow_dir]
                deco += f":shadowx={sdx * off:.1f}:shadowy={sdy * off:.1f}:shadowcolor=0x{sp.shadow_color[1:]}@{sp.shadow_opacity:.2f}"
            # A title that comes in or goes out is drawn whole (box, glow, 3D, gradient) on a clear layer of its own,
            # in its own time from 0, and that layer is faded, moved, scaled or revealed, then laid over the picture.
            moving = c.fade_in > 0 or c.fade_out > 0 or title_turns(c) or sp.loop != "none"
            t0 = 0.0 if moving else c.start
            if moving:
                under = last
                f.append(f"color=c=black@0:s={W}x{H}:r={FPS}:d={c.duration:.3f},format=yuva420p[t{k}c]")
                last = f"t{k}c"
            on = f"enable='between(t,{t0:.3f},{t0 + c.duration:.3f})'"
            face = f"fontfile='{_fpath(ff)}':expansion=none:fontsize={sp.size * px:.1f}:"
            ta = {"left": "L", "right": "R"}.get(sp.align, "C")
            common = (f"{face}textfile='{_fpath(tf)}':"
                      f"{f'text_align={ta}:' if chr(10) in sp.content else ''}{f'line_spacing={sp.line_spacing * px:.1f}:' if sp.line_spacing else ''}")
            sx = 0.0 if moving else xc * W
            at = lambda dx=0.0, dy=0.0: f"x=(w-text_w)/2{dx * px + sx:+.1f}:y={y}-text_h/2{dy * px:+.1f}"   # noqa: E731
            letters = lay.letters() if tracked else []
            files: dict[str, str] = {}
            for _, _, ch in letters:   # one file per letter used (no filtergraph escaping of user text)
                if ch not in files:
                    files[ch] = os.path.join(workdir, f"text{k}_{ord(ch)}.txt")
                    with open(files[ch], "w", encoding="utf-8", newline="\n") as fh:
                        fh.write(ch)

            def draw(color: str, dx: float = 0.0, dy: float = 0.0, extra: str = "") -> str:
                """drawtext filter(s) for the letters in `color`, moved (dx, dy) px on a 1080-high canvas."""
                if not tracked:
                    return f"drawtext={common}fontcolor={color}:{at(dx, dy)}{extra}"
                return ",".join(f"drawtext={face}textfile='{_fpath(files[ch])}':fontcolor={color}:y_align=baseline:"
                                f"x={lx + sx + dx * px:.1f}:y={ly + dy * px:.1f}{extra}" for lx, ly, ch in letters)

            layered = bool(sp.glow or sp.extrude)
            if tracked and box:   # one box round the whole block (not one per letter), under everything
                top, bot = lay.rows()
                f.append(f"[{last}]drawbox=x={W / 2 - lay.block / 2 - pad + sx:.1f}:y={top - pad:.1f}:w={lay.block + 2 * pad:.1f}:"
                         f"h={bot - top + 2 * pad:.1f}:color={boxc}:t=fill{':replace=1' if moving else ''}:{on}[t{k}b]")   # on a clear layer the box must set its own transparency
                last, box = f"t{k}b", ""
            elif layered and box:   # the box goes under the glow and the 3D sides: drawn first, with invisible letters
                f.append(f"[{last}]{draw('black@0', extra=':' + on + box)}[t{k}b]")
                last, box = f"t{k}b", ""
            # the glow: the letters in the glow colour on a clear layer, blurred, laid under the text; with an outer
            # colour, first a halo twice as wide in that colour, under the glow
            # (strengthened 4x rather than 2x: spread twice as wide, it would otherwise fade to almost nothing)
            halos = [(sp.glow_outer, sp.glow, 4, "o"), (sp.glow_color, sp.glow / 2, 2, "")] if sp.glow_outer else [(sp.glow_color, sp.glow / 2, 2, "")]
            for col, sigma, gain, tag in halos if sp.glow else []:
                g = f"t{k}g{tag}"
                # the clear layer is the glow colour (only its transparency is shaped), so blurring fades the glow out
                # instead of darkening it towards black
                f.append(f"color=c=0x{col[1:]}@0:s={W}x{H}:r={FPS}:d={c.duration:.3f},format=yuva420p,"
                         + draw(f"0x{col[1:]}", extra=f':borderw={max(1.0, sp.outline * px):.1f}:bordercolor=0x{col[1:]}' if sp.outline else '')
                         + f",gblur=sigma={max(0.5, sigma * px):.2f},lutyuv=a='clip(val*{gain},0,255)',setpts=PTS+{t0:.3f}/TB[{g}]")
                f.append(f"[{last}][{g}]overlay=0:0:eof_action=pass:{on}[t{k}gl{tag}]")
                last = f"t{k}gl{tag}"
            for j, ((dx, dy), col) in enumerate(zip(sp.extrusion(), sp.extrusion_colors())):   # the 3D sides, farthest first
                side = f":borderw={max(1.0, sp.outline * px):.1f}:bordercolor=0x{col[1:]}" if sp.outline else ""
                f.append(f"[{last}]{draw(f'0x{col[1:]}', dx, dy, ':' + on + side)}[t{k}x{j}]")
                last = f"t{k}x{j}"
            if sp.shadow and sp.shadow_blur:   # a soft shadow: the letters in its colour, moved, blurred, under the letters
                s_ = f"t{k}s"
                side = f":borderw={max(1.0, sp.outline * px):.1f}:bordercolor=0x{sp.shadow_color[1:]}@{sp.shadow_opacity:.2f}" if sp.outline else ""
                f.append(f"color=c=0x{sp.shadow_color[1:]}@0:s={W}x{H}:r={FPS}:d={c.duration:.3f},format=yuva420p,"
                         + draw(f"0x{sp.shadow_color[1:]}@{sp.shadow_opacity:.2f}", *sp.shadow_xy(), side)
                         + f",gblur=sigma={max(0.5, sp.shadow_blur * px / 2):.2f},setpts=PTS+{t0:.3f}/TB[{s_}]")
                f.append(f"[{last}][{s_}]overlay=0:0:eof_action=pass:{on}[t{k}sl]")
                last = f"t{k}sl"
            f.append(f"[{last}]{draw('black@0' if sp.gradient else '0x' + sp.color[1:], extra=':' + on + box + deco)}[t{k}]")
            last = f"t{k}"
            if sp.gradient:   # the gradient, cut to the letters' shape (a white-on-black mask of them), laid over the letters
                lines = sp.content.count("\n") + 1
                tall = (sp.size * 1.15 * lines + sp.line_spacing * (lines - 1)) * px   # the block's height, as the preview's lines
                mid = H * ({'top': 0.12, 'center': 0.5, 'bottom': 0.88}[sp.position] + sp.offset_y)
                top, bot = int(round(mid - tall / 2)), int(round(mid + tall / 2))
                cols = ":".join(f"c{i}=0x{c[1:]}" for i, c in enumerate(sp.gradient))
                clip = f"s={W}x{H}:r={FPS}:d={c.duration:.3f}"
                edges = (W / 2 + sx - lay.block / 2, top, W / 2 + sx + lay.block / 2, bot)
                radial = sp.gradient_dir == "radial"
                (x0, y0), (x1, y1) = gradient_radial(*edges, W, H) if radial else gradient_line(sp.gradient_dir, *edges, sp.gradient_angle)
                f.append(f"gradients={clip}:{cols}:n={len(sp.gradient)}:x0={x0}:y0={y0}:x1={x1}:y1={y1}{':type=radial' if radial else ''}:speed=0,format=rgba[t{k}gr]")
                f.append(f"color=c=black:{clip},{draw('white')},format=gray[t{k}m]")
                f.append(f"[t{k}gr][t{k}m]alphamerge,setpts=PTS+{t0:.3f}/TB[t{k}gf]")
                f.append(f"[{last}][t{k}gf]overlay=0:0:eof_action=pass:{on}[t{k}g2]")
                last = f"t{k}g2"
            if moving:
                last = _title_motion(f, k, c, last, under, ff, W, H, FPS, yc, title_bounds(sp, ff, W, H), xc)
        if lit:  # spoken-word highlight: libass lays the line out once and colours one word at a time
            fontdir = os.path.join(workdir, "fonts")
            os.makedirs(fontdir, exist_ok=True)
            files = {c.id: (fonts.path(c.text.font, c.text.bold, c.text.italic) if c.text.font else None) or font for c in lit}
            for src in {font, *files.values()}:
                shutil.copy(src, os.path.join(fontdir, os.path.basename(src)))
            # libass picks the face by family name and the style's bold/italic flags from the files in fontdir; the
            # regular file is copied too so a family's other styles can be found next to it
            for c in lit:
                if c.text.font and (reg := fonts.path(c.text.font)):
                    shutil.copy(reg, os.path.join(fontdir, os.path.basename(reg)))
            af = os.path.join(workdir, "highlight.ass")
            with open(af, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(highlight_ass(lit, W, H, *font_metrics(font), metrics=lambda c: font_metrics(files[c.id]), fps=FPS))
            f.append(f"[{last}]subtitles=filename='{_fpath(af)}':fontsdir='{_fpath(fontdir)}'[hl]")
            last = "hl"
    # A silent bed guarantees the audio stream spans the full duration.
    f.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur:.3f}[bed]")
    mix_labels = list(audio_labels)
    if duck_labels and audio_labels:
        # voice = everything that is not ducked; it both plays and drives the compressors that lower the ducked clips
        n = len(duck_labels)
        outs = "[vm]" + "".join(f"[vs{k}]" for k in range(n))
        f.append("".join(f"[{l}]" for l in audio_labels) + f"amix=inputs={len(audio_labels)}:normalize=0,asplit={n + 1}{outs}")
        for k, l in enumerate(duck_labels):
            depth, sense = duck_depth.get(l, ("full", "usual"))
            DUCK = DUCK_FILTER.replace("threshold=0.02", f"threshold={DUCK_THRESHOLD[sense]}")
            if depth == "light":   # a dry copy plus the ducked copy: with no voice they add back up to the clip
                f.append(f"[{l}]asplit=2[{l}dry][{l}wet]")
                f.append(f"[{l}wet][vs{k}]{DUCK}[{l}cmp]")
                f.append(f"[{l}dry][{l}cmp]amix=inputs=2:weights='{DUCK_LIGHT:.4f} {1 - DUCK_LIGHT:.4f}':normalize=0[{l}d]")
            elif depth == "deep":   # the compressor twice, from the same voice: twice the dip in dB
                f.append(f"[vs{k}]asplit=2[vs{k}a][vs{k}b]")
                f.append(f"[{l}][vs{k}a]{DUCK}[{l}c1]")
                f.append(f"[{l}c1][vs{k}b]{DUCK}[{l}d]")
            else:
                f.append(f"[{l}][vs{k}]{DUCK}[{l}d]")
        mix_labels = ["vm"] + [f"{l}d" for l in duck_labels]
    else:
        mix_labels += duck_labels  # nothing to duck under: the clip just plays normally
    mix_in = "".join(f"[{l}]" for l in mix_labels) + "[bed]"
    f.append(f"{mix_in}amix=inputs={len(mix_labels) + 1}:normalize=0:duration=longest,"
             f"atrim=duration={full:.3f},alimiter=limit=0.97[aout]")
    amap, vmap = "[aout]", f"[{last}]"
    if seek:  # keep only the window: cut inside the graph so picture and sound stay in step, then restart the clock at 0
        end = float(seek) + out_dur
        f.append(f"[aout]atrim=start={seek}:end={end:.3f},asetpts=PTS-STARTPTS[awin]")
        amap = "[awin]"
        if not audio_only:
            f.append(f"[{last}]trim=start={seek}:end={end:.3f},setpts=PTS-STARTPTS[vwin]")
            vmap = "[vwin]"
    if loudness in LOUDNESS:  # level the finished mix (after the window cut, so only what is exported is measured)
        target, peak, _ = LOUDNESS[loudness]
        f.append(f"{amap}loudnorm=I={target}:TP={peak}:LRA=11,aresample=48000[aloud]")
        amap = "[aloud]"
    if cover_idx is not None:  # at most 1400 px wide, as a JPEG (what every player reads)
        f.append(f"[{cover_idx}:v]scale='min(1400,iw)':-2,format=yuvj420p[cover]")
    graph = ";".join(f)
    if workdir and graph_flag:  # long graphs go via a file: command lines are length-limited on Windows
        gp = os.path.join(workdir, "graph.txt")
        with open(gp, "w", encoding="utf-8") as fh:
            fh.write(graph)
        cmd += [graph_flag, gp]
    else:
        cmd += ["-filter_complex", graph]
    tags = []  # title (the project's name) and year; given after -map_metadata so the chapter file cannot replace them
    if export_title(title):
        tags += ["-metadata", f"title={export_title(title)}"]
    if year:
        tags += ["-metadata", f"date={int(year)}"]
    if export_title(artist):
        tags += ["-metadata", f"artist={export_title(artist)[:120]}"]
    if export_title(album):
        tags += ["-metadata", f"album={export_title(album)[:120]}"]
    if audio_only:
        codec = ["-c:a", "libmp3lame", "-b:a", "192k", "-id3v2_version", "3"] if audio_only == "mp3" else ["-c:a", "pcm_s16le"]
        if chapter_idx is not None:
            cmd += ["-map_metadata", str(chapter_idx), "-map_chapters", str(chapter_idx)]
        pic = (["-map", "[cover]", "-c:v", "mjpeg", "-q:v", "3", "-disposition:v:0", "attached_pic",
                "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"] if cover_idx is not None else ["-vn"])
        cmd += ["-map", amap, *pic, *codec, *tags, "-t", f"{out_dur:.3f}", out_path]
        return cmd, out_dur
    if chapter_idx is not None:
        cmd += ["-map_metadata", str(chapter_idx), "-map_chapters", str(chapter_idx)]
    cmd += ["-map", vmap, "-map", amap,
            "-c:v", encoder, *enc_args, "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", *tags, "-t", f"{out_dur:.3f}", out_path]
    return cmd, out_dur
