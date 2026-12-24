/** Editor preferences kept in this browser between visits (never sensitive: no tokens, no project data). */
export type Prefs = { snap: boolean; pps: number; captionStyle: string; projectSort: string; mediaFilter: string; follow: boolean; followCentre: boolean; chapters: boolean; mediaSort: string; silenceLevel: string; silenceLeave: number; snapPx: number; cutAll: boolean; captionWords: number; captionHighlight: string; loudness: string; artist: string; album: string;
  // the thumbnail maker's last choices (the size key and font are checked against the editor's lists when applied)
  thumbPos: string; thumbSide: string; thumbLook: string; thumbColor: string; thumbSubColor: string; thumbFont: string; thumbBold: boolean; thumbSize: string; thumbEdge: string;
  // the speed ramp's shape and whether other tracks follow it
  rampCurve: string; rampAll: boolean;
  // a caption style of your own (lib/captions.ts encodeCaptionStyle; checked again when it is used)
  captionMine: string };
/** Allowed values, kept here so every caller validates the same way (a test checks they match lib/projects.ts and lib/media.ts). */
export const PROJECT_SORTS = ["recent", "oldest", "name", "name-desc"];
export const MEDIA_FILTERS = ["all", "video", "audio", "image", "render"];
export const MEDIA_SORTS = ["newest", "oldest", "name", "size", "duration"];
/** Silences panel: sensitivity levels and how much of each pause to leave (seconds). */
export const SILENCE_LEVELS = ["gentle", "normal", "tight"];
export const SILENCE_LEAVES = [0, 0.2, 0.4, 0.8];
/** How close (in screen pixels) a dragged clip must come to a snap point to jump to it. */
export const SNAP_DISTANCES = [4, 8, 16, 24];
/** Export loudness targets ("" = as mixed); the server lists the same keys at GET /workspaces/{id}/loudness-targets. */
export const LOUDNESS_TARGETS: { key: string; label: string }[] = [
  { key: "", label: "Loudness: as mixed" }, { key: "podcast", label: "Podcast (-16 LUFS)" },
  { key: "youtube", label: "YouTube / social (-14 LUFS)" }, { key: "broadcast", label: "TV broadcast (-23 LUFS)" }];
/** The artist / show name for an export's tags: one line, at most 120 characters (the server trims the same way). */
export const cleanArtist = (s: string) => s.replace(/[\x00-\x1f\x7f]/g, " ").replace(/\s+/g, " ").trimStart().slice(0, 120);
export const THUMB_POSITIONS = ["top", "center", "bottom"];
export const THUMB_SIDES = ["left", "center", "right"];
export const THUMB_LOOKS = ["box", "outline", "shadow"];
export const RAMP_CURVES = ["linear", "smooth", "in", "out"];
export const PREFS_KEY = "dy_editor_prefs";
export const DEFAULT_PREFS: Prefs = { snap: true, pps: 60, captionStyle: "classic", projectSort: "recent", mediaFilter: "all", follow: true, followCentre: false, chapters: true, mediaSort: "newest", silenceLevel: "normal", silenceLeave: 0, snapPx: 8, cutAll: false, captionWords: 0, captionHighlight: "", loudness: "", artist: "", album: "", thumbPos: "bottom", thumbSide: "center", thumbLook: "box", thumbColor: "#ffffff", thumbSubColor: "", thumbFont: "", thumbBold: false, thumbSize: "", thumbEdge: "#000000", rampCurve: "linear", rampAll: false, captionMine: "" };

const pick = (v: unknown, allowed: string[], d: string) => typeof v === "string" && allowed.includes(v) ? v : d;

/** Read saved preferences defensively: anything missing, of the wrong type, out of range or unknown falls back to the default for that field. */
export function parsePrefs(raw: string | null | undefined, styles: string[]): Prefs {
  let o: Record<string, unknown> = {};
  try { const v = raw ? JSON.parse(raw) : null; if (v && typeof v === "object" && !Array.isArray(v)) o = v as Record<string, unknown>; } catch { /* corrupt: use defaults */ }
  const pps = typeof o.pps === "number" && Number.isFinite(o.pps) ? Math.min(240, Math.max(10, Math.round(o.pps))) : DEFAULT_PREFS.pps;
  return {
    snap: typeof o.snap === "boolean" ? o.snap : DEFAULT_PREFS.snap,
    pps,
    // with no style list (pages that don't show captions), a sane-looking key is kept as it is, not reset: the captions
    // panel checks it against the real list when it reads it
    captionStyle: typeof o.captionStyle === "string" && (styles.length ? styles.includes(o.captionStyle) : /^[a-z0-9-]{1,40}$/.test(o.captionStyle)) ? o.captionStyle : DEFAULT_PREFS.captionStyle,
    projectSort: typeof o.projectSort === "string" && PROJECT_SORTS.includes(o.projectSort) ? o.projectSort : DEFAULT_PREFS.projectSort,
    mediaFilter: typeof o.mediaFilter === "string" && MEDIA_FILTERS.includes(o.mediaFilter) ? o.mediaFilter : DEFAULT_PREFS.mediaFilter,
    follow: typeof o.follow === "boolean" ? o.follow : DEFAULT_PREFS.follow,
    followCentre: typeof o.followCentre === "boolean" ? o.followCentre : DEFAULT_PREFS.followCentre,
    chapters: typeof o.chapters === "boolean" ? o.chapters : DEFAULT_PREFS.chapters,
    mediaSort: typeof o.mediaSort === "string" && MEDIA_SORTS.includes(o.mediaSort) ? o.mediaSort : DEFAULT_PREFS.mediaSort,
    silenceLevel: typeof o.silenceLevel === "string" && SILENCE_LEVELS.includes(o.silenceLevel) ? o.silenceLevel : DEFAULT_PREFS.silenceLevel,
    silenceLeave: typeof o.silenceLeave === "number" && SILENCE_LEAVES.includes(o.silenceLeave) ? o.silenceLeave : DEFAULT_PREFS.silenceLeave,
    captionWords: typeof o.captionWords === "number" && [0, 1, 2, 3, 5].includes(o.captionWords) ? o.captionWords : DEFAULT_PREFS.captionWords,
    captionHighlight: typeof o.captionHighlight === "string" && /^(#[0-9a-f]{6})?$/.test(o.captionHighlight) ? o.captionHighlight : DEFAULT_PREFS.captionHighlight,
    cutAll: typeof o.cutAll === "boolean" ? o.cutAll : DEFAULT_PREFS.cutAll,
    snapPx: typeof o.snapPx === "number" && SNAP_DISTANCES.includes(o.snapPx) ? o.snapPx : DEFAULT_PREFS.snapPx,
    loudness: typeof o.loudness === "string" && LOUDNESS_TARGETS.some(t => t.key === o.loudness) ? o.loudness : DEFAULT_PREFS.loudness,
    artist: typeof o.artist === "string" ? cleanArtist(o.artist) : DEFAULT_PREFS.artist,
    album: typeof o.album === "string" ? cleanArtist(o.album).trim() : DEFAULT_PREFS.album,
    thumbPos: pick(o.thumbPos, THUMB_POSITIONS, DEFAULT_PREFS.thumbPos),
    thumbSide: pick(o.thumbSide, THUMB_SIDES, DEFAULT_PREFS.thumbSide),
    thumbLook: pick(o.thumbLook, THUMB_LOOKS, DEFAULT_PREFS.thumbLook),
    thumbColor: typeof o.thumbColor === "string" && /^#[0-9a-f]{6}$/i.test(o.thumbColor) ? o.thumbColor.toLowerCase() : DEFAULT_PREFS.thumbColor,
    thumbSubColor: typeof o.thumbSubColor === "string" && /^(#[0-9a-f]{6})?$/i.test(o.thumbSubColor) ? o.thumbSubColor.toLowerCase() : DEFAULT_PREFS.thumbSubColor,
    // installed families only (a library or uploaded font belongs to one workspace and may be gone)
    thumbFont: typeof o.thumbFont === "string" && /^[a-z0-9]{0,40}$/.test(o.thumbFont) ? o.thumbFont : DEFAULT_PREFS.thumbFont,
    thumbBold: typeof o.thumbBold === "boolean" ? o.thumbBold : DEFAULT_PREFS.thumbBold,
    thumbSize: typeof o.thumbSize === "string" && /^[a-z0-9-]{0,30}$/.test(o.thumbSize) ? o.thumbSize : DEFAULT_PREFS.thumbSize,
    thumbEdge: typeof o.thumbEdge === "string" && /^#[0-9a-f]{6}$/i.test(o.thumbEdge) ? o.thumbEdge.toLowerCase() : DEFAULT_PREFS.thumbEdge,
    rampCurve: pick(o.rampCurve, RAMP_CURVES, DEFAULT_PREFS.rampCurve),
    rampAll: typeof o.rampAll === "boolean" ? o.rampAll : DEFAULT_PREFS.rampAll,
    captionMine: typeof o.captionMine === "string" && o.captionMine.length <= 200 && /^[a-z0-9#.|_-]*$/.test(o.captionMine) ? o.captionMine : DEFAULT_PREFS.captionMine,
  };
}

export const serializePrefs = (p: Prefs): string => JSON.stringify({ snap: p.snap, pps: p.pps, captionStyle: p.captionStyle, projectSort: p.projectSort, mediaFilter: p.mediaFilter, follow: p.follow, followCentre: p.followCentre, chapters: p.chapters, mediaSort: p.mediaSort, silenceLevel: p.silenceLevel, silenceLeave: p.silenceLeave, snapPx: p.snapPx, cutAll: p.cutAll, captionWords: p.captionWords, captionHighlight: p.captionHighlight, loudness: p.loudness, artist: p.artist, album: p.album,
  thumbPos: p.thumbPos, thumbSide: p.thumbSide, thumbLook: p.thumbLook, thumbColor: p.thumbColor, thumbSubColor: p.thumbSubColor, thumbFont: p.thumbFont, thumbBold: p.thumbBold, thumbSize: p.thumbSize, thumbEdge: p.thumbEdge, rampCurve: p.rampCurve, rampAll: p.rampAll, captionMine: p.captionMine });

export function loadPrefs(styles: string[]): Prefs {
  try { return parsePrefs(typeof localStorage !== "undefined" ? localStorage.getItem(PREFS_KEY) : null, styles); } catch { return { ...DEFAULT_PREFS }; }
}
/** Merge a change into the saved preferences. Storage being full or blocked is ignored (the setting just is not remembered).
 *  When a pusher is set (the editor sets one), the whole set is also sent to the account, at most once a second. */
export function savePrefs(patch: Partial<Prefs>, styles: string[]): void {
  const next = { ...loadPrefs(styles), ...patch };
  try { if (typeof localStorage !== "undefined") localStorage.setItem(PREFS_KEY, serializePrefs(next)); } catch { /* not remembered */ }
  if (pusher) {
    if (pushTimer) clearTimeout(pushTimer);
    pushTimer = setTimeout(() => { pushTimer = null; pusher?.(JSON.parse(serializePrefs(next))).catch(() => { /* kept in this browser */ }); }, 1000);
  }
}

type Pusher = (prefs: Record<string, unknown>) => Promise<unknown>;
let pusher: Pusher | null = null;
let pushTimer: ReturnType<typeof setTimeout> | null = null;
/** Where savePrefs also sends the preferences (the account), or null to keep them in this browser only. */
export function setPrefsPusher(fn: Pusher | null): void { pusher = fn; }

/** Bring the account's preferences into this browser: if the account has some, they win (checked like the local copy)
 *  and replace it; if it has none yet, this browser's are sent up so the account starts with them. A failure leaves
 *  the local copy as it is. */
export async function syncPrefsFromAccount(styles: string[], get: () => Promise<unknown>, put: Pusher): Promise<Prefs> {
  const local = loadPrefs(styles);
  let remote: unknown;
  try { remote = await get(); } catch { return local; }
  if (remote && typeof remote === "object" && !Array.isArray(remote) && Object.keys(remote).length) {
    const p = parsePrefs(JSON.stringify(remote), styles);
    try { if (typeof localStorage !== "undefined") localStorage.setItem(PREFS_KEY, serializePrefs(p)); } catch { /* not remembered here */ }
    return p;
  }
  try { await put(JSON.parse(serializePrefs(local))); } catch { /* kept in this browser */ }
  return local;
}
