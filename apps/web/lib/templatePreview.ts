// A small picture of what a template or starter holds, for the dashboard: the frame's shape with the titles shown at the
// first moment any title is on screen, and a strip with each track's clips and the markers. A sketch, not a render:
// fonts, effects and media pictures aren't drawn.
import * as T from "./timeline.ts";

export type PreviewText = { content: string; y: number; size: number; color: string; box: boolean };
export type Preview = { w: number; h: number; texts: PreviewText[]; rows: { kind: string; bars: { x: number; w: number }[] }[]; markers: number[] };

const PLACE = { top: 0.12, center: 0.5, bottom: 0.88 } as const;

/** The preview of a timeline document, or null when it isn't one (an empty or broken document). */
export function previewOf(doc: unknown): Preview | null {
  const tl = doc as Partial<T.Timeline> | null;
  if (!tl || typeof tl !== "object" || !Array.isArray(tl.tracks) || !(Number(tl.width) > 0) || !(Number(tl.height) > 0)) return null;
  const tracks = tl.tracks.filter(t => t && Array.isArray(t.clips));
  const markers = (Array.isArray(tl.markers) ? tl.markers : []).map(m => Number(m?.t)).filter(t => Number.isFinite(t) && t >= 0);
  const clips = tracks.flatMap(t => t.clips);
  const end = Math.max(1, ...clips.map(c => (Number(c.start) || 0) + (Number(c.duration) || 0)), ...markers.map(t => t + 1));
  const titles = clips.filter(c => c.text && typeof c.text.content === "string");
  const at = titles.length ? Math.min(...titles.map(c => Number(c.start) || 0)) : 0;
  const texts = titles.filter(c => c.start <= at + 1e-6 && c.start + c.duration > at).slice(0, 4).map(c => {
    const tx = c.text!;
    const y = (PLACE[tx.position] ?? 0.5) + (Number(tx.offset_y) || 0);
    return { content: tx.content.split("\n")[0].slice(0, 40), y: Math.min(0.95, Math.max(0.05, y)), size: Math.min(0.2, Math.max(0.02, (Number(tx.size) || 64) / 1080)),
      color: /^#[0-9a-f]{6}$/i.test(tx.color ?? "") ? tx.color : "#ffffff", box: !!tx.box };
  });
  const rows = tracks.slice(0, 6).map(t => ({ kind: t.kind, bars: t.clips.slice(0, 40).map(c => ({ x: Math.max(0, c.start) / end, w: Math.max(0.01, c.duration / end) })) }));
  return { w: Number(tl.width), h: Number(tl.height), texts, rows, markers: markers.slice(0, 20).map(t => Math.min(1, t / end)) };
}
