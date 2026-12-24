// Pure caption logic (no React): turn transcript segments into timeline text clips for a given source clip.
import * as T from "./timeline.ts";

export type Seg = { id?: number; start: number; end: number; text: string };
export const MAX_CHARS = 60;     // per caption on screen
export const MIN_DURATION = 0.3; // drop slivers that would flash by

/** Split text at word boundaries into pieces of at most `max` characters. */
export function splitText(text: string, max = MAX_CHARS): string[] {
  const out: string[] = []; let cur = "";
  for (const w of text.split(/\s+/).filter(Boolean)) {
    if (cur && cur.length + 1 + w.length > max) { out.push(cur); cur = w; } else cur = cur ? `${cur} ${w}` : w;
  }
  if (cur) out.push(cur);
  return out;
}

export type CaptionClip = { start: number; duration: number; text: string; words?: [number, number][] };   // words: when each word is said, from the caption's start

/**
 * Captions for one clip on the timeline. Only speech inside the clip's trimmed source window is kept
 * (partly covered segments are cut at the window edge), times follow the clip's position and speed,
 * and long segments are split in proportion to text length. Reversed/frozen clips have no matching speech.
 */
export function captionsForClip(segs: Seg[], clip: Pick<T.Clip, "start" | "duration" | "in_point" | "speed" | "reverse" | "freeze">): CaptionClip[] {
  if (clip.reverse || clip.freeze) return [];
  const speed = clip.speed || 1, w0 = clip.in_point, w1 = clip.in_point + clip.duration * speed;
  const out: CaptionClip[] = [];
  for (const s of [...segs].sort((a, b) => a.start - b.start)) {
    const a = Math.max(s.start, w0), b = Math.min(s.end, w1);
    if (b - a <= 1e-6 || !s.text.trim()) continue;
    const frac = (b - a) / Math.max(s.end - s.start, 1e-6);
    const parts = splitText(s.text.trim());
    // if the window cut the segment, keep only the share of text that falls inside (by time)
    const kept = frac < 0.999 ? [splitWords(s.text, (a - s.start) / (s.end - s.start), (b - s.start) / (s.end - s.start))] : parts;
    const pieces = kept.flatMap(k => splitText(k));
    const total = pieces.reduce((n, p) => n + p.length, 0) || 1;
    let t = a;
    for (const p of pieces) {
      const d = (b - a) * p.length / total;
      const start = clip.start + (t - w0) / speed, duration = d / speed;
      if (duration >= MIN_DURATION) out.push({ start: round(start), duration: round(duration), text: p });
      t += d;
    }
  }
  return out;
}

function splitWords(text: string, f0: number, f1: number): string {
  const w = text.trim().split(/\s+/); const n = w.length;
  const i0 = Math.round(f0 * n), i1 = Math.max(i0 + 1, Math.round(f1 * n));
  return w.slice(i0, i1).join(" ");
}
const round = (x: number) => Math.round(x * 1000) / 1000;

// ---------------- word-by-word captions ----------------
export type Word = [number, number, string];   // [start, end, word] in source seconds
export const WORD_GAP = 0.6;    // a pause this long (seconds) starts a new caption
export const WORD_MIN = 0.3;    // each caption stays up at least this long, unless the next one starts sooner
export const WORD_HOLD = 0.25;  // after the last word before a pause, the caption stays this much longer

/**
 * Short captions of `per` words (1-5) timed to the words themselves, like Shorts and Reels captions. A group also ends at
 * the end of a sentence and before a pause. Each caption stays until the next one starts (or a moment after its last word
 * before a pause). Only words whose middle falls in the clip's trimmed source window are used; times follow the clip's
 * position and speed. Reversed/frozen clips get none.
 */
export function wordCaptions(words: Word[], clip: Pick<T.Clip, "start" | "duration" | "in_point" | "speed" | "reverse" | "freeze">, per: number): CaptionClip[] {
  if (clip.reverse || clip.freeze) return [];
  const n = Math.max(1, Math.min(5, Math.round(per)));
  const ws = inWindow(words, clip);
  const groups: Word[][] = [];
  let cur: Word[] = [];
  ws.forEach((w, i) => {
    cur.push(w);
    const next = ws[i + 1];
    if (cur.length >= n || /[.?!]["')\]]?$/.test(w[2]) || !next || next[0] - w[1] >= WORD_GAP) { groups.push(cur); cur = []; }
  });
  return timeGroups(groups, clip);
}

/**
 * Full-line captions timed word by word (for the spoken-word highlight): one caption per transcript line, split into
 * pieces of at most `max` characters like the plain full lines, but each piece starts and ends with its own words
 * instead of a share of the line's time, and carries every word's timing. `words` come from alignWords, so the
 * text is the transcript as corrected. Only words whose middle falls in the clip's trimmed source window are used.
 */
export function lineCaptions(segs: Seg[], words: Word[], clip: Pick<T.Clip, "start" | "duration" | "in_point" | "speed" | "reverse" | "freeze">, max = MAX_CHARS): CaptionClip[] {
  if (clip.reverse || clip.freeze) return [];
  const ws = inWindow(words, clip);
  const groups: Word[][] = [];
  for (const s of [...segs].sort((a, b) => a.start - b.start)) {
    let cur: Word[] = [], len = 0;
    for (const w of ws.filter(([a, b]) => (a + b) / 2 >= s.start && (a + b) / 2 < s.end)) {
      if (cur.length && len + 1 + w[2].length > max) { groups.push(cur); cur = []; len = 0; }
      len += (cur.length ? 1 : 0) + w[2].length;
      cur.push(w);
    }
    if (cur.length) groups.push(cur);
  }
  return timeGroups(groups, clip);
}

/** Words whose middle falls in the clip's trimmed source window, cut to it, in order. */
function inWindow(words: Word[], clip: Pick<T.Clip, "duration" | "in_point" | "speed">): Word[] {
  const speed = clip.speed || 1, w0 = clip.in_point, w1 = clip.in_point + clip.duration * speed;
  return words.filter(([a, b, w]) => b > a && w.trim() && (a + b) / 2 >= w0 && (a + b) / 2 <= w1)
    .map(([a, b, w]) => [Math.max(a, w0), Math.min(b, w1), w.trim()] as Word).sort((x, y) => x[0] - y[0]);
}

/** Timeline captions for groups of words: each stays until the next starts (or a moment after its last word before a pause). */
function timeGroups(groups: Word[][], clip: Pick<T.Clip, "start" | "duration" | "in_point" | "speed">): CaptionClip[] {
  const speed = clip.speed || 1, w0 = clip.in_point;
  const toTl = (x: number) => clip.start + (x - w0) / speed, clipEnd = clip.start + clip.duration;
  return groups.map((g, i) => {
    const start = toTl(g[0][0]), lastEnd = toTl(g[g.length - 1][1]);
    const nextStart = i + 1 < groups.length ? toTl(groups[i + 1][0][0]) : Infinity;
    let end = nextStart - lastEnd < WORD_GAP / speed ? nextStart : lastEnd + WORD_HOLD / speed;   // hold through short gaps
    end = Math.min(Math.max(end, start + WORD_MIN / speed), nextStart, clipEnd);
    const words = g.map(([a, b]) => [round(Math.max(0, toTl(a) - start)), round(Math.min(end, toTl(b)) - start)] as [number, number]);
    return { start: round(start), duration: round(end - start), text: g.map(w => w[2]).join(" "), words };
  }).filter(c => c.duration > 0.01);   // never lose a word, however briefly it was said
}

/**
 * The words to time word-by-word captions with, taking the caption text as written (corrections included) and the timing
 * from the transcriber's words. For each caption, the spoken words whose middle falls inside it give the timing:
 * - the same number of words: one for one, the corrected spelling replacing what was heard;
 * - a different number (words merged, split, added or removed): the caption's words are spread over the spoken words'
 *   time in order, each written word taking its share of the speech;
 * - no spoken words at all (a caption typed in by hand): spread evenly over the caption's own time.
 * Spoken words outside every caption (a caption that was deleted) are left out.
 */
export function alignWords(segs: Seg[], words: Word[]): Word[] {
  const spoken = [...words].filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0]);
  const out: Word[] = [];
  for (const s of [...segs].sort((x, y) => x.start - y.start)) {
    const toks = s.text.trim().split(/\s+/).filter(Boolean);
    if (!toks.length || s.end <= s.start) continue;
    const inside = spoken.filter(([a, b]) => (a + b) / 2 >= s.start && (a + b) / 2 < s.end);
    if (inside.length === toks.length) { inside.forEach(([a, b], i) => out.push([a, b, toks[i]])); continue; }
    // map a position 0..1 through the speech: k spoken words, each its own time; with none, straight through the caption
    const at = (f: number): number => {
      if (!inside.length) return s.start + f * (s.end - s.start);
      const x = f * inside.length, i = Math.min(inside.length - 1, Math.floor(x)), [a, b] = inside[i];
      return a + (x - i) * (b - a);
    };
    toks.forEach((w, i) => out.push([r3(at(i / toks.length)), r3(at((i + 1) / toks.length)), w]));
  }
  return out;
}
const r3 = (x: number) => Math.round(x * 1000) / 1000;

/** Spoken words heard inside a clip's trimmed source window (by their middle), oldest first: what the word picker lists. */
export function wordsInClip(words: Word[], clip: Pick<T.Clip, "duration" | "in_point" | "speed">): Word[] {
  const w0 = clip.in_point, w1 = clip.in_point + clip.duration * (clip.speed || 1);
  return words.filter(([a, b]) => b > a && (a + b) / 2 >= w0 && (a + b) / 2 <= w1).sort((x, y) => x[0] - y[0]);
}

/** When a spoken word (source time) is heard on the timeline, through the clip that plays it: [start, end]. */
export function wordOnTimeline(w: Word, clip: Pick<T.Clip, "start" | "in_point" | "speed">): [number, number] {
  const sp = clip.speed || 1;
  return [r3(clip.start + (w[0] - clip.in_point) / sp), r3(clip.start + (w[1] - clip.in_point) / sp)];
}

/** Which of `spans` (timeline [start, end] of each listed word) is being heard at time t; -1 between words. */
export function wordAt(spans: [number, number][], t: number): number {
  return spans.findIndex(([a, b]) => t >= a - 1e-6 && t < b);
}

/** A word reduced to its letters and digits, lower case: "Show!" and "show" match. */
export const bareWord = (w: string) => w.toLowerCase().replace(/[^\p{L}\p{N}']+/gu, "").replace(/^'+|'+$/g, "");

/**
 * Where a word or phrase is said: the index of each match's first word, with the number of words it covers. Case and
 * punctuation are ignored; a phrase must be said word after word. Matches don't overlap. Empty search: none.
 */
export function findWords(ws: Word[], query: string): [number, number][] {
  const q = query.split(/\s+/).map(bareWord).filter(Boolean);
  if (!q.length) return [];
  const bare = ws.map(w => bareWord(w[2]));
  const out: [number, number][] = [];
  for (let i = 0; i + q.length <= bare.length; i++) {
    if (q.every((x, k) => bare[i + k] === x)) { out.push([i, q.length]); i += q.length - 1; }
  }
  return out;
}

export const WORD_PAD_BEFORE = 0.05, WORD_PAD_AFTER = 0.1;   // word edges from the model are a little tight
/**
 * Source-time ranges that cut the picked words (indexes into `words`, in time order). Each cut is padded a little so no
 * tail of the sound remains, but never reaches into a word that is kept; picked words next to each other become one cut
 * that also removes the pause between them. Ranges are clamped to [lo, hi] (the clip's window).
 */
export function wordCutRanges(words: Word[], picked: Iterable<number>, lo = 0, hi = Infinity): [number, number][] {
  const sel = [...new Set(picked)].filter(i => i >= 0 && i < words.length).sort((a, b) => a - b);
  const out: [number, number][] = [];
  for (const i of sel) {
    const [s, e] = words[i];
    const prevEnd = i > 0 ? words[i - 1][1] : -Infinity, nextStart = i + 1 < words.length ? words[i + 1][0] : Infinity;
    const a = Math.max(lo, Math.max(s - WORD_PAD_BEFORE, Math.min(prevEnd, s))), b = Math.min(hi, Math.min(e + WORD_PAD_AFTER, Math.max(nextStart, e)));
    const last = out[out.length - 1];
    if (last && sel.includes(i - 1)) last[1] = r3(b);          // runs on from the previous picked word, pause included
    else if (b - a > 0.01) out.push([r3(a), r3(b)]);
  }
  return out;
}

/** Put captions on a brand-new text track (so adding twice never collides). Returns the new timeline and how many were added. */
/** A highlight needs word timings that match the text: otherwise the caption is added without one. */
function withWords(tx: T.TextSpec, words?: [number, number][]): T.TextSpec {
  const { highlight, words: _, ...plain } = tx;
  return highlight && words?.length && T.titleWords(tx.content).length === words.length ? { ...plain, highlight, words } : plain;
}

/** Colours for highlighting the spoken word in captions ("" = off). */
export const HIGHLIGHTS: Record<string, string> = { "": "Off", "#ffe600": "Yellow", "#39ff14": "Green", "#00e5ff": "Cyan", "#ff4fd8": "Pink" };

export function addCaptionTrack(tl: T.Timeline, caps: CaptionClip[], style: Partial<T.TextSpec> = {}): { tl: T.Timeline; added: number } {
  if (!caps.length) return { tl, added: 0 };
  let next = T.addTrack(tl, "text");
  const trackId = next.tracks[next.tracks.length - 1].id;
  for (const c of caps) {
    const before = next;
    next = T.addClip(next, trackId, { asset_id: "", start: c.start, duration: c.duration, in_point: 0, speed: 1, volume: 1, muted: false,
      text: withWords({ content: c.text, size: 44, color: "#ffffff", position: "bottom", box: true, ...style }, c.words) });
    if (next === before) return { tl, added: 0 }; // locked/invalid: change nothing
  }
  return { tl: next, added: caps.length };
}

/** Looks for new captions. Sizes are in px on a 1080-high canvas (the exporter and preview scale them to the real canvas). */
export const CAPTION_STYLES: Record<string, { label: string; style: Pick<T.TextSpec, "size" | "color" | "position" | "box" | "outline" | "outline_color" | "shadow"> }> = {
  classic: { label: "Classic (white on a dark box, bottom)", style: { size: 44, color: "#ffffff", position: "bottom", box: true } },
  bold: { label: "Bold (large, bottom)", style: { size: 64, color: "#ffffff", position: "bottom", box: true } },
  yellow: { label: "Yellow (high contrast)", style: { size: 56, color: "#ffe600", position: "bottom", box: true } },
  top: { label: "Top (keeps the bottom clear)", style: { size: 44, color: "#ffffff", position: "top", box: true } },
  shorts: { label: "Shorts (big, centred)", style: { size: 80, color: "#ffffff", position: "center", box: true } },
  minimal: { label: "Minimal (no box)", style: { size: 40, color: "#ffffff", position: "bottom", box: false } },
  outlined: { label: "Outlined (white, black outline, no box)", style: { size: 56, color: "#ffffff", position: "bottom", box: false, outline: 4, outline_color: "#000000", shadow: 0 } },
  pop: { label: "Pop (yellow, outline and shadow)", style: { size: 64, color: "#ffe600", position: "bottom", box: false, outline: 5, outline_color: "#000000", shadow: 4 } },
};

/** Every caption style key the panel can choose: the presets, plus "mine" (a title's look saved to the account). */
export const CAPTION_STYLE_KEYS = [...Object.keys(CAPTION_STYLES), "mine"];

/** The look of a caption style of your own, saved as one short line in the editor preferences (the account keeps each
 *  setting under 200 characters): size, colours, place, box, outline, shadow and font. */
export type MyCaptionStyle = Pick<T.TextSpec, "size" | "color" | "position" | "box" | "outline" | "outline_color" | "shadow" | "shadow_color" | "font" | "bold" | "italic" | "box_color" | "box_opacity">
  & Partial<Pick<T.TextSpec, "shadow_blur" | "shadow_dir" | "shadow_opacity" | "shadow_angle">>;
const DIRS = ["down-right", "down-left", "up-right", "up-left", "down", "up"];
const HEX = /^#[0-9a-f]{6}$/;
export function encodeCaptionStyle(tx: T.TextSpec): string {
  const hex = (c: string | undefined, d: string) => (c && HEX.test(c.toLowerCase()) ? c.toLowerCase() : d);
  // c3: c1 plus the shadow's softness, direction, strength and (empty unless set) angle
  const angle = tx.shadow_angle == null ? "" : String(Math.round(tx.shadow_angle) % 360);
  return ["c3", Math.round(tx.size), hex(tx.color, "#ffffff"), tx.position, tx.box ? 1 : 0, Math.round(tx.outline ?? 0), hex(tx.outline_color, "#000000"),
    Math.round(tx.shadow ?? 0), hex(tx.shadow_color, "#000000"), tx.font ?? "", tx.bold ? 1 : 0, tx.italic ? 1 : 0, hex(tx.box_color, "#000000"),
    Math.round((tx.box_opacity ?? 0.55) * 100) / 100, Math.round(tx.shadow_blur ?? 0), tx.shadow_dir ?? "down-right",
    Math.round((tx.shadow_opacity ?? 0.75) * 100) / 100, angle].join("|");
}
/** Read a saved style back, or null when it is missing or not one this editor wrote (every part is checked). */
export function decodeCaptionStyle(s: string | undefined | null): MyCaptionStyle | null {
  const p = (s ?? "").split("|");
  // c1: saved before the shadow parts; c2: before the angle
  if (!((p.length === 14 && p[0] === "c1") || (p.length === 17 && p[0] === "c2") || (p.length === 18 && p[0] === "c3"))) return null;
  const [, size, color, position, box, outline, oc, shadow, sc, font, bold, italic, bc, bo] = p;
  const n = (v: string, lo: number, hi: number) => (/^\d+(\.\d+)?$/.test(v) && +v >= lo && +v <= hi ? +v : null);
  const pos = ["top", "center", "bottom"].includes(position) ? position as T.TextSpec["position"] : null;
  const vals = [n(size, 8, 400), n(outline, 0, 20), n(shadow, 0, 12), n(bo, 0, 1)];
  if (!pos || vals.some(v => v === null) || ![color, oc, sc, bc].every(c => HEX.test(c)) || !/^((gf|up)-[a-z0-9_-]+|[a-z0-9]*)$/.test(font) || font.length > 40
    || !["0", "1"].includes(box) || !["0", "1"].includes(bold) || !["0", "1"].includes(italic)) return null;
  let more: Partial<MyCaptionStyle> = {};
  if (p[0] !== "c1") {
    const blur = n(p[14], 0, 30), op = n(p[16], 0.1, 1);
    if (blur === null || op === null || !DIRS.includes(p[15])) return null;
    more = { shadow_blur: blur, shadow_dir: p[15] as T.ExtrudeDir, shadow_opacity: op };
    if (p[0] === "c3" && p[17] !== "") {
      if (!/^\d{1,3}$/.test(p[17]) || +p[17] > 359) return null;
      more.shadow_angle = +p[17];
    }
  }
  return { ...more, size: vals[0]!, color, position: pos, box: box === "1", outline: vals[1]!, outline_color: oc, shadow: vals[2]!, shadow_color: sc,
    font, bold: bold === "1", italic: italic === "1", box_color: bc, box_opacity: vals[3]! };
}
