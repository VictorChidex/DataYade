import test from "node:test";
import assert from "node:assert/strict";
import { applyKey, despillPixel, edgeColour, hexToRgb, keyAlpha, rgbToUV } from "./chromakey.ts";

const px = (...rgbs: [number, number, number][]) => new Uint8ClampedArray(rgbs.flatMap(([r, g, b]) => [r, g, b, 255]));
const alphas = (d: Uint8ClampedArray) => Array.from({ length: d.length / 4 }, (_, i) => d[i * 4 + 3]);

test("green is removed, other colours stay (default similarity 0.15, blend 0.05)", () => {
  const d = px([0, 255, 0], [0, 180, 0], [255, 0, 0], [0, 0, 255], [255, 255, 255], [128, 128, 128], [230, 190, 160]);
  assert.equal(applyKey(d, "#00ff00", 0.15, 0.05), true);
  const a = alphas(d);
  assert.equal(a[0], 0, "pure green");
  assert.equal(a[1], 0, "darker green: shade doesn't matter, only the colour");
  assert.deepEqual(a.slice(2), [255, 255, 255, 255, 255], "red, blue, white, grey and skin tone are kept");
});

test("similarity and blend", () => {
  const [ku, kv] = rgbToUV(0, 255, 0);
  const [u, v] = rgbToUV(90, 200, 90);      // a greyish green
  const tight = keyAlpha(u, v, ku, kv, 0.05, 0), loose = keyAlpha(u, v, ku, kv, 0.4, 0);
  assert.equal(tight, 1); assert.equal(loose, 0);
  const mid = keyAlpha(u, v, ku, kv, 0.1, 0.5);
  assert.ok(mid > 0 && mid < 1, `blend gives a soft edge (${mid})`);
  assert.equal(keyAlpha(ku, kv, ku, kv, 0, 0), 0, "the key colour itself, at similarity 0");
});

test("colour parsing", () => {
  assert.deepEqual(hexToRgb("#0000ff"), [0, 0, 255]);
  assert.deepEqual(hexToRgb("00FF00"), [0, 255, 0]);
  assert.equal(hexToRgb("green"), null);
  assert.equal(applyKey(px([0, 255, 0]), "", 0.15, 0.05), false, "no colour: nothing keyed");
  const [u, v] = rgbToUV(128, 128, 128);
  assert.ok(Math.abs(u - 128) < 1 && Math.abs(v - 128) < 1, "grey sits at the centre of the colour plane");
});

test("Detect finds the backdrop colour from the edges", () => {
  const w = 50, h = 30, d = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4, inner = x > 12 && x < 38 && y > 6 && y < 24;
    const [r, g, b] = inner ? [200, 150, 120] : [40 + ((x + y) % 3), 170 + (x % 2), 60];   // a person on a slightly uneven, dull green
    d[i] = r; d[i + 1] = g; d[i + 2] = b; d[i + 3] = 255;
  }
  const c = edgeColour(d, w, h)!;
  const [r, g, b] = [1, 3, 5].map(k => parseInt(c.slice(k, k + 2), 16));
  assert.ok(Math.abs(r - 41) <= 2 && Math.abs(g - 170) <= 2 && b === 60, c);
  // the detected colour then keys that backdrop but keeps the person
  const k = new Uint8ClampedArray(d); applyKey(k, c, 0.15, 0.05);
  assert.equal(k[3], 0, "backdrop removed");
  assert.equal(k[((15 * w) + 25) * 4 + 3], 255, "person kept");
});

test("Detect gives up when the edges have no main colour", () => {
  const w = 20, h = 20, d = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < w * h; i++) { d[i * 4] = (i * 37) % 256; d[i * 4 + 1] = (i * 91) % 256; d[i * 4 + 2] = (i * 53) % 256; d[i * 4 + 3] = 255; }
  assert.equal(edgeColour(d, w, h), null);
  assert.equal(edgeColour(new Uint8ClampedArray(0), 0, 0), null);
});

test("despill takes the screen's cast off the subject (as the export's despill filter)", () => {
  assert.deepEqual(despillPixel([200, 240, 200], false, 1), [200, 200, 200], "green cast removed");
  assert.deepEqual(despillPixel([200, 240, 200], false, 0.5), [200, 220, 200], "half strength");
  assert.deepEqual(despillPixel([230, 190, 160], false, 1), [230, 190, 160], "no cast: skin tone untouched");
  assert.deepEqual(despillPixel([180, 180, 230], true, 1), [180, 180, 180], "blue screen: blue is lowered");
  const d = new Uint8ClampedArray([0, 255, 0, 255, 200, 240, 200, 255]);
  applyKey(d, "#00ff00", 0.15, 0.05, 1);
  assert.equal(d[3], 0, "backdrop still removed");
  assert.deepEqual([...d.slice(4)], [200, 200, 200, 255], "subject kept and cleaned");
});
