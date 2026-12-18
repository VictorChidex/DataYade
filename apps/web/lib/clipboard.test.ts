import test from "node:test";
import assert from "node:assert/strict";
import { loadClipboard, saveClipboard } from "./clipboard.ts";

const mem = () => { const m = new Map<string, string>(); return { m, store: { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) } }; };
const clip = (asset_id: string, start = 0) => ({ id: "c" + start, asset_id, start, duration: 2, in_point: 0, speed: 1, volume: 1 });
const has = (ids: string[]) => (id: string) => ids.includes(id);

test("clips copied in one project paste into another of the same workspace", () => {
  const { store } = mem();
  assert.deepEqual(loadClipboard(store, "w1", has([])), { error: "empty" });
  const one = { kind: "video" as const, clip: clip("a1") };
  assert.equal(saveClipboard(store, "w1", one as never), true);
  assert.deepEqual(loadClipboard(store, "w1", has(["a1"])), { item: one });
  const group = { items: [{ trackId: "V1", kind: "video", clip: clip("a1", 3) }, { trackId: "T1", kind: "text", clip: { ...clip("", 4), text: { content: "Hi" } } }], origin: 3 };
  saveClipboard(store, "w1", group as never);
  assert.deepEqual(loadClipboard(store, "w1", has(["a1"])), { item: group }, "a title needs no media file");
});

test("a clipboard from elsewhere, with deleted media, or damaged is not pasted", () => {
  const { m, store } = mem();
  saveClipboard(store, "w1", { kind: "audio", clip: clip("a9") } as never);
  assert.deepEqual(loadClipboard(store, "w2", has(["a9"])), { error: "other-workspace" });
  assert.deepEqual(loadClipboard(store, "w1", has([])), { error: "missing-media" });
  for (const bad of ["{", "null", JSON.stringify({ v: 2, ws: "w1", item: {} }), JSON.stringify({ v: 1, ws: "w1", item: { kind: "picture", clip: clip("a9") } }),
    JSON.stringify({ v: 1, ws: "w1", item: { kind: "video", clip: { start: 0, duration: -1, asset_id: "a9" } } }),
    JSON.stringify({ v: 1, ws: "w1", item: { items: [{ kind: "video", clip: clip("a9") }] } }), JSON.stringify({ v: 1, ws: "w1", item: { items: [], origin: 0 } })]) {
    m.set("dy_clipboard", bad);
    assert.deepEqual(loadClipboard(store, "w1", has(["a9"])), { error: "empty" }, bad);
  }
  const full = { getItem: () => null, setItem: () => { throw new Error("quota"); } };
  assert.equal(saveClipboard(full, "w1", { kind: "video", clip: clip("a1") } as never), false);
});
