// Stage state (mirrors the API's `Stage` model) and pure layout math. No React, no LiveKit: unit-testable.
export type Layout = "grid" | "speaker" | "side" | "solo" | "screen" | "custom";
/** A box of a custom layout in percent of the picture; people fill person boxes in order, a screen box shows a shared screen. */
export type Slot = { x: number; y: number; w: number; h: number; kind: "person" | "screen" };
export const MAX_SLOTS = 9;
export type StageState = {
  layout: Layout; custom: Slot[]; focus: string | null; offstage: string[]; background: string; names: boolean;
  logo: { asset_id: string | null; url: string | null; pos: "tl" | "tr" | "bl" | "br"; size: number; visible: boolean };
  lower_third: { visible: boolean; title: string; subtitle: string; color: string };
  banner: { visible: boolean; text: string; color: string };
  bg_image: Picture; overlay: Picture;
  countdown: { visible: boolean; title: string; ends_at: string | null };
  qr: { visible: boolean; link: string; label: string; pos: "tl" | "tr" | "bl" | "br"; size: number; url: string | null };
  clip: StageClip;
};
/** A video or audio file played on the stream from started_at (an intro, an outro); url/kind/duration/name come from the server. */
export type StageClip = { asset_id: string | null; visible: boolean; started_at: string | null; url: string | null; kind: "video" | "audio" | null; duration: number | null; name: string };
const NO_CLIP: StageClip = { asset_id: null, visible: false, started_at: null, url: null, kind: null, duration: null, name: "" };
const MEDIA_URL = /^\/overlay\/media\/[a-f0-9]{32}\/[a-f0-9]{32}$/;

/** Where a clip is at `now`: playing (and from which second) or not. Every screen works this out from the same start time. */
export function clipAt(c: StageClip, now: number): { playing: boolean; offset: number; left: number } {
  const start = c.started_at ? Date.parse(c.started_at) : NaN;
  if (!c.visible || !c.url || !c.duration || Number.isNaN(start)) return { playing: false, offset: 0, left: 0 };
  const offset = Math.max(0, (now - start) / 1000);
  return offset < c.duration ? { playing: true, offset, left: c.duration - offset } : { playing: false, offset: c.duration, left: 0 };
}
export type Picture = { asset_id: string | null; url: string | null; visible: boolean };
export const DEFAULT_STAGE: StageState = {
  layout: "grid", custom: [], focus: null, offstage: [], background: "#0b0c0f", names: true,
  logo: { asset_id: null, url: null, pos: "tr", size: 12, visible: true },
  lower_third: { visible: false, title: "", subtitle: "", color: "#e5484d" },
  banner: { visible: false, text: "", color: "#111318" },
  bg_image: { asset_id: null, url: null, visible: true },
  overlay: { asset_id: null, url: null, visible: true },
  countdown: { visible: false, title: "Starting soon", ends_at: null },
  qr: { visible: false, link: "", label: "", pos: "br", size: 16, url: null },
  clip: NO_CLIP,
};

const OVERLAY_URL = /^\/overlay\/[a-f0-9]{32}\/[a-f0-9]{32}$/;
import { QR_STREAM_URL } from "./qr.ts";

/** Parse room metadata defensively: it is shared state anyone in the room could have influenced. */
export function parseStage(raw: string | undefined | null): StageState {
  try {
    const o = JSON.parse(raw || "{}");
    const hex = (v: unknown, d: string) => (typeof v === "string" && /^#[0-9a-fA-F]{6}$/.test(v) ? v : d);
    const str = (v: unknown, n: number) => (typeof v === "string" ? v.slice(0, n) : "");
    const D = DEFAULT_STAGE;
    return {
      ...(() => { const custom = slots(o.custom);
        const layout = (["grid", "speaker", "side", "solo", "screen", "custom"] as const).includes(o.layout) ? o.layout : D.layout;
        return { custom, layout: layout === "custom" && !custom.length ? "grid" as const : layout }; })(),
      focus: typeof o.focus === "string" ? o.focus.slice(0, 64) : null,
      offstage: Array.isArray(o.offstage) ? o.offstage.filter((x: unknown) => typeof x === "string").slice(0, 50) : [],
      background: hex(o.background, D.background), names: o.names !== false,
      logo: { asset_id: null, url: typeof o.logo?.url === "string" && OVERLAY_URL.test(o.logo.url) ? o.logo.url : null,
        pos: ["tl", "tr", "bl", "br"].includes(o.logo?.pos) ? o.logo.pos : D.logo.pos,
        size: Math.min(40, Math.max(4, Number(o.logo?.size) || D.logo.size)), visible: o.logo?.visible !== false },
      lower_third: { visible: !!o.lower_third?.visible, title: str(o.lower_third?.title, 80), subtitle: str(o.lower_third?.subtitle, 120), color: hex(o.lower_third?.color, D.lower_third.color) },
      banner: { visible: !!o.banner?.visible, text: str(o.banner?.text, 200), color: hex(o.banner?.color, D.banner.color) },
      bg_image: pic(o.bg_image), overlay: pic(o.overlay),
      countdown: { visible: !!o.countdown?.visible, title: str(o.countdown?.title, 60) || D.countdown.title,
        ends_at: typeof o.countdown?.ends_at === "string" && !Number.isNaN(Date.parse(o.countdown.ends_at)) ? o.countdown.ends_at : null },
      qr: { visible: !!o.qr?.visible, link: str(o.qr?.link, 300), label: str(o.qr?.label, 40),
        pos: ["tl", "tr", "bl", "br"].includes(o.qr?.pos) ? o.qr.pos : D.qr.pos, size: Math.min(30, Math.max(8, Number(o.qr?.size) || D.qr.size)),
        url: typeof o.qr?.url === "string" && QR_STREAM_URL.test(o.qr.url) ? o.qr.url : null },
      clip: typeof o.clip?.url === "string" && MEDIA_URL.test(o.clip.url) ? {
        asset_id: typeof o.clip.asset_id === "string" ? o.clip.asset_id.slice(0, 32) : null, visible: !!o.clip.visible,
        started_at: typeof o.clip.started_at === "string" && !Number.isNaN(Date.parse(o.clip.started_at)) ? o.clip.started_at : null,
        url: o.clip.url, kind: o.clip.kind === "audio" ? "audio" : "video", duration: Math.min(600, Math.max(0, Number(o.clip.duration) || 0)) || null,
        name: str(o.clip.name, 120) } : { ...NO_CLIP, asset_id: typeof o.clip?.asset_id === "string" ? o.clip.asset_id.slice(0, 32) : null },
    };
  } catch { return DEFAULT_STAGE; }
}

/** Custom-layout boxes from shared state: numbers only, kept inside the picture, at most MAX_SLOTS. */
export function slots(v: unknown): Slot[] {
  if (!Array.isArray(v)) return [];
  return v.slice(0, MAX_SLOTS).flatMap((b): Slot[] => {
    const n = (k: string) => Number((b as Record<string, unknown>)?.[k]);
    const [x, y, w, h] = ["x", "y", "w", "h"].map(n);
    if (![x, y, w, h].every(Number.isFinite) || w < 5 || h < 5 || x < 0 || y < 0 || x + w > 100.001 || y + h > 100.001) return [];
    return [{ x, y, w, h, kind: (b as { kind?: unknown }).kind === "screen" ? "screen" : "person" }];
  });
}

/** A box after dragging it (mode "move") or its bottom-right corner ("size") by dx/dy percent: kept inside the
 * picture, at least 5% each way, on whole-percent steps. "size" with keep16x9 keeps the box 16:9 (the picture's shape). */
export function placeSlot(b: Slot, dx: number, dy: number, mode: "move" | "size", keep16x9 = false): Slot {
  const r = (v: number) => Math.round(v);
  if (mode === "move") {
    return { ...b, x: Math.min(100 - b.w, Math.max(0, r(b.x + dx))), y: Math.min(100 - b.h, Math.max(0, r(b.y + dy))) };
  }
  let w = Math.min(100 - b.x, Math.max(5, r(b.w + dx)));
  let h = keep16x9 ? w : Math.min(100 - b.y, Math.max(5, r(b.h + dy)));   // equal percents of a 16:9 picture = a 16:9 box
  if (keep16x9 && b.y + h > 100) { h = 100 - b.y; w = h; }
  return { ...b, w, h };
}

/** Starting points for a custom layout. */
export const SLOT_PRESETS: { name: string; slots: Slot[] }[] = [
  { name: "Picture in picture", slots: [{ x: 0, y: 0, w: 100, h: 100, kind: "person" }, { x: 72, y: 70, w: 25, h: 25, kind: "person" }] },
  { name: "Screen and two", slots: [{ x: 2, y: 13, w: 66, h: 66, kind: "screen" }, { x: 70, y: 13, w: 28, h: 32, kind: "person" }, { x: 70, y: 47, w: 28, h: 32, kind: "person" }] },
  { name: "Interview", slots: [{ x: 2, y: 12, w: 47, h: 76, kind: "person" }, { x: 51, y: 12, w: 47, h: 76, kind: "person" }] },
  { name: "Three across", slots: [{ x: 1, y: 33, w: 32, h: 32, kind: "person" }, { x: 34, y: 33, w: 32, h: 32, kind: "person" }, { x: 67, y: 33, w: 32, h: 32, kind: "person" }] },
];

/** Only a server-signed image path from this API is ever drawn (room metadata is shared state). */
function pic(o: { url?: unknown; visible?: unknown } | undefined): Picture {
  return { asset_id: null, url: typeof o?.url === "string" && OVERLAY_URL.test(o.url) ? o.url : null, visible: o?.visible !== false };
}

/** Time left on a countdown as "m:ss" (or "h:mm:ss"); "" once it has run out or with no end time. */
export function countdownText(endsAt: string | null, now: number): string {
  if (!endsAt) return "";
  const left = Math.ceil((Date.parse(endsAt) - now) / 1000);
  if (!(left > 0)) return "";
  const h = Math.floor(left / 3600), m = Math.floor((left % 3600) / 60), sec = left % 60;
  const ss = String(sec).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

export const W = 1280, H = 720, BANNER_H = 72;
export type Tile = { key: string; identity: string; kind: "camera" | "screen"; x: number; y: number; w: number; h: number; fit: "cover" | "contain" };
export type PartLite = { identity: string; hasScreen: boolean };

const isRecorder = (id: string) => id.startsWith("EG_");
export const onStage = <T extends PartLite>(state: StageState, parts: T[]): T[] => parts.filter(p => !state.offstage.includes(p.identity) && !isRecorder(p.identity));

function gridRects(n: number, x0: number, y0: number, w: number, h: number, gap: number) {
  if (n === 0) return [];
  const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const cw = (w - gap * (cols - 1)) / cols, ch = (h - gap * (rows - 1)) / rows;
  // letterbox each cell to 16:9 so tiles keep their shape, centred in the cell
  const tw = Math.min(cw, (ch * 16) / 9), th = (tw * 9) / 16;
  return Array.from({ length: n }, (_, i) => {
    const r = Math.floor(i / cols), c = i % cols, inRow = r === rows - 1 ? n - cols * (rows - 1) : cols;
    const rowW = inRow * tw + (inRow - 1) * gap;                       // centre a short last row
    return { x: x0 + (w - rowW) / 2 + c * (tw + gap), y: y0 + (h - (rows * th + (rows - 1) * gap)) / 2 + r * (th + gap), w: tw, h: th };
  });
}

export function computeTiles(state: StageState, all: PartLite[]): Tile[] {
  const Hh = state.banner.visible ? H - BANNER_H : H; // tiles make room for the banner instead of hiding under it
  const parts = onStage(state, all);
  if (!parts.length) return [];
  const pad = 24, gap = 16;
  const cam = (p: PartLite, r: { x: number; y: number; w: number; h: number }, fit: Tile["fit"] = "cover"): Tile => ({ key: p.identity + ":camera", identity: p.identity, kind: "camera", fit, ...r });
  const ordered = (() => { const f = parts.find(p => p.identity === state.focus); return f ? [f, ...parts.filter(p => p !== f)] : parts; })();

  const withStrip = (main: Tile, rest: PartLite[]): Tile[] => {
    if (!rest.length) return [{ ...main, x: pad, y: pad, w: W - 2 * pad, h: Hh - 2 * pad }];
    const sw = 280, mainW = W - 3 * pad - sw;
    const sh = Math.min((sw * 9) / 16, (Hh - 2 * pad - (rest.length - 1) * gap) / rest.length);
    const top = pad + (Hh - 2 * pad - (rest.length * sh + (rest.length - 1) * gap)) / 2;
    return [{ ...main, x: pad, y: pad, w: mainW, h: Hh - 2 * pad },
      ...rest.map((p, i) => cam(p, { x: W - pad - sw, y: top + i * (sh + gap), w: sw, h: sh }))];
  };

  switch (state.layout) {
    case "custom": {
      if (!state.custom.length) return computeTiles({ ...state, layout: "grid" }, all);
      const sharer = ordered.find(p => p.hasScreen), people = [...ordered], sy = Hh / H;   // boxes shrink upward to make room for a banner
      const out: Tile[] = [];
      for (const b of state.custom) {
        const r = { x: (b.x * W) / 100, y: ((b.y * H) / 100) * sy, w: (b.w * W) / 100, h: ((b.h * H) / 100) * sy };
        if (b.kind === "screen") { if (sharer) out.push({ key: sharer.identity + ":screen", identity: sharer.identity, kind: "screen", fit: "contain", ...r }); continue; }
        const p = people.shift();
        if (p) out.push(cam(p, r));
      }
      return out;                                    // more people than boxes: the rest are heard, not seen (like solo)
    }
    case "solo": { const p = ordered[0]; return [cam(p, { x: 0, y: 0, w: W, h: H })]; } // full bleed: the banner overlays it
    case "side": {
      const two = ordered.slice(0, 2);
      if (two.length === 1) return [cam(two[0], { x: 0, y: 0, w: W, h: Hh })];
      const tw = (W - 3 * pad) / 2, th = Math.min(Hh - 2 * pad, (tw * 9) / 16 * 1.6);
      return two.map((p, i) => cam(p, { x: pad + i * (tw + pad), y: (Hh - th) / 2, w: tw, h: th }));
    }
    case "speaker": return withStrip(cam(ordered[0], { x: 0, y: 0, w: 0, h: 0 }), ordered.slice(1));
    case "screen": {
      const sharer = ordered.find(p => p.hasScreen);
      if (!sharer) return computeTiles({ ...state, layout: "speaker" }, all);  // nobody is sharing: behave like speaker
      const main: Tile = { key: sharer.identity + ":screen", identity: sharer.identity, kind: "screen", fit: "contain", x: 0, y: 0, w: 0, h: 0 };
      return withStrip(main, ordered);                                           // everyone (incl. the sharer's camera) in the strip
    }
    default: return gridRects(parts.length, pad, pad, W - 2 * pad, Hh - 2 * pad, gap).map((r, i) => cam(parts[i], r));
  }
}

export function logoBox(pos: StageState["logo"]["pos"], sizePct: number) {
  const w = (W * sizePct) / 100, m = 28;
  return { width: w, left: pos.endsWith("l") ? m : undefined, right: pos.endsWith("r") ? m : undefined, top: pos.startsWith("t") ? m : undefined, bottom: pos.startsWith("b") ? m : undefined };
}

/** Where the on-screen QR code goes: a corner like the logo, lifted above the banner (64 px high) when one is showing. */
export function qrBox(pos: StageState["qr"]["pos"], sizePct: number, bannerUp: boolean) {
  const b = logoBox(pos, sizePct);
  return bannerUp && b.bottom !== undefined ? { ...b, bottom: b.bottom + 64 } : b;
}

// ---------------- scene thumbnails ----------------
export type ThumbRect = { x: number; y: number; w: number; h: number; fill: string; kind: "camera" | "screen" | "logo" | "lower_third" | "lower_third_bar" | "banner" };
/** Stand-ins when fewer than two people are on stage (one person makes every layout look alike): three people, the first sharing a screen, so every layout shows its shape. */
export const THUMB_PEOPLE: PartLite[] = [{ identity: "thumb-a", hasScreen: true }, { identity: "thumb-b", hasScreen: false }, { identity: "thumb-c", hasScreen: false }];

/** The boxes of a small drawing of a saved scene, in stage pixels (W×H): the people on stage now (or the stand-ins),
 * plus the logo, lower third and banner where the stage puts them. Draw them over the scene's background colour. */
export function sceneThumb(state: StageState, people: PartLite[]): ThumbRect[] {
  let who = onStage(state, people);
  if (who.length < 2) who = THUMB_PEOPLE;                      // too few on stage to tell layouts apart: show the shape
  const out: ThumbRect[] = computeTiles({ ...state, offstage: [] }, who).map(t => ({ x: t.x, y: t.y, w: t.w, h: t.h, kind: t.kind, fill: t.kind === "screen" ? "#3a4150" : "#5b6170" }));
  const lg = state.logo;
  if (lg.visible && lg.url) {
    const b = logoBox(lg.pos, lg.size), h = b.width * 0.5;
    out.push({ kind: "logo", fill: "#d8dbe2", w: b.width, h, x: b.left ?? W - (b.right ?? 0) - b.width, y: b.top ?? H - (b.bottom ?? 0) - h });
  }
  if (state.lower_third.visible) {
    const y = H - (state.banner.visible ? 112 : 64) - 110;
    out.push({ kind: "lower_third", fill: "#0a0b0e", x: 56, y, w: 520, h: 110 }, { kind: "lower_third_bar", fill: state.lower_third.color, x: 56, y, w: 10, h: 110 });
  }
  if (state.banner.visible) out.push({ kind: "banner", fill: state.banner.color, x: 0, y: H - 64, w: W, h: 64 });
  return out;
}

// ---------------- scene hotkeys ----------------
export type KeyLike = { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; repeat?: boolean; target?: unknown };
/** Whether a key press happened while typing (a text box, list box or editable area), where digits are text, not hotkeys. */
export function typingIn(target: unknown): boolean {
  const t = target as { tagName?: string; isContentEditable?: boolean; type?: string } | null;
  if (!t || typeof t.tagName !== "string") return false;
  if (t.isContentEditable) return true;
  if (t.tagName === "TEXTAREA" || t.tagName === "SELECT") return true;
  return t.tagName === "INPUT" && !["button", "checkbox", "radio", "range", "color", "submit", "reset"].includes(t.type ?? "text");
}
/** The saved scene a key switches to: 1–9 pick the first nine scenes in list order. No modifier keys, no held-down
 * repeats, never while typing; null when the key does nothing. */
export function sceneForKey(e: KeyLike, count: number): number | null {
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || typingIn(e.target)) return null;
  if (!/^[1-9]$/.test(e.key)) return null;
  const i = Number(e.key) - 1;
  return i < count ? i : null;
}

/** The list with item i moved by delta (-1 up, +1 down); unchanged at the ends. */
export function moved<T>(list: readonly T[], i: number, delta: number): T[] {
  const j = i + delta;
  if (i < 0 || i >= list.length || j < 0 || j >= list.length) return [...list];
  const out = [...list];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}
