import test from "node:test";
import assert from "node:assert/strict";
import { ENHANCE_MAX_GAIN, ENHANCE_MIN_GAIN, ENHANCE_TARGET_DB, levelStep, rmsDb } from "./enhance.ts";

const db = (g: number) => 20 * Math.log10(g);

test("level of a block of samples", () => {
  assert.equal(rmsDb(new Float32Array(100)), -Infinity);
  assert.ok(Math.abs(rmsDb(new Float32Array(100).fill(1)) - 0) < 1e-9, "full scale is 0 dB");
  const sine = Float32Array.from({ length: 4800 }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 440 * i) / 48000));
  assert.ok(Math.abs(rmsDb(sine) - -9.03) < 0.05, `a 0.5 sine is about -9 dB: ${rmsDb(sine)}`);
});

test("levelling steers a quiet voice up and a loud one down, slowly", () => {
  let g = 1;
  for (let i = 0; i < 60; i++) g = levelStep(g, -28 + db(1));        // a quiet voice at -28 dB (measured before the gain)
  assert.ok(Math.abs(db(g) - (ENHANCE_TARGET_DB + 28)) < 0.5, `settles near +12 dB: ${db(g)}`);
  const first = levelStep(1, -28);
  assert.ok(db(first) > 0.5 && db(first) < 3, `one step only moves part of the way: ${db(first)}`);
  let h = 1;
  for (let i = 0; i < 60; i++) h = levelStep(h, -8);
  assert.ok(Math.abs(db(h) - -8) < 0.5, `a loud voice comes down: ${db(h)}`);
});

test("limits and pauses", () => {
  let g = 1;
  for (let i = 0; i < 200; i++) g = levelStep(g, -45);
  assert.ok(g <= ENHANCE_MAX_GAIN + 1e-9 && g > ENHANCE_MAX_GAIN * 0.95, "at most +12 dB");
  let h = 1;
  for (let i = 0; i < 200; i++) h = levelStep(h, 6);
  assert.ok(h >= ENHANCE_MIN_GAIN - 1e-9 && h < ENHANCE_MIN_GAIN * 1.05, "at least -12 dB");
  assert.equal(levelStep(2, -70), 2, "a pause keeps the gain, so background noise isn't pumped up");
  assert.equal(levelStep(2, -Infinity), 2);
});
