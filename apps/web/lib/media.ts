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
