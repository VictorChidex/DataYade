// Pure timeline-editing logic (no React, no imports) so it is unit-testable with `node --test`.
export type TextSpec = { content: string; size: number; color: string; position: "top" | "center" | "bottom"; box: boolean; outline?: number; outline_color?: string; shadow?: number; shadow_color?: string; shadow_blur?: number; shadow_dir?: ExtrudeDir; shadow_opacity?: number; shadow_angle?: number | null; offset_y?: number;
  /** Sideways from the middle, fraction of the width (+ right); not used by spoken-word captions. */
  offset_x?: number;
  /** Font family key from the server's list ("" or absent: the default font), and its style. */
  font?: string; bold?: boolean; italic?: boolean;
  /** Effects (px on a 1080-high canvas): extra space between lines, 3D extrusion (depth, side colour, direction), glow. */
  line_spacing?: number; extrude?: number; extrude_color?: string; extrude_dir?: ExtrudeDir; extrude_shade?: number; glow?: number; glow_color?: string; glow_outer?: string;
  /** Fill the letters top to bottom with 2–4 colours (empty: the plain colour). */
  gradient?: string[]; gradient_dir?: "down" | "across" | "diagonal" | "radial"; gradient_angle?: number | null;
  /** Colour of the word being spoken ("" or absent: no highlight). Needs `words`. */
  highlight?: string;
  /** When each word of `content` is spoken, [start, end] in the title's own time (in_point-based, so trims and splits keep it). */
  words?: [number, number][];
  /** Turned about its centre, degrees clockwise (-180..180); `spin` keyframes (clip time) replace it when set. */
  rotate?: number; spin?: SpinKey[];
  /** Motion all the time the title shows. */
  loop?: "none" | "breathe" | "sway" | "float";
  /** Extra space after each letter (px on a 1080-high canvas, as CSS letter-spacing; at most 120 letters when set). */
  letter_spacing?: number;
  /** Which edge of the text sits at its place (offset_x) and how its lines line up (not spoken-word captions). */
  align?: TextAlign;
  /** The box behind the text: its colour, how solid it is (0..1), and the space round the text (px; absent: automatic). */
  box_color?: string; box_opacity?: number; box_pad?: number | null };
export type TextAlign = "center" | "left" | "right";
export const MAX_SPACED_LETTERS = 120;
/** A keyframe move's shape: "in" starts slow, "out" ends slow, "back" overshoots and settles; unset = linear, or smooth with `ease`. */
export type Curve = "" | "in" | "out" | "back" | "back_small" | "back_big";
export type SpinKey = { t: number; angle: number; ease?: boolean; curve?: Curve };

/** The words of a title's text that the highlight counts (anything between spaces). */
export const titleWords = (content: string) => content.split(/\s+/).filter(Boolean);

/**
 * A title cut into pieces for drawing at timeline time t: [text, highlighted]. The word being spoken (by the title's
 * word timings) is highlighted; between words nothing is. Titles without a highlight, or whose text no longer has as many
 * words as timings (edited by hand), come back as one plain piece and are drawn as before.
 */
/** Why a title's highlight is not shown, or "" when it is (or none was asked for): for the clip panel. */
export function highlightProblem(tx: TextSpec): string {
  if (!tx.highlight || !tx.words?.length) return "";
  const n = titleWords(tx.content).length;
  return n === tx.words.length ? "" : `The text has ${n} word${n === 1 ? "" : "s"} but the speech timing has ${tx.words.length}: the highlight comes back when the counts match (Undo restores the original words).`;
}

export function highlightPieces(c: Pick<Clip, "start" | "in_point" | "speed" | "text">, t: number): [string, boolean][] {
  const tx = c.text;
  if (!tx) return [];
  if (!tx.highlight || !tx.words?.length || titleWords(tx.content).length !== tx.words.length) return [[tx.content, false]];
  const local = c.in_point + (t - c.start) * (c.speed || 1);
  const on = tx.words.findIndex(([a, b]) => local >= a && local < b);
  const out: [string, boolean][] = [];
  let k = 0;
  for (const part of tx.content.split(/(\s+)/)) {
    if (!part) continue;
    const isWord = !/^\s+$/.test(part);
    const hi = isWord && k === on;
    if (isWord) k++;
    const last = out[out.length - 1];
    if (last && last[1] === hi) last[0] += part; else out.push([part, hi]);
  }
  return out;
}

export const TEXT_LINE = { top: 0.12, center: 0.5, bottom: 0.88 };
/** Largest nudge the server accepts (fraction of the picture height, up or down). */
export const MAX_TEXT_NUDGE = 0.5;

/** Where a title's centre sits, as a fraction of the picture height: its position line moved by its nudge (as the export draws it). */
export function textCentre(tx: Pick<TextSpec, "position" | "offset_y">): number {
  return TEXT_LINE[tx.position] + clampNudge(tx.offset_y ?? 0);
}

/** A nudge rounded to 1% and kept within what the server accepts. */
export function clampNudge(v: number): number {
  return Math.round(Math.max(-MAX_TEXT_NUDGE, Math.min(MAX_TEXT_NUDGE, v || 0)) * 100) / 100;
}

/** The nudge after dragging a title on the preview by `dy` (fraction of the picture height, + is down), starting from `start`.
 * The title's centre stays inside the picture (3%–97%) and snaps back onto its position line within 1.5%. */
export function dragNudge(position: TextSpec["position"], start: number, dy: number): number {
  const line = TEXT_LINE[position];
  let v = (start || 0) + dy;
  v = Math.max(0.03 - line, Math.min(0.97 - line, v));
  if (Math.abs(v) < 0.015) v = 0;
  return clampNudge(v);
}

/** Where a title goes after dragging it by `dy` (fraction of the picture height, + is down) from where it was: anywhere
 * from 3% to 97% of the height, whatever it is anchored to and however it is turned. It keeps its position (top /
 * middle / bottom) while the nudge fits (±50%); past that it moves to the nearest one, which looks the same (the
 * export draws a title's centre at its position line plus the nudge). Within 1.5% of a position line it snaps onto it. */
export function dragPlace(position: TextSpec["position"], start: number, dy: number): { position: TextSpec["position"]; offset_y: number } {
  const target = Math.max(0.03, Math.min(0.97, TEXT_LINE[position] + (start || 0) + dy));
  const keys = Object.keys(TEXT_LINE) as TextSpec["position"][];
  const snap = keys.find(k => Math.abs(target - TEXT_LINE[k]) < 0.015);
  if (snap) return { position: snap, offset_y: 0 };
  const pos = Math.abs(target - TEXT_LINE[position]) <= MAX_TEXT_NUDGE ? position
    : keys.reduce((a, b) => (Math.abs(target - TEXT_LINE[b]) < Math.abs(target - TEXT_LINE[a]) ? b : a));
  return { position: pos, offset_y: clampNudge(target - TEXT_LINE[pos]) };
}

/** How far right (+) of the middle a title is drawn, fraction of the width: its sideways nudge, except on spoken-word
 * captions (the export lays those out in the middle). */
export const textShiftX = (tx: TextSpec) => clampNudge(tx.offset_x ?? 0);

/** Where a title goes when dragged by (`dx`, `dy`) (fractions of the width and height) from `tx`: up and down as
 * `dragPlace`, and sideways with its centre kept between 3% and 97% of the width, snapping back to the middle within
 * 1.5%. `axis` keeps it to one direction (Shift while dragging). */
export function dragTitle(tx: TextSpec, dx: number, dy: number, axis: "x" | "y" | null = null):
  { position: TextSpec["position"]; offset_y: number; offset_x: number } {
  const p = axis === "x" ? { position: tx.position, offset_y: tx.offset_y ?? 0 } : dragPlace(tx.position, tx.offset_y ?? 0, dy);
  const fixed = axis === "y";
  let x = fixed ? (tx.offset_x ?? 0) : Math.max(-0.47, Math.min(0.47, (tx.offset_x ?? 0) + dx));
  if (!fixed && Math.abs(x) < 0.015) x = 0;
  return { ...p, offset_x: clampNudge(x) };
}

/** Move a video or picture clip across the frame by (dx, dy), fractions of the frame: every keyframe shifts, so any
 * motion it has keeps its shape; one with no keyframes gets one at its start. Kept within the server's ±2. */
export function shiftPlace(tl: Timeline, id: string, dx: number, dy: number): Timeline {
  const c = findClip(tl, id)?.clip;
  if (!c) return tl;
  const r4 = (v: number) => Math.round(Math.max(-2, Math.min(2, v)) * 1e4) / 1e4;
  const keys = c.keys?.length ? c.keys : [{ t: 0, opacity: 1, scale: 1, x: 0, y: 0 }];
  return mapClip(tl, id, cl => ({ ...cl, keys: keys.map(k => ({ ...k, x: r4((k.x ?? 0) + dx), y: r4((k.y ?? 0) + dy) })) }));
}

/** Drag several titles together (the layers of a template, or any selected titles). The title under the pointer
 * (`lead`) moves as a single title would, snapping included; the others move by exactly the same amount, so they keep
 * their places relative to it. Video and pictures in the group move by the same amount too (every keyframe, or a new one at
 * their start when they have none), so the set keeps its layout. Audio, and clips on a locked track, stay put. */
export function dragTitles(tl: Timeline, ids: string[], lead: string, dx: number, dy: number, axis: "x" | "y" | null = null): Timeline {
  const l = findClip(tl, lead)?.clip.text;
  if (!l) return tl;
  const p = dragTitle(l, dx, dy, axis);
  const ddy = TEXT_LINE[p.position] + p.offset_y - (TEXT_LINE[l.position] + (l.offset_y ?? 0)), ddx = p.offset_x - (l.offset_x ?? 0);
  let out = tl;
  for (const id of ids) {
    const f = findClip(tl, id), tx = f?.clip.text;
    if (f && !tx && !f.track.locked && f.track.kind === "video" && (ddx || ddy)) { out = shiftPlace(out, id, ddx, ddy); continue; }
    if (!tx || f.track.locked) continue;
    if (id === lead) { out = setText(out, id, p); continue; }
    out = nudgeTitle(out, id, ddx, ddy);
  }
  return out;
}

/** Move a title by (dx, dy), fractions of the frame, keeping it inside: it changes to the nearest of top, middle and
 * bottom when the move takes it further than a nudge allows. */
export function nudgeTitle(tl: Timeline, id: string, ddx: number, ddy: number): Timeline {
  const tx = findClip(tl, id)?.clip.text;
  if (!tx) return tl;
  const keys = Object.keys(TEXT_LINE) as TextSpec["position"][];
  const target = Math.max(0.03, Math.min(0.97, TEXT_LINE[tx.position] + (tx.offset_y ?? 0) + ddy));
  const pos = Math.abs(target - TEXT_LINE[tx.position]) <= MAX_TEXT_NUDGE ? tx.position
    : keys.reduce((a, b) => (Math.abs(target - TEXT_LINE[b]) < Math.abs(target - TEXT_LINE[a]) ? b : a));
  return setText(tl, id, { position: pos, offset_y: Math.round((target - TEXT_LINE[pos]) * 1e4) / 1e4,
    offset_x: Math.round(Math.max(-0.47, Math.min(0.47, (tx.offset_x ?? 0) + ddx)) * 1e4) / 1e4 });
}

/** Where a video or picture clip's frame is at clip time `local`, as fractions of the frame (its keyframes' place and
 * size, about the middle): what a press on the preview can pick up. */
export function placeBox(c: Clip, local: number): { left: number; top: number; right: number; bottom: number } {
  const k = evalKeys(c, local), half = k.scale / 2;
  return { left: 0.5 + k.x - half, top: 0.5 + k.y - half, right: 0.5 + k.x + half, bottom: 0.5 + k.y + half };
}

/** Move a set of clips across the frame by (dx, dy), fractions of the frame: video and pictures shift every keyframe
 * (`shiftPlace`), titles are nudged (`nudgeTitle`). Audio, and clips on locked tracks, stay put. */
export function moveSet(tl: Timeline, ids: string[], dx: number, dy: number): Timeline {
  if (!dx && !dy) return tl;
  let out = tl;
  for (const id of ids) {
    const f = findClip(tl, id);
    if (!f || f.track.locked) continue;
    if (f.clip.text) out = nudgeTitle(out, id, dx, dy);
    else if (f.track.kind === "video") out = shiftPlace(out, id, dx, dy);
  }
  return out;
}

/** The words to keep after editing a title: as typed (Windows line breaks made plain), up to 500 characters; a blank
 * title keeps one space, as the panel's text box does (a title can't be empty). */
export const cleanTitleText = (text: string) => { const t = text.replace(/\r\n?/g, "\n").slice(0, 500); return t.trim() ? t : " "; };

/** Where the title's box sits across its place: its centre, or its left or right edge (CSS translateX of the box).
 * Spoken-word captions always sit by their centre. */
export const alignShift = (tx: Pick<TextSpec, "align" | "highlight" | "words">): string =>
  tx.highlight && tx.words?.length ? "-50%" : tx.align === "left" ? "0%" : tx.align === "right" ? "-100%" : "-50%";

/** The box behind a title as CSS: its colour and see-through-ness, and the space round the text (`unit` turns px on a
 * 1080-high canvas into CSS lengths). */
export function boxCss(tx: Pick<TextSpec, "box" | "box_color" | "box_opacity" | "box_pad">, unit: (px: number) => string): Record<string, string> {
  if (!tx.box) return {};
  const hex = /^#[0-9a-fA-F]{6}$/.test(tx.box_color ?? "") ? tx.box_color! : "#000000", a = Math.max(0, Math.min(1, tx.box_opacity ?? 0.55));
  const rgb = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(", ");
  return { background: `rgba(${rgb}, ${a})`, padding: tx.box_pad === undefined || tx.box_pad === null ? "0.1em 0.3em" : unit(tx.box_pad) };
}

/** How tall a title's letters really are, in em: the first line's ink above the baseline, the last line's below it,
 * and the font's own ascent and descent (what the export's lines are spaced by). */
export type Ink = { asc: number; desc: number; fontAsc: number; fontDesc: number };
type Measure = { actualBoundingBoxAscent: number; actualBoundingBoxDescent: number; fontBoundingBoxAscent: number; fontBoundingBoxDescent: number };

/** Measure a title's ink with a 2D canvas context whose `font` is set to the title's font at 100px. */
export function measureInk(ctx: { measureText(s: string): Measure }, content: string): Ink {
  const lines = content.split("\n");
  const first = ctx.measureText(lines[0] || " "), last = ctx.measureText(lines[lines.length - 1] || " ");
  return { asc: first.actualBoundingBoxAscent / 100, desc: last.actualBoundingBoxDescent / 100, fontAsc: first.fontBoundingBoxAscent / 100, fontDesc: first.fontBoundingBoxDescent / 100 };
}

/** A title's box as the export draws it (FFmpeg's drawtext box), in px on a 1080-high picture: one box round the whole
 * block, `pad` beyond the letters at the sides, and in height the letters' ink (first line's top to last line's bottom,
 * lines spaced by the font's ascent and descent) plus `pad` above and below. Automatic padding is a quarter of the size. */
export function exportBox(tx: Pick<TextSpec, "content" | "size" | "box_pad" | "line_spacing">, ink: Ink): { pad: number; height: number } {
  const pad = tx.box_pad ?? Math.max(4, tx.size * 0.25), n = tx.content.split("\n").length;
  const height = (n - 1) * ((ink.fontAsc + ink.fontDesc) * tx.size + (tx.line_spacing ?? 0)) + (ink.asc + ink.desc) * tx.size + 2 * pad;
  return { pad, height };
}

/** CSS for the editor's boxed title text: one inline block round all the lines, padded at the sides as the export is,
 * with the box painted as a band as tall as the export's box, centred on the lines (the preview's lines are
 * `lineEm` high, so the band can be shorter than them). Without `ink` (not measured yet) the box hugs the lines. */
export function boxBlockCss(tx: Pick<TextSpec, "content" | "size" | "box" | "box_color" | "box_opacity" | "box_pad" | "line_spacing">, ink: Ink | null,
  unit: (px: number) => string): Record<string, string> {
  if (!tx.box) return {};
  const fill = boxCss(tx, unit).background;
  const line = tx.line_spacing ? 1.15 * tx.size + tx.line_spacing : 1.25 * tx.size, lines = tx.content.split("\n").length * line;
  const { pad, height } = ink ? exportBox(tx, ink) : { pad: tx.box_pad ?? Math.max(4, tx.size * 0.25), height: lines };
  const v = Math.max(0, (height - lines) / 2);
  return { display: "inline-block", padding: `${unit(v)} ${unit(pad)}`, background: `linear-gradient(${fill}, ${fill}) center / 100% ${unit(height)} no-repeat` };
}

/** Too many letters to space out (the export draws spaced letters one at a time). */
export const tooManySpaced = (tx: Pick<TextSpec, "content" | "letter_spacing">): boolean =>
  !!tx.letter_spacing && tx.content.replace(/\s/g, "").length > MAX_SPACED_LETTERS;

/** Smallest and largest title sizes the server takes (px on a 1080-high picture). */
export const TEXT_SIZE: [number, number] = [8, 400];

/** A title's size after dragging a corner of its box: the size it had times how much farther from (or nearer to)
 * the title's centre the pointer now is than where the drag started; whole px, within TEXT_SIZE. */
export function cornerSize(start: number, d0: number, d1: number): number {
  const k = d0 > 0 ? d1 / d0 : 1;
  return Math.max(TEXT_SIZE[0], Math.min(TEXT_SIZE[1], Math.round(start * k)));
}

/** "Left 20%", "Right 5%" or "" for a sideways nudge. */
export const sideLabel = (v: number | undefined) => { const p = Math.round(clampNudge(v ?? 0) * 100); return p === 0 ? "" : p < 0 ? `Left ${-p}%` : `Right ${p}%`; };

/** "Top, down 40%": where a dragged title has ended up. */
export function placeLabel(p: { position: TextSpec["position"]; offset_y: number }): string {
  const n = nudgeLabel(p.offset_y);
  const s = sideLabel((p as { offset_x?: number }).offset_x);
  return `${{ top: "Top", center: "Middle", bottom: "Bottom" }[p.position]}${n === "None" ? "" : ", " + n.toLowerCase()}${s ? ", " + s.toLowerCase() : ""}`;
}

/** "Up 5%", "Down 12%" or "None" for the nudge control's label. */
export function nudgeLabel(v: number | undefined): string {
  const p = Math.round(clampNudge(v ?? 0) * 100);
  return p === 0 ? "None" : p < 0 ? `Up ${-p}%` : `Down ${p}%`;
}

/** CSS text-shadow for the editor preview: an outline (ring of shadows around the letters) and/or a drop shadow, sizes in px on a 1080-high canvas converted with `unit(px)`. */
export type ExtrudeDir = "down-right" | "down-left" | "up-right" | "up-left" | "down" | "up";
export const EXTRUDE_DIRS: Record<ExtrudeDir, [number, number]> = { "down-right": [1, 1], "down-left": [-1, 1], "up-right": [1, -1], "up-left": [-1, -1], down: [0, 1], up: [0, -1] };

/** The 3D side layers, farthest first: up to 16 copies stepped evenly to the full depth (as the export draws them). */
export function extrusion(tx: Pick<TextSpec, "extrude" | "extrude_dir">): [number, number][] {
  const depth = tx.extrude ?? 0;
  if (depth <= 0) return [];
  const [dx, dy] = EXTRUDE_DIRS[tx.extrude_dir ?? "down-right"];
  const n = Math.min(depth, 16), step = depth / n;
  return Array.from({ length: n }, (_, k) => { const i = n - k; return [dx * i * step, dy * i * step] as [number, number]; });
}

/** The colour of each 3D side layer, farthest first (as `extrusion`): the side colour darkened towards black by
 * `extrude_shade` times the layer's share of the depth (as the export draws them). */
export function extrusionColors(tx: Pick<TextSpec, "extrude" | "extrude_dir" | "extrude_color" | "extrude_shade">): string[] {
  const n = extrusion(tx).length, shade = tx.extrude_shade ?? 0, c = tx.extrude_color ?? "#7a1f0f";
  const rgb = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
  // Python's round() rounds halves to even; match it so both sides give the same hex
  const round = (v: number) => { const f = Math.floor(v), d = v - f; return d > 0.5 || (d === 0.5 && f % 2 === 1) ? f + 1 : f; };
  return Array.from({ length: n }, (_, k) => { const i = n - k; return "#" + rgb.map(v => round(v * (1 - shade * i / n)).toString(16).padStart(2, "0")).join(""); });
}

/** CSS for a gradient fill of the letters (the export spreads the colours evenly over the lines, down, across or diagonally). */
export function gradientCss(tx: Pick<TextSpec, "gradient" | "gradient_dir" | "gradient_angle">): Record<string, string> | undefined {
  const g = tx.gradient ?? [];
  if (g.length < 2) return undefined;
  const angle = tx.gradient_angle ?? null;   // any angle (CSS degrees), unless it runs out from the middle
  const way = angle !== null ? `${angle}deg` : { down: "to bottom", across: "to right", diagonal: "to bottom right", radial: "" }[tx.gradient_dir ?? "down"];
  const image = tx.gradient_dir === "radial" ? `radial-gradient(circle farthest-corner at 50% 50%, ${g.join(", ")})` : `linear-gradient(${way}, ${g.join(", ")})`;
  return { backgroundImage: image, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent" };
}

/** Ready-made looks for the title panel: only the effect settings change. */
export const TEXT_LOOKS: Record<string, { label: string; spec: Partial<TextSpec> }> = {
  neon: { label: "Neon", spec: { color: "#f2fdff", glow: 28, glow_color: "#00e5ff", glow_outer: "", extrude: 0, box: false } },
  "neon-pink": { label: "Neon pink", spec: { color: "#fff0fa", glow: 28, glow_color: "#ff2bd6", glow_outer: "", extrude: 0, box: false } },
  "neon-duo": { label: "Neon duo", spec: { color: "#ffffff", glow: 24, glow_color: "#ffd1f5", glow_outer: "#c026d3", extrude: 0, box: false } },
  "3d": { label: "3D", spec: { extrude: 18, extrude_color: "#7a1f0f", extrude_dir: "down-right", glow: 0, box: false } },
  retro: { label: "Retro 3D", spec: { color: "#ffd23f", extrude: 24, extrude_color: "#d9480f", extrude_dir: "down-left", outline: 0, glow: 0, box: false } },
  chrome: { label: "Chrome", spec: { gradient: ["#ffffff", "#8d96a0", "#f4f6f8", "#4f5660"], outline: 2, outline_color: "#22262c", glow: 0, box: false } },
  gold: { label: "Gold", spec: { gradient: ["#fff4b8", "#e0a526", "#fff1a6", "#8f5a0b"], outline: 2, outline_color: "#3d2400", glow: 0, box: false } },
  sunset: { label: "Sunset", spec: { gradient: ["#ffd23f", "#ff5e62", "#8e2de2"], extrude: 0, glow: 0, box: false } },
  flat: { label: "No effects", spec: { extrude: 0, glow: 0, glow_outer: "", gradient: [] } },
};

/** Which way a title's drop shadow falls per px of distance (as the export's TextSpec.shadow_unit): its direction's
 * step, or at shadow_angle (0 right, 90 down) a step as long as a diagonal one. */
export function shadowUnit(tx: Pick<TextSpec, "shadow_dir" | "shadow_angle">): [number, number] {
  if (tx.shadow_angle == null) return EXTRUDE_DIRS[tx.shadow_dir ?? "down-right"];
  const a = tx.shadow_angle * Math.PI / 180, r = (v: number) => Math.round(v * 1e4) / 1e4;
  return [r(Math.SQRT2 * Math.cos(a)), r(Math.SQRT2 * Math.sin(a))];
}

export function textShadowCss(tx: Pick<TextSpec, "outline" | "outline_color" | "shadow" | "shadow_color" | "shadow_blur" | "shadow_dir" | "shadow_opacity" | "shadow_angle" | "extrude" | "extrude_color" | "extrude_dir" | "extrude_shade" | "glow" | "glow_color" | "glow_outer">, unit: (px: number) => string): string | undefined {
  const parts: string[] = [];
  const o = tx.outline ?? 0;
  if (o > 0) {
    const c = tx.outline_color ?? "#000000";
    for (let i = 0; i < 12; i++) { const a = (i / 12) * 2 * Math.PI; parts.push(`${unit(Math.cos(a) * o)} ${unit(Math.sin(a) * o)} 0 ${c}`); }
  }
  const d = tx.shadow ?? 0;
  // its direction and solidity (75% unless set), as the export; a soft shadow is blurred by its softness (the export's
  // blur sigma is half of it)
  if (d > 0) {
    const [sx, sy] = shadowUnit(tx);
    const alpha = Math.round(Math.min(1, Math.max(0.1, tx.shadow_opacity ?? 0.75)) * 255).toString(16).padStart(2, "0");
    parts.push(`${unit(sx * d)} ${unit(sy * d)} ${tx.shadow_blur ? unit(tx.shadow_blur) : 0} ${tx.shadow_color ?? "#000000"}${alpha}`);
  }
  // CSS draws the first shadow on top: the 3D sides nearest first, then the glow under everything (as the export layers them)
  const cols = extrusionColors(tx);
  for (const [[x, y], col] of extrusion(tx).map((o, j) => [o, cols[j]] as const).reverse()) parts.push(`${unit(x)} ${unit(y)} 0 ${col}`);
  const g = tx.glow ?? 0;
  if (g > 0) { const c = tx.glow_color ?? "#00e5ff"; parts.push(`0 0 ${unit(g / 2)} ${c}`, `0 0 ${unit(g)} ${c}`); }
  // an outer colour: a halo twice as wide under the glow (the export blurs it twice as much), laid twice to be as strong
  if (g > 0 && tx.glow_outer) parts.push(`0 0 ${unit(2 * g)} ${tx.glow_outer}`, `0 0 ${unit(2 * g)} ${tx.glow_outer}`);
  return parts.length ? parts.join(", ") : undefined;
}
export type Keyframe = { t: number; opacity: number; scale: number; x: number; y: number; ease?: boolean; curve?: Curve };
export type Fx = { brightness: number; contrast: number; saturation: number; blur: number; rotate: 0 | 90 | 180 | 270; flip_h: boolean; flip_v: boolean; crop_x: number; crop_y: number; crop_w: number; crop_h: number; key_color: string; key_similarity: number; key_blend: number; key_despill?: number; fit: "contain" | "cover" | "blur"; bg_blur?: number; bg_dim?: number; bg_tint?: string; bg_tint_amount?: number; focus_x_end?: number | null; focus_y_end?: number | null; focus_ease?: boolean; focus_x: number; focus_y: number };
export const DEFAULT_FX: Fx = { brightness: 0, contrast: 1, saturation: 1, blur: 0, rotate: 0, flip_h: false, flip_v: false, crop_x: 0, crop_y: 0, crop_w: 1, crop_h: 1, key_color: "", key_similarity: 0.15, key_blend: 0.05, key_despill: 0, fit: "contain", bg_blur: 40, bg_dim: 0, focus_x: 0.5, focus_y: 0.5 };
export const MAX_REVERSE_SECONDS = 600;   // the server reverses more than 10 s in pieces on disk
export type VolKey = { t: number; gain: number };
export type Clip = { group?: string; vol_keys?: VolKey[]; fx?: Fx; keys?: Keyframe[]; reverse?: boolean; freeze?: boolean; enhance?: boolean; duck?: boolean; duck_depth?: DuckDepth; duck_sense?: DuckSense; text?: TextSpec; id: string; asset_id: string; start: number; duration: number; in_point: number; speed: number; volume: number; muted: boolean; fade_in?: number; fade_out?: number; in_style?: InStyle; out_style?: OutStyle; wipe_color?: string };
export type Track = { id: string; kind: "video" | "audio" | "text"; clips: Clip[]; locked?: boolean; hidden?: boolean };
export type Timeline = { version: 1; width: number; height: number; fps: number; tracks: Track[]; mark_in?: number | null; mark_out?: number | null; markers?: Marker[]; join_fade?: number };
export type Marker = { t: number; label: string; color?: string };
/** Marker colours offered in the editor (the server accepts any #rrggbb). */
export const MARKER_COLORS: { name: string; hex: string }[] = [{ name: "Yellow", hex: "#facc15" }, { name: "Red", hex: "#f87171" }, { name: "Green", hex: "#4ade80" }, { name: "Blue", hex: "#60a5fa" }, { name: "Purple", hex: "#c084fc" }];
/** The colour's name in MARKER_COLORS, or "Custom" for any other colour (picked with the colour picker). */
export const markerColorName = (hex: string): string => MARKER_COLORS.find(c => c.hex.toLowerCase() === hex.toLowerCase())?.name ?? "Custom";
export const markerColor = (m: Marker): string => (m.color && /^#[0-9a-fA-F]{6}$/.test(m.color) ? m.color : MARKER_COLORS[0].hex);

export const MAX_SECONDS = 3600;
export const MIN_CLIP = 0.1;
const EPS = 1e-6;

export const emptyTimeline = (): Timeline => ({
  version: 1, width: 1920, height: 1080, fps: 30,
  tracks: [{ id: "V1", kind: "video", clips: [] }, { id: "A1", kind: "audio", clips: [] }],
});

/** What the server takes a title's left-out settings to be (`TextSpec` in apps/api/app/timeline.py), for those whose
 * default isn't empty: a title saved without `box`, say, is exported on a box, so the editor must show it on one. */
export const TEXT_DEFAULTS: Readonly<Partial<TextSpec>> = {
  size: 72, color: "#ffffff", position: "bottom", box: true, outline_color: "#000000", extrude_color: "#7a1f0f",
  extrude_dir: "down-right", glow_color: "#00e5ff", shadow_color: "#000000", shadow_dir: "down-right", shadow_opacity: 0.75, gradient_dir: "down", align: "center", box_color: "#000000", box_opacity: 0.55, loop: "none",
};

export function normalize(doc: Partial<Timeline> | null | undefined): Timeline {
  if (!doc || !Array.isArray(doc.tracks) || doc.tracks.length === 0) return emptyTimeline();
  // Clips saved by other tools may leave out fields the server fills with defaults (speed 1, volume 1, ...);
  // the editor fills them the same way, so playback never gets NaN.
  const num = (v: unknown, d: number) => (typeof v === "number" && Number.isFinite(v) ? v : d);
  const tracks = doc.tracks.map(t => ({ ...t, clips: (t.clips ?? []).map(c => ({
    ...c, start: num(c.start, 0), duration: num(c.duration, 0), in_point: num(c.in_point, 0),
    speed: num(c.speed, 1) > 0 ? num(c.speed, 1) : 1, volume: num(c.volume, 1), muted: !!c.muted, asset_id: c.asset_id ?? "",
    ...(c.text ? { text: withTextDefaults(c.text) } : {}),
    // keyframes too: a key saved with only some settings (the server reads the rest as opacity 1, scale 1, x 0, y 0)
    ...(Array.isArray(c.keys) ? { keys: c.keys.map(k => ({ ...k, t: num(k.t, 0), opacity: num(k.opacity, 1), scale: num(k.scale, 1), x: num(k.x, 0), y: num(k.y, 0) })) } : {}),
  })) }));
  return { ...emptyTimeline(), ...doc, tracks, version: 1 } as Timeline;
}

/** A title with the server's defaults filled in where a setting is left out (null or missing). */
function withTextDefaults(t: TextSpec): TextSpec {
  const out = { ...t } as Record<string, unknown>;
  for (const [k, v] of Object.entries(TEXT_DEFAULTS)) if (out[k] === undefined || out[k] === null) out[k] = v;
  return out as TextSpec;
}

export const totalDuration = (tl: Timeline) =>
  tl.tracks.reduce((m, t) => t.hidden ? m : t.clips.reduce((mm, c) => Math.max(mm, c.start + c.duration), m), 0);

export const findClip = (tl: Timeline, id: string | null) => {
  for (const t of tl.tracks) for (const c of t.clips) if (c.id === id) return { track: t, clip: c };
  return null;
};

const mapClip = (tl: Timeline, id: string, f: (c: Clip) => Clip): Timeline => ({
  ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => (c.id === id ? f(c) : c)) })),
});

/** Clamp keyframe times into the clip, keep them strictly increasing. */
export function normKeys(keys: Keyframe[] | undefined, duration: number): Keyframe[] | undefined {
  if (!keys?.length) return keys;
  const out: Keyframe[] = [];
  for (const k of [...keys].sort((a, b) => a.t - b.t)) {
    const t = Math.max(0, Math.min(k.t, duration));
    if (!out.length || t > out[out.length - 1].t + 1e-6) out.push({ ...k, t });
  }
  return out;
}

/** Gain of the volume envelope at clip-local time (linear between points, ends held, 1 when there are none). Same maths as the exporter. */
/** The loudest a clip's own volume gets (volume × the highest volume point). Above 1 the preview needs a Web Audio gain,
 * because a media element's volume stops at 100%. */
export function peakVolume(c: Pick<Clip, "volume" | "vol_keys">): number {
  return c.volume * (c.vol_keys?.length ? Math.max(...c.vol_keys.map(k => k.gain)) : 1);
}

export function evalVol(keys: VolKey[] | undefined, t: number): number {
  if (!keys?.length) return 1;
  if (t <= keys[0].t) return keys[0].gain;
  for (let i = 0; i < keys.length - 1; i++) {
    const a = keys[i], b = keys[i + 1];
    if (t < b.t) return a.gain + (b.gain - a.gain) * ((t - a.t) / (b.t - a.t));
  }
  return keys[keys.length - 1].gain;
}

/** Clamp envelope points into the clip and keep them strictly increasing. */
export function normVol(keys: VolKey[] | undefined, duration: number): VolKey[] | undefined {
  if (!keys?.length) return keys;
  const out: VolKey[] = [];
  for (const k of [...keys].sort((a, b) => a.t - b.t)) {
    const t = Math.max(0, Math.min(k.t, duration)), gain = Math.max(0, Math.min(4, k.gain));
    if (!out.length || t > out[out.length - 1].t + 1e-6) out.push({ t, gain });
  }
  return out;
}

/** The envelope for a piece of a clip: the part from `from` to `from + len` (clip-local seconds), re-based to 0, with exact values at both new edges. */
export function sliceVol(keys: VolKey[] | undefined, from: number, len: number): VolKey[] | undefined {
  if (!keys?.length) return keys;
  const inner = keys.filter(k => k.t > from + 1e-6 && k.t < from + len - 1e-6).map(k => ({ t: k.t - from, gain: k.gain }));
  return normVol([{ t: 0, gain: evalVol(keys, from) }, ...inner, { t: len, gain: evalVol(keys, from + len) }], len);
}

/** Keep fades within the clip: in + out <= duration, and keyframes inside the clip. */
const fit = (c0: Clip): Clip => {
  const c1 = c0.keys?.length ? { ...c0, keys: normKeys(c0.keys, c0.duration) } : c0;
  const c = c1.vol_keys?.length ? { ...c1, vol_keys: normVol(c1.vol_keys, c1.duration) } : c1;
  const fi = Math.max(0, Math.min(c.fade_in ?? 0, c.duration)), fo = Math.max(0, Math.min(c.fade_out ?? 0, c.duration - fi));
  return fi === (c.fade_in ?? 0) && fo === (c.fade_out ?? 0) ? c : { ...c, fade_in: fi, fade_out: fo };
};
const locked = (tl: Timeline, trackId: string) => !!tl.tracks.find(t => t.id === trackId)?.locked;

export const overlaps = (t: Track, start: number, dur: number, ignoreId?: string) =>
  t.clips.some(c => c.id !== ignoreId && start < c.start + c.duration - EPS && start + dur > c.start + EPS);

/**
 * Snap a time to 0, the playhead, a marker, or any clip edge if within `tol` seconds. `ignore` is a clip id (or several, e.g. a group being moved)
 * whose own edges are not targets. `at` is the point snapped to, or null when nothing was close enough (used to draw a guide line).
 */
export function snapPoint(tl: Timeline, t: number, tol: number, playhead: number, ignore?: string | string[]): { t: number; at: number | null } {
  const skip = new Set(Array.isArray(ignore) ? ignore : ignore ? [ignore] : []);
  const pts = [0, playhead, ...(tl.markers ?? []).map(m => m.t)]; // 0, the playhead, markers and every other clip edge
  for (const tr of tl.tracks) for (const c of tr.clips) if (!skip.has(c.id)) pts.push(c.start, c.start + c.duration);
  let best = t, d = tol, at: number | null = null;
  for (const p of pts) if (Math.abs(p - t) <= d) { best = p; d = Math.abs(p - t); at = p; }
  return { t: best, at };
}

export const snap = (tl: Timeline, t: number, tol: number, playhead: number, ignoreId?: string | string[]): number => snapPoint(tl, t, tol, playhead, ignoreId).t;

let n = 0;
export const newId = (p = "c") => `${p}${Date.now().toString(36)}${(n++).toString(36)}`;

/** Add a clip at `start` on the first suitable track (audio never overlaps; video may layer). */
export function addClip(tl: Timeline, trackId: string, clip: Omit<Clip, "id">): Timeline {
  const tr = tl.tracks.find(t => t.id === trackId);
  if (!tr || tr.locked) return tl;
  let start = Math.max(0, clip.start);
  if (tr.kind === "audio") {
    // push after any overlapping clip so audio tracks stay valid
    let moved = true;
    while (moved) {
      moved = false;
      for (const c of tr.clips) if (start < c.start + c.duration - EPS && start + clip.duration > c.start + EPS) { start = c.start + c.duration; moved = true; }
    }
  }
  return { ...tl, tracks: tl.tracks.map(t => (t.id === trackId ? { ...t, clips: [...t.clips, { ...clip, start, id: newId() }] } : t)) };
}

export function moveClip(tl: Timeline, id: string, start: number, trackId?: string): Timeline {
  const f = findClip(tl, id);
  if (!f) return tl;
  const dest = tl.tracks.find(t => t.id === (trackId ?? f.track.id));
  if (!dest || dest.kind !== f.track.kind || dest.locked || f.track.locked) return tl;
  start = Math.max(0, Math.min(start, MAX_SECONDS - f.clip.duration));
  if (dest.kind === "audio" && overlaps(dest, start, f.clip.duration, id)) return tl; // reject
  const moved = { ...f.clip, start };
  return { ...tl, tracks: tl.tracks.map(t => {
    const rest = t.clips.filter(c => c.id !== id);
    return t.id === dest.id ? { ...t, clips: [...rest, moved] } : { ...t, clips: rest };
  }) };
}

/** Trim the left edge to timeline time `t` (keeps the right edge fixed). */
export function trimLeft(tl: Timeline, id: string, t: number): Timeline {
  const f = findClip(tl, id);
  if (!f) return tl;
  if (f.track.locked) return tl;
  const c = f.clip, end = c.start + c.duration;
  let ns = Math.max(0, Math.min(t, end - MIN_CLIP));
  ns = Math.max(ns, c.start - c.in_point / c.speed); // can't extend before source start
  if (f.track.kind === "audio" && overlaps(f.track, ns, end - ns, id)) return tl;
  const dIn = (ns - c.start) * c.speed;
  const shift = ns - c.start; // keyframes are relative to clip start: keep them glued to the picture
  return mapClip(tl, id, x => fit({ ...x, start: ns, duration: end - ns, in_point: Math.max(0, x.in_point + dIn), keys: x.keys?.map(k => ({ ...k, t: k.t - shift })), vol_keys: sliceVol(x.vol_keys, shift, end - ns) }));
}

/** Trim the right edge to timeline time `t`. `srcDuration` limits extension (undefined for images). */
export function trimRight(tl: Timeline, id: string, t: number, srcDuration?: number): Timeline {
  const f = findClip(tl, id);
  if (!f) return tl;
  if (f.track.locked) return tl;
  const c = f.clip;
  let nd = Math.max(MIN_CLIP, t - c.start);
  if (srcDuration !== undefined) nd = Math.min(nd, (srcDuration - c.in_point) / c.speed);
  nd = Math.min(nd, MAX_SECONDS - c.start);
  if (f.track.kind === "audio" && overlaps(f.track, c.start, nd, id)) return tl;
  return mapClip(tl, id, x => fit({ ...x, duration: nd, vol_keys: sliceVol(x.vol_keys, 0, nd) }));
}

export function splitAt(tl: Timeline, id: string, t: number): Timeline {
  const f = findClip(tl, id);
  if (!f) return tl;
  if (f.track.locked) return tl;
  const c = f.clip;
  if (t <= c.start + MIN_CLIP || t >= c.start + c.duration - MIN_CLIP) return tl;
  const left = fit({ ...c, duration: t - c.start, fade_out: 0, vol_keys: sliceVol(c.vol_keys, 0, t - c.start) });
  const right = fit({ ...c, id: newId(), start: t, duration: c.start + c.duration - t, in_point: c.in_point + (t - c.start) * c.speed, fade_in: 0, keys: c.keys?.map(k => ({ ...k, t: k.t - (t - c.start) })), vol_keys: sliceVol(c.vol_keys, t - c.start, c.start + c.duration - t) });
  return { ...tl, tracks: tl.tracks.map(tr => tr.id !== f.track.id ? tr : { ...tr, clips: tr.clips.flatMap(x => (x.id === id ? [left, right] : [x])) }) };
}

export const deleteClip = (tl: Timeline, id: string): Timeline => {
  const f = findClip(tl, id);
  if (!f || f.track.locked) return tl;
  return { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.filter(c => c.id !== id) })) };
};

/** Delete and close the gap: later clips on the same track shift left by the clip's length. */
export function rippleDelete(tl: Timeline, id: string): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked) return tl;
  const { start, duration } = f.clip;
  return { ...tl, tracks: tl.tracks.map(t => t.id !== f.track.id ? t : { ...t,
    clips: t.clips.filter(c => c.id !== id).map(c => (c.start >= start + duration - EPS ? { ...c, start: Math.max(0, c.start - duration) } : c)) }) };
}

/**
 * Cut ranges of SOURCE time (seconds into the media file) out of one clip and close the gaps, like deleting text in a transcript.
 * The clip becomes several consecutive pieces (the first keeps the id); clips after it on the same track shift left.
 * Reversed/frozen/locked clips are left alone. Slivers shorter than MIN_CLIP are dropped with the cut.
 */
export function cutRanges(tl: Timeline, id: string, ranges: [number, number][]): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.clip.reverse || f.clip.freeze || f.clip.text) return tl;
  const c = f.clip, sp = c.speed || 1, w0 = c.in_point, w1 = c.in_point + c.duration * sp;
  const cuts = ranges.map(([a, b]) => [Math.max(a, w0), Math.min(b, w1)] as [number, number]).filter(([a, b]) => b - a > EPS).sort((x, y) => x[0] - y[0]);
  if (!cuts.length) return tl;
  const keeps: [number, number][] = []; let at = w0;
  for (const [a, b] of cuts) { if (a > at) keeps.push([at, a]); at = Math.max(at, b); }
  if (at < w1) keeps.push([at, w1]);
  const good = keeps.filter(([a, b]) => (b - a) / sp >= MIN_CLIP - EPS);
  if (!good.length) return rippleDelete(tl, id);
  let pos = c.start;
  const pieces = good.map(([a, b], i) => {
    const d = (b - a) / sp, off = (a - w0) / sp;
    const p = fit({ ...c, id: i === 0 ? c.id : newId(), start: pos, duration: d, in_point: a,
      fade_in: i === 0 ? c.fade_in : 0, fade_out: i === good.length - 1 ? c.fade_out : 0, keys: c.keys?.map(k => ({ ...k, t: k.t - off })), vol_keys: sliceVol(c.vol_keys, off, d) });
    pos += d; return p;
  });
  const removed = c.duration - pieces.reduce((n, p) => n + p.duration, 0), end = c.start + c.duration;
  return { ...tl, tracks: tl.tracks.map(t => t.id !== f.track.id ? t : { ...t,
    clips: t.clips.flatMap(x => x.id === id ? pieces : [x.start >= end - EPS ? { ...x, start: Math.max(0, x.start - removed) } : x]) }) };
}

/** Overlap this clip onto the end of the previous clip on its track and fade it in: a crossfade. */
export function crossfadeWithPrevious(tl: Timeline, id: string, d = 1): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "video") return tl;
  const prev = f.track.clips.filter(c => c.id !== id && c.start < f.clip.start && c.start + c.duration <= f.clip.start + 0.05)
    .sort((a, b) => b.start + b.duration - (a.start + a.duration))[0];
  if (!prev) return tl;
  const pend = prev.start + prev.duration;
  const ns = Math.max(prev.start + MIN_CLIP, pend - Math.min(d, f.clip.duration / 2));
  const eff = pend - ns;
  return mapClip(tl, id, c => fit({ ...c, start: ns, fade_in: eff }));
}

export const toggleTrack = (tl: Timeline, trackId: string, key: "locked" | "hidden"): Timeline =>
  ({ ...tl, tracks: tl.tracks.map(t => (t.id === trackId ? { ...t, [key]: !t[key] } : t)) });

export type WipeStyle = "wipe-left" | "wipe-right" | "wipe-up" | "wipe-down" | "circle" | "color-left" | "color-right" | "color-up" | "color-down";
export type OutStyle = "fade" | "slide-left" | "slide-right" | "slide-up" | "slide-down" | "zoom" | WipeStyle | "tumble" | "flicker" | "blur" | "letters";
export type InStyle = OutStyle | "typewriter" | "words" | "lines" | "rise" | "burst" | "stomp" | "bounce";
/** Styles only titles can use (the export refuses them on video tracks). */
export const TITLE_ONLY: InStyle[] = ["typewriter", "words", "lines", "rise", "burst", "letters", "stomp", "bounce", "tumble", "flicker", "blur"];
const WIPE_NAMES: Record<WipeStyle, string> = { "wipe-right": "Wipe right", "wipe-left": "Wipe left", "wipe-up": "Wipe up", "wipe-down": "Wipe down", circle: "Circle wipe",
  "color-right": "Colour wipe right", "color-left": "Colour wipe left", "color-up": "Colour wipe up", "color-down": "Colour wipe down" };
const SLIDE_NAMES = { "slide-left": "Slide left", "slide-right": "Slide right", "slide-up": "Slide up", "slide-down": "Slide down" } as const;
/** Video clips, coming in or going out. */
export const OUT_STYLES: Partial<Record<InStyle, string>> = { fade: "Fade", ...SLIDE_NAMES, zoom: "Zoom", ...WIPE_NAMES };
/** Titles coming in (Canva-style entrances included) and going out. */
export const TITLE_IN_STYLES: Partial<Record<InStyle, string>> = { fade: "Fade", ...SLIDE_NAMES, zoom: "Pop", stomp: "Stomp", bounce: "Bounce", tumble: "Tumble",
  flicker: "Neon flicker", blur: "Blur (into focus)", typewriter: "Typewriter", words: "Word by word", lines: "Line by line", rise: "Rise word by word", burst: "Burst (words pop in)", letters: "Letter by letter (fade)", ...WIPE_NAMES };
export const TITLE_OUT_STYLES: Partial<Record<InStyle, string>> = { fade: "Fade", ...SLIDE_NAMES, zoom: "Zoom", tumble: "Tumble", flicker: "Neon flicker", blur: "Blur (out of focus)", letters: "Letter by letter (fade)", ...WIPE_NAMES };
/** Spoken-word captions (a highlighted word follows the speech) come in and go out with these styles; the others,
 * which cut up or reveal the words, would fight the highlight. They don't turn or move while they show. */
export const CAPTION_IN: InStyle[] = ["fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom", "stomp", "bounce", "flicker", "blur"];
export const CAPTION_OUT: InStyle[] = ["fade", "slide-left", "slide-right", "slide-up", "slide-down", "zoom", "flicker", "blur"];
export const isSpokenCaption = (c: Clip) => !!c.text?.highlight && !!c.text?.words?.length;
/** A spoken-word caption as it animates (the export's caption_motion): a style captions don't have fades instead, and
 * it doesn't breathe, sway or float (it does turn: its angle and angle keyframes, since v1.245.0). */
export function asCaption(c: Clip): Clip {
  if (!c.text) return c;
  const pick = (s: InStyle | undefined, ok: InStyle[]) => (s && ok.includes(s) ? s : "fade");
  return { ...c, in_style: pick(c.in_style, CAPTION_IN), out_style: pick(c.out_style, CAPTION_OUT) as Clip["out_style"],
    text: { ...c.text, loop: "none" } };
}

export const STYLE_NAMES: Record<InStyle, string> = { ...OUT_STYLES, ...TITLE_OUT_STYLES, ...TITLE_IN_STYLES } as Record<InStyle, string>;
export const LOOPS = { none: "Nothing", breathe: "Breathe (grow and shrink)", sway: "Sway (rock side to side)", float: "Float (bob up and down)" } as const;
const WIPE_DIRS: Record<string, [number, number]> = { "wipe-left": [-1, 0], "wipe-right": [1, 0], "wipe-up": [0, -1], "wipe-down": [0, 1],
  "color-left": [-1, 0], "color-right": [1, 0], "color-up": [0, -1], "color-down": [0, 1] };
const FLICKER: [number, number][] = [[0.10, 0.16], [0.28, 0.34], [0.45, 0.52], [0.62, 1.01]];
const SOFT = 0.015, BAND = 0.3;
const smooth = (u: number) => u * u * (3 - 2 * u);
/** A move's shape name: its curve, else smooth when eased, else linear (the export's Keyframe.shape). */
export const shapeOf = (k: { ease?: boolean; curve?: Curve }) => k.curve || (k.ease ? "smooth" : "linear");
/** A filled clip's focus point at `local` seconds into it: still, or moving at a steady speed to its end point (the
 *  export's cover_focus). */
export function coverFocus(fx: Pick<Fx, "focus_x" | "focus_y" | "focus_x_end" | "focus_y_end" | "focus_ease">, local: number, duration: number): { x: number; y: number } {
  const lin = Math.min(1, Math.max(0, duration > 0 ? local / duration : 0)), u = fx.focus_ease ? smooth(lin) : lin;
  const at = (a: number, b?: number | null) => b === undefined || b === null ? a : a + (b - a) * u;
  return { x: at(fx.focus_x, fx.focus_x_end), y: at(fx.focus_y, fx.focus_y_end) };
}
/** How far along (0..1, "back" passes 1) a move is at u, for each shape (the export's CURVES). */
export function curveAt(shape: string, u: number): number {
  const s = BACK[shape];
  if (s !== undefined) return 1 + (s + 1) * (u - 1) ** 3 + s * (u - 1) ** 2;
  return shape === "smooth" ? smooth(u) : shape === "in" ? u ** 3 : shape === "out" ? 1 - (1 - u) ** 3 : u;
}
/** Each overshoot's "ease out back" constant: about 10%, 5% and 20% past the target (the export's BACK). */
const BACK: Record<string, number> = { back: 1.70158, back_small: 1.1653, back_big: 2.59239 };
/** The move-shape choices, as the panels list them. */
export const CURVE_CHOICES: [string, string][] = [["linear", "Steady"], ["smooth", "Smooth"], ["in", "Speed up"], ["out", "Slow down"], ["back_small", "Overshoot a little"], ["back", "Overshoot"], ["back_big", "Overshoot a lot"]];
/** The keyframe fields for a chosen shape (smooth keeps the older `ease` switch, so older saves read the same). */
export const curveFields = (shape: string): { ease?: boolean; curve?: Curve } =>
  shape === "smooth" ? { ease: true, curve: undefined } : { ease: undefined, curve: shape === "linear" ? undefined : shape as Curve };
const isWipe = (s?: string) => !!s && (s in WIPE_DIRS || s === "circle");
const bounceOut = (u: number) => { const n = 7.5625, d = 2.75;
  return u < 1 / d ? n * u * u : u < 2 / d ? n * (u - 1.5 / d) ** 2 + 0.75 : u < 2.5 / d ? n * (u - 2.25 / d) ** 2 + 0.9375 : n * (u - 2.625 / d) ** 2 + 0.984375; };

/** A title's own angle at clip time `local`: its keyframes (linear, or smoothstep when eased, held at the ends) or its
 * fixed angle (the export's angle_expr). */
export function spinAt(tx: TextSpec, local: number): number {
  const ks = tx.spin ?? [];
  if (!ks.length) return tx.rotate ?? 0;
  if (local <= ks[0].t) return ks[0].angle;
  for (let i = 0; i < ks.length - 1; i++) {
    const a = ks[i], b = ks[i + 1];
    if (local < b.t) { const u = (local - a.t) / (b.t - a.t); return a.angle + (b.angle - a.angle) * curveAt(shapeOf(a), u); }
  }
  return ks[ks.length - 1].angle;
}

/** A title's angle at timeline time t: its own, plus tumbling in or out and swaying (the export's title_angle_expr). */
export function titleAngle(c: Clip, t: number): number {
  const tx = c.text;
  if (!tx) return 0;
  const local = t - c.start, fi = c.fade_in ?? 0, fo = c.fade_out ?? 0;
  let a = spinAt(tx, local);
  if (fi > 0 && c.in_style === "tumble") a -= 180 * (1 - clamp01(local / fi)) ** 3;
  if (fo > 0 && c.out_style === "tumble") a += 180 * clamp01((local - (c.duration - fo)) / fo) ** 3;
  if (tx.loop === "sway") a += 4 * Math.sin((2 * Math.PI * local) / 2.4);
  return a;
}

/** Set a title's angle at clip time `local`: its fixed angle, or (when it has angle keyframes) the keyframe there,
 * added if there is none within 0.05 s. */
export function setAngleAt(tl: Timeline, id: string, local: number, angle: number): Timeline {
  const f = findClip(tl, id), tx = f?.clip.text;
  if (!tx) return tl;
  if (!tx.spin?.length) return setText(tl, id, { rotate: Math.max(-180, Math.min(180, angle)) });
  return setText(tl, id, { spin: upsertSpin(tx.spin, local, angle, f!.clip.duration) });
}

/** Add an angle keyframe at clip time `local` with the angle shown there (and one at the start, so the turn begins
 * from the title's current angle). */
export function addSpinKey(tl: Timeline, id: string, local: number): Timeline {
  const f = findClip(tl, id), tx = f?.clip.text;
  if (!tx) return tl;
  const t = Math.max(0, Math.min(f!.clip.duration, local)), cur = spinAt(tx, t);
  let ks = tx.spin ?? [];
  if (!ks.length && t > 0.05) ks = [{ t: 0, angle: tx.rotate ?? 0 }];
  return setText(tl, id, { spin: upsertSpin(ks, t, cur, f!.clip.duration), rotate: 0 });
}

function upsertSpin(ks: SpinKey[], local: number, angle: number, dur: number): SpinKey[] {
  const t = Math.round(Math.max(0, Math.min(dur, local)) * 1000) / 1000, a = Math.max(-3600, Math.min(3600, Math.round(angle * 10) / 10));
  const near = ks.find(k => Math.abs(k.t - t) <= 0.05);
  const out = near ? ks.map(k => k === near ? { ...k, angle: a } : k) : [...ks, { t, angle: a }];
  return out.sort((x, y) => x.t - y.t).slice(0, 50);
}

/** 1 while a flickering title shows, 0 while it's off (the export's flicker_expr). */
export function flickerOn(c: Clip, local: number): number {
  const fi = c.fade_in ?? 0, fo = c.fade_out ?? 0, on = (u: number) => FLICKER.some(([a, b]) => u >= a && u <= b);
  if (fi > 0 && c.in_style === "flicker" && local < fi && !on(local / fi)) return 0;
  if (fo > 0 && c.out_style === "flicker" && local >= c.duration - fo && !on(1 - (local - (c.duration - fo)) / fo)) return 0;
  return 1;
}

/** CSS masks (mask-image) for a clip wiping in or out at timeline time t, with the export's soft edge (its _wipe_masks:
 * the edge fades over SOFT of what it crosses): `show` for the clip itself and `band` for a colour wipe's band. Null
 * when it isn't wiping. */
export function clipWipe(c: Clip, t: number): { show: string; band?: string; color: string } | null {
  const local = t - c.start, fi = c.fade_in ?? 0, fo = c.fade_out ?? 0;
  let side: "in" | "out", st: string, raw: number;
  if (fi > 0 && isWipe(c.in_style) && local < fi) { side = "in"; st = c.in_style!; raw = clamp01(local / fi); }
  else if (fo > 0 && isWipe(c.out_style) && local > c.duration - fo) { side = "out"; st = c.out_style!; raw = clamp01((local - (c.duration - fo)) / fo); }
  else return null;
  const p = smooth(raw), color = c.wipe_color ?? "#ffffff";
  if (st === "circle") {   // a farthest-corner circle's radius is the half-diagonal, the export's rmax
    const r = (side === "in" ? p : 1 - p) * (1 + SOFT);
    return { show: `radial-gradient(circle farthest-corner at 50% 50%, ${stops([["#000", r - SOFT], ["transparent", r]])})`, color };
  }
  const banded = st.startsWith("color-"), way = wipeWay(WIPE_DIRS[st]), e = p * (1 + (banded ? BAND : 0) + SOFT);
  const show = side === "out" ? stops([["transparent", e - SOFT], ["#000", e]])
    : banded ? stops([["#000", e - BAND], ["transparent", e - BAND + SOFT]]) : stops([["#000", e - SOFT], ["transparent", e]]);
  const band = banded ? stops([["transparent", e - BAND], ["#000", e - BAND + SOFT], ["#000", e - SOFT], ["transparent", e]]) : "";
  return { show: `linear-gradient(${way}, ${show})`, band: banded ? `linear-gradient(${way}, ${band})` : undefined, color };
}

/** A mask's colour stops at fractions of the way across (as percentages). */
const stops = (list: [string, number][]) => list.map(([col, at]) => `${col} ${(at * 100).toFixed(2)}%`).join(", ");
/** The CSS gradient direction a wipe's edge travels in. */
const wipeWay = ([dx, dy]: [number, number]) => dx === 1 ? "to right" : dx === -1 ? "to left" : dy === 1 ? "to bottom" : "to top";

/** The style that cuts an element with a wipe's mask (and none when there's no mask). */
export const maskCss = (m?: string): Record<string, string> => m ? { maskImage: m, WebkitMaskImage: m } : {};

const SLIDES: Record<string, [number, number]> = { "slide-left": [-1, 0], "slide-right": [1, 0], "slide-up": [0, -1], "slide-down": [0, 1] };
const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

/** How a clip looks at time t while it comes in or goes out (the export's curves, app/renderer.py): opacity, offset as a
 * fraction of the frame (dx, dy), size (1 = full). Slides ease out on the way in and ease in on the way out; a zoom
 * pops in from 60% (showing itself within the first 30%) and grows to 130% as it fades out. */
export function clipMotion(c: Clip, t: number): { opacity: number; dx: number; dy: number; scale: number; angle: number } {
  const fi = c.fade_in ?? 0, fo = c.fade_out ?? 0, local = t - c.start;
  const m = { opacity: 1, dx: 0, dy: 0, scale: 1, angle: c.text ? titleAngle(c, t) : 0 };
  const zoomable = !(c.keys?.length);
  const dist = c.text ? 0.25 : 1;   // titles slide a quarter of the frame and fade as they go; video slides all the way
  if (fi > 0) {
    const u = clamp01(local / fi), st = c.in_style ?? "fade";
    if (st === "fade") m.opacity *= u;
    else if (st === "zoom") { m.opacity *= clamp01(local / (0.3 * fi)); const v = u - 1; if (zoomable) m.scale *= 0.6 + 0.4 * (1 + 2.70158 * v ** 3 + 1.70158 * v ** 2); }
    else if (SLIDES[st]) { const e = (1 - u) ** 3 * dist; m.dx -= SLIDES[st][0] * e; m.dy -= SLIDES[st][1] * e; if (c.text) m.opacity *= u; }
    else if (st === "stomp") { m.opacity *= clamp01(local / (0.3 * fi)); m.scale *= 1 + 1.5 * (1 - u * u); }
    else if (st === "bounce") { m.opacity *= clamp01(local / (0.25 * fi)); m.dy -= 0.3 * (1 - bounceOut(u)); }
    else if (st === "tumble") { m.opacity *= u; m.dx -= 0.25 * (1 - u) ** 3; }
    else if (st === "blur" && c.text) m.opacity *= u;
  }
  if (fo > 0) {
    const v = clamp01((local - (c.duration - fo)) / fo), st = c.out_style ?? "fade";
    if (st === "fade" || st === "zoom" || st === "tumble" || (c.text && (SLIDES[st] || st === "blur"))) m.opacity *= 1 - v;
    if (st === "tumble") m.dx += 0.25 * v ** 3;
    if (st === "zoom" && zoomable) m.scale *= 1 + 0.3 * v ** 2;
    if (SLIDES[st]) { m.dx += SLIDES[st][0] * v ** 3 * dist; m.dy += SLIDES[st][1] * v ** 3 * dist; }
  }
  if (c.text) {
    m.opacity *= flickerOn(c, local);
    if (c.text.loop === "breathe") m.scale *= 1 + 0.04 * Math.sin((2 * Math.PI * local) / 2.4);
    if (c.text.loop === "float") m.dy += 0.012 * Math.sin((2 * Math.PI * local) / 3);
  }
  return m;
}

/** How many characters of a typing title show at clip-local time `local` (all of them when it isn't typing): letter by
 * letter or word by word, evenly over the fade-in, in reading order (the export's reveal_steps). */
export function typedChars(c: Clip, local: number): number {
  const text = c.text?.content ?? "", fi = c.fade_in ?? 0, st = c.in_style;
  if (!(fi > 0) || (st !== "typewriter" && st !== "words" && st !== "lines") || local >= fi) return text.length;
  const pieces: number[] = [];   // the end position (in the text) of each piece
  let pos = 0;
  for (const line of text.split("\n")) {
    const parts = st === "typewriter" ? [...line] : st === "lines" ? (line ? [line] : []) : line.match(/\S+\s*|\s+/g) ?? [];
    for (const p of parts) { pos += p.length; pieces.push(pos); }
    pos += 1;   // the line break
  }
  const shown = Math.floor((Math.max(0, local) / fi) * pieces.length + 1e-9) + 1;   // piece j appears at fi * j / n
  return shown >= pieces.length ? text.length : pieces[Math.min(shown, pieces.length) - 1];
}

/** A bursting word's size at `u` (0..1) of its time: from nothing, past full size (about 110%), settling at 1 (the
 * export's burst_scale, the same "ease out back" as the title zoom's pop). */
export function burstScale(u: number): number {
  const v = clamp01(u) - 1;
  return Math.max(0, 1 + 2.70158 * v ** 3 + 1.70158 * v ** 2);
}

/** A title coming in word by word, "rise" or "burst": each piece of the text with how far below its place it still is
 * (in em), its size and how see-through, at clip time `local`; null when the title isn't coming in that way now. Spaces
 * and line breaks are plain pieces (dy 0, scale 1, opacity 1). Same times and curves as the export (`rise_times`): each
 * word takes 40% of the time, they start evenly one after another, the last landing at the end. A rising word comes up
 * 0.6 of the font size, easing out, as it fades in; a bursting one grows from its middle (`burstScale`), fading in over
 * the first 30% of its time. */
export function riseWords(c: Clip, local: number): { s: string; word: boolean; dy: number; scale: number; opacity: number }[] | null {
  const text = c.text?.content ?? "", fi = c.fade_in ?? 0, burst = c.in_style === "burst";
  if (!(fi > 0) || (c.in_style !== "rise" && !burst) || local >= fi) return null;
  const parts = text.match(/\S+|\s+/g) ?? [];
  const n = parts.filter(p => /\S/.test(p)).length, d = n > 1 ? fi * 0.4 : fi;
  let j = 0;
  return parts.map(s => {
    if (!/\S/.test(s)) return { s, word: false, dy: 0, scale: 1, opacity: 1 };
    const st = n > 1 ? (fi - d) * j / (n - 1) : 0; j++;
    const u = clamp01((local - st) / d);
    return burst ? { s, word: true, dy: 0, scale: burstScale(u), opacity: clamp01(u / 0.3) } : { s, word: true, dy: 0.6 * (1 - u) ** 3, scale: 1, opacity: u };
  });
}

/** How out of focus a title is at time t, in em (CSS blur(), a gaussian's spread like the export's gblur sigma):
 * 0.25 of the font size at the start of "blur" coming in, easing to sharp; the same backwards going out. */
export function blurAt(c: Clip, t: number): number {
  const fi = c.fade_in ?? 0, fo = c.fade_out ?? 0, local = t - c.start;
  let s = 0;
  if (fi > 0 && c.in_style === "blur" && local < fi) s = Math.max(s, (1 - Math.max(0, local) / fi) ** 2);
  if (fo > 0 && c.out_style === "blur" && local > c.duration - fo) s = Math.max(s, Math.min(1, (local - (c.duration - fo)) / fo) ** 2);
  return 0.25 * s;
}

/** Letters fading in (and/or out) one after another ("letters"): the opacity of each character of the title (line
 * breaks included, at 1) at clip time `local`, or null when no letter is fading. Same times as the export: each letter
 * takes 30% of the time, starting evenly in reading order so the last one finishes at the end. */
export function letterFades(c: Clip, local: number): number[] | null {
  const text = c.text?.content ?? "", fi = c.fade_in ?? 0, fo = c.fade_out ?? 0;
  const goingIn = fi > 0 && c.in_style === "letters" && local < fi;
  const goingOut = fo > 0 && c.out_style === "letters" && local > c.duration - fo;
  if (!goingIn && !goingOut) return null;
  const n = [...text].filter(ch => ch !== "\n").length;
  const u = (j: number, start: number, dur: number) => clamp01((local - start - (n > 1 ? (dur - 0.3 * dur) * j / (n - 1) : 0)) / (0.3 * dur));
  let j = 0;
  return [...text].map(ch => {
    if (ch === "\n") return 1;
    let o = 1;
    if (fi > 0 && c.in_style === "letters") o *= u(j, 0, fi);
    if (fo > 0 && c.out_style === "letters") o *= 1 - u(j, c.duration - fo, fo);
    j++;
    return o;
  });
}

/** Where one line of a title sits in its box, in px from the box's top-left: its letters' left and right edges and its
 * middle height (null for an empty line). */
export type LineBox = { left: number; right: number; mid: number } | null;

/** The mask that fades a title letter by letter as the export does (renderer._letters): one band per line, from half-way
 * to the line above down to half-way to the line below. Across a band, letter j of the line fades at (j + 0.5) / n of
 * the way across the line's letters (an even spread), and past the first or last letter the box follows that letter.
 * `fades` are letterFades' (one per character, line breaks included); `height` is the box's. Fading the box this way
 * fades the box with the letters over it. */
export function letterMask(content: string, fades: number[], lines: LineBox[], height: number): Record<string, string> {
  const texts = content.split("\n"), mids = lines.map(l => l?.mid ?? null);
  const images: string[] = [], sizes: string[] = [], places: string[] = [];
  let at = 0, top = 0;
  texts.forEach((text, i) => {
    const chars = [...text], box = lines[i], ours = fades.slice(at, at + chars.length);
    at += chars.length + 1;
    if (!box || !chars.length) return;
    const next = mids.slice(i + 1).find(m => m !== null);
    const bottom = next == null ? height : (box.mid + next) / 2;
    const wide = Math.max(1, box.right - box.left);
    const stops = ours.map((o, j) => `rgba(0,0,0,${o.toFixed(3)}) ${(box.left + ((j + 0.5) / chars.length) * wide).toFixed(1)}px`);
    images.push(`linear-gradient(to right, ${stops.join(", ")})`);
    sizes.push(`100% ${Math.max(0, bottom - top).toFixed(1)}px`);
    places.push(`0 ${top.toFixed(1)}px`);
    top = bottom;
  });
  if (!images.length) return {};
  const img = images.join(", "), size = sizes.join(", "), pos = places.join(", "), rep = images.map(() => "no-repeat").join(", ");
  return { maskImage: img, WebkitMaskImage: img, maskSize: size, WebkitMaskSize: size, maskPosition: pos, WebkitMaskPosition: pos, maskRepeat: rep, WebkitMaskRepeat: rep };
}

/** A rising title's box cut into tiles as the export cuts its layer (renderer.rise_tiles): per line, a band from half-way
 * to the line above to half-way to the line below (the first from the top, the last to the bottom); across it, one tile
 * per word, cut half-way through the space after each word, the first reaching the left edge and the last the right.
 * A line with no words is one still tile (word -1). `lines` gives each line's words (left and right edges, in reading
 * order across the title) and middle height, in px from the box's top-left. */
export function riseTiles(lines: { words: { left: number; right: number }[]; mid: number }[], width: number, height: number):
  { x: number; y: number; w: number; h: number; word: number }[] {
  const out: { x: number; y: number; w: number; h: number; word: number }[] = [];
  let n = 0;
  lines.forEach((line, i) => {
    const top = i === 0 ? 0 : (lines[i - 1].mid + line.mid) / 2;
    const bottom = i === lines.length - 1 ? height : (line.mid + lines[i + 1].mid) / 2;
    if (bottom <= top) { n += line.words.length; return; }
    if (!line.words.length) { out.push({ x: 0, y: top, w: width, h: bottom - top, word: -1 }); return; }
    const edges = [0, ...line.words.slice(0, -1).map((wd, j) => (wd.right + line.words[j + 1].left) / 2), width];
    line.words.forEach((_, j) => { if (edges[j + 1] > edges[j]) out.push({ x: edges[j], y: top, w: edges[j + 1] - edges[j], h: bottom - top, word: n + j }); });
    n += line.words.length;
  });
  return out;
}

/** 0..1 opacity/gain multiplier of a clip's fades at time t. */
export function fadeFactor(c: Clip, t: number): number {
  const fi = c.fade_in ?? 0, fo = c.fade_out ?? 0;
  let k = 1;
  if (fi > 0) k = Math.min(k, (t - c.start) / fi);
  if (fo > 0) k = Math.min(k, (c.start + c.duration - t) / fo);
  return Math.max(0, Math.min(1, k));
}

export const duplicateClip = (tl: Timeline, id: string): Timeline => {
  const f = findClip(tl, id);
  if (!f) return tl;
  const { group: _g, ...clip } = f.clip;   // a copy is a title of its own, not one of the original's template layers
  return addClip(tl, f.track.id, { ...clip, start: f.clip.start + f.clip.duration });
};

export const setClip = (tl: Timeline, id: string, patch: Partial<Pick<Clip, "volume" | "muted" | "enhance" | "duck" | "duck_depth" | "duck_sense" | "speed" | "fade_in" | "fade_out" | "in_style" | "out_style" | "wipe_color">>): Timeline => {
  const f = findClip(tl, id);
  if (!f || f.track.locked) return tl;
  if (patch.speed !== undefined) { // keep source span constant: duration scales inversely
    const sp = Math.min(4, Math.max(0.25, patch.speed));
    const span = f.clip.duration * f.clip.speed;
    const nd = span / sp;
    if (f.track.kind === "audio" && overlaps(f.track, f.clip.start, nd, id)) return tl;
    return mapClip(tl, id, c => fit({ ...c, speed: sp, duration: nd, keys: c.keys?.map(k => ({ ...k, t: k.t * (nd / c.duration) })), vol_keys: c.vol_keys?.map(k => ({ ...k, t: k.t * (nd / c.duration) })) }));
  }
  return mapClip(tl, id, c => {
    const n = { ...c, ...patch };
    // a fade edit wins: shrink the other fade if the pair no longer fits
    if (patch.fade_in !== undefined) n.fade_out = Math.min(n.fade_out ?? 0, Math.max(0, n.duration - patch.fade_in));
    if (patch.fade_out !== undefined) n.fade_in = Math.min(n.fade_in ?? 0, Math.max(0, n.duration - patch.fade_out));
    return fit(n);
  });
};

export const addTrack = (tl: Timeline, kind: Track["kind"]): Timeline => {
  const k = tl.tracks.filter(t => t.kind === kind).length + 1;
  return { ...tl, tracks: [...tl.tracks, { id: `${{ video: "V", audio: "A", text: "T" }[kind]}${k}`, kind, clips: [] }] };
};

/** Add a title at `start` on the first text track (creating one if needed). */
export function addText(tl: Timeline, start: number): { tl: Timeline; id: string } {
  const withTrack = tl.tracks.some(t => t.kind === "text") ? tl : addTrack(tl, "text");
  const tr = withTrack.tracks.find(t => t.kind === "text")!;
  const next = addClip(withTrack, tr.id, { asset_id: "", start, duration: 3, in_point: 0, speed: 1, volume: 1, muted: false,
    text: { content: "Title", size: 72, color: "#ffffff", position: "bottom", box: true } });
  const added = next.tracks.find(t => t.id === tr.id)!.clips.find(c => !tr.clips.some(o => o.id === c.id))!;
  return { tl: next, id: added.id };
}

export const setText = (tl: Timeline, id: string, patch: Partial<TextSpec>): Timeline => findClip(tl, id)?.track.locked ? tl : mapClip(tl, id, c => (c.text ? { ...c, text: { ...c.text, ...patch } } : c));

/** All text clips visible at t, in track order (later tracks draw on top). */
export const activeTexts = (tl: Timeline, t: number) =>
  tl.tracks.filter(tr => tr.kind === "text" && !tr.hidden).flatMap(tr => tr.clips).filter(c => t >= c.start - EPS && t < c.start + c.duration - EPS);

/** Every video/image clip visible at t, bottom to top (track order, then start time: the exporter's stacking). */
export function activeVideoClips(tl: Timeline, t: number): Clip[] {
  const out: Clip[] = [];
  for (const tr of tl.tracks) {
    if (tr.kind !== "video" || tr.hidden) continue;
    out.push(...[...tr.clips].sort((a, b) => a.start - b.start).filter(c => t >= c.start - EPS && t < c.start + c.duration - EPS));
  }
  return out;
}

export const PREVIEW_MAX_LAYERS = 4;

/** Whether a clip, at time t, hides everything beneath it in the export: fully opaque (no fade, no opacity key), not
 * chroma-keyed, and filling the frame (no move, shrink, quarter-turn or crop). The exporter pads every clip to the full
 * frame in opaque black, so letterboxed ("fit") clips still cover. Anything unsure counts as not covering. */
export function coversFrame(c: Clip, t: number): boolean {
  const fx = { ...DEFAULT_FX, ...c.fx }, k = evalKeys(c, t - c.start);
  const m = clipMotion(c, t);
  return !clipWipe(c, t) && m.opacity >= 0.999 && Math.abs(m.dx) < 1e-3 && Math.abs(m.dy) < 1e-3 && m.scale >= 0.999 && k.opacity >= 0.999 && !fx.key_color && k.scale >= 0.999 && Math.abs(k.x) < 1e-3 && Math.abs(k.y) < 1e-3 &&
    (fx.rotate === 0 || fx.rotate === 180) && fx.crop_x <= 1e-3 && fx.crop_y <= 1e-3 && fx.crop_w >= 0.999 && fx.crop_h >= 0.999;
}

/** The video layers the preview draws at t, bottom to top: from the top down to (and including) the first clip that
 * covers the frame, at most PREVIEW_MAX_LAYERS (the browser decodes each one live). */
export function previewLayers(tl: Timeline, t: number, max = PREVIEW_MAX_LAYERS): Clip[] {
  const all = activeVideoClips(tl, t), out: Clip[] = [];
  for (let i = all.length - 1; i >= 0 && out.length < max; i--) {
    out.unshift(all[i]);
    if (coversFrame(all[i], t)) break;
  }
  return out;
}

/** Topmost video/image clip at time t (later tracks draw above earlier ones, as in the renderer). */
export function activeVideoClip(tl: Timeline, t: number) {
  for (let i = tl.tracks.length - 1; i >= 0; i--) {
    const tr = tl.tracks[i];
    if (tr.kind !== "video" || tr.hidden) continue;
    // later-starting clip is drawn on top (same rule as the exporter)
    const c = [...tr.clips].sort((a, b) => a.start - b.start).filter(c => t >= c.start - EPS && t < c.start + c.duration - EPS).pop();
    if (c) return c;
  }
  return null;
}

/** How far the preview lowers a ducked clip while something else is audible: a fixed stand-in for the exporter's
 * compressor (ratio 6), which lowers it by about this much under ordinary speech. */
export const PREVIEW_DUCK_GAIN = 0.35;
/** How far a ducked clip dips: light (about half as far, a third kept un-ducked), full (the usual), deep (twice as far). */
export type DuckDepth = "light" | "full" | "deep";
/** How quiet a voice still makes it dip: high (even a soft voice), usual, low (only a loud voice). Export only. */
export type DuckSense = "high" | "usual" | "low";
/** The preview's stand-in level for each depth, built from PREVIEW_DUCK_GAIN the way the export builds each depth. */
export function previewDuckGain(depth: DuckDepth = "full"): number {
  return depth === "light" ? 1 / 3 + (2 / 3) * PREVIEW_DUCK_GAIN : depth === "deep" ? PREVIEW_DUCK_GAIN ** 2 : PREVIEW_DUCK_GAIN;
}

/** What the preview mixes at t: the clip playing on every visible audio track (bottom to top), each with whether it is
 * ducked right now. A ducked clip dips while another audio clip, or a video clip with sound, is audible: as in the
 * export, where everything not ducked drives the ducking. `hasAudio` tells whether a video asset has a sound track. */
export function previewAudio(tl: Timeline, t: number, hasAudio: (assetId: string) => boolean): { trackId: string; clip: Clip; ducked: boolean }[] {
  const at = (c: Clip) => t >= c.start - EPS && t < c.start + c.duration - EPS;
  const playing = tl.tracks.filter(tr => tr.kind === "audio" && !tr.hidden)
    .map(tr => ({ trackId: tr.id, clip: tr.clips.find(at) })).filter((x): x is { trackId: string; clip: Clip } => !!x.clip);
  const audible = (c: Clip) => !c.muted && c.volume > 0;
  const voice = playing.some(x => !x.clip.duck && audible(x.clip)) || activeVideoClips(tl, t).some(c => audible(c) && hasAudio(c.asset_id));
  return playing.map(x => ({ ...x, ducked: !!x.clip.duck && voice }));
}

/** Topmost audio-track clip at t. */
export function activeAudioClip(tl: Timeline, t: number) {
  for (let i = tl.tracks.length - 1; i >= 0; i--) {
    const tr = tl.tracks[i];
    if (tr.kind !== "audio" || tr.hidden) continue;
    const c = tr.clips.find(c => t >= c.start - EPS && t < c.start + c.duration - EPS);
    if (c) return c;
  }
  return null;
}

// ---------------- effects & keyframes ----------------
const sameFx = (a: Fx) => (Object.keys(DEFAULT_FX) as (keyof Fx)[]).every(k => a[k] === DEFAULT_FX[k]);
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

export function setFx(tl: Timeline, id: string, patch: Partial<Fx>): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "video") return tl;
  const next: Fx = { ...DEFAULT_FX, ...f.clip.fx, ...patch };
  next.crop_x = clamp(next.crop_x, 0, 0.9); next.crop_y = clamp(next.crop_y, 0, 0.9);
  next.crop_w = clamp(next.crop_w, 0.1, 1 - next.crop_x); next.crop_h = clamp(next.crop_h, 0.1, 1 - next.crop_y);
  return mapClip(tl, id, c => ({ ...c, fx: sameFx(next) ? undefined : next }));
}

/** Crop as insets from each edge (0..0.8), the form the UI edits. */
export const setCrop = (tl: Timeline, id: string, ins: { left: number; top: number; right: number; bottom: number }) =>
  setFx(tl, id, { crop_x: ins.left, crop_y: ins.top, crop_w: 1 - ins.left - ins.right, crop_h: 1 - ins.top - ins.bottom });

export const cropInsets = (fx?: Fx) => { const f = { ...DEFAULT_FX, ...fx }; return { left: f.crop_x, top: f.crop_y, right: 1 - f.crop_x - f.crop_w, bottom: 1 - f.crop_y - f.crop_h }; };

const KEYDEF = { opacity: 1, scale: 1, x: 0, y: 0 };
/** Smoothstep: 0→0, 1→1, slow at both ends (the "Ease" curve between keyframes). */
export const easeInOut = (u: number) => u * u * (3 - 2 * u);
const look = (k: Keyframe) => ({ opacity: k.opacity, scale: k.scale, x: k.x, y: k.y });
/** The keyframes' values at clip-local time: each move is linear, or eased when the keyframe it starts from has `ease`
 * (same maths as the exporter; ends are held). */
export function evalKeys(c: Clip, tl: number): Omit<Keyframe, "t" | "ease"> {
  const ks = c.keys ?? [];
  if (!ks.length) return { ...KEYDEF };
  if (tl <= ks[0].t) return look(ks[0]);
  for (let i = 0; i < ks.length - 1; i++) {
    const a = ks[i], b = ks[i + 1];
    if (tl < b.t) { const lin = (tl - a.t) / (b.t - a.t), u = curveAt(shapeOf(a), lin); const L = (p: number, q: number) => p + (q - p) * u; return { opacity: Math.max(0, Math.min(1, L(a.opacity, b.opacity))), scale: L(a.scale, b.scale), x: L(a.x, b.x), y: L(a.y, b.y) }; }
  }
  return look(ks[ks.length - 1]);
}

/** Capture the current animated values as a keyframe at clip-local time `tl` (replaces one within 50 ms). */
export function addKeyframe(tl: Timeline, id: string, local: number): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "video") return tl;
  const t = clamp(local, 0, f.clip.duration);
  const vals = evalKeys(f.clip, t);
  const keys = (f.clip.keys ?? []).filter(k => Math.abs(k.t - t) > 0.05);
  if ((f.clip.keys ?? []).length === 0 && t > 0.05) keys.push({ t: 0, ...vals }); // anchor so the animation starts from the current look
  keys.push({ t, ...vals });
  return mapClip(tl, id, c => fit({ ...c, keys: keys.sort((a, b) => a.t - b.t).slice(0, 50) }));
}

/** Add a volume point at clip-local time `local` holding the volume the envelope has there (or `gain` if given); replaces one within 50 ms. */
/** Lower (or raise) a clip's sound between two timeline times: points at the level it had, `ramp` seconds before
 * `from` and after `to`, and at `gain` from `from` to `to` (clipped to the clip). Points already inside that stretch
 * are replaced; the rest of the envelope stays as it was. Unchanged when the stretch misses the clip. */
export function dipVolume(tl: Timeline, id: string, from: number, to: number, gain: number, ramp = 0.3): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.clip.text) return tl;
  const d = f.clip.duration, a = clamp(Math.min(from, to) - f.clip.start, 0, d), b = clamp(Math.max(from, to) - f.clip.start, 0, d);
  if (b - a < 0.05) return tl;
  const cur = f.clip.vol_keys ?? [], g = clamp(gain, 0, 4);
  const a0 = Math.max(0, a - ramp), b1 = Math.min(d, b + ramp);
  const keep = cur.filter(k => k.t < a0 - 1e-6 || k.t > b1 + 1e-6);
  const pts: VolKey[] = [];
  if (a0 < a - 1e-6) pts.push({ t: a0, gain: evalVol(cur, a0) });
  if (a0 > 1e-6 && !keep.some(k => k.t < a0)) pts.push({ t: 0, gain: evalVol(cur, 0) });   // the level before the dip stays as it was
  pts.push({ t: a, gain: g }, { t: b, gain: g });
  if (b1 > b + 1e-6) pts.push({ t: b1, gain: evalVol(cur, b1) });
  if (b1 < d - 1e-6 && !keep.some(k => k.t > b1)) pts.push({ t: d, gain: evalVol(cur, d) });
  return mapClip(tl, id, c => fit({ ...c, vol_keys: [...keep, ...pts].sort((x, y) => x.t - y.t).slice(0, 50) }));
}

/** dipVolume on several clips (titles, locked tracks and clips the stretch misses are skipped); `count` says how many changed. */
export function dipVolumeMany(tl: Timeline, ids: string[], from: number, to: number, gain: number, ramp = 0.3): { tl: Timeline; count: number } {
  let out = tl, count = 0;
  for (const id of ids) { const next = dipVolume(out, id, from, to, gain, ramp); if (next !== out) { out = next; count++; } }
  return { tl: out, count };
}

export function addVolKey(tl: Timeline, id: string, local: number, gain?: number): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.clip.text) return tl;
  const t = clamp(local, 0, f.clip.duration);
  const cur = f.clip.vol_keys ?? [];
  const g = gain ?? evalVol(cur, t);
  const keys = cur.filter(k => Math.abs(k.t - t) > 0.05);
  if (cur.length === 0 && t > 0.05) keys.push({ t: 0, gain: evalVol(cur, 0) }); // anchor: the level before this point stays as it was (full) even when the new point has its own level
  keys.push({ t, gain: g });
  return mapClip(tl, id, c => fit({ ...c, vol_keys: keys.sort((a, b) => a.t - b.t).slice(0, 50) }));
}

export function updateVolKey(tl: Timeline, id: string, index: number, patch: Partial<VolKey>): Timeline {
  const f = findClip(tl, id);
  const ks = f?.clip.vol_keys;
  if (!f || f.track.locked || !ks?.[index]) return tl;
  const lo = index > 0 ? ks[index - 1].t + 0.01 : 0, hi = index < ks.length - 1 ? ks[index + 1].t - 0.01 : f.clip.duration;
  const k = { t: clamp(patch.t ?? ks[index].t, lo, Math.max(lo, hi)), gain: clamp(patch.gain ?? ks[index].gain, 0, 4) };
  return mapClip(tl, id, c => ({ ...c, vol_keys: ks.map((x, i) => (i === index ? k : x)) }));
}

export function deleteVolKey(tl: Timeline, id: string, index: number): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked) return tl;
  const rest = (f.clip.vol_keys ?? []).filter((_, i) => i !== index);
  return mapClip(tl, id, c => ({ ...c, vol_keys: rest.length > 1 ? rest : undefined })); // a single point is just a constant: drop it
}

/** Several volume points at once (the clip panel's ticked ones): delete them all; a single point left over goes too. */
export function deleteVolKeys(tl: Timeline, id: string, indexes: number[]): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || !indexes.length) return tl;
  const drop = new Set(indexes);
  const rest = (f.clip.vol_keys ?? []).filter((_, i) => !drop.has(i));
  return mapClip(tl, id, c => ({ ...c, vol_keys: rest.length > 1 ? rest : undefined }));
}

/** Several volume points to one level (0–400%), or each changed by `by` (e.g. -0.1 for 10 points quieter). */
export function setVolKeysGain(tl: Timeline, id: string, indexes: number[], to: { gain?: number; by?: number }): Timeline {
  const f = findClip(tl, id);
  const ks = f?.clip.vol_keys;
  if (!f || f.track.locked || !ks || !indexes.length) return tl;
  const pick = new Set(indexes);
  const next = ks.map((k, i) => !pick.has(i) ? k : { ...k, gain: clamp(Math.round((to.gain ?? k.gain + (to.by ?? 0)) * 100) / 100, 0, 4) });
  return mapClip(tl, id, c => ({ ...c, vol_keys: next }));
}

/** Moves several volume points earlier (by < 0) or later together. The move is cut short so they stay inside the
 * clip and keep their order with the points that weren't picked (0.01 s apart). Returns the timeline and how far they moved. */
export function shiftVolKeys(tl: Timeline, id: string, indexes: number[], by: number): { tl: Timeline; moved: number } {
  const f = findClip(tl, id);
  const ks = f?.clip.vol_keys;
  if (!f || f.track.locked || !ks || !indexes.length || !by) return { tl, moved: 0 };
  const pick = new Set(indexes.filter(i => i >= 0 && i < ks.length));
  let lo = -Infinity, hi = Infinity;
  ks.forEach((k, i) => {
    if (!pick.has(i)) return;
    let p = i - 1; while (p >= 0 && pick.has(p)) p--;
    let n = i + 1; while (n < ks.length && pick.has(n)) n++;
    lo = Math.max(lo, (p >= 0 ? ks[p].t + 0.01 : 0) - k.t);
    hi = Math.min(hi, (n < ks.length ? ks[n].t - 0.01 : f.clip.duration) - k.t);
  });
  const moved = Math.round(clamp(by, Math.min(0, lo), Math.max(0, hi)) * 1000) / 1000;
  if (!moved) return { tl, moved: 0 };
  return { tl: mapClip(tl, id, c => ({ ...c, vol_keys: ks.map((k, i) => pick.has(i) ? { ...k, t: Math.round((k.t + moved) * 1000) / 1000 } : k) })), moved };
}

export function updateKeyframe(tl: Timeline, id: string, index: number, patch: Partial<Keyframe>): Timeline {
  const f = findClip(tl, id);
  const ks = f?.clip.keys;
  if (!f || f.track.locked || !ks?.[index]) return tl;
  const lo = index > 0 ? ks[index - 1].t + 0.01 : 0, hi = index < ks.length - 1 ? ks[index + 1].t - 0.01 : f.clip.duration;
  const k = { ...ks[index], ...patch };
  k.t = clamp(k.t, lo, Math.max(lo, hi)); k.opacity = clamp(k.opacity, 0, 1); k.scale = clamp(k.scale, 0.05, 5);
  k.x = clamp(k.x, -2, 2); k.y = clamp(k.y, -2, 2);
  return mapClip(tl, id, c => ({ ...c, keys: ks.map((x, i) => (i === index ? k : x)) }));
}

export const deleteKeyframe = (tl: Timeline, id: string, index: number): Timeline => {
  const f = findClip(tl, id);
  if (!f || f.track.locked) return tl;
  return mapClip(tl, id, c => ({ ...c, keys: (c.keys ?? []).filter((_, i) => i !== index) }));
};

export type Preset = "zoom-in" | "zoom-out" | "slide-in-left" | "clear";
export function applyPreset(tl: Timeline, id: string, p: Preset): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "video") return tl;
  const d = f.clip.duration, k = (t: number, o: Partial<Keyframe>): Keyframe => ({ t, ...KEYDEF, ...o });
  const keys: Keyframe[] = p === "zoom-in" ? [k(0, {}), k(d, { scale: 1.25 })]
    : p === "zoom-out" ? [k(0, { scale: 1.25 }), k(d, {})]
    : p === "slide-in-left" ? [k(0, { x: -1, ease: true }), k(Math.min(1, d / 2), {})] : []; // a slide that glides to a stop
  return mapClip(tl, id, c => ({ ...c, keys }));
}

/** Reverse is memory-bound in FFmpeg: refuse long clips (same limit the server enforces). */
export function toggleReverse(tl: Timeline, id: string): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind === "text") return tl;
  if (!f.clip.reverse && f.clip.duration * f.clip.speed > MAX_REVERSE_SECONDS + 1e-6) return tl;
  return mapClip(tl, id, c => ({ ...c, reverse: !c.reverse, freeze: false }));
}

/** Insert a held frame at `t`: splits the clip there, pushes everything after it later by `hold` seconds. */
export function freezeAt(tl: Timeline, id: string, t: number, hold = 2): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "video") return tl;
  const c = f.clip;
  if (t <= c.start + MIN_CLIP || t >= c.start + c.duration - MIN_CLIP) return tl;
  const srcTime = c.in_point + (t - c.start) * c.speed;
  const split = splitAt(tl, id, t);
  const moved: Timeline = { ...split, tracks: split.tracks.map(tr => tr.id !== f.track.id ? tr : { ...tr,
    clips: tr.clips.map(x => (x.start >= t - EPS ? { ...x, start: x.start + hold } : x)) }) };
  return addClip(moved, f.track.id, { ...c, start: t, duration: hold, in_point: srcTime, speed: 1, freeze: true, reverse: false,
    fade_in: 0, fade_out: 0, keys: [], muted: true });
}

/** CSS approximation of a clip's effects/keyframes for the live preview (export is authoritative). */
export function previewStyle(c: Clip, localT: number, canvasH: number): { opacity: number; transform: string; filter: string; clipPath: string } {
  const k = evalKeys(c, localT), fx = { ...DEFAULT_FX, ...c.fx };
  const cx = fx.crop_x + fx.crop_w / 2, cy = fx.crop_y + fx.crop_h / 2, refit = Math.min(1 / fx.crop_w, 1 / fx.crop_h);
  const turned = fx.rotate === 90 || fx.rotate === 270;
  const parts = [`translate(${k.x * 100}%, ${k.y * 100}%)`, `scale(${k.scale})`,
    `rotate(${fx.rotate}deg)`, turned ? "scale(0.5625)" : "", `scale(${fx.flip_h ? -1 : 1}, ${fx.flip_v ? -1 : 1})`,
    `scale(${refit})`, `translate(${(0.5 - cx) * 100}%, ${(0.5 - cy) * 100}%)`].filter(Boolean);
  return {
    opacity: k.opacity,
    transform: parts.join(" "),
    filter: `brightness(${1 + fx.brightness}) contrast(${fx.contrast}) saturate(${fx.saturation}) blur(${(fx.blur / canvasH) * 100}cqh)`,
    clipPath: `inset(${fx.crop_y * 100}% ${(1 - fx.crop_x - fx.crop_w) * 100}% ${(1 - fx.crop_y - fx.crop_h) * 100}% ${fx.crop_x * 100}%)`,
  };
}

export const fmt = (s: number) => {
  const m = Math.floor(s / 60), sec = s - m * 60;
  return `${m}:${sec.toFixed(2).padStart(5, "0")}`;
};

/** Undo/redo stack. */
export type History<T> = { past: T[]; present: T; future: T[] };
export const hist = <T,>(present: T): History<T> => ({ past: [], present, future: [] });
export const commit = <T,>(h: History<T>, next: T): History<T> =>
  next === h.present ? h : { past: [...h.past.slice(-99), h.present], present: next, future: [] };
export const undo = <T,>(h: History<T>): History<T> =>
  h.past.length ? { past: h.past.slice(0, -1), present: h.past[h.past.length - 1], future: [h.present, ...h.future] } : h;
export const redo = <T,>(h: History<T>): History<T> =>
  h.future.length ? { past: [...h.past, h.present], present: h.future[0], future: h.future.slice(1) } : h;


// ---- clipboard and keyboard navigation ----
export type ClipboardItem = { kind: Track["kind"]; clip: Clip };

/** A deep copy of a clip (and the kind of track it came from) to paste later. */
export function copyClip(tl: Timeline, id: string | null): ClipboardItem | null {
  const f = findClip(tl, id);
  return f ? { kind: f.track.kind, clip: JSON.parse(JSON.stringify(f.clip)) } : null;
}

/** Paste at time `at` on `preferTrackId` if it is the same kind and unlocked, otherwise the first unlocked track of that kind. Returns the new clip's id. */
export function pasteClip(tl: Timeline, item: ClipboardItem, at: number, preferTrackId?: string | null): { tl: Timeline; id: string } | null {
  const ok = (t: Track) => t.kind === item.kind && !t.locked;
  const track = tl.tracks.find(t => t.id === preferTrackId && ok(t)) ?? tl.tracks.find(ok);
  if (!track) return null;
  const before = new Set(tl.tracks.flatMap(t => t.clips.map(c => c.id)));
  const { id: _old, group: _g, ...rest } = JSON.parse(JSON.stringify(item.clip)) as Clip;
  const next = addClip(tl, track.id, { ...rest, start: at });
  const added = next.tracks.flatMap(t => t.clips).find(c => !before.has(c.id));
  return added ? { tl: next, id: added.id } : null;
}

/** Playhead after an arrow key: one frame (or `big` seconds), kept inside 0..total. */
export function stepTime(t: number, dir: -1 | 1, fps: number, big: boolean, total: number): number {
  const frame = 1 / Math.max(1, fps);
  const next = big ? t + dir * 1 : (Math.round(t / frame) + dir) * frame; // snap to the frame grid so repeated steps do not drift
  return Math.max(0, Math.min(total, Math.round(next * 1e6) / 1e6));
}

/** Trim the start or end of a clip to the playhead; does nothing unless the playhead is inside the clip. */
export function trimToPlayhead(tl: Timeline, id: string, t: number, edge: "start" | "end"): Timeline {
  const f = findClip(tl, id);
  if (!f || t <= f.clip.start + MIN_CLIP || t >= f.clip.start + f.clip.duration - MIN_CLIP) return tl;
  return edge === "start" ? trimLeft(tl, id, t) : trimRight(tl, id, t);
}


/** Set "fit the whole picture" or "fill the frame" on every unlocked video-track clip (e.g. after switching to a vertical canvas). */
export function setFitAll(tl: Timeline, fit: "contain" | "cover"): Timeline {
  let out = tl;
  for (const tr of tl.tracks) {
    if (tr.kind !== "video" || tr.locked) continue;
    for (const c of tr.clips) if (!c.text) out = setFx(out, c.id, { fit });
  }
  return out;
}


/** Copy one title's look (font and style, size, colour, position, box, outline, shadow, nudge, spoken-word highlight colour) onto every title on the
 * same track; the words and their timings stay as they are (a title without timings gets the colour but shows no highlight). */
export function restyleTrack(tl: Timeline, id: string): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "text" || !f.clip.text) return tl;
  const { size, color, position, box, outline, outline_color, shadow, shadow_color, shadow_blur, shadow_dir, shadow_opacity, shadow_angle, offset_y, offset_x, highlight, font, bold, italic, line_spacing, extrude, extrude_color, extrude_dir, extrude_shade, glow, glow_color, glow_outer, gradient,
    letter_spacing, align, box_color, box_opacity, box_pad } = f.clip.text;
  const look = { size, color, position, box, outline, outline_color, shadow, shadow_color: shadow_color ?? "#000000", shadow_blur: shadow_blur ?? 0, shadow_dir: shadow_dir ?? "down-right", shadow_opacity: shadow_opacity ?? 0.75, shadow_angle: shadow_angle ?? null, offset_y, offset_x: offset_x ?? 0, highlight: highlight ?? "", font: font ?? "", bold: !!bold, italic: !!italic,
    line_spacing: line_spacing ?? 0, extrude: extrude ?? 0, extrude_color, extrude_dir, extrude_shade: extrude_shade ?? 0, glow: glow ?? 0, glow_color, glow_outer: glow_outer ?? "", gradient: gradient ?? [],
    letter_spacing: letter_spacing ?? 0, align: align ?? "center", box_color: box_color ?? "#000000", box_opacity: box_opacity ?? 0.55, box_pad: box_pad ?? null };
  return { ...tl, tracks: tl.tracks.map(t => (t.id !== f.track.id ? t : { ...t, clips: t.clips.map(c => (c.text ? { ...c, text: { ...c.text, ...look } } : c)) })) };
}


// ---- multi-select ----
/** Toggle `id` in a selection list (Shift/Ctrl+click). The list keeps click order; the first entry is the "primary" clip shown in the panel. */
/** The title a clip is grouped under: a template layer's `group` is its title's id; a group made by hand marks it
 * with a leading "+" (restyling a title replaces only its template layers, never what was grouped by hand). */
export const groupHead = (c: Pick<Clip, "group">): string => (c.group ?? "").replace(/^\+/, "");

/** A title and the titles grouped under it (a template's layers, or ones grouped by hand), the title first: what a
 * click on any of them selects. Locked tracks are left out; a clip in no group is on its own. */
export function groupOf(tl: Timeline, id: string): string[] {
  const f = findClip(tl, id);
  if (!f) return [];
  const head = groupHead(f.clip) && findClip(tl, groupHead(f.clip)) ? groupHead(f.clip) : id;
  const open = tl.tracks.filter(t => !t.locked);
  const members = open.flatMap(t => t.clips.filter(c => c.id !== head && groupHead(c) === head).map(c => c.id));
  if (!members.length) return [id];
  const lead = open.some(t => t.clips.some(c => c.id === head)) ? [head] : [];
  const ids = [...lead, ...members];
  return ids.includes(id) ? ids : [id];
}

/** Group the selected clips (titles, video, audio or pictures, with any group they are already in) under one clip, so a
 * click on any of them picks up them all; null with fewer than two clips on unlocked tracks. The lead is a clip in no
 * group of its own (a template's title keeps its layers as they are), else the first. */
export function groupClips(tl: Timeline, ids: string[]): { tl: Timeline; ids: string[] } | null {
  const open = (id: string) => { const f = findClip(tl, id); return !!f && !f.track.locked; };
  const all = [...new Set(ids.filter(open).flatMap(id => groupOf(tl, id)).filter(open))];
  if (all.length < 2) return null;
  const head = all.find(id => !findClip(tl, id)!.clip.group) ?? all[0];
  const set = new Set(all);
  const next: Timeline = { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => !set.has(c.id) ? c
    : c.id === head ? (c.group ? { ...c, group: "" } : c)
    : c.group === head ? c : { ...c, group: "+" + head }) })) };
  return { tl: next, ids: [head, ...all.filter(x => x !== head)] };
}

/** Break up the groups the given clips are in (template layers too): each becomes a clip of its own. */
export function ungroup(tl: Timeline, ids: string[]): { tl: Timeline; count: number } {
  const all = new Set(ids.flatMap(id => groupOf(tl, id)));
  if (all.size < 2) return { tl, count: 0 };
  return { tl: { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => all.has(c.id) && c.group ? { ...c, group: "" } : c) })) }, count: all.size };
}

export function toggleSel(sel: string[], id: string): string[] { return sel.includes(id) ? sel.filter(x => x !== id) : [...sel, id]; }

/** Every unlocked clip on the timeline (Ctrl+A). */
export function allClipIds(tl: Timeline): string[] { return tl.tracks.filter(t => !t.locked).flatMap(t => t.clips.map(c => c.id)); }

/**
 * Move several clips by the same amount of time, each staying on its own track. The shift is limited so nothing goes before 0
 * or past the maximum; if any clip is on a locked track, or an audio clip would land on one that is not moving, nothing moves.
 */
export function moveClips(tl: Timeline, ids: string[], delta: number): Timeline {
  const set = new Set(ids);
  const picked = tl.tracks.flatMap(t => t.clips.filter(c => set.has(c.id)).map(c => ({ c, t })));
  if (!picked.length || picked.some(p => p.t.locked)) return tl;
  const lo = Math.min(...picked.map(p => p.c.start)), hi = Math.max(...picked.map(p => p.c.start + p.c.duration));
  delta = Math.max(-lo, Math.min(delta, MAX_SECONDS - hi));
  if (Math.abs(delta) < 1e-9) return tl;
  const tracks = tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => (set.has(c.id) ? { ...c, start: Math.round((c.start + delta) * 1000) / 1000 } : c)) }));
  for (const t of tracks) {
    if (t.kind !== "audio") continue;
    const cs = [...t.clips].sort((a, b) => a.start - b.start);
    for (let i = 1; i < cs.length; i++) if (cs[i].start < cs[i - 1].start + cs[i - 1].duration - EPS) return tl;
  }
  return { ...tl, tracks };
}

/** Delete several clips at once (clips on locked tracks stay). */
export function deleteClips(tl: Timeline, ids: string[]): Timeline {
  const set = new Set(ids);
  return { ...tl, tracks: tl.tracks.map(t => (t.locked ? t : { ...t, clips: t.clips.filter(c => !set.has(c.id)) })) };
}


// ---- marked range (In/Out) ----
/** Normalise two marks: both set and at least 0.05 s apart, in order; otherwise null. */
export function markRange(a: number | null, b: number | null): [number, number] | null {
  if (a === null || b === null) return null;
  const lo = Math.min(a, b), hi = Math.max(a, b);
  return hi - lo >= 0.05 ? [lo, hi] : null;
}

/**
 * Remove everything between a and b on every unlocked track and close the gap: clips are split at both marks, the pieces inside
 * are dropped, and everything after moves earlier by the length of the range. Locked tracks are left exactly as they are.
 */
export function cutRange(tl: Timeline, a: number, b: number): Timeline {
  if (!(b - a >= 0.05)) return tl;
  const gap = b - a;
  let cur = tl;
  for (const at of [a, b]) {
    for (let guard = 0; guard < 500; guard++) {
      const hit = cur.tracks.filter(t => !t.locked).flatMap(t => t.clips).find(c => c.start < at - 0.01 && c.start + c.duration > at + 0.01);
      if (!hit) break;
      const next = splitAt(cur, hit.id, at);
      if (next === cur) break;
      cur = next;
    }
  }
  return { ...cur, tracks: cur.tracks.map(t => (t.locked ? t : { ...t, clips: t.clips
    .filter(c => !(c.start >= a - 0.01 && c.start + c.duration <= b + 0.01))
    .map(c => (c.start >= b - 0.01 ? { ...c, start: Math.max(0, Math.round((c.start - gap) * 1000) / 1000) } : c)) })) };
}

/**
 * Like cutRanges, but the same moments are cut from every unlocked track, so other tracks (the camera picture, music, titles)
 * stay in sync with the edited clip. Source ranges are turned into timeline ranges through the clip (its start, in point and
 * speed), clipped to the clip, then cut latest first so earlier positions don't move. Nothing happens if the clip's own
 * track is locked or the clip is reversed, frozen or a title.
 */
export function cutRangesEverywhere(tl: Timeline, id: string, ranges: [number, number][]): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.clip.reverse || f.clip.freeze || f.clip.text) return tl;
  const c = f.clip, sp = c.speed || 1, end = c.start + c.duration;
  const toTl = (src: number) => c.start + (src - c.in_point) / sp;
  const spans = ranges.map(([a, b]) => [Math.max(c.start, toTl(a)), Math.min(end, toTl(b))] as [number, number])
    .filter(([a, b]) => b - a > EPS).sort((x, y) => x[0] - y[0]);
  const merged: [number, number][] = [];
  for (const r of spans) { const last = merged[merged.length - 1]; if (last && r[0] <= last[1] + EPS) last[1] = Math.max(last[1], r[1]); else merged.push([...r]); }
  return merged.reverse().reduce((cur, [a, b]) => cutRange(cur, a, b), tl);
}

/** Shuttle speed after pressing J (dir -1) or L (dir +1): starts at 1x, each further press in the same direction doubles up to 8x. */
export function shuttleRate(rate: number, playing: boolean, dir: 1 | -1): number {
  if (!playing || Math.sign(rate) !== dir) return dir;
  return Math.max(-8, Math.min(8, rate * 2));
}


// ---- speed ramp ----
export const RAMP_STEPS = 10;

/**
 * Ramp a clip's speed from its current speed to `to` by cutting it into RAMP_STEPS pieces of equal source length, each a little
 * faster (or slower) than the last, so the motion eases in or out. Every piece is an ordinary clip (preview, trim, render and
 * captions all keep working). `curve` "smooth" eases in and out instead of changing speed at a constant rate; more `steps` look smoother. The timeline length changes, so later clips on the same track move to follow. One undo step.
 */
/** How a speed ramp spreads its change: evenly, eased in and out, mostly late ("in": holds, then changes) or mostly early ("out"). */
export type RampCurve = "linear" | "smooth" | "in" | "out";
/** Ramps a clip's speed to `to` in `steps` pieces. Later clips on its track move to follow; with `others`, so do later
 *  clips on the other unlocked tracks (refused when that would push one into a clip that runs across the ramp's end). */
export function rampSpeed(tl: Timeline, id: string, to: number, steps = RAMP_STEPS, curve: RampCurve = "linear", others = false): Timeline {
  const f = findClip(tl, id);
  if (!f || f.track.locked || f.clip.text || f.clip.reverse || f.clip.freeze) return tl;
  if (!Number.isInteger(steps) || steps < 2 || steps > 40 || !Number.isFinite(to)) return tl;   // 0 or NaN steps would make one piece at a wild speed
  const c = f.clip, s0 = c.speed || 1, s1 = Math.min(4, Math.max(0.25, to));
  if (Math.abs(s1 - s0) < 0.01 || c.duration < steps * MIN_CLIP * 2) return tl;
  const trackIds = (x: Timeline) => x.tracks.find(t => t.id === f.track.id)!.clips.map(k => k.id);
  let cur = tl; const pieces = [id];
  for (let k = 1; k < steps; k++) {
    const before = new Set(trackIds(cur));
    const next = splitAt(cur, pieces[pieces.length - 1], c.start + (k * c.duration) / steps);
    if (next === cur) return tl;
    const added = trackIds(next).find(x => !before.has(x));
    if (!added) return tl;
    cur = next; pieces.push(added);
  }
  const r3 = (x: number) => Math.round(x * 1000) / 1000;
  const spec = new Map<string, { speed: number; start: number; duration: number }>();
  let at = c.start;
  pieces.forEach((pid, i) => {
    const p = findClip(cur, pid)!.clip;
    const f0 = (i + 0.5) / steps, frac = curveAt(curve, f0);   // the keyframe curves: smooth eases in and out, in changes late, out early
    const v = Math.min(4, Math.max(0.25, Math.round((s0 + (s1 - s0) * frac) * 10000) / 10000));
    const nd = r3((p.duration * (p.speed || 1)) / v);
    spec.set(pid, { speed: v, start: r3(at), duration: nd });
    at += nd;
  });
  const delta = at - (c.start + c.duration), end = c.start + c.duration;
  if (at > MAX_SECONDS) return tl;
  const follows = (t: Track) => others && t.id !== f.track.id && !t.locked;
  for (const t of cur.tracks.filter(follows)) {
    const later = t.clips.filter(k => k.start >= end - 0.01);
    if (!later.length || delta >= 0) continue;
    const first = Math.min(...later.map(k => k.start)) + delta;
    // a clip that runs across the ramp's end (or ends where the moved clips would now start) would be overlapped
    if (first < -0.001 || t.clips.some(k => k.start < end - 0.01 && k.start + k.duration > first + 0.001)) return tl;
  }
  return { ...cur, tracks: cur.tracks.map(t => (follows(t) ? { ...t, clips: t.clips.map(k => (k.start >= end - 0.01 ? { ...k, start: Math.max(0, r3(k.start + delta)) } : k)) }
    : t.id !== f.track.id ? t : { ...t, clips: t.clips.map(k => {
    const sp = spec.get(k.id);
    if (sp) {
      const q = k.duration ? sp.duration / k.duration : 1;
      return fit({ ...k, ...sp, keys: k.keys?.map(x => ({ ...x, t: x.t * q })), vol_keys: k.vol_keys?.map(x => ({ ...x, t: x.t * q })) });
    }
    return k.start >= c.start + c.duration - 0.01 ? { ...k, start: Math.max(0, r3(k.start + delta)) } : k;
  }) })) };
}


/** The In/Out marks stored in a saved document (anything invalid becomes "not set"). */
export function marksFromDoc(doc: unknown): { a: number | null; b: number | null } {
  const d = (doc ?? {}) as { mark_in?: unknown; mark_out?: unknown };
  const ok = (v: unknown) => (typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 3600 ? v : null);
  return { a: ok(d.mark_in), b: ok(d.mark_out) };
}


// ---- group copy / paste / duplicate ----
export type GroupClipboard = { items: { trackId: string; kind: Track["kind"]; clip: Clip }[]; origin: number };

/** A deep copy of several clips with their tracks and where the group starts; null when none of the ids exist. */
export function copyGroup(tl: Timeline, ids: string[]): GroupClipboard | null {
  const items = ids.map(id => findClip(tl, id)).filter((f): f is NonNullable<typeof f> => !!f)
    .map(f => ({ trackId: f.track.id, kind: f.track.kind, clip: JSON.parse(JSON.stringify(f.clip)) as Clip }));
  if (!items.length) return null;
  return { items, origin: Math.min(...items.map(i => i.clip.start)) };
}

/**
 * Paste a group so its first clip lands at `at` and every other clip keeps its distance from it. Each clip goes back on its own
 * track (or the first unlocked track of the same kind). If any clip cannot be placed exactly (a locked or missing track, or an
 * audio clip that would land on another), nothing is pasted.
 */
export function pasteGroup(tl: Timeline, g: GroupClipboard, at: number): { tl: Timeline; ids: string[] } | null {
  let cur = tl; const ids: string[] = [];
  const fresh = new Map<string, string>();   // old id -> new id, so pasted template layers follow their pasted title
  const placed: { clip: string; group: string }[] = [];
  for (const it of [...g.items].sort((a, b) => a.clip.start - b.clip.start)) {
    const ok = (t: Track) => t.kind === it.kind && !t.locked;
    const track = cur.tracks.find(t => t.id === it.trackId && ok(t)) ?? cur.tracks.find(ok);
    if (!track) return null;
    const want = Math.max(0, Math.round((at + it.clip.start - g.origin) * 1000) / 1000);
    const before = new Set(cur.tracks.flatMap(t => t.clips.map(c => c.id)));
    const { id: old, group, ...rest } = JSON.parse(JSON.stringify(it.clip)) as Clip;
    const next = addClip(cur, track.id, { ...rest, start: want });
    const added = next.tracks.flatMap(t => t.clips).find(c => !before.has(c.id));
    if (!added || Math.abs(added.start - want) > 0.0015) return null; // an audio clip got pushed: the group would no longer line up
    cur = next; ids.push(added.id); fresh.set(old, added.id);
    if (group) placed.push({ clip: added.id, group });
  }
  // a layer whose title was pasted with it belongs to the pasted title (a group made by hand stays so); one pasted
  // without its title stands alone
  const regroup = new Map(placed.filter(p => fresh.has(groupHead(p))).map(p => [p.clip, (p.group.startsWith("+") ? "+" : "") + fresh.get(groupHead(p))!]));
  if (regroup.size) cur = { ...cur, tracks: cur.tracks.map(t => ({ ...t, clips: t.clips.map(c => regroup.has(c.id) ? { ...c, group: regroup.get(c.id) } : c) })) };
  return { tl: cur, ids };
}

/** Duplicate a group right after its own end. */
export function duplicateGroup(tl: Timeline, ids: string[]): { tl: Timeline; ids: string[] } | null {
  const g = copyGroup(tl, ids);
  if (!g) return null;
  return pasteGroup(tl, g, Math.max(...g.items.map(i => i.clip.start + i.clip.duration)));
}


/**
 * Split several clips at time `t` (those that span it and sit on unlocked tracks); returns the new timeline and how many were split.
 * Pass `null` for ids to split every clip on every unlocked track (an "all tracks" cut).
 */
export function splitGroup(tl: Timeline, ids: string[] | null, t: number): { tl: Timeline; count: number } {
  const want = ids ? new Set(ids) : null;
  const targets = tl.tracks.filter(x => !x.locked).flatMap(x => x.clips)
    .filter(c => (!want || want.has(c.id)) && t > c.start + MIN_CLIP && t < c.start + c.duration - MIN_CLIP).map(c => c.id);
  let cur = tl, count = 0;
  for (const id of targets) { const next = splitAt(cur, id, t); if (next !== cur) { cur = next; count++; } }
  return { tl: cur, count };
}


// ---- settings for a whole selection ----
type ClipPatch = Parameters<typeof setClip>[2];

/** Apply the same clip settings (volume, mute, speed, fades, enhance, duck) to several clips. Titles are skipped; a speed change that would overlap on an audio track is skipped for that clip. */
export function setClips(tl: Timeline, ids: string[], patch: ClipPatch): Timeline {
  let out = tl;
  for (const id of ids) { const f = findClip(out, id); if (f && !f.clip.text) out = setClip(out, id, patch); }
  return out;
}

/** Apply the same picture settings (setFx patch) to every selected video clip. */
export function setFxClips(tl: Timeline, ids: string[], patch: Partial<Fx>): Timeline {
  let out = tl;
  for (const id of ids) out = setFx(out, id, patch);
  return out;
}

/** Give every other selected video clip the same picture settings as clip `fromId` (brightness, fit, crop, green screen...). */
export function copyFxToClips(tl: Timeline, fromId: string, ids: string[]): Timeline {
  const src = findClip(tl, fromId);
  if (!src) return tl;
  const fx: Fx = { ...DEFAULT_FX, ...src.clip.fx };
  let out = tl;
  for (const id of ids) if (id !== fromId) out = setFx(out, id, fx);
  return out;
}


/** Rubber-band selection: every clip on the listed (unlocked) tracks that overlaps the time span [t0, t1]; ordered by start time. */
export function boxSelect(tl: Timeline, t0: number, t1: number, trackIds: string[]): string[] {
  const lo = Math.min(t0, t1), hi = Math.max(t0, t1), want = new Set(trackIds);
  return tl.tracks.filter(x => want.has(x.id) && !x.locked).flatMap(x => x.clips)
    .filter(c => c.start < hi && c.start + c.duration > lo).sort((a, b) => a.start - b.start).map(c => c.id);
}


/**
 * Where to scroll the timeline so the playhead stays in view. `x` is the playhead's distance from the left of the scrollable
 * content (label column included), `labelW` the sticky label column. Returns the new scrollLeft, or null if the playhead is
 * already visible. When it leaves the view the timeline "turns the page": the playhead lands 15% in from the left of the clip area.
 */
/** Centred follow: the scroll position that keeps the playhead (content x) in the middle of the visible lanes, or null
 * when it is already there (within a pixel) or the timeline cannot scroll that far (start and end stay put). */
export function centreScroll(scrollLeft: number, viewW: number, labelW: number, x: number, maxScroll = Infinity): number | null {
  const target = Math.min(maxScroll, Math.max(0, x - labelW - (viewW - labelW) / 2));
  return Math.abs(target - scrollLeft) < 1 ? null : target;
}

export function followScroll(scrollLeft: number, viewW: number, labelW: number, x: number, maxScroll = Infinity): number | null {
  const left = scrollLeft + labelW, right = scrollLeft + viewW - 24;
  if (x >= left && x <= right) return null;
  const target = Math.min(maxScroll, Math.max(0, x - labelW - (viewW - labelW) * 0.15));
  return Math.abs(target - scrollLeft) < 1 ? null : target;
}


// ---- markers: labelled points to jump back to (saved with the project, undoable, ignored by exports) ----
export const MAX_MARKERS = 200;
const MARKER_NEAR = 0.05; // seconds: a second marker this close to an existing one counts as the same spot

/** Markers in time order. */
export const sortedMarkers = (tl: Timeline): Marker[] => [...(tl.markers ?? [])].sort((a, b) => a.t - b.t);

/** The marker at (within a hair of) time `t`, if any. */
export const markerAt = (tl: Timeline, t: number): Marker | undefined => (tl.markers ?? []).find(m => Math.abs(m.t - t) <= MARKER_NEAR);

/** Add a marker at `t`, or remove the one already there (the M key toggles). Capped at MAX_MARKERS. */
export function toggleMarker(tl: Timeline, t: number): Timeline {
  const at = markerAt(tl, t);
  if (at) return { ...tl, markers: (tl.markers ?? []).filter(m => m !== at) };
  if ((tl.markers ?? []).length >= MAX_MARKERS) return tl;
  const when = Math.max(0, Math.min(3600, Math.round(t * 1000) / 1000));
  return { ...tl, markers: sortedMarkers({ ...tl, markers: [...(tl.markers ?? []), { t: when, label: "" }] }) };
}

/** Rename the marker at index `i` of the sorted list (labels are trimmed and capped at 60 characters). */
export function labelMarker(tl: Timeline, i: number, label: string): Timeline {
  const list = sortedMarkers(tl);
  if (i < 0 || i >= list.length) return tl;
  list[i] = { ...list[i], label: label.slice(0, 60) };
  return { ...tl, markers: list };
}

export function colorMarker(tl: Timeline, i: number, color: string): Timeline {
  const list = sortedMarkers(tl);
  if (i < 0 || i >= list.length || !/^#[0-9a-fA-F]{6}$/.test(color)) return tl;
  list[i] = { ...list[i], color };
  return { ...tl, markers: list };
}

/** Move the marker at index `i` of the sorted list to time `t` (0–3600 s, to the millisecond). Refused (same timeline)
 * when another marker already sits there. The list stays in time order, so the marker's index can change. */
export function moveMarker(tl: Timeline, i: number, t: number): Timeline {
  const list = sortedMarkers(tl);
  if (i < 0 || i >= list.length || !Number.isFinite(t)) return tl;
  const when = Math.max(0, Math.min(3600, Math.round(t * 1000) / 1000));
  if (when === list[i].t) return tl;
  if (list.some((m, j) => j !== i && Math.abs(m.t - when) <= MARKER_NEAR)) return tl;
  list[i] = { ...list[i], t: when };
  return { ...tl, markers: sortedMarkers({ ...tl, markers: list }) };
}

/** Remove every marker, or (with a range) only those from `a` to `b` inclusive. Returns the timeline and how many went. */
export function clearMarkers(tl: Timeline, range?: [number, number]): { tl: Timeline; removed: number } {
  const all = tl.markers ?? [];
  const keep = range ? all.filter(m => m.t < Math.min(...range) - 1e-6 || m.t > Math.max(...range) + 1e-6) : [];
  const removed = all.length - keep.length;
  return removed ? { tl: { ...tl, markers: keep }, removed } : { tl, removed: 0 };
}

/** Shift every marker at or after `from` by `by` seconds (after inserting or cutting footage). An earlier shift stops
 * short of the last marker before `from` (and of 0); a later one stops at 3600 s. Returns the timeline, how far they
 * went and how many moved. */
export function shiftMarkersFrom(tl: Timeline, from: number, by: number): { tl: Timeline; moved: number; count: number } {
  const list = sortedMarkers(tl);
  const after = list.filter(m => m.t >= from - MARKER_NEAR), before = list.filter(m => m.t < from - MARKER_NEAR);
  if (!after.length || !by) return { tl, moved: 0, count: 0 };
  const floor = before.length ? before[before.length - 1].t + MARKER_NEAR + 0.001 : 0;
  const lo = floor - after[0].t, hi = 3600 - after[after.length - 1].t;
  const moved = Math.round(Math.max(Math.min(0, lo), Math.min(Math.max(0, hi), by)) * 1000) / 1000;
  if (!moved) return { tl, moved: 0, count: 0 };
  const shifted = after.map(m => ({ ...m, t: Math.round((m.t + moved) * 1000) / 1000 }));
  return { tl: { ...tl, markers: [...before, ...shifted] }, moved, count: after.length };
}

/** Add a marker at the start of every clip on track `trackId` (skipping spots that already have one), labelled by
 * `label(clip)` (cut to 60 characters). Capped at MAX_MARKERS. Returns the timeline and how many were added. */
export function markersFromClips(tl: Timeline, trackId: string, label: (c: Clip) => string = () => ""): { tl: Timeline; added: number } {
  const tr = tl.tracks.find(x => x.id === trackId);
  if (!tr) return { tl, added: 0 };
  let list = [...(tl.markers ?? [])], added = 0;
  for (const c of [...tr.clips].sort((a, b) => a.start - b.start)) {
    if (list.length >= MAX_MARKERS) break;
    const t = Math.max(0, Math.min(3600, Math.round(c.start * 1000) / 1000));
    if (list.some(m => Math.abs(m.t - t) <= MARKER_NEAR)) continue;
    list = [...list, { t, label: label(c).trim().slice(0, 60) }]; added++;
  }
  return added ? { tl: { ...tl, markers: sortedMarkers({ ...tl, markers: list }) }, added } : { tl, added: 0 };
}

export function removeMarker(tl: Timeline, i: number): Timeline {
  const list = sortedMarkers(tl);
  if (i < 0 || i >= list.length) return tl;
  list.splice(i, 1);
  return { ...tl, markers: list };
}

/** Time of the next (dir 1) or previous (dir -1) marker from `t`, or null if there is none that way. */
export function jumpMarker(tl: Timeline, t: number, dir: 1 | -1): number | null {
  const list = sortedMarkers(tl).map(m => m.t);
  const hit = dir === 1 ? list.find(x => x > t + MARKER_NEAR) : [...list].reverse().find(x => x < t - MARKER_NEAR);
  return hit ?? null;
}

/** The section of the timeline the playhead is in: from the marker at or before `t` (or the start) to the next marker
 * after it (or `end`). A playhead sitting on a marker starts that marker's section. Null when there is nothing to mark
 * (no length). */
export function sectionAt(tl: Timeline, t: number, end: number): [number, number] | null {
  const list = sortedMarkers(tl).map(m => m.t).filter(x => x > 1e-6 && x < end - 1e-6);
  const a = [...list].reverse().find(x => x <= t + MARKER_NEAR) ?? 0;
  const b = list.find(x => x > a + 1e-6 && x > t + MARKER_NEAR) ?? end;
  return b - a > 0.01 ? [a, b] : null;
}

/** The ids (from `ids`) of clips on audio tracks: the ones ducking applies to. */
export const audioClipIds = (tl: Timeline, ids: string[]): string[] => ids.filter(i => findClip(tl, i)?.track.kind === "audio");

/** Height (0 = bottom, 1 = top) at which the timeline draws a gain: a decibel scale from -30 dB (and silence) at the bottom to +12 dB (gain 4) at the top; 0 dB sits at about 0.71. */
export function gainHeight(gain: number): number {
  if (!(gain > 0)) return 0;
  const db = 20 * Math.log10(gain);
  return Math.max(0, Math.min(1, (db + 30) / 42));
}

/** SVG polyline points for a clip's volume points, drawn across `width` x `height` pixels (ends held flat, like the exporter). Null when the clip has none. */
export function volEnvelopePoints(keys: VolKey[] | undefined, duration: number, width: number, height: number): string | null {
  if (!keys?.length || duration <= 0) return null;
  const ks = normVol(keys, duration)!;
  const pts: [number, number][] = [[0, evalVol(ks, 0)], ...ks.map(k => [k.t, k.gain] as [number, number]), [duration, evalVol(ks, duration)]];
  const f = (n: number) => Math.round(n * 10) / 10;
  return pts.map(([t, g]) => `${f((t / duration) * width)},${f((1 - gainHeight(g)) * height)}`).join(" ");
}

/** The gain for a height on the timeline drawing (inverse of gainHeight). The very bottom is silence; within 0.75 dB of normal level it snaps to exactly 1. */
export function heightGain(h: number): number {
  if (!(h > 0.05)) return 0; // the bottom 5% is silence, so it is easy to hit
  if (h >= 0.995) return 4; // the top is the maximum (gain 4 is +12.04 dB, just above the scale)
  const db = h * 42 - 30;
  if (Math.abs(db) < 0.75) return 1;
  return Math.min(4, Math.round(10 ** (db / 20) * 1000) / 1000);
}

/** Percent and dB text for a gain, as shown while dragging a volume point. */
export function gainLabel(gain: number): string {
  if (gain <= 0) return "0% (silent)";
  const db = 20 * Math.log10(gain);
  return `${Math.round(gain * 100)}% (${db >= 0 ? "+" : ""}${db.toFixed(1)} dB)`;
}

/** Pixels per frame to scroll the timeline while a drag is held near its edge: 0 in the middle, rising to `max` at (or past) the left/right edge within `zone` pixels. Negative scrolls left. */
export function edgeSpeed(x: number, left: number, right: number, zone = 48, max = 24): number {
  if (right - left < zone * 2) zone = Math.max(1, (right - left) / 2);
  if (x < left + zone) return -Math.ceil(max * Math.min(1, (left + zone - x) / zone));
  if (x > right - zone) return Math.ceil(max * Math.min(1, (x - (right - zone)) / zone));
  return 0;
}

/** How far to scroll the timeline this frame while a drag is held near an edge: [across, down]. Across uses the left/right
 * edges (the track labels are not part of the scroll area); down uses the top (below the time ruler) and bottom edges, in a
 * smaller zone and more slowly, as tracks are short. Only drags that can change track or box-select pass `vertical`. */
export function edgeStep(x: number, y: number, box: { left: number; right: number; top: number; bottom: number }, labelW: number, rulerH: number, vertical: boolean): [number, number] {
  return [edgeSpeed(x, box.left + labelW, box.right), vertical ? edgeSpeed(y, box.top + rulerH, box.bottom, 32, 12) : 0];
}

/** The track a media file dropped on `overTrackId` goes to: that track if it takes this kind of file and is unlocked, otherwise the
 * first unlocked track that does (sound files go on audio tracks; videos and images on video tracks). Null when there is none. */
export function dropTrack(tl: Timeline, mediaType: string, overTrackId: string | null): string | null {
  const kind = mediaType === "audio" ? "audio" : "video";
  const ok = (t: Track) => t.kind === kind && !t.locked;
  return (tl.tracks.find(t => t.id === overTrackId && ok(t)) ?? tl.tracks.find(ok))?.id ?? null;
}

/** Put media files on the timeline one after another from `at` (each on the track `dropTrack` picks), as one change.
 * A project with no track of that kind at all gets one (a voiceover in a video-only project gets an audio track).
 * Files whose tracks are all locked are left out and named in `skipped`. Returns the new timeline and the new clips' ids. */
export function placeMedia(tl: Timeline, files: { id: string; media_type: string; duration?: number; name?: string }[], at: number, overTrackId: string | null):
  { tl: Timeline; ids: string[]; skipped: string[] } {
  let cur = tl, t = Math.max(0, at); const ids: string[] = [], skipped: string[] = [];
  for (const f of files) {
    const kind = f.media_type === "audio" ? "audio" : "video";
    if (!cur.tracks.some(x => x.kind === kind)) cur = addTrack(cur, kind);
    const trackId = dropTrack(cur, f.media_type, overTrackId);
    if (!trackId) { skipped.push(f.name ?? f.id); continue; }
    const before = new Set(cur.tracks.flatMap(x => x.clips.map(c => c.id)));
    const dur = f.media_type === "image" ? 5 : f.duration && f.duration > 0 ? f.duration : 5;
    cur = addClip(cur, trackId, { asset_id: f.id, start: t, duration: dur, in_point: 0, speed: 1, volume: 1, muted: false });
    const added = cur.tracks.flatMap(x => x.clips).find(c => !before.has(c.id));
    if (added) { ids.push(added.id); t = added.start + added.duration; }
  }
  return { tl: cur, ids, skipped };
}

/** Silences found in a clip's source (seconds of source), as the clip plays them: each clipped to the part the clip uses,
 * with where it starts on the timeline and how long it lasts there (speed applied). Tiny slivers are dropped. */
/** Shorten silences so `leave` seconds of each pause (as played, so speed applies) stay in, split evenly before and after
 * the cut. Pauses no longer than `leave` are dropped. Ranges are seconds of source. */
export function leavePause(ranges: [number, number][], leave: number, speed = 1): [number, number][] {
  const half = Math.max(0, leave) * (speed || 1) / 2;
  return ranges.map(([a, b]) => [a + half, b - half] as [number, number]).filter(([a, b]) => b - a > 0.05);
}

/** As `leavePause`, with each pause's own amount to leave (`leaves[i]`, or `leave` where that is undefined). */
export function leaveEach(ranges: [number, number][], leaves: (number | undefined)[], leave: number, speed = 1): [number, number][] {
  return ranges.flatMap((r, i) => leavePause([r], leaves[i] ?? leave, speed));
}

export function silencesInClip(found: [number, number][], c: Clip): { src: [number, number]; at: number; len: number }[] {
  const sp = c.speed || 1, w0 = c.in_point, w1 = c.in_point + c.duration * sp;
  return found.map(([a, b]) => [Math.max(a, w0), Math.min(b, w1)] as [number, number]).filter(([a, b]) => b - a > 0.05)
    .sort((x, y) => x[0] - y[0]).map(src => ({ src, at: c.start + (src[0] - w0) / sp, len: (src[1] - src[0]) / sp }));
}

/** The pattern for a find-and-replace in title text: plain text (not a regular expression), optionally case-sensitive
 * and whole words only. Null for an empty search. */
export function titleSearch(find: string, o: { matchCase?: boolean; wholeWord?: boolean } = {}): RegExp | null {
  if (!find) return null;
  const esc = find.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(o.wholeWord ? `(?<![\\p{L}\\p{N}_])${esc}(?![\\p{L}\\p{N}_])` : esc, o.matchCase ? "gu" : "giu");
}

/** How many times `find` occurs in the titles (text clips) of unlocked tracks, and in how many titles. */
export function countInTitles(tl: Timeline, find: string, o: { matchCase?: boolean; wholeWord?: boolean } = {}): { hits: number; titles: number } {
  const re = titleSearch(find, o);
  let hits = 0, titles = 0;
  if (re) for (const tr of tl.tracks) if (!tr.locked) for (const c of tr.clips) {
    const n = c.text ? (c.text.content.match(re) ?? []).length : 0;
    if (n) { hits += n; titles++; }
  }
  return { hits, titles };
}

export type TextCase = "upper" | "lower" | "sentence" | "title";
const SMALL_WORDS = new Set(["a", "an", "the", "and", "but", "or", "nor", "of", "to", "in", "on", "at", "for", "by", "as", "vs", "via"]);

/** `s` in UPPERCASE, lowercase, Sentence case (the first letter of each sentence or line capitalised) or Title Case
 * (each word capitalised, short joining words lower case unless they start a line or sentence). Sentence and Title
 * case keep names with capitals inside ("DataYade", "YouTube") and 2–3 letter acronyms ("API", "TV"), unless the
 * whole text is in capitals (then there is no telling a name from shouting). */
export function changeCase(s: string, mode: TextCase): string {
  if (mode === "upper") return s.toUpperCase();
  if (mode === "lower") return s.toLowerCase();
  const shouting = s === s.toUpperCase();
  const keep = (w: string) => !shouting && (/^\p{L}+$/u.test(w) && w.length >= 2 && w.length <= 3 && w === w.toUpperCase() || /\p{Ll}/u.test(w) && /\p{Lu}/u.test(w.slice(1)));
  const WORD = /[\p{L}\p{N}][\p{L}\p{N}'’]*/gu;
  const cap = (w: string) => w.charAt(0).toUpperCase() + w.slice(1);
  if (mode === "sentence") return s.replace(WORD, w => keep(w) ? w : w.toLowerCase())
    .replace(/(^|[.!?]\s+|\n\s*)(\p{L})/gu, (_m, pre: string, ch: string) => pre + ch.toUpperCase()).replace(/\bi\b/g, "I");
  let start = true;
  return s.replace(/[\p{L}\p{N}][\p{L}\p{N}'’]*|[.!?:\n]/gu, w => {
    if (/^[.!?:\n]$/.test(w)) { start = true; return w; }
    const low = w.toLowerCase();
    const out = keep(w) ? w : start || !SMALL_WORDS.has(low) ? cap(low) : low;
    start = false; return out;
  });
}

/** Comfortable subtitle reading speed, in characters per second (common broadcast guidance for adult viewers). */
export const READ_CPS = 17;
const readChars = (text: string) => text.replace(/\s+/g, " ").trim().length;

/** Characters per second a viewer needs to read `text` in `duration` seconds (spaces count, runs of them as one). */
export const readingSpeed = (text: string, duration: number) => duration > 0 ? readChars(text) / duration : Infinity;

/** The shortest comfortable on-screen time for `text`, in seconds (at least 1 s, rounded up to a tenth). */
export const readableDuration = (text: string, cps = READ_CPS) => Math.max(1, Math.ceil((readChars(text) / cps) * 10) / 10);

/** Lengthen a title so it can be read at `cps`, without running into the next clip on its track.
 * `changed` is false when it was already long enough or there is no room; `short` is true when the room ran out first. */
export function makeReadable(tl: Timeline, id: string, cps = READ_CPS): { tl: Timeline; changed: boolean; short: boolean; duration: number } {
  const f = findClip(tl, id);
  if (!f?.clip.text || f.track.locked) return { tl, changed: false, short: false, duration: f?.clip.duration ?? 0 };
  const c = f.clip, need = readableDuration(f.clip.text.content, cps);
  if (c.duration >= need - EPS) return { tl, changed: false, short: false, duration: c.duration };
  const next = Math.min(MAX_SECONDS, ...f.track.clips.filter(o => o.id !== id && o.start >= c.start + c.duration - EPS).map(o => o.start));
  const nd = Math.min(need, next - c.start);
  if (nd <= c.duration + EPS) return { tl, changed: false, short: true, duration: c.duration };
  const out = trimRight(tl, id, c.start + nd);
  return { tl: out, changed: out !== tl, short: nd < need - EPS, duration: findClip(out, id)!.clip.duration };
}

/** Where to break a long title in two: at a line break or sentence end near the middle if there is one, else after a
 * comma, semicolon or colon, else at the space nearest the middle. Null when there is no space to break at. */
export function splitTitleText(text: string): [string, string] | null {
  const t = text.trim(), mid = t.length / 2;
  const best = (re: RegExp, reach: number) => {
    let pick = -1;
    for (const m of t.matchAll(re)) { const at = m.index! + m[0].length; if (at > 0 && at < t.length && Math.abs(at - mid) <= reach && (pick < 0 || Math.abs(at - mid) < Math.abs(pick - mid))) pick = at; }
    return pick;
  };
  const at = [best(/\n/g, t.length * 0.3), best(/[.!?…]["”’)]?\s/g, t.length * 0.25), best(/[,;:–—]\s/g, t.length * 0.2), best(/\s/g, t.length)].find(i => i > 0);
  if (!at) return null;
  const a = t.slice(0, at).trim(), b = t.slice(at).trim();
  return a && b ? [a, b] : null;
}

/** Split a title in two at `splitTitleText`'s break, sharing its time between the halves by their length. */
export function splitTitle(tl: Timeline, id: string): { tl: Timeline; ids: [string, string] } | null {
  const f = findClip(tl, id);
  if (!f?.clip.text || f.track.locked) return null;
  const parts = splitTitleText(f.clip.text.content);
  if (!parts) return null;
  const c = f.clip, share = parts[0].length / (parts[0].length + parts[1].length);
  const at = Math.round((c.start + c.duration * share) * 100) / 100;
  const cut = splitAt(tl, id, Math.min(c.start + c.duration - MIN_CLIP - EPS, Math.max(c.start + MIN_CLIP + EPS, at)));
  if (cut === tl) return null;
  const right = findClip(cut, id)!.track.clips.find(x => x.id !== id && !f.track.clips.some(o => o.id === x.id))!;
  const out = setText(setText(cut, id, { content: parts[0] }), right.id, { content: parts[1] });
  return { tl: out, ids: [id, right.id] };
}

/** The next title after `id` on the same track (the one starting soonest after it ends), if any. */
export function nextTitle(tl: Timeline, id: string): Clip | null {
  const f = findClip(tl, id);
  if (!f?.clip.text) return null;
  const end = f.clip.start + f.clip.duration - EPS;
  return [...f.track.clips].filter(c => c.id !== id && c.text && c.start >= end).sort((a, b) => a.start - b.start)[0] ?? null;
}

/** Join a title with the next title on its track: one title with both texts (a space between them, or the line break
 * the first ends with), the first's style, spanning from the first's start to the second's end. Null when there is
 * no next title or the track is locked. */
export function joinTitles(tl: Timeline, id: string): { tl: Timeline; joined: string } | null {
  const f = findClip(tl, id), nx = nextTitle(tl, id);
  if (!f?.clip.text || !nx?.text || f.track.locked) return null;
  const a = f.clip.text.content.replace(/[ \t]+$/, ""), b = nx.text.content.trim();
  const content = (a.endsWith("\n") ? a + b : `${a.trimEnd()} ${b}`).slice(0, 500);
  const duration = Math.min(MAX_SECONDS - f.clip.start, nx.start + nx.duration - f.clip.start);
  const out = mapClip(deleteClip(tl, nx.id), id, c => fit({ ...c, duration, fade_out: nx.fade_out, text: { ...c.text!, content } }));
  return { tl: out, joined: nx.id };
}

/** Titles (on unlocked tracks) that are too fast to read at `cps`. */
export const fastTitles = (tl: Timeline, cps = READ_CPS): string[] =>
  tl.tracks.filter(tr => !tr.locked).flatMap(tr => tr.clips).filter(c => c.text && readingSpeed(c.text.content, c.duration) > cps + EPS).map(c => c.id);

/** `makeReadable` for every too-fast title. Returns how many were lengthened and how many are still too fast
 * (no room before the next clip). */
export function makeAllReadable(tl: Timeline, cps = READ_CPS): { tl: Timeline; fixed: number; left: number } {
  let out = tl, fixed = 0;
  for (const id of fastTitles(tl, cps)) { const r = makeReadable(out, id, cps); if (r.changed) { out = r.tl; fixed++; } }
  return { tl: out, fixed, left: fastTitles(out, cps).length };
}

/** Tidy a title: trims each line, squeezes runs of spaces, drops spaces before , . ! ? ; : and adds one after a comma,
 * semicolon or ellipsis when a letter follows straight away (not after . ? ! or :, so "e.g." and web addresses survive), turns "..." into an ellipsis and straight quotes into curly ones, and keeps
 * at most one empty line in a row. */
export function tidyText(s: string): string {
  let t = s.replace(/\r\n?/g, "\n").replace(/[\t\u00a0 ]+/g, " ");
  t = t.split("\n").map(l => l.trim()).join("\n").replace(/\n{3,}/g, "\n\n").trim();
  const urls: string[] = [];   // web addresses are left exactly as they are
  t = t.replace(/\b(?:https?:\/\/|www\.)\S+/gi, u => `\u0000${urls.push(u) - 1}\u0000`);
  t = t.replace(/ +([,.!?;:…])/g, "$1")
    .replace(/\.{3}/g, "…")
    .replace(/([,;…])(\p{L})/gu, "$1 $2");
  t = t.replace(/(^|[\s(\[{—–-])"/g, "$1“").replace(/"/g, "”")
    .replace(/(^|[\s(\[{—–-])'/g, "$1‘").replace(/'/g, "’");
  return t.replace(/\u0000(\d+)\u0000/g, (_m, i: string) => urls[+i]);
}

/** Tidy the titles `ids` (locked tracks are left alone; a title that would become empty is kept). */
export function tidyTitles(tl: Timeline, ids: string[]): { tl: Timeline; titles: number } {
  const want = new Set(ids);
  let n = 0;
  const tracks = tl.tracks.map(tr => tr.locked ? tr : { ...tr, clips: tr.clips.map(c => {
    if (!want.has(c.id) || !c.text) return c;
    const content = tidyText(c.text.content);
    if (!content || content === c.text.content) return c;
    n++; return { ...c, text: { ...c.text, content } };
  }) });
  return n ? { tl: { ...tl, tracks }, titles: n } : { tl, titles: 0 };
}

/** Change the case of the titles `ids` (titles on locked tracks are left alone). Returns how many changed. */
export function caseTitles(tl: Timeline, ids: string[], mode: TextCase): { tl: Timeline; titles: number } {
  const want = new Set(ids);
  let n = 0;
  const tracks = tl.tracks.map(tr => tr.locked ? tr : { ...tr, clips: tr.clips.map(c => {
    if (!want.has(c.id) || !c.text) return c;
    const content = changeCase(c.text.content, mode);
    if (content === c.text.content) return c;
    n++; return { ...c, text: { ...c.text, content } };
  }) });
  return n ? { tl: { ...tl, tracks }, titles: n } : { tl, titles: 0 };
}

/** How many chapter markers have `find` in their label. */
export function countInMarkers(tl: Timeline, find: string, o: { matchCase?: boolean; wholeWord?: boolean } = {}): number {
  const re = titleSearch(find, o);
  return re ? (tl.markers ?? []).filter(m => m.label.search(re) >= 0).length : 0;
}

/** Replace `find` with `repl` in chapter marker labels (literal text). A marker the replacement would leave without a
 * label keeps its label. Returns the timeline and how many markers changed. */
export function replaceInMarkers(tl: Timeline, find: string, repl: string, o: { matchCase?: boolean; wholeWord?: boolean } = {}): { tl: Timeline; markers: number } {
  const re = titleSearch(find, o);
  if (!re || !tl.markers?.length) return { tl, markers: 0 };
  let n = 0;
  const markers = tl.markers.map(m => {
    const label = m.label.replace(re, () => repl);
    if (label === m.label || !label.trim()) return m;
    n++; return { ...m, label };
  });
  return n ? { tl: { ...tl, markers }, markers: n } : { tl, markers: 0 };
}

/** The titles (on unlocked tracks) containing `find`, in timeline order (start time, then track order). */
export function titleMatches(tl: Timeline, find: string, o: { matchCase?: boolean; wholeWord?: boolean } = {}): { id: string; start: number; track: string }[] {
  const re = titleSearch(find, o);
  if (!re) return [];
  const out: { id: string; start: number; track: string; order: number }[] = [];
  tl.tracks.forEach((tr, order) => { if (!tr.locked) for (const c of tr.clips) if (c.text && c.text.content.search(re) >= 0) out.push({ id: c.id, start: c.start, track: tr.id, order }); });
  return out.sort((a, b) => a.start - b.start || a.order - b.order).map(({ id, start, track }) => ({ id, start, track }));
}

/** The match after (dir 1) or before (dir -1) the title `current`, wrapping round; the first (or last) one when
 * `current` isn't a match. Null when nothing matches. */
export function stepMatch(list: { id: string }[], current: string | null, dir: 1 | -1): number | null {
  if (!list.length) return null;
  const i = list.findIndex(m => m.id === current);
  if (i < 0) return dir === 1 ? 0 : list.length - 1;
  return (i + dir + list.length) % list.length;
}

/** Replace every `find` with `repl` in the titles of unlocked tracks (or with `only`, in that one title) (text is kept literal: "$1" in `repl` is not special).
 * A title the replacement would leave empty keeps its text. Returns the timeline and how many titles changed. */
export function replaceInTitles(tl: Timeline, find: string, repl: string, o: { matchCase?: boolean; wholeWord?: boolean; only?: string } = {}): { tl: Timeline; titles: number } {
  const re = titleSearch(find, o);
  if (!re) return { tl, titles: 0 };
  let titles = 0;
  const tracks = tl.tracks.map(tr => tr.locked ? tr : { ...tr, clips: tr.clips.map(c => {
    if (!c.text || (o.only && c.id !== o.only)) return c;
    const next = c.text.content.replace(re, () => repl);
    if (next === c.text.content || !next.trim()) return c;
    titles++;
    return { ...c, text: { ...c.text, content: next } };
  }) });
  return titles ? { tl: { ...tl, tracks }, titles } : { tl, titles: 0 };
}

/** "1:05" or "1:02:05": the time format YouTube reads in a video description. */
export const chapterClock = (sec: number) => {
  const s = Math.floor(sec + 1e-6), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
};

/** The markers as a chapter list to paste into a video description, one "0:00 Label" line each, following the same rules
 * as the chapters written into exports: a "Start" chapter is added when the first marker is not at 0:00, markers past the
 * end are left out, and two markers less than a second apart count once. `problems` lists why YouTube would ignore it. */
export function chapterText(tl: Timeline, range: [number, number] | null = null): { text: string; problems: string[] } {
  // with an In/Out range: only its markers, timed from its start, as a range export writes its chapters
  const from = range ? range[0] : 0, end = range ? Math.min(range[1], totalDuration(tl)) - from : totalDuration(tl), pts: { t: number; label: string }[] = [];
  for (const m of sortedMarkers(tl)) {
    if (m.t < from - 1e-6 || m.t - from >= end - 0.05) continue;
    const t = Math.floor(m.t - from + 1e-6);                // whole seconds, as they are written
    if (pts.length && t - pts[pts.length - 1].t < 1) continue;
    pts.push({ t, label: m.label.trim() });
  }
  if (!pts.length) return { text: "", problems: [range ? "No markers inside the In/Out range" : "No markers inside the video"] };
  if (pts[0].t > 0) pts.unshift({ t: 0, label: "Start" });
  const text = pts.map((p, i) => `${chapterClock(p.t)} ${p.label || `Chapter ${i + 1}`}`).join("\n");
  const problems: string[] = [];
  if (pts.length < 3) problems.push("YouTube needs at least 3 chapters");
  const short = pts.filter((p, i) => (i + 1 < pts.length ? pts[i + 1].t : end) - p.t < 10).length;
  if (short) problems.push(`YouTube needs every chapter to be at least 10 s long (${short} ${short === 1 ? "is" : "are"} shorter)`);
  return { text, problems };
}

/** Read a pasted chapter list ("0:00 Intro", "[1:05] - Setup", "01:02:05 Q&A", "Outro 12:30"), one chapter per line.
 * Each line needs a m:ss or h:mm:ss time; the rest of the line (without dashes, bullets or brackets around it) is the label.
 * Lines without a time are counted in `skipped`. */
export function parseChapters(text: string): { points: { t: number; label: string }[]; skipped: number } {
  const points: { t: number; label: string }[] = []; let skipped = 0;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const m = /(?:^|[^\d:])((?:(\d{1,2}):)?(\d{1,2}):(\d{2}))(?![\d:])/.exec(` ${line}`);
    if (!m || +m[4] > 59 || (m[2] !== undefined && +m[3] > 59)) { skipped++; continue; }
    const t = (m[2] ? +m[2] * 3600 : 0) + +m[3] * 60 + +m[4];
    const label = ` ${line}`.replace(m[1], " ").replace(/[\[\]()]/g, " ").replace(/^[\s\-–—:|•*]+|[\s\-–—:|•*]+$/g, "").replace(/\s+/g, " ").slice(0, 60);
    points.push({ t, label });
  }
  return { points, skipped };
}

/** Turn chapters into markers in one change: a chapter at the same moment as an existing marker renames it, others add
 * a marker. Times past `end` (or the 1-hour limit) and anything over the marker cap are left out and counted. */
export function importChapters(tl: Timeline, points: { t: number; label: string }[], end: number):
  { tl: Timeline; added: number; renamed: number; ignored: number } {
  let list = [...(tl.markers ?? [])], added = 0, renamed = 0, ignored = 0;
  for (const p of points) {
    if (p.t > Math.min(end, 3600) + 1e-6) { ignored++; continue; }
    const i = list.findIndex(m => Math.abs(m.t - p.t) <= MARKER_NEAR);
    if (i >= 0) { if (p.label && list[i].label !== p.label) { list[i] = { ...list[i], label: p.label }; renamed++; } continue; }
    if (list.length >= MAX_MARKERS) { ignored++; continue; }
    list.push({ t: p.t, label: p.label }); added++;
  }
  list = [...list].sort((a, b) => a.t - b.t);
  return { tl: added || renamed ? { ...tl, markers: list } : tl, added, renamed, ignored };
}

/** Picture sizes the thumbnail maker offers ("" = the project's own shape, short side at most 720 px). The keys are the
 * server's render presets (apps/api/app/renderer.py PRESETS; a test checks they match). */
export const THUMB_SIZES: { key: string; label: string; w: number; h: number }[] = [
  { key: "", label: "Same shape as the project", w: 0, h: 0 },
  { key: "720p", label: "YouTube 1280×720", w: 1280, h: 720 },
  { key: "1080p", label: "Full HD 1920×1080", w: 1920, h: 1080 },
  { key: "vertical-1080", label: "Vertical 1080×1920 (Shorts, Reels)", w: 1080, h: 1920 },
  { key: "square-1080", label: "Square 1080×1080", w: 1080, h: 1080 },
  { key: "portrait-4x5", label: "Portrait 1080×1350", w: 1080, h: 1350 },
];
/** The size a thumbnail will come out at: the chosen preset, or the project's shape scaled so its short side is at most 720 (even numbers). */
export function thumbSize(key: string, projectW: number, projectH: number): { w: number; h: number } {
  const p = THUMB_SIZES.find(s => s.key === key && s.key);
  if (p) return { w: p.w, h: p.h };
  const k = Math.min(1, 720 / Math.min(projectW, projectH));
  return { w: Math.round(projectW * k / 2) * 2, h: Math.round(projectH * k / 2) * 2 };
}

// ---- intro and outro: the workspace's standard start and end, put on the timeline in one change ----
export type Bookend = { id: string; media_type: string; duration: number; filename?: string };

/** Everything moved later by `d` seconds: clips, markers and the in/out marks. */
export function shiftAll(tl: Timeline, d: number): Timeline {
  const mv = (v: number | null | undefined) => (v === null || v === undefined ? v : v + d);
  return { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => ({ ...c, start: c.start + d })) })),
    markers: tl.markers?.map(m => ({ ...m, t: m.t + d })), mark_in: mv(tl.mark_in), mark_out: mv(tl.mark_out) };
}

/** Put the intro before everything (all else moves later by its length) and the outro after the end. One already in
 * place (the same file at 0:00, or ending the timeline) is not added twice. Returns what was done, or why not. */
export function addBookends(tl: Timeline, intro: Bookend | null, outro: Bookend | null): { tl: Timeline; added: string[] } | { error: string } {
  if (!intro && !outro) return { error: "Choose an intro or outro for this workspace first." };
  if (tl.tracks.some(t => t.locked && t.clips.length)) return { error: "Unlock all tracks first: adding an intro moves every clip later." };
  let cur = tl; const added: string[] = [];
  const ok = (b: Bookend) => b.duration > 0 && (b.media_type === "video" || b.media_type === "audio");
  const all = () => cur.tracks.flatMap(t => t.clips);
  if (intro && ok(intro) && !all().some(c => c.asset_id === intro.id && c.start < EPS)) {
    const track = dropTrack(cur, intro.media_type, null);
    if (!track) return { error: `No track for the ${intro.media_type} intro.` };
    if (totalDuration(cur) + intro.duration > MAX_SECONDS) return { error: "The project would pass the 1 hour limit." };
    cur = shiftAll(cur, intro.duration);
    cur = { ...cur, tracks: cur.tracks.map(t => t.id === track ? { ...t, clips: [{ id: newId(), asset_id: intro.id, start: 0, duration: intro.duration, in_point: 0, speed: 1, volume: 1, muted: false }, ...t.clips] } : t) };
    added.push("intro");
  }
  if (outro && ok(outro)) {
    const end = totalDuration(cur);
    if (!all().some(c => c.asset_id === outro.id && Math.abs(c.start + c.duration - end) < 0.05)) {
      const track = dropTrack(cur, outro.media_type, null);
      if (!track) return { error: `No track for the ${outro.media_type} outro.` };
      if (end + outro.duration > MAX_SECONDS) return { error: "The project would pass the 1 hour limit." };
      cur = addClip(cur, track, { asset_id: outro.id, start: end, duration: outro.duration, in_point: 0, speed: 1, volume: 1, muted: false });
      added.push("outro");
    }
  }
  return added.length ? { tl: cur, added } : { error: "The intro and outro are already in place." };
}

/** How long the fade at a hard audio cut between two clips is (the export's Timeline.join_fade, in seconds). */
export const JOIN_FADES: { s: number; label: string }[] = [
  { s: 0.012, label: "Cuts: no click (12 ms)" }, { s: 0.05, label: "Cuts: soft (50 ms)" }, { s: 0.15, label: "Cuts: gentle (150 ms)" }];
export const setJoinFade = (tl: Timeline, s: number): Timeline => JOIN_FADES.some(f => f.s === s) ? { ...tl, join_fade: s } : tl;
