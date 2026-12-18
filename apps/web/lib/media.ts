export type MediaFilter = "all" | "video" | "audio" | "image" | "render";
export const MEDIA_FILTER_LABELS: Record<MediaFilter, string> = { all: "All media", video: "Video", audio: "Audio", image: "Images", render: "Exports" };
export const isMediaFilter = (v: string): v is MediaFilter => v in MEDIA_FILTER_LABELS;

/** Filter the media library by kind and by a search: every word must appear in the file name or one of its tags
 *  (case-insensitive). A word starting with # must match a whole tag, with "-" standing for a space ("#b-roll" also finds "b roll").
 *  "render" means files made by this app's own exports. */
export function filterAssets<A extends { filename: string; media_type: string; source?: string; tags?: string[] }>(assets: A[], query: string, kind: MediaFilter): A[] {
  const words = query.toLowerCase().split(/\s+/).filter(w => w && w !== "#");
  return assets.filter(a => {
    if (kind === "render" ? a.source !== "render" : kind !== "all" && a.media_type !== kind) return false;
    const n = a.filename.toLowerCase();
    const tags = a.tags ?? [];
    return words.every(w => {
      if (w.startsWith("#")) { const t = w.slice(1); return tags.some(g => g === t || g.replace(/ /g, "-") === t); }
      return n.includes(w) || tags.some(g => g.includes(w));
    });
  });
}

/** The search word that finds exactly one tag (spaces become "-" so the tag stays one word). */
export const tagQuery = (tag: string) => "#" + tag.replace(/ /g, "-");

/** Every tag used in the library with how many files carry it, most used first, then A–Z. */
export function tagCounts(assets: { tags?: string[] }[]): [string, number][] {
  const m = new Map<string, number>();
  for (const a of assets) for (const t of new Set(a.tags ?? [])) m.set(t, (m.get(t) ?? 0) + 1);
  return [...m].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/** Turn what was typed in the tag box ("B-roll, intro  shot,") into the list to send; the server re-checks it. */
export function parseTagInput(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(",")) { const t = raw.trim().split(/\s+/).join(" ").toLowerCase(); if (t && !out.includes(t)) out.push(t); }
  return out;
}

export type MediaSort = "newest" | "oldest" | "name" | "size" | "duration";
export const MEDIA_SORT_LABELS: Record<MediaSort, string> = { newest: "Newest first", oldest: "Oldest first", name: "Name A–Z", size: "Largest first", duration: "Longest first" };
export const isMediaSort = (v: string): v is MediaSort => v in MEDIA_SORT_LABELS;

/** Order the media list. The server sends newest first, so "newest" keeps that order and "oldest" reverses it. Ties keep the server order. */
export function sortAssets<A extends { filename: string; size?: number; meta?: { duration?: number } }>(assets: A[], key: MediaSort): A[] {
  const idx = new Map(assets.map((a, i) => [a, i]));
  const tie = (a: A, b: A) => idx.get(a)! - idx.get(b)!;
  const list = [...assets];
  if (key === "oldest") return list.reverse();
  if (key === "name") return list.sort((a, b) => a.filename.localeCompare(b.filename, undefined, { numeric: true, sensitivity: "base" }) || tie(a, b));
  if (key === "size") return list.sort((a, b) => (b.size ?? 0) - (a.size ?? 0) || tie(a, b));
  if (key === "duration") return list.sort((a, b) => (b.meta?.duration ?? 0) - (a.meta?.duration ?? 0) || tie(a, b));
  return list;
}
