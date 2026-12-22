import { test } from "node:test";
import assert from "node:assert/strict";

test("intro goes first and moves everything; outro goes last; not added twice", async () => {
  const T = await import("./timeline.ts");
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "main", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "A1", { asset_id: "music", start: 2, duration: 5, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = { ...tl, markers: [{ t: 4, label: "Point" }], mark_in: 1, mark_out: 9 };
  const r = T.addBookends(tl, { id: "in", media_type: "video", duration: 3 }, { id: "out", media_type: "video", duration: 2 });
  assert.ok("tl" in r); assert.deepEqual(r.added, ["intro", "outro"]);
  const v = r.tl.tracks[0].clips.map(c => [c.asset_id, c.start, c.duration]);
  assert.deepEqual(v.sort((a, b) => (a[1] as number) - (b[1] as number)), [["in", 0, 3], ["main", 3, 10], ["out", 13, 2]]);
  assert.equal(r.tl.tracks[1].clips[0].start, 5, "audio moves with the picture");
  assert.equal(r.tl.markers![0].t, 7); assert.equal(r.tl.mark_in, 4); assert.equal(r.tl.mark_out, 12);
  assert.equal(T.totalDuration(r.tl), 15);
  const again = T.addBookends(r.tl, { id: "in", media_type: "video", duration: 3 }, { id: "out", media_type: "video", duration: 2 });
  assert.ok("error" in again && /already/.test(again.error));
});

test("audio bookends, locked tracks, limits", async () => {
  const T = await import("./timeline.ts");
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "A1", { asset_id: "talk", start: 0, duration: 30, in_point: 0, speed: 1, volume: 1, muted: false });
  const r = T.addBookends(tl, null, { id: "jingle", media_type: "audio", duration: 4 });
  assert.ok("tl" in r); assert.deepEqual(r.added, ["outro"]);
  assert.deepEqual(r.tl.tracks[1].clips.map(c => [c.asset_id, c.start]), [["talk", 0], ["jingle", 30]]);
  const locked = { ...tl, tracks: tl.tracks.map(t => t.id === "A1" ? { ...t, locked: true } : t) };
  const l = T.addBookends(locked, { id: "in", media_type: "video", duration: 2 }, null);
  assert.ok("error" in l && /Unlock/.test(l.error));
  assert.ok("error" in T.addBookends(tl, null, null));
  const long = T.addClip(T.emptyTimeline(), "V1", { asset_id: "x", start: 0, duration: 3590, in_point: 0, speed: 1, volume: 1, muted: false });
  const over = T.addBookends(long, { id: "in", media_type: "video", duration: 20 }, null);
  assert.ok("error" in over && /1 hour/.test(over.error));
  // an empty project gets just the two, back to back
  const e = T.addBookends(T.emptyTimeline(), { id: "in", media_type: "video", duration: 2 }, { id: "out", media_type: "video", duration: 2 });
  assert.ok("tl" in e); assert.deepEqual(e.tl.tracks[0].clips.map(c => c.start).sort(), [0, 2]);
});
