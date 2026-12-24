"""Timeline document schema (versioned). Single source of truth consumed by every renderer."""
import re
from typing import Literal
from pydantic import BaseModel, Field, model_validator
import math

MAX_TIMELINE_SECONDS = 3600


EXTRUDE_DIRS = {"down-right": (1, 1), "down-left": (-1, 1), "up-right": (1, -1), "up-left": (-1, -1), "down": (0, 1), "up": (0, -1)}


TITLE_ONLY = ("typewriter", "words", "lines", "rise", "burst", "letters", "stomp", "bounce", "tumble", "flicker", "blur")


class SpinKey(BaseModel):
    t: float = Field(ge=0, description="Seconds from the clip's start")
    angle: float = Field(ge=-3600, le=3600, description="Degrees clockwise (beyond 360 spins round more than once)")
    ease: bool = Field(default=False, description="Ease the turn to the next keyframe (slow start and stop) instead of a constant speed")
    curve: Literal["", "in", "out", "back", "back_small", "back_big"] = Field(default="", description="The move's shape to the next keyframe, over `ease`: in (starts slow), out (ends slow), back (overshoots by about 10%, then settles; back_small about 5%, back_big about 20%); empty = linear or eased")

    def shape(self) -> str:
        """The move's curve: in, out, back, smooth (eased) or linear."""
        return self.curve or ("smooth" if self.ease else "linear")


MAX_SPACED_LETTERS = 120


class TextSpec(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    size: int = Field(default=72, ge=8, le=400, description="Font size in px on a 1080-high canvas")
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")  # validated: goes into a filtergraph
    position: Literal["top", "center", "bottom"] = "bottom"
    box: bool = True
    outline: int = Field(default=0, ge=0, le=12, description="Outline thickness in px on a 1080-high canvas (0 = none)")
    outline_color: str = Field(default="#000000", pattern=r"^#[0-9a-fA-F]{6}$")
    shadow: int = Field(default=0, ge=0, le=12, description="Drop-shadow offset in px on a 1080-high canvas (0 = none)")
    shadow_color: str = Field(default="#000000", pattern=r"^#[0-9a-fA-F]{6}$", description="The drop shadow's colour (drawn 75% solid)")
    shadow_blur: int = Field(default=0, ge=0, le=30, description="How soft the drop shadow is, in px on a 1080-high canvas (0 = a sharp copy)")
    shadow_dir: Literal["down-right", "down-left", "up-right", "up-left", "down", "up"] = Field(default="down-right", description="Which way the drop shadow falls")
    shadow_opacity: float = Field(default=0.75, ge=0.1, le=1, description="How solid the drop shadow is (1 = solid)")
    shadow_angle: int | None = Field(default=None, ge=0, le=359, description="The drop shadow at any angle: 0 falls right, 90 down, 180 left, 270 up (as far as the diagonal directions reach); overrides shadow_dir; none = use shadow_dir")
    offset_y: float = Field(default=0.0, ge=-0.5, le=0.5, description="Moves the text down (+) or up (-) from its position, as a fraction of the canvas height")
    offset_x: float = Field(default=0.0, ge=-0.5, le=0.5, description="Moves the text right (+) or left (-) from the middle, as a fraction of the canvas width (not spoken-word captions)")
    highlight: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$", description="Colour of the word being spoken (empty: none); needs words")
    font: str = Field(default="", max_length=40, pattern=r"^((gf|up)-[a-z0-9_-]+|[a-z0-9]*)$", description="Font family key from GET /fonts, a font library id (gf-...) from GET /fonts/library, or an uploaded font (up-...) (empty: the default font)")
    bold: bool = False
    italic: bool = False
    line_spacing: int = Field(default=0, ge=-60, le=200, description="Extra space between lines in px on a 1080-high canvas")
    extrude: int = Field(default=0, ge=0, le=60, description="3D extrusion depth in px on a 1080-high canvas (0 = flat)")
    extrude_color: str = Field(default="#7a1f0f", pattern=r"^#[0-9a-fA-F]{6}$", description="Colour of the 3D sides")
    extrude_dir: Literal["down-right", "down-left", "up-right", "up-left", "down", "up"] = "down-right"
    extrude_shade: float = Field(default=0, ge=0, le=1, description="How much the 3D sides darken towards the back: 0 = one flat colour, 1 = black at the far end")
    glow: int = Field(default=0, ge=0, le=60, description="Glow radius in px on a 1080-high canvas (0 = none); neon is a bright glow")
    glow_color: str = Field(default="#00e5ff", pattern=r"^#[0-9a-fA-F]{6}$")
    glow_outer: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$", description="A second glow colour: a wider halo under the glow (empty = none)")
    gradient: list[str] = Field(default_factory=list, max_length=4,
                                description="Fill the letters with 2-4 colours (empty: the plain colour); chrome and gold are gradients")
    gradient_dir: Literal["down", "across", "diagonal", "radial"] = Field(
        default="down", description="Which way the gradient runs: top to bottom, left to right, top left to bottom right, or out from the middle (radial: the first colour in the middle, the last at the corners)")
    gradient_angle: int | None = Field(default=None, ge=0, le=359, description="A linear gradient at any angle, as CSS's linear-gradient(Ndeg): 0 runs bottom to top, 90 left to right, 180 top to bottom; overrides gradient_dir unless that is radial; none = use gradient_dir")
    rotate: float = Field(default=0.0, ge=-180, le=180, description="Turns the title about its centre, in degrees clockwise")
    letter_spacing: int = Field(default=0, ge=0, le=100, description="Extra space after each letter in px on a 1080-high canvas (CSS letter-spacing); spaced titles are drawn a letter at a time")
    align: Literal["center", "left", "right"] = Field(default="center", description="Which edge of the text sits at its place (offset_x), and how its lines line up; not spoken-word captions")
    box_color: str = Field(default="#000000", pattern=r"^#[0-9a-fA-F]{6}$", description="Colour of the box behind the text")
    box_opacity: float = Field(default=0.55, ge=0, le=1, description="How solid the box is (0 clear, 1 solid)")
    box_pad: int | None = Field(default=None, ge=0, le=200, description="Space between the text and the box's edge in px on a 1080-high canvas (none: a quarter of the size)")
    loop: Literal["none", "breathe", "sway", "float"] = Field(default="none", description="Motion all the time the title shows: gently growing and shrinking, rocking, or bobbing")
    spin: list[SpinKey] = Field(default_factory=list, max_length=50,
                                  description="Angle keyframes (clip time from its start); when set they replace `rotate`, held before the first and after the last")
    words: list[tuple[float, float]] = Field(default_factory=list, max_length=200,
                                             description="When each word of content is spoken: [start, end] in the clip's own time (from in_point)")

    @model_validator(mode="after")
    def _gradient(self):
        if len(self.gradient) == 1 or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in self.gradient):
            raise ValueError("A gradient needs 2 to 4 colours like #ff8800")
        return self

    @model_validator(mode="after")
    def _spaced(self):
        # spaced-out letters are drawn one at a time: a short line (a name, a heading), not a paragraph
        if self.letter_spacing and sum(1 for ch in self.content if not ch.isspace()) > MAX_SPACED_LETTERS:
            raise ValueError(f"Spaced-out letters work on up to {MAX_SPACED_LETTERS} letters: shorten the text or set the spacing to 0")
        return self

    @model_validator(mode="after")
    def _known_font(self):
        from .fonts import FAMILIES
        if self.font and not self.font.startswith(("gf-", "up-")) and self.font not in FAMILIES:
            raise ValueError(f"Unknown font: {self.font}")
        return self

    def extrusion(self) -> list[tuple[float, float]]:
        """The offsets of the 3D side layers, farthest first, in px on a 1080-high canvas: up to 16 copies of the text
        stepped evenly to the full depth (the editor's preview draws the same ones)."""
        if not self.extrude:
            return []
        dx, dy = EXTRUDE_DIRS[self.extrude_dir]
        n = min(self.extrude, 16)
        step = self.extrude / n
        return [(dx * i * step, dy * i * step) for i in range(n, 0, -1)]

    def shadow_xy(self) -> tuple[float, float]:
        """The drop shadow's offset in px on a 1080-high canvas: its distance in its direction (the editor's preview
        moves it the same way)."""
        dx, dy = self.shadow_unit()
        return dx * self.shadow, dy * self.shadow

    def shadow_unit(self) -> tuple[float, float]:
        """Which way the shadow falls, per px of distance: shadow_dir's step, or at shadow_angle one as long as a diagonal
        step (so 45 / 135 / 225 / 315 land exactly where the diagonal directions do)."""
        if self.shadow_angle is None:
            return EXTRUDE_DIRS[self.shadow_dir]
        a = math.radians(self.shadow_angle)
        return round(math.sqrt(2) * math.cos(a), 4), round(math.sqrt(2) * math.sin(a), 4)

    def extrusion_colors(self) -> list[str]:
        """The colour of each 3D side layer, farthest first (as `extrusion`): the side colour darkened towards black by
        `extrude_shade` times the layer's share of the depth (the editor's preview works them out the same way)."""
        n = len(self.extrusion())
        rgb = [int(self.extrude_color[i:i + 2], 16) for i in (1, 3, 5)]
        return ["#" + "".join(f"{round(v * (1 - self.extrude_shade * i / n)):02x}" for v in rgb) for i in range(n, 0, -1)]

    @model_validator(mode="after")
    def _spin(self):
        ts = [k.t for k in self.spin]
        if any(b <= a for a, b in zip(ts, ts[1:])):
            raise ValueError("Angle keyframes must be in time order, at different times")
        return self

    def turning(self) -> bool:
        """Whether the title is turned at any moment."""
        return bool(self.rotate) or any(k.angle for k in self.spin)

    def highlighted(self) -> bool:
        """Whether the spoken word is highlighted: a colour, and one timing per word of the text (an edit that changed the
        number of words turns it off, as in the editor)."""
        return bool(self.highlight) and bool(self.words) and len(self.content.split()) == len(self.words)


class Keyframe(BaseModel):
    t: float = Field(ge=0, description="Seconds from clip start (timeline time)")
    opacity: float = Field(default=1.0, ge=0, le=1)
    scale: float = Field(default=1.0, ge=0.05, le=5)
    x: float = Field(default=0.0, ge=-2, le=2, description="Horizontal offset, fraction of canvas width")
    y: float = Field(default=0.0, ge=-2, le=2, description="Vertical offset, fraction of canvas height")
    ease: bool = Field(default=False, description="Ease the move to the next keyframe (slow start and stop) instead of a constant speed")
    curve: Literal["", "in", "out", "back", "back_small", "back_big"] = Field(default="", description="The move's shape to the next keyframe, over `ease`: in (starts slow), out (ends slow), back (overshoots by about 10%, then settles; back_small about 5%, back_big about 20%); empty = linear or eased")

    def shape(self) -> str:
        """The move's curve: in, out, back, smooth (eased) or linear."""
        return self.curve or ("smooth" if self.ease else "linear")


class VolKey(BaseModel):
    t: float = Field(ge=0, description="Seconds from clip start (timeline time)")
    gain: float = Field(default=1.0, ge=0, le=4, description="Multiplies the clip's volume at this moment; 0 is silent")


class Fx(BaseModel):
    brightness: float = Field(default=0.0, ge=-1, le=1)
    contrast: float = Field(default=1.0, ge=0, le=4)
    saturation: float = Field(default=1.0, ge=0, le=4)
    blur: float = Field(default=0.0, ge=0, le=30)
    rotate: Literal[0, 90, 180, 270] = 0
    flip_h: bool = False
    flip_v: bool = False
    crop_x: float = Field(default=0.0, ge=0, le=0.9)
    crop_y: float = Field(default=0.0, ge=0, le=0.9)
    crop_w: float = Field(default=1.0, ge=0.1, le=1)
    crop_h: float = Field(default=1.0, ge=0.1, le=1)
    fit: Literal["contain", "cover", "blur"] = Field(default="contain", description="contain = whole picture, with bars if the shape differs; cover = fill the canvas and crop the overflow; blur = whole picture over a blurred, enlarged copy of itself")
    bg_blur: int = Field(default=40, ge=0, le=100, description="With fit=blur: how blurred the backdrop copy is (about px of blur on the canvas; 0 = sharp, 40 = the original look)")
    bg_dim: float = Field(default=0.0, ge=0, le=0.9, description="With fit=blur: how much darker the backdrop copy is (0 = as bright as the picture, 0.5 = half as bright)")
    bg_tint: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$", description="With fit=blur: a colour laid over the backdrop copy. Empty = none")  # validated: goes into a filtergraph
    bg_tint_amount: float = Field(default=0.3, ge=0, le=1, description="With bg_tint: how strongly (0 = not at all, 1 = only the colour)")
    focus_x: float = Field(default=0.5, ge=0, le=1, description="With fit=cover: which part of a too-wide picture stays (0 left, 0.5 centre, 1 right)")
    focus_y: float = Field(default=0.5, ge=0, le=1, description="With fit=cover: which part of a too-tall picture stays (0 top, 1 bottom)")
    focus_x_end: float | None = Field(default=None, ge=0, le=1, description="With fit=cover: where focus_x has moved to by the clip's end, at a steady speed (a slow pan); none = it stays")
    focus_y_end: float | None = Field(default=None, ge=0, le=1, description="With fit=cover: where focus_y has moved to by the clip's end; none = it stays")
    focus_ease: bool = Field(default=False, description="With a focus end point: the pan starts and stops smoothly (smoothstep) instead of at a steady speed")
    key_color: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$", description="Chroma key (green screen): this colour becomes transparent. Empty = off")  # validated: goes into a filtergraph
    key_similarity: float = Field(default=0.15, ge=0.01, le=0.6, description="How far from key_color still counts as background")
    key_blend: float = Field(default=0.05, ge=0, le=0.5, description="Soft edge between kept and removed pixels")
    key_despill: float = Field(default=0, ge=0, le=1, description="Removes the green (or blue) cast the screen leaves on the subject: 0 = off, 1 = full")

    @model_validator(mode="after")
    def _crop(self):
        if self.crop_x + self.crop_w > 1 + 1e-6 or self.crop_y + self.crop_h > 1 + 1e-6:
            raise ValueError("Crop rectangle exceeds the frame")
        return self


MAX_REVERSE_SECONDS = 600  # longer than 10 s is reversed on disk in pieces first (renderer.prepare_reversed)


class Clip(BaseModel):
    id: str = Field(max_length=64)
    asset_id: str = ""
    text: TextSpec | None = None  # only on text tracks
    group: str = Field(default="", max_length=64, description="The clip this one is grouped under: a template layer holds its title's id (restyling that title replaces it); a group made by hand, of any clips, holds \"+\" and the lead clip's id")
    start: float = Field(ge=0, description="Position on the timeline, seconds")
    duration: float = Field(gt=0, le=MAX_TIMELINE_SECONDS, description="Length on the timeline, seconds")
    in_point: float = Field(default=0, ge=0, description="Offset into the source, seconds")
    speed: float = Field(default=1.0, ge=0.25, le=4.0)
    volume: float = Field(default=1.0, ge=0, le=4.0)
    muted: bool = False
    duck: bool = Field(default=False, description="Audio-track clips only: lower this clip while the other (non-ducked) audio is loud, e.g. music under a voice")
    duck_sense: Literal["high", "usual", "low"] = Field(default="usual", description="How quiet a voice still makes a ducked clip dip: high = even a soft voice (threshold 0.006), usual = 0.02, low = only a loud one (0.06)")
    duck_depth: Literal["light", "full", "deep"] = Field(default="full", description="How far a ducked clip dips under the voice: full = the usual (about 12 dB under ordinary speech, more under a loud voice), light = about half as far (never past 9.5 dB), deep = twice as far")
    enhance: bool = Field(default=False, description="Export-time audio clean-up: rumble filter, noise reduction, loudness normalisation")
    fx: Fx | None = None
    keys: list[Keyframe] = Field(default_factory=list, max_length=50)
    vol_keys: list[VolKey] = Field(default_factory=list, max_length=50, description="Volume envelope: gain points, linearly interpolated, ends held")
    reverse: bool = False
    freeze: bool = Field(default=False, description="Hold the frame at in_point for the clip's duration")
    fade_in: float = Field(default=0, ge=0, le=MAX_TIMELINE_SECONDS, description="Seconds; video fades from transparent (a crossfade when overlapping a clip below), audio fades in")
    fade_out: float = Field(default=0, ge=0, le=MAX_TIMELINE_SECONDS)
    in_style: Literal["fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom",
                      "wipe-left", "wipe-right", "wipe-up", "wipe-down", "circle",
                      "color-left", "color-right", "color-up", "color-down",
                      "typewriter", "words", "lines", "rise", "burst", "letters", "stomp", "bounce", "tumble", "flicker", "blur"] = Field(
        default="fade", description="How the clip comes in over fade_in seconds: fade, slide, zoom (a pop on titles), line/circle/colour "
                                    "wipes; titles also: typewriter, words, lines (one at a time), rise (word by word), burst (words pop in one by one), letters (fading in one by one), stomp, bounce, tumble, flicker, blur")
    out_style: Literal["fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom",
                       "wipe-left", "wipe-right", "wipe-up", "wipe-down", "circle",
                       "color-left", "color-right", "color-up", "color-down", "tumble", "flicker", "blur", "letters"] = Field(
        default="fade", description="How the clip goes out over fade_out seconds (tumble, flicker, blur and letters: titles)")
    wipe_color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$", description="Colour of a colour wipe's band")


class Track(BaseModel):
    id: str = Field(max_length=64)
    kind: Literal["video", "audio", "text"]  # video tracks may contain video or image assets
    clips: list[Clip] = Field(default_factory=list, max_length=500)
    locked: bool = False   # editor-only
    hidden: bool = False   # excluded from preview and export


class Marker(BaseModel):
    """A labelled point on the timeline (a note to jump back to). Editor-only: exports ignore it."""
    t: float = Field(ge=0, le=3600, description="Seconds")
    label: str = Field(default="", max_length=60)
    color: str = Field(default="#facc15", pattern=r"^#[0-9a-fA-F]{6}$")


class Timeline(BaseModel):
    version: Literal[1] = 1
    width: int = Field(default=1920, ge=16, le=7680)
    height: int = Field(default=1080, ge=16, le=4320)
    fps: int = Field(default=30, ge=1, le=120)
    tracks: list[Track] = Field(default_factory=list, max_length=32)
    mark_in: float | None = Field(default=None, ge=0, le=3600, description="Editor In mark (seconds), kept so it survives a reload")
    mark_out: float | None = Field(default=None, ge=0, le=3600, description="Editor Out mark (seconds)")
    markers: list[Marker] = Field(default_factory=list, max_length=200)
    join_fade: float = Field(default=0.012, ge=0.005, le=0.25, description="Seconds of fade either side of a hard audio cut between clips (12 ms just stops the click; longer softens the jump between two takes)")

    @model_validator(mode="after")
    def _check(self):
        for t in self.tracks:
            for c in t.clips:
                if c.fade_in + c.fade_out > c.duration + 1e-6:
                    raise ValueError(f"Fades on clip {c.id} exceed its duration")
                if (c.fx or c.keys or c.freeze) and t.kind != "video":
                    raise ValueError(f"Effects, keyframes and freeze are only for video tracks (clip {c.id})")
                if c.keys:
                    ts = [k.t for k in c.keys]
                    if any(b <= a for a, b in zip(ts, ts[1:])) or ts[-1] > c.duration + 1e-6:
                        raise ValueError(f"Keyframes on clip {c.id} must be strictly increasing and within the clip")
                if c.reverse and c.duration * c.speed > MAX_REVERSE_SECONDS + 1e-6:
                    raise ValueError(f"Reverse is limited to {MAX_REVERSE_SECONDS}s of source (clip {c.id})")
                if c.reverse and c.freeze:
                    raise ValueError("A clip cannot be both reversed and frozen")
                if t.kind != "text" and (c.in_style in TITLE_ONLY or c.out_style in TITLE_ONLY):
                    raise ValueError(f"Typewriter, word by word, line by line, stomp, bounce, tumble and flicker are for titles (clip {c.id})")
                if t.kind == "text" and c.text is None:
                    raise ValueError(f"Clip {c.id} on text track {t.id} needs text")
                if t.kind != "text" and (c.text is not None or not c.asset_id):
                    raise ValueError(f"Clip {c.id} on {t.kind} track {t.id} needs an asset and no text")
            cs = sorted(t.clips, key=lambda c: c.start)
            if t.kind == "audio":
                for a, b in zip(cs, cs[1:]):
                    if a.start + a.duration > b.start + 1e-6:
                        raise ValueError(f"Overlapping clips on audio track {t.id}")
        if self.total_duration() > MAX_TIMELINE_SECONDS:
            raise ValueError("Timeline too long")
        return self

    def total_duration(self) -> float:
        return max((c.start + c.duration for t in self.tracks if not t.hidden for c in t.clips), default=0.0)
