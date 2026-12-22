import { test } from "node:test";
import assert from "node:assert/strict";
import { computeTiles, DEFAULT_STAGE, H, parseStage, placeSlot, SLOT_PRESETS, slots, W, BANNER_H, type StageState } from "./stage.ts";
import { runCommands } from "./commands.ts";

const people = [{ identity: "a", hasScreen: false }, { identity: "b", hasScreen: true }, { identity: "c", hasScreen: false }];
const pip = SLOT_PRESETS.find(p => p.name === "Picture in picture")!.slots;

test("custom layout: people fill person boxes in order, featured first; later boxes on top", () => {
  const s: StageState = { ...DEFAULT_STAGE, layout: "custom", custom: pip, focus: "c" };
  const t = computeTiles(s, people);
  assert.deepEqual(t.map(x => x.identity), ["c", "a"], "c is featured, then a; b has no box (heard, not seen)");
  assert.deepEqual([t[0].x, t[0].y, t[0].w, t[0].h], [0, 0, W, H]);
  assert.deepEqual([t[1].x, t[1].y, t[1].w, t[1].h], [921.6, 504, 320, 180]);
});

test("custom layout: a screen box shows the sharer's screen, and is left empty with no share", () => {
  const sc = SLOT_PRESETS.find(p => p.name === "Screen and two")!.slots;
  const s: StageState = { ...DEFAULT_STAGE, layout: "custom", custom: sc };
  const t = computeTiles(s, people);
  assert.deepEqual(t.map(x => `${x.kind}:${x.identity}`), ["screen:b", "camera:a", "camera:b"]);
  assert.equal(t[0].fit, "contain");
  const none = computeTiles(s, people.map(p => ({ ...p, hasScreen: false })));
  assert.deepEqual(none.map(x => `${x.kind}:${x.identity}`), ["camera:a", "camera:b"]);
});

test("custom layout makes room for the banner, and falls back to a grid with no boxes", () => {
  const s: StageState = { ...DEFAULT_STAGE, layout: "custom", custom: pip, banner: { ...DEFAULT_STAGE.banner, visible: true } };
  const t = computeTiles(s, people);
  assert.ok(Math.abs(t[0].h - (H - BANNER_H)) < 1e-9 && Math.abs(t[1].y + t[1].h - 0.95 * (H - BANNER_H)) < 1e-9);
  assert.equal(computeTiles({ ...DEFAULT_STAGE, layout: "custom", custom: [] }, people).length, 3);
});

test("boxes from shared state are checked", () => {
  assert.deepEqual(slots([{ x: 0, y: 0, w: 50, h: 50, kind: "screen" }, { x: 60, y: 0, w: 50, h: 10 }, { x: "1", y: 1, w: 4, h: 50 }, { x: 0, y: 0, w: 10, h: 10, kind: "evil" }, null]),
    [{ x: 0, y: 0, w: 50, h: 50, kind: "screen" }, { x: 0, y: 0, w: 10, h: 10, kind: "person" }]);
  assert.equal(slots(Array(20).fill({ x: 0, y: 0, w: 10, h: 10 })).length, 9);
  const p = parseStage(JSON.stringify({ layout: "custom", custom: [] }));
  assert.equal(p.layout, "grid", "custom with no boxes reads as grid");
  assert.equal(parseStage(JSON.stringify({ layout: "custom", custom: pip })).layout, "custom");
});

test("dragging and sizing a box keeps it inside, whole percents, at least 5%", () => {
  const b = { x: 70, y: 70, w: 25, h: 25, kind: "person" as const };
  assert.deepEqual(placeSlot(b, 10.4, -3.6, "move"), { ...b, x: 75, y: 66 });
  assert.deepEqual(placeSlot(b, -100, -100, "move"), { ...b, x: 0, y: 0 });
  assert.deepEqual(placeSlot(b, 20, 20, "size"), { ...b, w: 30, h: 30 });
  assert.deepEqual(placeSlot(b, -50, 2, "size"), { ...b, w: 5, h: 27 });
  assert.deepEqual(placeSlot({ ...b, x: 10, y: 80 }, 30, 0, "size", true), { ...b, x: 10, y: 80, w: 20, h: 20 }, "16:9 kept, stopped by the bottom edge");
});

test("the director switches to the custom layout only once one is designed", () => {
  const none = runCommands("custom layout", DEFAULT_STAGE, [], [], 0);
  assert.ok(!none.ok && /No custom layout/.test(none.error));
  const r = runCommands("switch to my layout", { ...DEFAULT_STAGE, custom: pip }, [], [], 0);
  assert.ok(r.ok && "state" in r && r.state.layout === "custom");
});
