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

/** Keys an RGBA image in place (as from canvas getImageData). Returns false if the colour isn't valid. */
export function applyKey(data: Uint8ClampedArray, hex: string, similarity: number, blend: number): boolean {
  const rgb = hexToRgb(hex);
  if (!rgb) return false;
  const [ku, kv] = rgbToUV(...rgb);
  for (let i = 0; i < data.length; i += 4) {
    const [u, v] = rgbToUV(data[i], data[i + 1], data[i + 2]);
    const a = keyAlpha(u, v, ku, kv, similarity, blend);
    if (a < 1) data[i + 3] = Math.round(data[i + 3] * a);
  }
  return true;
}
