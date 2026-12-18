import test from "node:test";
import assert from "node:assert/strict";
import { applyKey, hexToRgb, keyAlpha, rgbToUV } from "./chromakey.ts";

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
