export type MediaFilter = "all" | "video" | "audio" | "image" | "render";
export const MEDIA_FILTER_LABELS: Record<MediaFilter, string> = { all: "All media", video: "Video", audio: "Audio", image: "Images", render: "Exports" };
export const isMediaFilter = (v: string): v is MediaFilter => v in MEDIA_FILTER_LABELS;

/** Filter the media library by file name (case-insensitive, every word must appear) and by kind. "render" means files made by this app's own exports. */
export function filterAssets<A extends { filename: string; media_type: string; source?: string }>(assets: A[], query: string, kind: MediaFilter): A[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return assets.filter(a => {
    if (kind === "render" ? a.source !== "render" : kind !== "all" && a.media_type !== kind) return false;
    const n = a.filename.toLowerCase();
    return words.every(w => n.includes(w));
  });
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
