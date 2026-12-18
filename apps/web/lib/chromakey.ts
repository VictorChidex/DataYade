/** Chroma key for the editor preview, following FFmpeg's `chromakey` filter (what the export uses): a pixel's distance
 * from the key colour is measured in the colour (U/V) plane only, so shading of the green screen doesn't matter;
 * below `similarity` it is removed, and over the next `blend` it fades back in. FFmpeg averages a 3×3 neighbourhood for
 * subsampled video; the preview works per pixel, so edges can differ slightly. */

/** U and V (BT.601, video range) of an RGB colour, as FFmpeg computes them for the key colour. */
export function rgbToUV(r: number, g: number, b: number): [number, number] {
  return [(-0.148 * r - 0.291 * g + 0.439 * b) + 128, (0.439 * r - 0.368 * g - 0.071 * b) + 128];
}

export function hexToRgb(hex: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** Opacity (0–1) a pixel keeps. */
export function keyAlpha(u: number, v: number, keyU: number, keyV: number, similarity: number, blend: number): number {
  const du = u - keyU, dv = v - keyV;
  const diff = Math.sqrt((du * du + dv * dv) / (255 * 255 * 2));
  if (blend > 0.0001) return Math.min(1, Math.max(0, (diff - similarity) / blend));
  return diff > similarity ? 1 : 0;
}

/** Despill, as FFmpeg's `despill` filter with mix 0.5: the screen channel (green, or blue for a blue key) is lowered
 * by how far it rises above the average of the other two, times `amount` (0–1). Changes rgb in place. */
export function despillPixel(rgb: [number, number, number], blueScreen: boolean, amount: number): [number, number, number] {
  const [r, g, b] = rgb;
  if (blueScreen) { const spill = Math.max(0, b - (r + g) / 2); return [r, g, Math.max(0, b - spill * amount)]; }
  const spill = Math.max(0, g - (r + b) / 2);
  return [r, Math.max(0, g - spill * amount), b];
}

/** Keys an RGBA image in place (as from canvas getImageData), then removes spill from what is kept when `despill` > 0.
 * Returns false if the colour isn't valid. */
export function applyKey(data: Uint8ClampedArray, hex: string, similarity: number, blend: number, despill = 0): boolean {
  const rgb = hexToRgb(hex);
  if (!rgb) return false;
  const [ku, kv] = rgbToUV(...rgb), blueScreen = rgb[2] > rgb[1];   // same choice as the export
  for (let i = 0; i < data.length; i += 4) {
    const [u, v] = rgbToUV(data[i], data[i + 1], data[i + 2]);
    const a = keyAlpha(u, v, ku, kv, similarity, blend);
    if (a < 1) data[i + 3] = Math.round(data[i + 3] * a);
    if (despill > 0 && a > 0) {
      const [r, g, b] = despillPixel([data[i], data[i + 1], data[i + 2]], blueScreen, despill);
      data[i] = r; data[i + 1] = g; data[i + 2] = b;
    }
  }
  return true;
}

/** The backdrop colour of a frame, for "Detect": the most common colour around the edges (the outer 12% of each side),
 * where a green screen usually is, averaged within its bucket. Returns null when the edges have no clear main colour
 * (under 30% of edge pixels share it) or the image is empty. */
export function edgeColour(data: Uint8ClampedArray, w: number, h: number): string | null {
  const bw = Math.max(1, Math.round(w * 0.12)), bh = Math.max(1, Math.round(h * 0.12));
  const buckets = new Map<number, { n: number; r: number; g: number; b: number }>();
  let total = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (x >= bw && x < w - bw && y >= bh && y < h - bh) continue;
    const i = (y * w + x) * 4;
    if (data[i + 3] < 128) continue;
    const r = data[i], g = data[i + 1], b = data[i + 2];
    const k = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);   // 16 levels a channel
    const e = buckets.get(k) ?? { n: 0, r: 0, g: 0, b: 0 };
    e.n++; e.r += r; e.g += g; e.b += b; buckets.set(k, e); total++;
  }
  let best: { n: number; r: number; g: number; b: number } | null = null;
  for (const e of buckets.values()) if (!best || e.n > best.n) best = e;
  if (!best || best.n < total * 0.3) return null;
  const hx = (v: number) => Math.round(v / best!.n).toString(16).padStart(2, "0");
  return `#${hx(best.r)}${hx(best.g)}${hx(best.b)}`;
}
