// Text templates (CapCut-style): a designed look plus motion for a title, or for every subtitle at once. Many are
// made of several layers that work together (a name, a small spaced-out role, a thin accent rule), each its own title
// on its own text track, coming in one after another. Applying a template to a title restyles that title (its main
// layer) and keeps its words; adding one puts all its layers at the playhead. Fonts are only ones the export already
// has installed (no downloads). Pure, so it is unit-testable with `node --test`.
import * as T from "./timeline.ts";

export type Motion = { in_style?: T.InStyle; fade_in?: number; out_style?: T.OutStyle; fade_out?: number; wipe_color?: string };
/** A layer that comes with the main title when the template is added. */
export type Layer = {
  content: string; look: Partial<T.TextSpec>; motion: Motion;
  /** Up (-) or down (+) from the main title, as a fraction of the picture's height. */
  dy: number;
  /** Seconds after the main title it comes in (it goes out with it). */
  delay?: number;
};
export type TextTemplate = {
  key: string; name: string; category: Category;
  /** Words for a new title made from the template; one line per "\n". */
  sample: string;
  /** The main layer's look. Fields it leaves out go back to plain (no outline, glow, 3D, gradient, spacing…),
   * except where the text sits: without `position` the title stays where it is. */
  look: Partial<T.TextSpec>;
  motion: Motion;
  layers?: Layer[];
  /** Seconds a new title made from it lasts. */
  length?: number;
};
export const CATEGORIES = ["Titles", "Lower thirds", "Subtitles", "Quotes & intros", "Social", "Glow"] as const;
export type Category = (typeof CATEGORIES)[number];

/** Every look field a template sets or puts back to plain. */
const PLAIN: Partial<T.TextSpec> = {
  font: "", bold: false, italic: false, box: false, outline: 0, outline_color: "#000000", shadow: 0, line_spacing: 0,
  extrude: 0, extrude_color: "#7a1f0f", extrude_dir: "down-right", extrude_shade: 0, glow: 0, glow_color: "#00e5ff", glow_outer: "", shadow_color: "#000000", shadow_blur: 0, shadow_dir: "down-right", shadow_opacity: 0.75, gradient: [], gradient_angle: null, shadow_angle: null, highlight: "", loop: "none",
  letter_spacing: 0, align: "center", box_color: "#000000", box_opacity: 0.55, box_pad: null,
};
// A considered palette: warm whites, champagne gold, deep navy, soft charcoal.
const IVORY = "#f5f0e6", GOLD = "#c9a96e", NAVY = "#0f1b2d", INK = "#111111", MIST = "#c9c3b8";
const SUB = { position: "bottom", offset_x: 0, offset_y: 0 } as const;   // subtitles: centred near the bottom
const LT = { position: "bottom", offset_x: -0.42, offset_y: -0.07, align: "left" } as const;   // lower thirds: bottom left
const RULE = "————";   // em dashes run together into a thin line in these fonts: an accent rule
const rule = (dy: number, color = GOLD, extra: Partial<T.TextSpec> = {}, delay = 0.15): Layer =>
  ({ content: RULE, look: { font: "arial", size: 34, color, ...extra }, motion: { in_style: "wipe-right", fade_in: 0.6, out_style: "fade", fade_out: 0.3 }, dy, delay });

export const TEXT_TEMPLATES: TextTemplate[] = [
  // ---- Titles: a headline with a small companion line, staggered in ----
  { key: "ti-editorial", name: "Editorial", category: "Titles", sample: "THE COLLECTION", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "bahnschrift", size: 92, color: IVORY, letter_spacing: 38 },
    motion: { in_style: "blur", fade_in: 1, out_style: "fade", fade_out: 0.6 },
    layers: [{ content: "VOLUME 01", look: { font: "segoe", size: 28, color: GOLD, letter_spacing: 30 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.5 }, dy: -0.1, delay: 0.35 },
      rule(0.085)] },
  { key: "ti-maison", name: "Maison", category: "Titles", sample: "Maison Lumière", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "palatino", italic: true, size: 120, color: IVORY, shadow: 2 },
    motion: { in_style: "letters", fade_in: 1.3, out_style: "fade", fade_out: 0.6 },
    layers: [{ content: "EST. 2026 · PARIS", look: { font: "segoe", size: 26, color: GOLD, letter_spacing: 34 }, motion: { in_style: "fade", fade_in: 0.7, out_style: "fade", fade_out: 0.5 }, dy: 0.1, delay: 0.8 }] },
  { key: "ti-cinema", name: "Cinematic", category: "Titles", sample: "THE LAST LIGHT", length: 4.5,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "times", size: 86, color: IVORY, letter_spacing: 52 },
    motion: { in_style: "fade", fade_in: 1.4, out_style: "fade", fade_out: 1 },
    layers: [{ content: "A FILM BY YOUR NAME", look: { font: "segoe", size: 24, color: MIST, letter_spacing: 26 }, motion: { in_style: "fade", fade_in: 1, out_style: "fade", fade_out: 0.8 }, dy: 0.095, delay: 0.9 }] },
  { key: "ti-foil", name: "Gold foil", category: "Titles", sample: "Celebrate", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "georgia", bold: true, size: 150, color: "#ffffff", gradient: ["#fff3c4", "#e2b857", "#9c6b1f"], shadow: 3 },
    motion: { in_style: "zoom", fade_in: 0.6, out_style: "fade", fade_out: 0.5 },
    layers: [{ content: "SAVE THE DATE", look: { font: "segoe", size: 30, color: "#ffffff", letter_spacing: 32 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.5 }, dy: -0.125, delay: 0.4 }] },
  { key: "ti-script", name: "Script & sans", category: "Titles", sample: "Summer", length: 4,
    look: { position: "center", offset_x: 0, offset_y: -0.03, font: "gabriola", size: 210, color: "#ffffff", shadow: 2 },
    motion: { in_style: "blur", fade_in: 1, out_style: "blur", fade_out: 0.6 },
    layers: [{ content: "COLLECTION", look: { font: "bahnschrift", size: 38, color: "#ffffff", letter_spacing: 62 }, motion: { in_style: "fade", fade_in: 0.8, out_style: "fade", fade_out: 0.5 }, dy: 0.13, delay: 0.5 }] },
  { key: "ti-modern", name: "Modern left", category: "Titles", sample: "MAKE IT\nHAPPEN", length: 4,
    look: { position: "center", offset_x: -0.4, offset_y: 0.02, align: "left", font: "arialblack", size: 120, color: "#ffffff", line_spacing: -12 },
    motion: { in_style: "rise", fade_in: 0.9, out_style: "fade", fade_out: 0.4 },
    layers: [{ content: "01 — INTRODUCTION", look: { font: "segoe", bold: true, size: 26, color: "#ff6b5a", letter_spacing: 22 }, motion: { in_style: "wipe-right", fade_in: 0.5, out_style: "fade", fade_out: 0.4 }, dy: -0.17, delay: 0.2 }] },
  { key: "ti-headline", name: "Boxed headline", category: "Titles", sample: "BREAKING BARRIERS", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "bahnschrift", size: 78, color: NAVY, letter_spacing: 10, box: true, box_color: "#ffffff", box_opacity: 1, box_pad: 30 },
    motion: { in_style: "wipe-right", fade_in: 0.6, out_style: "wipe-left", fade_out: 0.5 },
    layers: [{ content: "SPECIAL REPORT", look: { font: "segoe", bold: true, size: 26, color: "#ffffff", letter_spacing: 18, box: true, box_color: "#c8102e", box_opacity: 1, box_pad: 14 },
      motion: { in_style: "slide-right", fade_in: 0.4, out_style: "fade", fade_out: 0.3 }, dy: -0.11, delay: 0.3 }] },
  { key: "ti-minimal", name: "Minimal", category: "Titles", sample: "less, but better", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "georgia", italic: true, size: 84, color: IVORY },
    motion: { in_style: "fade", fade_in: 1.2, out_style: "fade", fade_out: 0.8 },
    layers: [rule(0.085, MIST, {}, 0.6)] },

  // ---- Lower thirds: name and role, bottom left, lined up on the left ----
  { key: "lt-executive", name: "Executive", category: "Lower thirds", sample: "Alexandra Chen", length: 5,
    look: { ...LT, font: "segoe", bold: true, size: 54, color: "#ffffff", shadow: 2 }, motion: { in_style: "slide-right", fade_in: 0.6, out_style: "fade", fade_out: 0.4 },
    layers: [{ content: "CHIEF EXECUTIVE OFFICER", look: { font: "segoe", size: 24, color: GOLD, letter_spacing: 22 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.4 }, dy: 0.055, delay: 0.25 },
      rule(-0.055, GOLD, {}, 0)] },
  { key: "lt-broadcast", name: "Broadcast", category: "Lower thirds", sample: "JORDAN BLAKE", length: 5,
    look: { ...LT, font: "bahnschrift", size: 46, color: "#ffffff", letter_spacing: 6, box: true, box_color: NAVY, box_opacity: 0.94, box_pad: 18 },
    motion: { in_style: "color-right", fade_in: 0.6, wipe_color: "#f2c14e", out_style: "wipe-left", fade_out: 0.4 },
    layers: [{ content: "Senior Correspondent", look: { font: "segoe", bold: true, size: 28, color: NAVY, box: true, box_color: "#f2c14e", box_opacity: 1, box_pad: 12 },
      motion: { in_style: "wipe-right", fade_in: 0.4, out_style: "wipe-left", fade_out: 0.3 }, dy: 0.072, delay: 0.35 }] },
  { key: "lt-glass", name: "Frosted", category: "Lower thirds", sample: "Maya Patel", length: 5,
    look: { ...LT, font: "segoe", size: 50, color: "#ffffff", box: true, box_color: "#ffffff", box_opacity: 0.16, box_pad: 22 },
    motion: { in_style: "fade", fade_in: 0.5, out_style: "fade", fade_out: 0.4 },
    layers: [{ content: "Product Designer  ·  London", look: { font: "segoe", size: 26, color: "#e7e5e4" }, motion: { in_style: "fade", fade_in: 0.5, out_style: "fade", fade_out: 0.4 }, dy: 0.07, delay: 0.25 }] },
  { key: "lt-atelier", name: "Atelier", category: "Lower thirds", sample: "Olivia Laurent", length: 5,
    look: { ...LT, font: "palatino", italic: true, size: 60, color: IVORY, shadow: 2 }, motion: { in_style: "blur", fade_in: 0.8, out_style: "fade", fade_out: 0.5 },
    layers: [{ content: "INTERIOR ARCHITECT", look: { font: "bahnschrift", size: 22, color: GOLD, letter_spacing: 40 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.5 }, dy: 0.055, delay: 0.4 }] },
  { key: "lt-place", name: "Place", category: "Lower thirds", sample: "LISBON, PORTUGAL", length: 5,
    look: { ...LT, font: "bahnschrift", size: 32, color: "#ffffff", letter_spacing: 40, shadow: 2 }, motion: { in_style: "letters", fade_in: 0.9, out_style: "fade", fade_out: 0.4 },
    layers: [{ content: "38.7223° N   9.1393° W", look: { font: "consolas", size: 22, color: "#a8a29e" }, motion: { in_style: "typewriter", fade_in: 0.8, out_style: "fade", fade_out: 0.4 }, dy: 0.045, delay: 0.5 },
      rule(-0.045, "#ffffff", {}, 0)] },

  // ---- Subtitles: one look for every line of captions (the main layer only); the ones with a highlight colour light up each word as it is spoken ----
  { key: "sub-clean", name: "Clean", category: "Subtitles", sample: "Clean subtitles that are easy to read",
    look: { ...SUB, font: "segoe", bold: true, size: 46, color: "#ffffff", shadow: 3 }, motion: { in_style: "fade", fade_in: 0.1, out_style: "fade", fade_out: 0.1 } },
  { key: "sub-soft", name: "Soft box", category: "Subtitles", sample: "White words on a soft dark box",
    look: { ...SUB, font: "segoe", size: 42, color: "#ffffff", box: true, box_color: INK, box_opacity: 0.72, box_pad: 16 }, motion: {} },
  { key: "sub-gold", name: "Karaoke gold", category: "Subtitles", sample: "Each word lights up as it is spoken",
    look: { ...SUB, font: "arialblack", size: 50, color: "#ffffff", outline: 3, highlight: "#f2c14e" }, motion: { in_style: "zoom", fade_in: 0.15 } },
  { key: "sub-creator", name: "Creator bold", category: "Subtitles", sample: "THIS IS HOW YOU DO IT",
    look: { ...SUB, position: "center", font: "arialblack", size: 66, color: "#ffffff", outline: 6, shadow: 3, highlight: "#4ade80" }, motion: { in_style: "zoom", fade_in: 0.15 } },
  { key: "sub-pastel", name: "Pastel", category: "Subtitles", sample: "Words on a warm yellow tab",
    look: { ...SUB, font: "segoe", bold: true, size: 42, color: "#1f2937", box: true, box_color: "#fde68a", box_opacity: 1, box_pad: 14 }, motion: { in_style: "zoom", fade_in: 0.12 } },
  { key: "sub-cinema", name: "Cinema", category: "Subtitles", sample: "I never thought we'd make it this far.",
    look: { ...SUB, font: "georgia", italic: true, size: 44, color: IVORY, shadow: 2 }, motion: { in_style: "fade", fade_in: 0.15, out_style: "fade", fade_out: 0.15 } },
  { key: "sub-caps", name: "Spaced caps", category: "Subtitles", sample: "QUIET, CONFIDENT CAPTIONS",
    look: { ...SUB, font: "bahnschrift", size: 38, color: "#ffffff", letter_spacing: 14, shadow: 2 }, motion: { in_style: "fade", fade_in: 0.12 } },
  { key: "sub-glow", name: "Glow", category: "Subtitles", sample: "Soft glowing words",
    look: { ...SUB, font: "segoe", bold: true, size: 48, color: "#ffffff", glow: 10, glow_color: "#60a5fa", highlight: "#93c5fd" }, motion: { in_style: "fade", fade_in: 0.15, out_style: "fade", fade_out: 0.15 } },
  { key: "sub-words", name: "Word by word", category: "Subtitles", sample: "Words appear one after another",
    look: { ...SUB, font: "arialblack", size: 54, color: "#ffffff", outline: 4 }, motion: { in_style: "words", fade_in: 0.5 } },
  { key: "sub-typed", name: "Typed", category: "Subtitles", sample: "typed out as you watch",
    look: { ...SUB, font: "consolas", size: 40, color: "#e5e7eb", box: true, box_color: "#000000", box_opacity: 0.8, box_pad: 12 }, motion: { in_style: "typewriter", fade_in: 0.6 } },

  // ---- Quotes and intros ----
  { key: "qu-quote", name: "Quote", category: "Quotes & intros", sample: "“Simplicity is the\nultimate sophistication.”", length: 5,
    look: { position: "center", offset_x: 0, offset_y: -0.03, font: "georgia", italic: true, size: 66, color: IVORY, line_spacing: 14 },
    motion: { in_style: "lines", fade_in: 1.2, out_style: "fade", fade_out: 0.6 },
    layers: [{ content: "LEONARDO DA VINCI", look: { font: "bahnschrift", size: 24, color: GOLD, letter_spacing: 36 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.5 }, dy: 0.15, delay: 1.2 }] },
  { key: "qu-chapter", name: "Chapter", category: "Quotes & intros", sample: "The Beginning", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0.02, font: "palatino", size: 104, color: IVORY },
    motion: { in_style: "fade", fade_in: 1, out_style: "fade", fade_out: 0.6 },
    layers: [{ content: "CHAPTER ONE", look: { font: "segoe", size: 26, color: GOLD, letter_spacing: 44 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.5 }, dy: -0.1, delay: 0.3 },
      rule(0.1, GOLD, {}, 0.7)] },
  { key: "qu-welcome", name: "Welcome", category: "Quotes & intros", sample: "Welcome back", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "gabriola", size: 180, color: "#ffffff", glow: 8, glow_color: "#fde68a" },
    motion: { in_style: "letters", fade_in: 1.2, out_style: "blur", fade_out: 0.6 },
    layers: [{ content: "EPISODE 12", look: { font: "bahnschrift", size: 30, color: "#ffffff", letter_spacing: 50 }, motion: { in_style: "fade", fade_in: 0.6, out_style: "fade", fade_out: 0.5 }, dy: 0.13, delay: 0.9 }] },
  { key: "qu-date", name: "Date stamp", category: "Quotes & intros", sample: "SUMMER 2026", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "bahnschrift", size: 120, color: "#ffffff", letter_spacing: 24, gradient: ["#ffffff", "#e7e5e4"] },
    motion: { in_style: "rise", fade_in: 0.8, out_style: "fade", fade_out: 0.5 },
    layers: [{ content: "a short film about long days", look: { font: "georgia", italic: true, size: 40, color: MIST }, motion: { in_style: "fade", fade_in: 0.8, out_style: "fade", fade_out: 0.5 }, dy: 0.11, delay: 0.7 }] },

  // ---- Social ----
  { key: "so-subscribe", name: "Subscribe", category: "Social", sample: "SUBSCRIBE", length: 3.5,
    look: { position: "bottom", offset_x: 0, offset_y: -0.08, font: "bahnschrift", size: 52, color: "#ffffff", letter_spacing: 14, box: true, box_color: "#e11d48", box_opacity: 1, box_pad: 22, loop: "breathe" },
    motion: { in_style: "bounce", fade_in: 0.5, out_style: "zoom", fade_out: 0.3 },
    layers: [{ content: "new videos every week", look: { font: "segoe", size: 26, color: "#ffffff", shadow: 2 }, motion: { in_style: "fade", fade_in: 0.4, out_style: "fade", fade_out: 0.3 }, dy: 0.085, delay: 0.4 }] },
  { key: "so-handle", name: "Handle", category: "Social", sample: "@yourhandle", length: 3.5,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "segoe", bold: true, size: 60, color: "#ffffff", box: true, box_color: "#000000", box_opacity: 0.6, box_pad: 22 },
    motion: { in_style: "zoom", fade_in: 0.35, out_style: "fade", fade_out: 0.3 },
    layers: [{ content: "FOLLOW FOR MORE", look: { font: "bahnschrift", size: 26, color: "#f9a8d4", letter_spacing: 34 }, motion: { in_style: "fade", fade_in: 0.4, out_style: "fade", fade_out: 0.3 }, dy: -0.1, delay: 0.25 }] },
  { key: "so-tips", name: "Big number", category: "Social", sample: "3 TIPS", length: 3.5,
    look: { position: "center", offset_x: 0, offset_y: -0.03, font: "arialblack", size: 170, color: "#ffffff", gradient: ["#ffffff", "#c7d2fe"], shadow: 4 },
    motion: { in_style: "stomp", fade_in: 0.45, out_style: "fade", fade_out: 0.3 },
    layers: [{ content: "YOU NEED TO KNOW", look: { font: "bahnschrift", size: 36, color: "#ffffff", letter_spacing: 30 }, motion: { in_style: "fade", fade_in: 0.4, out_style: "fade", fade_out: 0.3 }, dy: 0.14, delay: 0.35 }] },
  { key: "so-hook", name: "Hook", category: "Social", sample: "Wait for it…", length: 2.5,
    look: { position: "top", offset_x: 0, offset_y: 0.05, font: "arialblack", size: 96, color: "#fde047", outline: 7, shadow: 4 }, motion: { in_style: "stomp", fade_in: 0.35 } },

  // ---- Glow ----
  { key: "gl-neon", name: "Neon sign", category: "Glow", sample: "OPEN LATE", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "bahnschrift", size: 120, color: "#ffffff", letter_spacing: 20, glow: 30, glow_color: "#ff2bd6" },
    motion: { in_style: "flicker", fade_in: 0.8, out_style: "flicker", fade_out: 0.5 } },
  { key: "gl-night", name: "Night drive", category: "Glow", sample: "Night Drive", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "segoe", size: 110, color: "#e0f2fe", glow: 26, glow_color: "#0ea5e9" },
    motion: { in_style: "flicker", fade_in: 0.6, out_style: "fade", fade_out: 0.4 },
    layers: [{ content: "SIDE A", look: { font: "bahnschrift", size: 28, color: "#7dd3fc", letter_spacing: 44, glow: 10, glow_color: "#0ea5e9" }, motion: { in_style: "fade", fade_in: 0.5, out_style: "fade", fade_out: 0.4 }, dy: 0.11, delay: 0.6 }] },
  { key: "gl-aurora", name: "Aurora", category: "Glow", sample: "NORTHERN LIGHTS", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "bahnschrift", size: 96, color: "#ffffff", letter_spacing: 26, gradient: ["#a7f3d0", "#67e8f9", "#c4b5fd"], glow: 14, glow_color: "#67e8f9" },
    motion: { in_style: "blur", fade_in: 1, out_style: "blur", fade_out: 0.6 } },
  { key: "gl-gold", name: "Gold glow", category: "Glow", sample: "Celebrate", length: 4,
    look: { position: "center", offset_x: 0, offset_y: 0, font: "georgia", bold: true, size: 130, color: "#ffffff", gradient: ["#fff7cc", "#f5c542", "#b7791f"], glow: 16, glow_color: "#f59e0b" },
    motion: { in_style: "blur", fade_in: 0.8, out_style: "fade", fade_out: 0.4 } },
];

export const templateByKey = (key: string) => TEXT_TEMPLATES.find(t => t.key === key);
export const templatesIn = (cat: Category) => TEXT_TEMPLATES.filter(t => t.category === cat);

/** The template's motion fitted into a clip `duration` seconds long: the server needs fade in + fade out to fit, so both
 * shrink in proportion when they don't (a 1-second subtitle can't take a 0.8 s entrance and a 0.5 s exit). */
export function fitMotion(m: Motion, duration: number): Required<Pick<Motion, "in_style" | "fade_in" | "out_style" | "fade_out">> & { wipe_color?: string } {
  let fin = m.fade_in ?? 0, fout = m.fade_out ?? 0;
  const room = Math.max(0, duration) * 0.9;   // leave a moment where the words are fully shown
  if (fin + fout > room && fin + fout > 0) { const k = room / (fin + fout); fin *= k; fout *= k; }
  const r = (x: number) => Math.floor(x * 100) / 100;
  return { in_style: m.in_style ?? "fade", fade_in: r(fin), out_style: m.out_style ?? "fade", fade_out: r(fout), ...(m.wipe_color ? { wipe_color: m.wipe_color } : {}) };
}

/** A title restyled by a template's main layer: the words, their timings, the turn and (unless the template places
 * it) the position stay; the look and the motion are the template's. Spoken-word captions stay in the middle. */
export function styledClip(c: T.Clip, tpl: Pick<TextTemplate, "look" | "motion">): T.Clip {
  if (!c.text) return c;
  const text: T.TextSpec = { ...c.text, ...PLAIN, ...tpl.look };
  if (c.text.words?.length && (text.offset_x || text.align !== "center")) { text.offset_x = 0; text.align = "center"; }
  return { ...c, text, ...fitMotion(tpl.motion, c.duration) };
}

/** Apply a template to one title, or to every title on its track ("track": all the subtitles at once). Only the main
 * layer's look is used here (restyleWithLayers adds the others). Locked tracks and non-text clips are left alone. */
export function applyTemplate(tl: T.Timeline, id: string, tpl: TextTemplate, scope: "one" | "track"): T.Timeline {
  const f = T.findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "text" || !f.clip.text) return tl;
  return { ...tl, tracks: tl.tracks.map(t => t.id !== f.track.id ? t
    : { ...t, clips: t.clips.map(c => (scope === "track" || c.id === id) && c.text ? styledClip(c, tpl) : c) }) };
}

/** A layer's own look, placed from the main title as it finally sits (its position, sideways place and lining up),
 * moved `dy` up or down. */
export function layerLook(main: Pick<T.TextSpec, "position" | "offset_x" | "offset_y" | "align">, layer: Layer): Partial<T.TextSpec> {
  return { position: main.position ?? "center", offset_x: main.offset_x ?? 0, align: main.align ?? "center", ...layer.look,
    offset_y: Math.max(-0.5, Math.min(0.5, (main.offset_y ?? 0) + layer.dy)) };
}

/** A text track for a layer from `start` to `end`: an unlocked one (not in `skip`) with nothing there, else a new one. */
function freeTextTrack(tl: T.Timeline, start: number, end: number, skip: string[]): { tl: T.Timeline; id: string } {
  const free = tl.tracks.find(t => t.kind === "text" && !t.locked && !skip.includes(t.id)
    && t.clips.every(c => c.start >= end - 1e-6 || c.start + c.duration <= start + 1e-6));
  if (free) return { tl, id: free.id };
  const before = new Set(tl.tracks.map(t => t.id));
  const next = T.addTrack(tl, "text");
  return { tl: next, id: next.tracks.find(t => !before.has(t.id))!.id };
}

/** The template's other layers around a main title (already styled, on track `mainTrack`): each on a text track of its
 * own, coming in a little later and ending with the main title. Returns the new clips' ids. */
function addLayers(tl: T.Timeline, main: T.Clip, mainTrack: string, tpl: TextTemplate): { tl: T.Timeline; ids: string[] } {
  let out = tl;
  const ids: string[] = [], used = [mainTrack], start = main.start, length = main.duration;
  for (const layer of tpl.layers ?? []) {
    const delay = Math.min(layer.delay ?? 0, Math.max(0, length - T.MIN_CLIP));
    const s = start + delay, d = Math.max(T.MIN_CLIP, length - delay);
    const tr = freeTextTrack(out, s, s + d, used);
    out = tr.tl; used.push(tr.id);
    const before = new Set(out.tracks.find(t => t.id === tr.id)!.clips.map(c => c.id));
    out = T.addClip(out, tr.id, { asset_id: "", group: main.id, start: s, duration: d, in_point: 0, speed: 1, volume: 1, muted: false,
      text: { ...(PLAIN as T.TextSpec), content: layer.content, size: 48, color: "#ffffff", position: "center", box: false, ...layerLook(main.text!, layer) }, ...fitMotion(layer.motion, d) });
    ids.push(out.tracks.find(t => t.id === tr.id)!.clips.find(c => !before.has(c.id))!.id);
  }
  return { tl: out, ids };
}

/** A new title made from the template at `start`, with its sample words, and its other layers on text tracks of
 * their own, each coming in a little later (one undo step for the caller). `id` is the main title's. */
export function addFromTemplate(tl: T.Timeline, start: number, tpl: TextTemplate): { tl: T.Timeline; id: string; ids: string[] } {
  if (tl.tracks.some(t => t.kind === "text") && tl.tracks.find(t => t.kind === "text")!.locked) return { tl, id: "", ids: [] };   // the title track is locked
  const r = T.addText(tl, start);
  const f = T.findClip(r.tl, r.id);
  if (!f) return { tl, id: "", ids: [] };
  const length = tpl.length ?? f.clip.duration;
  const clip = styledClip({ ...f.clip, duration: length, text: { ...f.clip.text!, content: tpl.sample } }, tpl);
  const out: T.Timeline = { ...r.tl, tracks: r.tl.tracks.map(t => t.id !== f.track.id ? t : { ...t, clips: t.clips.map(c => (c.id === r.id ? clip : c)) }) };
  const more = addLayers(out, clip, f.track.id, tpl);
  return { tl: more.tl, id: r.id, ids: [r.id, ...more.ids] };
}

/** The layers that came with title `id` from a template (their `group` is its id), on unlocked tracks. */
export const layersOf = (tl: T.Timeline, id: string): string[] =>
  tl.tracks.filter(t => !t.locked).flatMap(t => t.clips.filter(c => c.group === id).map(c => c.id));

/** One title restyled by the template, with the template's other layers (a role line, a label, a rule) added around
 * it, with their sample words, to be changed. Layers an earlier template gave this title are taken away first, so
 * trying one template after another leaves just the last one's. The title keeps its words, timing and turn. Subtitle lines (titles
 * with word timings) get the main look only. `ids` lists the title first, then the new layers. */
export function restyleWithLayers(tl: T.Timeline, id: string, tpl: TextTemplate): { tl: T.Timeline; ids: string[] } {
  const f = T.findClip(tl, id);
  if (!f || f.track.locked || f.track.kind !== "text" || !f.clip.text) return { tl, ids: [] };
  const old = new Set(layersOf(tl, id));
  const cleared: T.Timeline = old.size ? { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.filter(c => !old.has(c.id)) })) } : tl;
  const out = applyTemplate(cleared, id, tpl, "one");
  if (f.clip.text.words?.length || !tpl.layers?.length) return { tl: out, ids: [id] };   // a subtitle line: the look only
  const main = T.findClip(out, id)!.clip;
  const more = addLayers(out, main, f.track.id, tpl);
  return { tl: more.tl, ids: [id, ...more.ids] };
}
