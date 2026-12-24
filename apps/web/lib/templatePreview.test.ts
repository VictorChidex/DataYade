import { test } from "node:test";
import assert from "node:assert/strict";
import { previewOf } from "./templatePreview.ts";

const doc = {
  version: 1, width: 1080, height: 1920, fps: 30,
  tracks: [
    { id: "V1", kind: "video", clips: [{ id: "v", asset_id: "a", start: 0, duration: 20, in_point: 0, speed: 1, volume: 1, muted: false }] },
    { id: "T1", kind: "text", clips: [
      { id: "hook", start: 0, duration: 3, text: { content: "Your hook\nsecond line", size: 108, position: "top", box: false, offset_y: 0.08, color: "#ffcc00" } },
      { id: "cta", start: 27, duration: 3, text: { content: "Follow", size: 80, position: "center", box: true } }] }],
  markers: [{ t: 0 }, { t: 15 }],
};

test("a template's preview shows its shape, the first titles and a strip of its clips and markers", () => {
  const p = previewOf(doc)!;
  assert.deepEqual([p.w, p.h], [1080, 1920]);
  assert.deepEqual(p.texts, [{ content: "Your hook", y: 0.2, size: 0.1, color: "#ffcc00", box: false }], "only what shows at the first title's moment");
  assert.deepEqual(p.rows.map(r => r.kind), ["video", "text"]);
  assert.deepEqual(p.rows[1].bars.map(b => [b.x, +b.w.toFixed(2)]), [[0, 0.1], [0.9, 0.1]], "the clips across the 30 s");
  assert.deepEqual(p.markers, [0, 0.5]);
});

test("anything that isn't a timeline has no preview", () => {
  for (const bad of [null, undefined, {}, { tracks: [] }, { width: 0, height: 10, tracks: [] }, "x"]) assert.equal(previewOf(bad), null);
  assert.deepEqual(previewOf({ width: 100, height: 100, tracks: [] })!.texts, []);
});
