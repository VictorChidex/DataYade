/** Editor preferences kept in this browser between visits (never sensitive: no tokens, no project data). */
export type Prefs = { snap: boolean; pps: number; captionStyle: string };
export const PREFS_KEY = "dy_editor_prefs";
export const DEFAULT_PREFS: Prefs = { snap: true, pps: 60, captionStyle: "classic" };

/** Read saved preferences defensively: anything missing, of the wrong type, out of range or unknown falls back to the default for that field. */
export function parsePrefs(raw: string | null | undefined, styles: string[]): Prefs {
  let o: Record<string, unknown> = {};
  try { const v = raw ? JSON.parse(raw) : null; if (v && typeof v === "object" && !Array.isArray(v)) o = v as Record<string, unknown>; } catch { /* corrupt: use defaults */ }
  const pps = typeof o.pps === "number" && Number.isFinite(o.pps) ? Math.min(240, Math.max(10, Math.round(o.pps))) : DEFAULT_PREFS.pps;
  return {
    snap: typeof o.snap === "boolean" ? o.snap : DEFAULT_PREFS.snap,
    pps,
    captionStyle: typeof o.captionStyle === "string" && styles.includes(o.captionStyle) ? o.captionStyle : DEFAULT_PREFS.captionStyle,
  };
}

export const serializePrefs = (p: Prefs): string => JSON.stringify({ snap: p.snap, pps: p.pps, captionStyle: p.captionStyle });

export function loadPrefs(styles: string[]): Prefs {
  try { return parsePrefs(typeof localStorage !== "undefined" ? localStorage.getItem(PREFS_KEY) : null, styles); } catch { return { ...DEFAULT_PREFS }; }
}
/** Merge a change into the saved preferences. Storage being full or blocked is ignored (the setting just is not remembered). */
export function savePrefs(patch: Partial<Prefs>, styles: string[]): void {
  try { if (typeof localStorage !== "undefined") localStorage.setItem(PREFS_KEY, serializePrefs({ ...loadPrefs(styles), ...patch })); } catch { /* not remembered */ }
}
