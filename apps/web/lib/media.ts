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

export type CaptionInfo = { status: string; progress: number; count: number } | null | undefined;

/** The small caption badge for a file in the media lists, or null when it has no transcript. */
export function captionBadge(c: CaptionInfo): { label: string; tone: "busy" | "ok" | "bad"; title: string } | null {
  if (!c) return null;
  if (c.status === "queued") return { label: "CC queued", tone: "busy", title: "Captions are waiting their turn" };
  if (c.status === "running") return { label: `CC ${Math.round(Math.min(1, Math.max(0, c.progress)) * 100)}%`, tone: "busy", title: "Transcribing speech" };
  if (c.status === "ready") return { label: "CC", tone: "ok", title: `${c.count} caption${c.count === 1 ? "" : "s"} ready` };
  if (c.status === "failed") return { label: "CC failed", tone: "bad", title: "Transcription failed: open the file's clip in the editor to retry" };
  return null;
}

type ProxyAsset = { media_type: string; meta?: { height?: number; proxy?: string } };
const PROXY_MIN_HEIGHT = 720; // matches the server: only taller videos get a light preview copy

/** True while a large video's light preview copy is still being made (also for files from before proxies had a state). */
export const proxyWaiting = (a: ProxyAsset) => a.media_type === "video" && (a.meta?.height ?? 0) > PROXY_MIN_HEIGHT && (!a.meta?.proxy || a.meta.proxy === "pending");

/** Badge for a large video's preview copy: shown while it is being made and when it failed; nothing once ready. */
export function proxyBadge(a: ProxyAsset): { label: string; tone: "busy" | "bad"; title: string } | null {
  if (proxyWaiting(a)) return { label: "Preview…", tone: "busy", title: "Making a light preview copy; the full file is used until it is ready" };
  if (a.media_type === "video" && a.meta?.proxy === "failed")
    return { label: "Preview copy failed", tone: "bad", title: "The light preview copy could not be made; the editor plays the full file (it may be slow)" };
  return null;
}

/** True while any file's captions are still being made (the lists refresh until they finish). */
export const captionsPending = (assets: { captions?: CaptionInfo }[]) => assets.some(a => a.captions?.status === "queued" || a.captions?.status === "running");

/** Why the media list is empty although the library is not: names the search and the kind filter in force. */
export function noMatchText(query: string, kind: MediaFilter): string {
  const q = query.trim();
  const k = { all: "", video: "video", audio: "audio", image: "image", render: "export" }[kind];
  const none = { all: "", video: "No video files.", audio: "No audio files.", image: "No images.", render: "No exports yet." }[kind];
  if (q && k) return `No ${k} matches "${q}".`;
  if (q) return `No media matches "${q}".`;
  return none || "No media matches.";
}

/** The drag type a media file carries when it is dragged from a media list (onto the timeline or a folder button). */
export const MEDIA_DRAG = "application/x-dy-asset";

/** Files dropped from the computer: which can go into the library (video, audio or image, by type or by extension when the
 * browser gives no type), and the names of those that cannot. At most `max` are taken; the rest are listed as skipped. */
const MEDIA_EXT = /\.(mp4|mov|m4v|webm|mkv|avi|mp3|wav|m4a|aac|ogg|flac|opus|png|jpe?g|gif|webp)$/i;
export function pickDropped<F extends { name: string; type: string }>(files: F[], max = 10): { ok: F[]; skipped: string[] } {
  const ok: F[] = [], skipped: string[] = [];
  for (const f of files) {
    const media = /^(video|audio|image)\//.test(f.type) || (!f.type && MEDIA_EXT.test(f.name));
    if (media && ok.length < max) ok.push(f); else skipped.push(f.name);
  }
  return { ok, skipped };
}
