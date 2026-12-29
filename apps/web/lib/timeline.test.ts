import { test } from "node:test";
import assert from "node:assert/strict";
import * as T from "./timeline.ts";

const clip = (o: Partial<T.Clip> = {}) => ({ asset_id: "a", start: 0, duration: 4, in_point: 0, speed: 1, volume: 1, muted: false, ...o });
const base = () => T.addClip(T.emptyTimeline(), "V1", clip());
const id0 = (tl: T.Timeline, tr = 0) => tl.tracks[tr].clips[0].id;

test("split preserves total span and advances in_point", () => {
  const tl = base();
  const s = T.splitAt(tl, id0(tl), 1.5);
  const [a, b] = s.tracks[0].clips;
  assert.equal(a.duration, 1.5); assert.equal(b.start, 1.5); assert.equal(b.duration, 2.5); assert.equal(b.in_point, 1.5);
});
test("split respects speed for in_point", () => {
  let tl = base(); tl = T.setClip(tl, id0(tl), { speed: 2 }); // duration 2, span 4
  const s = T.splitAt(tl, id0(tl), 1);
  assert.equal(s.tracks[0].clips[1].in_point, 2);
});
test("split near edges is a no-op", () => {
  const tl = base();
  assert.equal(T.splitAt(tl, id0(tl), 0.05), tl);
});
test("trimLeft keeps right edge and bumps in_point; cannot extend before source", () => {
  let tl = T.moveClip(base(), id0(base()), 0); tl = base();
  const t1 = T.trimLeft(tl, id0(tl), 1);
  const c = t1.tracks[0].clips[0];
  assert.equal(c.start, 1); assert.equal(c.duration, 3); assert.equal(c.in_point, 1);
  const t2 = T.trimLeft(t1, c.id, -5);
  assert.equal(t2.tracks[0].clips[0].start, 0); assert.equal(t2.tracks[0].clips[0].in_point, 0);
});
test("trimRight limited by source duration", () => {
  const tl = base();
  assert.equal(T.trimRight(tl, id0(tl), 100, 10).tracks[0].clips[0].duration, 10);
  assert.equal(T.trimRight(tl, id0(tl), 0, 10).tracks[0].clips[0].duration, T.MIN_CLIP);
});
test("audio tracks reject overlap, video tracks layer", () => {
  let a = T.addClip(T.emptyTimeline(), "A1", clip());
  a = T.addClip(a, "A1", clip({ start: 1 }));
  assert.equal(a.tracks[1].clips[1].start, 4); // pushed after
  const m = T.moveClip(a, a.tracks[1].clips[1].id, 2);
  assert.equal(m, a); // rejected
  let v = T.addClip(T.emptyTimeline(), "V1", clip());
  v = T.addClip(v, "V1", clip({ start: 1 }));
  assert.equal(v.tracks[0].clips[1].start, 1);
});
test("move across tracks only within same kind", () => {
  let tl = T.addTrack(base(), "video");
  const moved = T.moveClip(tl, id0(tl), 2, "V2");
  assert.equal(moved.tracks[0].clips.length, 0); assert.equal(moved.tracks[2].clips[0].start, 2);
  assert.equal(T.moveClip(tl, id0(tl), 2, "A1"), tl);
});
test("speed change rescales duration, keeps source span", () => {
  const tl = base();
  const f = T.setClip(tl, id0(tl), { speed: 4 }).tracks[0].clips[0];
  assert.equal(f.duration, 1); assert.equal(f.speed, 4);
  assert.equal(T.setClip(tl, id0(tl), { speed: 99 }).tracks[0].clips[0].speed, 4);
});
test("snap picks nearest edge within tolerance", () => {
  const tl = base();
  assert.equal(T.snap(tl, 3.95, 0.1, 10), 4);
  assert.equal(T.snap(tl, 7, 0.1, 7.05), 7.05);
  assert.equal(T.snap(tl, 6, 0.1, 10), 6);
});
test("active clips: topmost video wins", () => {
  let tl = T.addTrack(T.emptyTimeline(), "video");
  tl = T.addClip(tl, "V1", clip({ asset_id: "low" })); tl = T.addClip(tl, "V2", clip({ asset_id: "high", start: 1 }));
  assert.equal(T.activeVideoClip(tl, 0.5)!.asset_id, "low");
  assert.equal(T.activeVideoClip(tl, 2)!.asset_id, "high");
  assert.equal(T.activeVideoClip(tl, 9), null);
});
test("history undo/redo", () => {
  let h = T.hist(1); h = T.commit(h, 2); h = T.commit(h, 3);
  h = T.undo(h); assert.equal(h.present, 2);
  h = T.redo(h); assert.equal(h.present, 3);
  h = T.undo(T.undo(h)); h = T.commit(h, 9); assert.equal(h.future.length, 0);
});
test("duplicate and delete", () => {
  let tl = base(); tl = T.duplicateClip(tl, id0(tl));
  assert.equal(tl.tracks[0].clips.length, 2); assert.equal(tl.tracks[0].clips[1].start, 4);
  tl = T.deleteClip(tl, id0(tl)); assert.equal(tl.tracks[0].clips.length, 1);
  assert.equal(T.totalDuration(tl), 8);
});

test("text clips: add, edit, active, split keeps text, text tracks may layer", () => {
  const { tl, id } = T.addText(T.emptyTimeline(), 2);
  assert.equal(tl.tracks.at(-1)!.kind, "text");
  const c = T.findClip(tl, id)!.clip;
  assert.equal(c.start, 2); assert.equal(c.asset_id, ""); assert.equal(c.text!.content, "Title");
  const edited = T.setText(tl, id, { content: "Hi", color: "#ff0000" });
  assert.equal(T.findClip(edited, id)!.clip.text!.content, "Hi");
  assert.equal(T.activeTexts(edited, 3).length, 1);
  assert.equal(T.activeTexts(edited, 5.5).length, 0);
  const sp = T.splitAt(edited, id, 3);
  const parts = sp.tracks.at(-1)!.clips;
  assert.equal(parts.length, 2); assert.equal(parts[1].text!.color, "#ff0000");
  const again = T.addText(sp, 2.5); // second title overlaps existing: allowed on text track
  assert.equal(again.tl.tracks.filter(t => t.kind === "text").length, 1);
  assert.equal(again.tl.tracks.at(-1)!.clips.length, 3);
});

test("fades are clamped and survive split correctly", () => {
  let tl = base(); const id = id0(tl);
  tl = T.setClip(tl, id, { fade_in: 1, fade_out: 1 });
  let c = tl.tracks[0].clips[0]; assert.equal(c.fade_in, 1); assert.equal(c.fade_out, 1);
  tl = T.setClip(tl, id, { fade_in: 3.5 });            // 4s clip: out shrinks to fit
  c = tl.tracks[0].clips[0]; assert.equal(c.fade_in, 3.5); assert.ok(Math.abs(c.fade_out! - 0.5) < 1e-9);
  let t2 = base(); const i2 = id0(t2); t2 = T.setClip(t2, i2, { fade_in: 1, fade_out: 1 });
  const s2 = T.splitAt(t2, i2, 2).tracks[0].clips;
  assert.equal(s2[0].fade_in, 1); assert.equal(s2[0].fade_out, 0); assert.equal(s2[1].fade_in, 0); assert.equal(s2[1].fade_out, 1);
  const t3 = T.trimRight(t2, i2, 1.5);                  // duration 1.5 → fades 1 + 0.5
  assert.ok(t3.tracks[0].clips[0].fade_in! + t3.tracks[0].clips[0].fade_out! <= 1.5 + 1e-9);
  const sh = T.setClip(t2, i2, { speed: 4 });           // duration 1 → fades fit in 1s
  assert.ok(sh.tracks[0].clips[0].fade_in! + sh.tracks[0].clips[0].fade_out! <= 1 + 1e-9);
});
test("fadeFactor", () => {
  const c = { ...clip({ duration: 4 }), id: "x", fade_in: 1, fade_out: 2 } as T.Clip;
  assert.equal(T.fadeFactor(c, 0), 0); assert.equal(T.fadeFactor(c, 0.5), 0.5); assert.equal(T.fadeFactor(c, 1.5), 1);
  assert.equal(T.fadeFactor(c, 3), 0.5); assert.equal(T.fadeFactor(c, 4), 0);
});
test("ripple delete closes the gap only on its own track", () => {
  let tl = T.addTrack(T.emptyTimeline(), "video");
  tl = T.addClip(tl, "V1", clip()); tl = T.addClip(tl, "V1", clip({ start: 4 })); tl = T.addClip(tl, "V1", clip({ start: 8 }));
  tl = T.addClip(tl, "V2", clip({ start: 6 }));
  const r = T.rippleDelete(tl, tl.tracks[0].clips[1].id);
  assert.deepEqual(r.tracks[0].clips.map(c => c.start), [0, 4]);
  assert.deepEqual(r.tracks[2].clips.map(c => c.start), [6]);
});
test("crossfade overlaps previous clip and sets fade_in", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip()); tl = T.addClip(tl, "V1", clip({ start: 4 }));
  const x = T.crossfadeWithPrevious(tl, tl.tracks[0].clips[1].id, 1).tracks[0].clips[1];
  assert.equal(x.start, 3); assert.equal(x.fade_in, 1);
  assert.equal(T.crossfadeWithPrevious(tl, tl.tracks[0].clips[0].id), tl); // nothing before it
});
test("locked tracks reject edits; hidden tracks drop out of duration and preview", () => {
  let tl = base(); const id = id0(tl);
  const L = T.toggleTrack(tl, "V1", "locked");
  for (const r of [T.deleteClip(L, id), T.moveClip(L, id, 2), T.splitAt(L, id, 2), T.trimRight(L, id, 1), T.setClip(L, id, { volume: 0 }), T.rippleDelete(L, id), T.addClip(L, "V1", clip())])
    assert.equal(r.tracks[0].clips.length === 1 && r.tracks[0].clips[0].start === 0 && r.tracks[0].clips[0].duration === 4, true);
  const H = T.toggleTrack(tl, "V1", "hidden");
  assert.equal(T.totalDuration(H), 0); assert.equal(T.activeVideoClip(H, 1), null);
});

test("overlapping clips on one track: later start is on top regardless of array order", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ asset_id: "late", start: 2 }));
  tl = T.addClip(tl, "V1", clip({ asset_id: "early", start: 0 })); // array order: late, early
  assert.equal(T.activeVideoClip(tl, 2.5)!.asset_id, "late");
  assert.equal(T.activeVideoClip(tl, 1)!.asset_id, "early");
});

const withClip = (o: Partial<T.Clip> = {}) => { const tl = T.addClip(T.emptyTimeline(), "V1", clip(o)); return { tl, id: tl.tracks[0].clips[0].id }; };

test("setFx stores changes, drops fx when everything is default, clamps crop, ignores non-video", () => {
  let { tl, id } = withClip();
  tl = T.setFx(tl, id, { saturation: 0, blur: 3 });
  assert.equal(tl.tracks[0].clips[0].fx!.saturation, 0);
  tl = T.setFx(tl, id, { saturation: 1, blur: 0 });
  assert.equal(tl.tracks[0].clips[0].fx, undefined);
  tl = T.setFx(tl, id, { crop_x: 0.7, crop_w: 0.9 });
  const fx = tl.tracks[0].clips[0].fx!; assert.ok(fx.crop_x + fx.crop_w <= 1 + 1e-9);
  const a = T.addClip(T.emptyTimeline(), "A1", clip());
  assert.equal(T.setFx(a, a.tracks[1].clips[0].id, { blur: 5 }), a);
});
test("crop insets round-trip", () => {
  let { tl, id } = withClip();
  tl = T.setCrop(tl, id, { left: 0.1, top: 0.2, right: 0.3, bottom: 0.0 });
  const ins = T.cropInsets(tl.tracks[0].clips[0].fx);
  for (const [k, v] of Object.entries({ left: 0.1, top: 0.2, right: 0.3, bottom: 0 })) assert.ok(Math.abs((ins as any)[k] - v) < 1e-9, k);
});
test("keyframes: eval interpolates and holds ends; add/update/delete keep order and bounds", () => {
  let { tl, id } = withClip({ duration: 4 });
  tl = T.applyPreset(tl, id, "zoom-in");
  let c = tl.tracks[0].clips[0];
  assert.equal(T.evalKeys(c, 0).scale, 1); assert.ok(Math.abs(T.evalKeys(c, 2).scale - 1.125) < 1e-9);
  assert.equal(T.evalKeys(c, 99).scale, 1.25); assert.equal(T.evalKeys(c, -5).scale, 1);
  tl = T.addKeyframe(tl, id, 2);                                   // captures the interpolated value
  c = tl.tracks[0].clips[0]; assert.equal(c.keys!.length, 3); assert.ok(Math.abs(c.keys![1].scale - 1.125) < 1e-9);
  tl = T.updateKeyframe(tl, id, 1, { t: 99, opacity: 7 });          // clamped between neighbours, opacity capped
  c = tl.tracks[0].clips[0]; assert.ok(c.keys![1].t < c.keys![2].t); assert.equal(c.keys![1].opacity, 1);
  tl = T.deleteKeyframe(tl, id, 1); assert.equal(tl.tracks[0].clips[0].keys!.length, 2);
  assert.equal(T.evalKeys(T.findClip(T.applyPreset(tl, id, "clear"), id)!.clip, 1).scale, 1);
});
test("first keyframe added mid-clip anchors t=0 so the animation starts from the current look", () => {
  let { tl, id } = withClip({ duration: 4 });
  tl = T.addKeyframe(tl, id, 3);
  assert.deepEqual(tl.tracks[0].clips[0].keys!.map(k => k.t), [0, 3]);
});
test("keyframes stay glued to the picture through split, trimLeft and speed changes; always valid", () => {
  let { tl, id } = withClip({ duration: 4 });
  tl = T.applyPreset(tl, id, "zoom-in");                           // keys at 0 and 4
  const parts = T.splitAt(tl, id, 1).tracks[0].clips;
  assert.deepEqual(parts[1].keys!.map(k => k.t), [0, 3]);          // right half re-based
  assert.equal(parts[0].keys!.at(-1)!.t, 1);                       // left half clamped to its length
  const tr = T.trimLeft(tl, id, 1).tracks[0].clips[0];
  assert.ok(tr.keys!.every((k, i, a) => k.t >= 0 && k.t <= tr.duration && (i === 0 || k.t > a[i - 1].t)));
  const sp = T.setClip(tl, id, { speed: 2 }).tracks[0].clips[0];
  assert.deepEqual(sp.keys!.map(k => k.t), [0, 2]);
  const short = T.trimRight(tl, id, 1.5).tracks[0].clips[0];
  assert.ok(short.keys!.at(-1)!.t <= short.duration + 1e-9);
});
test("reverse guard (10 min) and exclusivity with freeze", () => {
  let { tl, id } = withClip({ duration: 4 });
  tl = T.toggleReverse(tl, id); assert.equal(tl.tracks[0].clips[0].reverse, true);
  tl = T.toggleReverse(tl, id); assert.equal(tl.tracks[0].clips[0].reverse, false);
  const long = withClip({ duration: 601 }); assert.equal(T.toggleReverse(long.tl, long.id), long.tl);
  const mid = withClip({ duration: 12 }); assert.equal(T.toggleReverse(mid.tl, mid.id).tracks[0].clips[0].reverse, true, "12 s is fine now");
});
test("freezeAt splits, inserts a held frame with the right source time, and pushes the rest later", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ duration: 6, in_point: 1 }));
  tl = T.addClip(tl, "V1", clip({ start: 6, duration: 2 }));
  const id = tl.tracks[0].clips[0].id;
  const r = T.freezeAt(tl, id, 2.5, 2);
  const cs = [...r.tracks[0].clips].sort((a, b) => a.start - b.start);
  assert.equal(cs.length, 4);
  assert.deepEqual(cs.map(c => [c.start, c.duration]), [[0, 2.5], [2.5, 2], [4.5, 3.5], [8, 2]]);
  assert.equal(cs[1].freeze, true); assert.equal(cs[1].in_point, 3.5);   // 1 + 2.5
  assert.equal(cs[2].in_point, 3.5);                                       // continues from the same frame
  assert.equal(T.freezeAt(tl, id, 0.01), tl);                              // too close to an edge
});
test("previewStyle: identity by default; keys/fx change it", () => {
  const { tl, id } = withClip();
  const s0 = T.previewStyle(T.findClip(tl, id)!.clip, 0, 1080);
  assert.equal(s0.opacity, 1); assert.match(s0.filter, /brightness\(1\)/);
  const t2 = T.setFx(T.applyPreset(tl, id, "zoom-in"), id, { saturation: 0 });
  const s1 = T.previewStyle(T.findClip(t2, id)!.clip, 4, 1080);
  assert.match(s1.transform, /scale\(1.25\)/); assert.match(s1.filter, /saturate\(0\)/);
});

test("activeVideoClips lists the whole visible stack bottom-to-top (for crossfade preview)", () => {
  let tl = T.addTrack(T.emptyTimeline(), "video");
  tl = T.addClip(tl, "V1", clip({ asset_id: "a", start: 0 })); tl = T.addClip(tl, "V1", clip({ asset_id: "b", start: 3 }));
  tl = T.addClip(tl, "V2", clip({ asset_id: "c", start: 3.5 }));
  assert.deepEqual(T.activeVideoClips(tl, 3.7).map(c => c.asset_id), ["a", "b", "c"]);
  assert.deepEqual(T.activeVideoClips(T.toggleTrack(tl, "V2", "hidden"), 3.7).map(c => c.asset_id), ["a", "b"]);
  assert.deepEqual(T.activeVideoClips(tl, 5).map(c => c.asset_id), ["b", "c"]);
});

import * as C from "./captions.ts";
const segs = [{ start: 0, end: 2, text: "Welcome to the show." }, { start: 2.5, end: 4, text: "Let's begin." }, { start: 10, end: 12, text: "Much later on." }];
const cc = (o: Partial<T.Clip> = {}) => ({ start: 0, duration: 5, in_point: 0, speed: 1, ...o });

test("captions follow clip position, trim and speed", () => {
  assert.deepEqual(C.captionsForClip(segs, cc()).map(c => [c.start, c.duration, c.text]), [[0, 2, "Welcome to the show."], [2.5, 1.5, "Let's begin."]]);
  // clip placed at t=10 on the timeline
  assert.equal(C.captionsForClip(segs, cc({ start: 10 }))[0].start, 10);
  // trimmed: source starts at 2.5, so the first caption is gone and the second lines up at the clip start
  const trimmed = C.captionsForClip(segs, cc({ in_point: 2.5, duration: 2 }));
  assert.deepEqual(trimmed.map(c => [c.start, c.text]), [[0, "Let's begin."]]);
  // 2x speed halves the timeline durations and positions
  const fast = C.captionsForClip(segs, cc({ speed: 2, duration: 2.5 }));
  assert.deepEqual(fast.map(c => [c.start, c.duration]), [[0, 1], [1.25, 0.75]]);
  assert.deepEqual(C.captionsForClip(segs, cc({ reverse: true })), []);
  assert.deepEqual(C.captionsForClip(segs, cc({ freeze: true })), []);
});

test("a window that cuts through a segment keeps only the matching words", () => {
  const out = C.captionsForClip([{ start: 0, end: 4, text: "one two three four five six seven eight" }], cc({ in_point: 2, duration: 2 }));
  assert.equal(out.length, 1);
  assert.equal(out[0].text, "five six seven eight");
  assert.equal(out[0].start, 0); assert.ok(Math.abs(out[0].duration - 2) < 1e-6);
});

test("long segments split into readable, non-overlapping captions", () => {
  const long = "word ".repeat(40).trim();
  const out = C.captionsForClip([{ start: 0, end: 20, text: long }], cc({ duration: 20 }));
  assert.ok(out.length >= 3 && out.every(c => c.text.length <= C.MAX_CHARS));
  for (let i = 1; i < out.length; i++) assert.ok(out[i].start >= out[i - 1].start + out[i - 1].duration - 1e-6);
  assert.ok(Math.abs(out.reduce((n, c) => n + c.duration, 0) - 20) < 0.01);
});

test("addCaptionTrack adds one new text track, never touches existing clips", () => {
  const tl = base();
  const caps = C.captionsForClip(segs, cc());
  const r = C.addCaptionTrack(tl, caps);
  assert.equal(r.added, 2);
  const texts = r.tl.tracks.filter(t => t.kind === "text");
  assert.equal(texts.length, 1);
  assert.deepEqual(texts[0].clips.map(c => c.text?.content), ["Welcome to the show.", "Let's begin."]);
  assert.deepEqual(r.tl.tracks[0], tl.tracks[0]);
  assert.equal(C.addCaptionTrack(r.tl, caps).tl.tracks.filter(t => t.kind === "text").length, 2, "second run gets its own track");
  assert.equal(C.addCaptionTrack(tl, []).added, 0);
});


// ---------------------------------------------------------------- cutRanges (edit by transcript)
{
  const base = () => {
    let tl = T.emptyTimeline();
    const v = tl.tracks.find(t => t.kind === "video")!.id;
    tl = T.addClip(tl, v, { asset_id: "a", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false });
    tl = T.addClip(tl, v, { asset_id: "b", start: 10, duration: 5, in_point: 0, speed: 1, volume: 1, muted: false });
    return { tl, v, id: tl.tracks.find(t => t.id === v)!.clips[0].id };
  };
  const clips = (tl: T.Timeline, v: string) => tl.tracks.find(t => t.id === v)!.clips.map(c => [c.asset_id, +c.start.toFixed(3), +c.duration.toFixed(3), +c.in_point.toFixed(3)]);

  test("cutRanges removes the middle, closes the gap and shifts later clips", () => {
    const { tl, v, id } = base();
    const r = T.cutRanges(tl, id, [[3, 5]]);
    assert.deepEqual(clips(r, v), [["a", 0, 3, 0], ["a", 3, 5, 5], ["b", 8, 5, 0]]);
    assert.equal(T.totalDuration(r), 13);
  });
  test("cutRanges handles edges, overlaps and unsorted ranges", () => {
    const { tl, v, id } = base();
    assert.deepEqual(clips(T.cutRanges(tl, id, [[0, 2]]), v), [["a", 0, 8, 2], ["b", 8, 5, 0]]);
    assert.deepEqual(clips(T.cutRanges(tl, id, [[8, 12]]), v), [["a", 0, 8, 0], ["b", 8, 5, 0]]);
    assert.deepEqual(clips(T.cutRanges(tl, id, [[6, 8], [1, 3], [2, 4]]), v), [["a", 0, 1, 0], ["a", 1, 2, 4], ["a", 3, 2, 8], ["b", 5, 5, 0]]);
  });
  test("cutRanges: nothing to cut, whole clip cut, tiny leftovers dropped", () => {
    const { tl, v, id } = base();
    assert.equal(T.cutRanges(tl, id, []), tl);
    assert.equal(T.cutRanges(tl, id, [[20, 30]]), tl);
    assert.deepEqual(clips(T.cutRanges(tl, id, [[0, 10]]), v), [["b", 0, 5, 0]]);
    assert.deepEqual(clips(T.cutRanges(tl, id, [[0.02, 9.99]]), v), [["b", 0, 5, 0]]); // both slivers are < MIN_CLIP
  });
  test("cutRanges respects speed, trims, fades and keyframes", () => {
    let { tl, v, id } = base();
    tl = T.setClip(tl, id, { speed: 2, fade_in: 1, fade_out: 1 });
    tl = T.trimLeft(tl, id, 1); // clip now starts at 1s on the timeline, reads source from 2s
    const c0 = T.findClip(tl, id)!.clip;
    assert.equal(c0.in_point, 2);
    const r = T.cutRanges(tl, id, [[4, 6]]); // 2 source seconds = 1 timeline second at 2x
    const pc = r.tracks.find(t => t.id === v)!.clips.filter(c => c.asset_id === "a");
    assert.equal(pc.length, 2);
    assert.equal(pc[0].fade_out, 0); assert.equal(pc[1].fade_in, 0);
    assert.equal(pc[0].fade_in, c0.fade_in); assert.equal(pc[1].fade_out, c0.fade_out);
    assert.ok(Math.abs(pc[0].duration - 1) < 1e-9);
    assert.ok(Math.abs(pc[1].start - (pc[0].start + pc[0].duration)) < 1e-9);
    assert.equal(pc[1].in_point, 6);
    assert.ok(Math.abs(pc[0].duration + pc[1].duration - (c0.duration - 1)) < 1e-9);
  });
  test("cutRanges leaves locked, reversed, frozen and text clips alone", () => {
    const { tl, v, id } = base();
    assert.equal(T.cutRanges(T.toggleTrack(tl, v, "locked"), id, [[1, 2]]).tracks.find(t => t.id === v)!.clips.length, 2);
    assert.equal(T.cutRanges(T.toggleReverse(tl, id), id, [[1, 2]]).tracks.find(t => t.id === v)!.clips.length, 2);
  });
}

test("chroma key: turning it on stores the key, turning it off drops the effect again", () => {
  let tl = base(); const id = id0(tl);
  tl = T.setFx(tl, id, { key_color: "#00ff00" });
  assert.equal(tl.tracks[0].clips[0].fx?.key_color, "#00ff00");
  assert.equal(tl.tracks[0].clips[0].fx?.key_similarity, 0.15, "defaults filled in");
  tl = T.setFx(tl, id, { key_similarity: 0.3 });
  assert.equal(tl.tracks[0].clips[0].fx?.key_similarity, 0.3);
  assert.equal(tl.tracks[0].clips[0].fx?.key_color, "#00ff00", "changing a slider keeps the colour");
  tl = T.setFx(tl, id, { key_color: "", key_similarity: 0.15 });
  assert.equal(tl.tracks[0].clips[0].fx, undefined, "all default again, so no effect is stored");
});

test("volume envelope: evaluation holds the ends and interpolates linearly", () => {
  const k = [{ t: 1, gain: 1 }, { t: 3, gain: 0 }];
  assert.equal(T.evalVol(undefined, 2), 1);
  assert.equal(T.evalVol(k, 0), 1, "before the first point");
  assert.equal(T.evalVol(k, 2), 0.5);
  assert.equal(T.evalVol(k, 9), 0, "after the last point");
});

test("volume points: add holds the current level, edit and delete work, a lone point is dropped", () => {
  let tl = base(); const id = id0(tl);
  tl = T.addVolKey(tl, id, 2);
  assert.deepEqual(tl.tracks[0].clips[0].vol_keys, [{ t: 0, gain: 1 }, { t: 2, gain: 1 }], "anchored at the start so nothing changes yet");
  tl = T.updateVolKey(tl, id, 1, { gain: 0.2 });
  assert.equal(T.evalVol(tl.tracks[0].clips[0].vol_keys, 1), 0.6, "ramps down from the anchor");
  tl = T.addVolKey(tl, id, 1);
  assert.equal(tl.tracks[0].clips[0].vol_keys!.length, 3);
  assert.equal(tl.tracks[0].clips[0].vol_keys![1].gain, 0.6, "a new point holds what the envelope already was there");
  tl = T.updateVolKey(tl, id, 1, { t: 99, gain: 9 });
  const k = tl.tracks[0].clips[0].vol_keys!;
  assert.ok(k[1].t < k[2].t && k[1].gain === 4, "time stays between neighbours, gain is capped at 4");
  tl = T.deleteVolKey(tl, id, 1); tl = T.deleteVolKey(tl, id, 0);
  assert.equal(tl.tracks[0].clips[0].vol_keys, undefined, "one point left means a constant, so none are stored");
});

test("volume points stay right when a clip is split, trimmed, cut or re-timed", () => {
  let tl = base(); const id = id0(tl); // 4 s clip
  tl = T.addVolKey(tl, id, 0, 1); tl = T.addVolKey(tl, id, 4, 0); // linear fade 1 -> 0 over 4 s
  const s = T.splitAt(tl, id, 1);
  const [a, b] = s.tracks[0].clips;
  assert.equal(T.evalVol(a.vol_keys, 1), 0.75, "left piece ends exactly where the envelope was at the cut");
  assert.equal(T.evalVol(b.vol_keys, 0), 0.75, "right piece starts at the same level: no jump");
  assert.equal(T.evalVol(b.vol_keys, 3), 0, "and still ends at silence");
  const tr = T.trimLeft(tl, id, 2);
  const c = tr.tracks[0].clips[0];
  assert.equal(c.duration, 2); assert.equal(T.evalVol(c.vol_keys, 0), 0.5, "trimming the head keeps the later part of the fade");
  const sp = T.setClip(tl, id, { speed: 2 }).tracks[0].clips[0];
  assert.equal(sp.duration, 2); assert.equal(T.evalVol(sp.vol_keys, 1), 0.5, "twice as fast: the fade takes half as long, half way is still half");
  const cut = T.cutRanges(tl, id, [[1, 2]]).tracks[0].clips;
  assert.equal(cut.length, 2);
  assert.equal(T.evalVol(cut[1].vol_keys, 0), 0.5, "after cutting 1..2 s the second piece starts at the 2 s level");
});

test("trimming a clip's end keeps the volume envelope's real levels (no clamp to silence)", () => {
  let tl = base(); const id = id0(tl); // 4 s
  tl = T.addVolKey(tl, id, 0, 1); tl = T.addVolKey(tl, id, 4, 0);
  const c = T.trimRight(tl, id, 2).tracks[0].clips[0];
  assert.equal(c.duration, 2);
  assert.equal(T.evalVol(c.vol_keys, 2), 0.5, "the fade now ends at the level it had at 2 s, not at silence");
});

test("copy and paste: a separate copy at the playhead, on the same track when possible", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ start: 1, duration: 2, volume: 0.5 }));
  const id = id0(tl);
  const item = T.copyClip(tl, id)!;
  assert.equal(item.kind, "video");
  const r = T.pasteClip(tl, item, 5, "V1")!;
  const [a, b] = r.tl.tracks[0].clips;
  assert.equal(r.tl.tracks[0].clips.length, 2);
  assert.ok(a.id !== b.id && b.id === r.id, "new id, and it is the one we are told to select");
  assert.equal(b.start, 5); assert.equal(b.volume, 0.5); assert.equal(b.duration, 2);
  b.volume = 1; assert.equal(item.clip.volume, 0.5, "the clipboard is a snapshot, not a live link");
  // audio never overlaps: pasting onto the original's own spot lands right after it
  let au = T.addClip(T.emptyTimeline(), "A1", clip({ start: 0, duration: 3 }));
  const ai = T.copyClip(au, id0(au, 1))!;
  const ap = T.pasteClip(au, ai, 1, "A1")!;
  assert.equal(ap.tl.tracks[1].clips.find(c => c.id === ap.id)!.start, 3);
  // wrong kind or locked: falls back to another track of the right kind, or refuses
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "V1" ? { ...t, locked: true } : t)) };
  assert.equal(T.pasteClip(locked, item, 0, "V1"), null, "the only video track is locked");
  assert.equal(T.copyClip(tl, "nope"), null);
  const onAudioPref = T.pasteClip(tl, item, 0, "A1")!;
  assert.equal(onAudioPref.tl.tracks[0].clips.length, 2, "preferring an audio track for a video clip falls back to the video track");
});

test("frame stepping stays on the frame grid and inside the timeline", () => {
  assert.equal(T.stepTime(0, -1, 30, false, 10), 0);
  assert.equal(T.stepTime(10, 1, 30, false, 10), 10);
  const one = T.stepTime(0, 1, 30, false, 10);
  assert.ok(Math.abs(one - 1 / 30) < 1e-6);
  let t = 0.5; for (let i = 0; i < 30; i++) t = T.stepTime(t, 1, 30, false, 10);
  assert.ok(Math.abs(t - 1.5) < 1e-6, "30 frame steps at 30 fps is exactly one second, no drift");
  assert.equal(T.stepTime(2.3, 1, 30, true, 10), 3.3);
  assert.equal(T.stepTime(2.3, -1, 30, true, 10), 1.3);
  assert.equal(T.stepTime(0.4, -1, 30, true, 10), 0);
});

test("trim to playhead cuts the start or end, and ignores a playhead outside the clip", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ start: 2, duration: 4 })); const id = id0(tl);
  const s = T.trimToPlayhead(tl, id, 3, "start").tracks[0].clips[0];
  assert.equal(s.start, 3); assert.equal(s.duration, 3); assert.equal(s.in_point, 1);
  const e = T.trimToPlayhead(tl, id, 5, "end").tracks[0].clips[0];
  assert.equal(e.start, 2); assert.equal(e.duration, 3);
  assert.equal(T.trimToPlayhead(tl, id, 1, "start"), tl, "before the clip: nothing happens (it must not extend the clip)");
  assert.equal(T.trimToPlayhead(tl, id, 9, "end"), tl, "after the clip: nothing happens");
});

test("fill frame: set per clip or for all video clips, and going back to fit removes the effect", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ start: 0, duration: 2 }));
  tl = T.addClip(tl, "V1", clip({ start: 2, duration: 2 }));
  tl = T.addClip(tl, "A1", clip({ start: 0, duration: 2 }));
  const filled = T.setFitAll(tl, "cover");
  assert.ok(filled.tracks[0].clips.every(c => c.fx?.fit === "cover" && c.fx.focus_x === 0.5), "every video clip fills, focus defaults to the centre");
  assert.equal(filled.tracks[1].clips[0].fx, undefined, "audio clips are untouched");
  const moved = T.setFx(filled, filled.tracks[0].clips[0].id, { focus_x: 0.1 });
  assert.equal(moved.tracks[0].clips[0].fx?.focus_x, 0.1);
  assert.equal(moved.tracks[0].clips[1].fx?.focus_x, 0.5, "focus is per clip");
  const back = T.setFitAll(T.setFitAll(tl, "cover"), "contain");
  assert.ok(back.tracks[0].clips.every(c => c.fx === undefined), "back to fit leaves no effect stored");
  const lockedTl = { ...tl, tracks: tl.tracks.map(t => (t.id === "V1" ? { ...t, locked: true } : t)) };
  assert.ok(T.setFitAll(lockedTl, "cover").tracks[0].clips.every(c => c.fx === undefined), "locked tracks are left alone");
});

test("blurred-background fit is stored per clip and clears back to the default", () => {
  let tl = base(); const id = id0(tl);
  tl = T.setFx(tl, id, { fit: "blur" });
  assert.equal(tl.tracks[0].clips[0].fx?.fit, "blur");
  tl = T.setFx(tl, id, { fit: "contain" });
  assert.equal(tl.tracks[0].clips[0].fx, undefined);
});

test("multi-select: toggle, select all skips locked tracks", () => {
  assert.deepEqual(T.toggleSel(["a"], "b"), ["a", "b"]);
  assert.deepEqual(T.toggleSel(["a", "b"], "a"), ["b"]);
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 0, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 0, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  assert.equal(T.allClipIds(tl).length, 2);
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "A1" ? { ...t, locked: true } : t)) };
  assert.equal(T.allClipIds(locked).length, 1);
});

test("moveClips shifts a group together and clamps at zero", () => {
  let tl = T.emptyTimeline();
  for (const s of [1, 5]) tl = T.addClip(tl, "V1", { asset_id: "x", start: s, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 2, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  const ids = T.allClipIds(tl);
  const starts = (x: T.Timeline) => x.tracks.flatMap(t => t.clips.map(c => c.start)).sort((a, b) => a - b);
  assert.deepEqual(starts(T.moveClips(tl, ids, 3)), [4, 5, 8]);
  assert.deepEqual(starts(T.moveClips(tl, ids, -10)), [0, 1, 4], "stops when the earliest clip reaches 0; spacing is kept");
  assert.equal(T.moveClips(tl, ids, 0), tl);
  assert.equal(T.moveClips(tl, [], 2), tl);
});

test("moveClips refuses locked tracks and audio collisions; deleteClips respects locks", () => {
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 0, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 3, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  const [a, b] = tl.tracks.find(t => t.id === "A1")!.clips.map(c => c.id);
  assert.equal(T.moveClips(tl, [a], 2), tl, "would land on the other audio clip");
  assert.notEqual(T.moveClips(tl, [a, b], 2), tl, "both moving: spacing kept, fine");
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "A1" ? { ...t, locked: true } : t)) };
  assert.equal(T.moveClips(locked, [a], 1), locked);
  assert.equal(T.deleteClips(locked, [a, b]).tracks.find(t => t.id === "A1")!.clips.length, 2);
  assert.equal(T.deleteClips(tl, [a, b]).tracks.find(t => t.id === "A1")!.clips.length, 0);
  assert.equal(T.deleteClips(tl, [a]).tracks.find(t => t.id === "A1")!.clips.length, 1);
});

test("markRange orders marks and ignores empty ranges", () => {
  assert.deepEqual(T.markRange(2, 5), [2, 5]);
  assert.deepEqual(T.markRange(5, 2), [2, 5]);
  assert.equal(T.markRange(null, 5), null);
  assert.equal(T.markRange(3, 3.01), null);
});

test("cutRange removes the span from every track and closes the gap", () => {
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "V1", { asset_id: "y", start: 12, duration: 3, in_point: 0, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 4, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false });
  const out = T.cutRange(tl, 3, 7);
  const v = out.tracks.find(t => t.id === "V1")!.clips.sort((p, q) => p.start - q.start);
  assert.deepEqual(v.map(c => [c.asset_id, c.start, c.duration, c.in_point]), [["x", 0, 3, 0], ["x", 3, 3, 7], ["y", 8, 3, 0]], "first clip loses its middle; the tail now starts at 3 and keeps its source position");
  assert.equal(out.tracks.find(t => t.id === "A1")!.clips.length, 0, "a clip entirely inside the range is gone");
  assert.equal(T.cutRange(tl, 3, 3.01), tl);
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "A1" ? { ...t, locked: true } : t)) };
  assert.deepEqual(T.cutRange(locked, 3, 7).tracks.find(t => t.id === "A1")!.clips.map(c => c.start), [4], "locked tracks stay as they are");
  const speedy = T.addClip(T.emptyTimeline(), "V1", { asset_id: "x", start: 0, duration: 10, in_point: 0, speed: 2, volume: 1, muted: false });
  const sp = T.cutRange(speedy, 2, 4).tracks[0].clips.sort((p, q) => p.start - q.start);
  assert.deepEqual(sp.map(c => [c.start, c.duration, c.in_point]), [[0, 2, 0], [2, 6, 8]], "at 2x the source jumps 4 s of picture = 8 s of source");
});

test("shuttle: L/J start at 1x and double on repeat; switching direction restarts", () => {
  assert.equal(T.shuttleRate(1, false, 1), 1);
  assert.equal(T.shuttleRate(1, true, 1), 2);
  assert.equal(T.shuttleRate(2, true, 1), 4);
  assert.equal(T.shuttleRate(8, true, 1), 8);
  assert.equal(T.shuttleRate(4, true, -1), -1, "J while going forward starts reverse at 1x");
  assert.equal(T.shuttleRate(-1, true, -1), -2);
  assert.equal(T.shuttleRate(-2, false, -1), -1);
});

test("rampSpeed: ten pieces with rising speeds, continuous source, later clips follow", () => {
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 2, duration: 10, in_point: 3, speed: 1, volume: 1, muted: false });
  tl = T.addClip(tl, "V1", { asset_id: "y", start: 20, duration: 4, in_point: 0, speed: 1, volume: 1, muted: false });
  const id = tl.tracks[0].clips[0].id;
  const out = T.rampSpeed(tl, id, 2);
  const cs = out.tracks.find(t => t.id === "V1")!.clips.filter(c => c.asset_id === "x").sort((a, b) => a.start - b.start);
  assert.equal(cs.length, 10);
  assert.equal(cs[0].id, id, "the original clip is the first piece");
  assert.equal(cs[0].start, 2);
  for (let i = 0; i < 10; i++) {
    assert.ok(Math.abs(cs[i].in_point - (3 + i)) < 1e-6, `piece ${i} starts ${i} s into the source span`);
    assert.ok(Math.abs(cs[i].duration * cs[i].speed - 1) < 0.01, "each piece uses 1 s of source");
    if (i) { assert.ok(cs[i].speed > cs[i - 1].speed, "speeds rise"); assert.ok(Math.abs(cs[i].start - (cs[i - 1].start + cs[i - 1].duration)) < 0.002, "pieces butt against each other"); }
  }
  assert.ok(cs[0].speed > 1 && cs[9].speed < 2 && Math.abs(cs[0].speed - 1.05) < 1e-6 && Math.abs(cs[9].speed - 1.95) < 1e-6);
  const total = cs.reduce((n, c) => n + c.duration, 0);
  assert.ok(total < 10 && total > 6.5, `ramping up shortens the clip: ${total}`);
  const later = out.tracks.find(t => t.id === "V1")!.clips.find(c => c.asset_id === "y")!;
  assert.ok(Math.abs(later.start - (20 + total - 10)) < 0.002, "the next clip moves up by the time saved");
});

test("rampSpeed down, clamping, refusals and volume points", () => {
  let tl = T.addClip(T.emptyTimeline(), "A1", { asset_id: "x", start: 0, duration: 8, in_point: 0, speed: 2, volume: 1, muted: false });
  const id = tl.tracks.find(t => t.id === "A1")!.clips[0].id;
  tl = T.setClip(tl, id, { volume: 1 });
  const down = T.rampSpeed(tl, id, 0.5);
  const cs = down.tracks.find(t => t.id === "A1")!.clips.sort((a, b) => a.start - b.start);
  assert.ok(cs[0].speed < 2 && cs[9].speed > 0.5 && cs[9].speed < cs[0].speed);
  for (let i = 1; i < cs.length; i++) assert.ok(cs[i].start >= cs[i - 1].start + cs[i - 1].duration - 0.002, "no overlap on the audio track");
  assert.ok(Math.abs(cs.reduce((n, c) => n + c.duration * c.speed, 0) - 16) < 0.1, "same 16 s of source");
  const top = T.rampSpeed(tl, id, 99).tracks.find(t => t.id === "A1")!.clips.map(c => c.speed);
  assert.ok(Math.max(...top) <= 4);
  assert.equal(T.rampSpeed(tl, id, 2), tl, "same speed: nothing to ramp");
  assert.equal(T.rampSpeed(tl, "nope", 3), tl);
  const rev = { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => ({ ...c, reverse: true })) })) };
  assert.equal(T.rampSpeed(rev, id, 3), rev, "reversed clips are refused");
  const frozen = { ...tl, tracks: tl.tracks.map(t => ({ ...t, clips: t.clips.map(c => ({ ...c, freeze: true })) })) };
  assert.equal(T.rampSpeed(frozen, id, 3), frozen, "frozen frames are refused");
  const locked = { ...tl, tracks: tl.tracks.map(t => ({ ...t, locked: true })) };
  assert.equal(T.rampSpeed(locked, id, 3), locked);
  // volume points slice along with the pieces and stay inside them
  let v = T.addClip(T.emptyTimeline(), "V1", { asset_id: "x", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false, vol_keys: [{ t: 0, gain: 1 }, { t: 5, gain: 0.2 }, { t: 10, gain: 1 }] });
  const vid = v.tracks[0].clips[0].id;
  for (const c of T.rampSpeed(v, vid, 2).tracks[0].clips) for (const k of c.vol_keys ?? []) assert.ok(k.t >= -1e-6 && k.t <= c.duration + 1e-6, "points stay inside their piece");
});

test("marksFromDoc reads saved marks and ignores anything invalid", () => {
  assert.deepEqual(T.marksFromDoc({ mark_in: 2.5, mark_out: 8 }), { a: 2.5, b: 8 });
  assert.deepEqual(T.marksFromDoc({}), { a: null, b: null });
  assert.deepEqual(T.marksFromDoc(null), { a: null, b: null });
  assert.deepEqual(T.marksFromDoc({ mark_in: "3", mark_out: -1 }), { a: null, b: null });
  assert.deepEqual(T.marksFromDoc({ mark_in: NaN, mark_out: 99999 }), { a: null, b: null });
  assert.deepEqual(T.marksFromDoc({ mark_in: 1, mark_out: null }), { a: 1, b: null });
});

test("rampSpeed: smooth curve eases in and out, and more steps make more pieces", () => {
  const mk = () => { let tl = T.addClip(T.emptyTimeline(), "V1", { asset_id: "x", start: 0, duration: 20, in_point: 0, speed: 1, volume: 1, muted: false }); return { tl, id: tl.tracks[0].clips[0].id }; };
  const { tl, id } = mk();
  const lin = T.rampSpeed(tl, id, 3, 10, "linear").tracks[0].clips.sort((a, b) => a.start - b.start).map(c => c.speed);
  const smo = T.rampSpeed(tl, id, 3, 10, "smooth").tracks[0].clips.sort((a, b) => a.start - b.start).map(c => c.speed);
  assert.equal(smo.length, 10);
  for (let i = 1; i < 10; i++) assert.ok(smo[i] > smo[i - 1], "still rising");
  assert.ok(smo[0] < lin[0] && smo[9] > lin[9], "smooth starts slower and finishes faster-settled: closer to the end values at both ends");
  assert.ok(smo[0] - 1 < lin[0] - 1 && 3 - smo[9] < 3 - lin[9], "ends sit closer to the start and target speeds");
  for (let i = 0; i < 10; i++) assert.ok(Math.abs(smo[i] + smo[9 - i] - 4) < 0.001, "symmetric around the middle speed");
  const late = T.rampSpeed(tl, id, 3, 10, "in").tracks[0].clips.sort((a, b) => a.start - b.start).map(c => c.speed);
  const early = T.rampSpeed(tl, id, 3, 10, "out").tracks[0].clips.sort((a, b) => a.start - b.start).map(c => c.speed);
  assert.equal(late[0], 1.0003, "late: holds near the start speed (0.05³ of the change)");
  assert.ok(late[4] < 1.2 && late[9] > 2.7, "and changes mostly at the end");
  assert.ok(early[0] > 1.27 && early[5] > 2.7, "early: changes mostly at the start");
  for (const sp of [late, early]) for (let i = 1; i < 10; i++) assert.ok(sp[i] > sp[i - 1], "still rising");
  for (const curve of ["in", "out"] as const) {
    const ps = T.rampSpeed(tl, id, 3, 10, curve).tracks[0].clips;
    assert.ok(Math.abs(ps.reduce((n, c) => n + c.duration * c.speed, 0) - 20) < 0.05, "the same source");
  }
  const finest = T.rampSpeed(tl, id, 3, 40, "smooth").tracks[0].clips;
  assert.equal(finest.length, 40, "40 steps on a 20 s clip");
  assert.ok(Math.abs(finest.reduce((n, c) => n + c.duration * c.speed, 0) - 20) < 0.05, "the same source at 40 steps");
  const short = T.addClip(T.emptyTimeline(), "V1", { asset_id: "x", start: 0, duration: 7, in_point: 0, speed: 1, volume: 1, muted: false });
  assert.equal(T.rampSpeed(short, short.tracks[0].clips[0].id, 3, 40), short, "40 steps need a clip of 8 s or more (40 x 0.1 s x 2)");
  for (const bad of [0, NaN, 1, 2.5, 80]) assert.equal(T.rampSpeed(tl, id, 3, bad), tl, `refused: ${bad} steps`);
  assert.equal(T.rampSpeed(tl, id, NaN, 10), tl, "refused: no target speed");
  const fine = T.rampSpeed(tl, id, 3, 20, "smooth").tracks[0].clips;
  assert.equal(fine.length, 20);
  assert.ok(Math.abs(fine.reduce((n, c) => n + c.duration * c.speed, 0) - 20) < 0.05, "same source whatever the steps");
});

test("rampSpeed: with others, later clips on other unlocked tracks follow; refused when one would overlap", () => {
  const base = { asset_id: "x", in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.addClip(T.emptyTimeline(), "V1", { ...base, start: 0, duration: 10 });
  tl = T.addClip(tl, "A1", { ...base, start: 2, duration: 3 });     // before the end: stays
  tl = T.addClip(tl, "A1", { ...base, start: 12, duration: 3 });    // after: follows
  const id = tl.tracks.find(t => t.id === "V1")!.clips[0].id;
  const a1 = (x: T.Timeline) => x.tracks.find(t => t.id === "A1")!.clips.map(c => c.start).sort((p, q) => p - q);
  assert.deepEqual(a1(T.rampSpeed(tl, id, 2)), [2, 12], "not asked: the other track stays");
  const fast = T.rampSpeed(tl, id, 2, 10, "linear", true);
  const newEnd = Math.max(...fast.tracks.find(t => t.id === "V1")!.clips.map(c => c.start + c.duration));
  assert.ok(Math.abs(a1(fast)[1] - (12 + newEnd - 10)) < 0.002 && a1(fast)[0] === 2, "the later clip moves by the change in length");
  const slow = T.rampSpeed(tl, id, 0.5, 10, "linear", true);
  assert.ok(a1(slow)[1] > 12, "a slower ramp pushes it later");
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "A1" ? { ...t, locked: true } : t)) };
  assert.deepEqual(a1(T.rampSpeed(locked, id, 2, 10, "linear", true)), [2, 12], "a locked track stays");
  let across = T.addClip(T.emptyTimeline(), "V1", { ...base, start: 0, duration: 10 });
  across = T.addClip(across, "A1", { ...base, start: 8, duration: 4 });    // runs across the end at 10
  across = T.addClip(across, "A1", { ...base, start: 12, duration: 2 });
  const id2 = across.tracks.find(t => t.id === "V1")!.clips[0].id;
  assert.equal(T.rampSpeed(across, id2, 2, 10, "linear", true), across, "faster would pull the later clip into the one across the end");
  assert.notEqual(T.rampSpeed(across, id2, 0.5, 10, "linear", true), across, "slower only pushes it away: fine");
});

test("group copy/paste keeps spacing and tracks; refuses when audio would collide", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 2, duration: 3, ...base });
  tl = T.addClip(tl, "V1", { asset_id: "y", start: 6, duration: 2, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 3, duration: 4, ...base });
  const ids = T.allClipIds(tl);
  const g = T.copyGroup(tl, ids)!;
  assert.equal(g.items.length, 3); assert.equal(g.origin, 2);
  const out = T.pasteGroup(tl, g, 20)!;
  assert.equal(out.ids.length, 3);
  const at = (tid: string) => out.tl.tracks.find(t => t.id === tid)!.clips.map(c => c.start).sort((a, b) => a - b);
  assert.deepEqual(at("V1"), [2, 6, 20, 24], "video: originals stay, copies at 20 and 24 (4 s apart like the originals)");
  assert.deepEqual(at("A1"), [3, 21], "audio keeps its offset of 1 s from the first clip");
  assert.equal(JSON.stringify(g.items[0].clip), JSON.stringify(T.copyGroup(tl, ids)!.items[0].clip), "copy is independent of later edits");
  // pasting onto itself: the audio clip would overlap its original, so nothing is pasted
  assert.equal(T.pasteGroup(tl, g, 2), null);
  // a locked destination also refuses
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "V1" ? { ...t, locked: true } : t)) };
  assert.equal(T.pasteGroup(locked, g, 20), null, "the only video track is locked: refused");
  const spare = T.addTrack(locked, "video");
  assert.equal(T.pasteGroup(spare, g, 20)?.ids.length, 3, "another unlocked video track takes the video clips");
});

test("duplicateGroup places the copies right after the group", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 0, duration: 2, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 1, duration: 3, ...base });
  const d = T.duplicateGroup(tl, T.allClipIds(tl))!;
  assert.equal(d.ids.length, 2);
  const starts = d.tl.tracks.flatMap(t => t.clips.map(c => [t.id, c.start])).sort() as [string, number][];
  assert.deepEqual(starts, [["A1", 1], ["A1", 5], ["V1", 0], ["V1", 4]], "the group spans 0-4 s, copies start at 4 s keeping the 1 s offset");
  assert.equal(T.duplicateGroup(tl, ["nope"]), null);
});

test("splitGroup cuts only spanning, unlocked clips; null means every track", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 0, duration: 10, ...base });
  tl = T.addClip(tl, "V1", { asset_id: "y", start: 20, duration: 4, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 2, duration: 6, ...base });
  const [v1, , a1] = [...tl.tracks[0].clips, ...tl.tracks[1].clips].map(c => c.id);
  const all = T.splitGroup(tl, null, 5);
  assert.equal(all.count, 2, "the video clip and the audio clip span 5 s; the clip at 20 s does not");
  assert.equal(all.tl.tracks[0].clips.length, 3); assert.equal(all.tl.tracks[1].clips.length, 2);
  const one = T.splitGroup(tl, [a1], 5);
  assert.equal(one.count, 1); assert.equal(one.tl.tracks[0].clips.length, 2, "the video clip was not selected");
  assert.equal(T.splitGroup(tl, [v1], 10).count, 0, "at a clip's edge nothing to split");
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "A1" ? { ...t, locked: true } : t)) };
  assert.equal(T.splitGroup(locked, null, 5).count, 1, "locked tracks are left alone");
  assert.equal(T.splitGroup(tl, null, 15).tl, tl, "nothing at 15 s: same timeline object");
});

test("group settings: volume/mute/speed on clips, fx on video clips, copy fx from the first", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 0, duration: 4, ...base });
  tl = T.addClip(tl, "V1", { asset_id: "y", start: 5, duration: 4, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "x", start: 0, duration: 4, ...base });
  const ids = T.allClipIds(tl);
  const title = T.addText(tl, 1); const withTitle = title.tl;
  const all = T.allClipIds(withTitle);
  const v = T.setClips(withTitle, all, { volume: 0.5, muted: true });
  const clips = v.tracks.flatMap(t => t.clips);
  assert.ok(clips.filter(c => !c.text).every(c => c.volume === 0.5 && c.muted), "every media clip changed");
  assert.equal(clips.find(c => c.text)!.volume, 1, "the title is left alone");
  const sp = T.setClips(tl, ids, { speed: 2 });
  assert.ok(sp.tracks.flatMap(t => t.clips).every(c => c.speed === 2 && Math.abs(c.duration - 2) < 1e-9), "speed 2 halves each duration");
  const fx = T.setFxClips(tl, ids, { brightness: 0.2 });
  const vids = fx.tracks.filter(t => t.kind === "video").flatMap(t => t.clips);
  assert.ok(vids.every(c => c.fx?.brightness === 0.2));
  assert.equal(fx.tracks.find(t => t.kind === "audio")!.clips[0].fx, undefined, "audio clips cannot take picture effects");
  const first = vids[0].id;
  const pre = T.setFx(tl, tl.tracks[0].clips[0].id, { contrast: 1.4, fit: "cover" });
  const copied = T.copyFxToClips(pre, pre.tracks[0].clips[0].id, ids);
  const cv = copied.tracks.find(t => t.kind === "video")!.clips;
  assert.ok(cv.every(c => c.fx?.contrast === 1.4 && c.fx?.fit === "cover"), "the second video clip got the same look");
  assert.equal(T.copyFxToClips(pre, "nope", ids), pre);
  assert.ok(first);
});

test("group fades and enhance apply to every media clip and respect each clip's length", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "x", start: 0, duration: 4, ...base });
  tl = T.addClip(tl, "V1", { asset_id: "y", start: 5, duration: 1, ...base });
  const ids = T.allClipIds(tl);
  const f = T.setClips(tl, ids, { fade_in: 2, fade_out: 2 }).tracks[0].clips;
  assert.deepEqual(f.map(c => [c.fade_in, c.fade_out]).map(([a, b]) => a! + b! <= 4.0001), [true, true]);
  assert.equal(f[0].fade_in, 2); assert.ok(f[1].fade_in! + f[1].fade_out! <= 1.0001, "the 1 s clip cannot hold two 2 s fades");
  const e = T.setClips(tl, ids, { enhance: true }).tracks[0].clips;
  assert.ok(e.every(c => c.enhance === true));
});

test("boxSelect picks clips that overlap the time span on the chosen unlocked tracks", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "a", start: 0, duration: 4, ...base });
  tl = T.addClip(tl, "V1", { asset_id: "b", start: 6, duration: 4, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "a", start: 3, duration: 4, ...base });
  const [a, b] = tl.tracks[0].clips.map(c => c.id), au = tl.tracks[1].clips[0].id;
  assert.deepEqual(T.boxSelect(tl, 3.5, 6.5, ["V1", "A1"]), [a, au, b], "touches all three, ordered by start");
  assert.deepEqual(T.boxSelect(tl, 6.5, 3.5, ["V1"]), [a, b], "a box dragged right to left, one track only");
  assert.deepEqual(T.boxSelect(tl, 4, 6, ["V1"]), [], "touching an edge is not overlapping");
  const locked = { ...tl, tracks: tl.tracks.map(t => (t.id === "A1" ? { ...t, locked: true } : t)) };
  assert.deepEqual(T.boxSelect(locked, 0, 20, ["V1", "A1"]), [a, b], "locked tracks are skipped");
  assert.deepEqual(T.boxSelect(tl, 0, 20, []), []);
});

test("snapPoint reports what it snapped to, ignores a whole group's own edges, and can be switched off", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "a", start: 0, duration: 4, ...base });
  tl = T.addClip(tl, "V1", { asset_id: "b", start: 6, duration: 2, ...base });
  const [a, b] = tl.tracks[0].clips.map(c => c.id);
  assert.deepEqual(T.snapPoint(tl, 4.05, 0.1, 99), { t: 4, at: 4 });
  assert.deepEqual(T.snapPoint(tl, 5, 0.1, 99), { t: 5, at: null }, "nothing near: unchanged, no guide");
  assert.deepEqual(T.snapPoint(tl, 4.05, 0.1, 99, a), { t: 4.05, at: null }, "a clip's own edge is ignored");
  assert.deepEqual(T.snapPoint(tl, 6.05, 0.1, 99, [a, b]), { t: 6.05, at: null }, "a moving group ignores all its members");
  assert.deepEqual(T.snapPoint(tl, 4.05, -1, 99), { t: 4.05, at: null }, "a negative tolerance is 'off'");
  assert.equal(T.snap(tl, 7.98, 0.1, 99), 8, "snap still works as before");
});

test("followScroll keeps the playhead visible and turns the page when it leaves", () => {
  // 1000 px wide view, 56 px label column
  assert.equal(T.followScroll(0, 1000, 56, 500), null, "visible: no scroll");
  assert.equal(T.followScroll(0, 1000, 56, 1200), 1200 - 56 - (1000 - 56) * 0.15, "off the right edge: playhead lands 15% in");
  assert.equal(T.followScroll(0, 1000, 56, 990), 990 - 56 - (1000 - 56) * 0.15, "inside the right-edge margin counts as leaving");
  assert.equal(T.followScroll(800, 1000, 56, 300), 300 - 56 - (1000 - 56) * 0.15, "scrolled away to the left of the view");
  assert.equal(T.followScroll(800, 1000, 56, 70), 0, "never scrolls below 0");
  assert.equal(T.followScroll(0, 1000, 56, 5000, 1500), 1500, "never past the end of the content");
  assert.equal(T.followScroll(0, 1000, 56, 5000, 0), null, "content fits: nothing to scroll");
});

test("markers: toggle at the playhead, keep time order, label, remove, jump", () => {
  let tl = T.emptyTimeline();
  tl = T.toggleMarker(tl, 5); tl = T.toggleMarker(tl, 2); tl = T.toggleMarker(tl, 9);
  assert.deepEqual(T.sortedMarkers(tl).map(m => m.t), [2, 5, 9], "kept in time order");
  assert.equal(T.toggleMarker(tl, 5.03).markers!.length, 2, "toggling near an existing marker removes it");
  assert.equal(T.toggleMarker(tl, 5.2).markers!.length, 4, "a different spot adds one");
  assert.equal(T.markerAt(tl, 9.04)?.t, 9);
  const named = T.labelMarker(tl, 1, "x".repeat(80));
  assert.equal(named.markers![1].label.length, 60); assert.equal(named.markers![1].t, 5);
  assert.equal(T.labelMarker(tl, 7, "no"), tl, "bad index changes nothing");
  assert.deepEqual(T.removeMarker(tl, 0).markers!.map(m => m.t), [5, 9]);
  assert.equal(T.removeMarker(tl, -1), tl);
  assert.equal(T.jumpMarker(tl, 5, 1), 9, "next skips the one we are on");
  assert.equal(T.jumpMarker(tl, 5, -1), 2);
  assert.equal(T.jumpMarker(tl, 9, 1), null); assert.equal(T.jumpMarker(tl, 2, -1), null);
  assert.equal(T.jumpMarker(T.emptyTimeline(), 3, 1), null, "no markers: nowhere to jump");
  let many = T.emptyTimeline();
  for (let i = 0; i < T.MAX_MARKERS + 5; i++) many = T.toggleMarker(many, i);
  assert.equal(many.markers!.length, T.MAX_MARKERS, "capped");
  assert.equal(T.toggleMarker(T.emptyTimeline(), 99999).markers![0].t, 3600, "clamped to the timeline limit");
  assert.equal(T.normalize({ ...tl }).markers!.length, 3, "survive loading a saved project");
});

test("video, audio and picture clips can be grouped with titles and move as one", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ asset_id: "cam", start: 1 }));
  tl = T.addTrack(tl, "audio");
  const aud = tl.tracks.find(t => t.kind === "audio")!.id;
  tl = T.addClip(tl, aud, clip({ asset_id: "music", start: 1 }));
  tl = T.addTrack(tl, "text");
  const t = T.addText(tl, 1); tl = t.tl;
  const v = tl.tracks.find(x => x.id === "V1")!.clips[0].id, a = tl.tracks.find(x => x.id === aud)!.clips[0].id;
  assert.equal(T.groupClips(tl, [v]), null, "one clip is no group");
  const g = T.groupClips(tl, [v, a, t.id])!;
  assert.deepEqual(g.ids, [v, a, t.id], "the first clip leads");
  assert.equal(T.findClip(g.tl, a)!.clip.group, "+" + v);
  assert.deepEqual(T.groupOf(g.tl, t.id), [v, a, t.id], "a click on the title picks up the video and the music");
  const moved = T.moveClips(g.tl, T.groupOf(g.tl, a), 2);
  assert.deepEqual([v, a, t.id].map(id => T.findClip(moved, id)!.clip.start), [3, 3, 3]);
  // a locked track's clip isn't grouped
  const locked = { ...tl, tracks: tl.tracks.map(x => x.id === aud ? { ...x, locked: true } : x) };
  assert.deepEqual(T.groupClips(locked, [v, a, t.id])!.ids, [v, t.id]);
  assert.equal(T.ungroup(g.tl, [a]).count, 3);
});

test("dragging a group on the preview moves its video and pictures with its titles", () => {
  let tl = T.addClip(T.emptyTimeline(), "V1", clip({ asset_id: "logo", start: 0 }));
  tl = T.addClip(tl, "V1", clip({ asset_id: "moving", start: 5, keys: [{ t: 0, opacity: 1, scale: 1, x: -0.2, y: 0 }, { t: 2, opacity: 1, scale: 1, x: 0.2, y: 0.1 }] }));
  tl = T.addTrack(tl, "audio");
  const aud = tl.tracks.find(t => t.kind === "audio")!.id;
  tl = T.addClip(tl, aud, clip({ asset_id: "music" }));
  const t = T.addText(tl, 0); tl = t.tl;
  const [still, moving] = tl.tracks.find(x => x.id === "V1")!.clips.map(c => c.id);
  const music = tl.tracks.find(x => x.id === aud)!.clips[0].id;
  const before = T.findClip(tl, t.id)!.clip.text!;
  const out = T.dragTitles(tl, [t.id, still, moving, music], t.id, 0.1, 0.05);
  const after = T.findClip(out, t.id)!.clip.text!;
  const ddx = after.offset_x! - (before.offset_x ?? 0), ddy = T.TEXT_LINE[after.position] + after.offset_y! - (T.TEXT_LINE[before.position] + (before.offset_y ?? 0));
  assert.ok(Math.abs(ddx - 0.1) < 1e-9 && Math.abs(ddy - 0.05) < 1e-9, "the title moved");
  assert.deepEqual(T.findClip(out, still)!.clip.keys, [{ t: 0, opacity: 1, scale: 1, x: 0.1, y: 0.05 }], "a still picture gets a keyframe at its start");
  assert.deepEqual(T.findClip(out, moving)!.clip.keys!.map(k => [k.x, k.y]), [[-0.1, 0.05], [0.3, 0.15]], "a moving one keeps its motion, shifted");
  assert.equal(T.findClip(out, music)!.clip.keys, undefined, "audio stays as it was");
  assert.equal(T.findClip(T.dragTitles(tl, [t.id, still], t.id, 0, 0), still)!.clip.keys, undefined, "no move, no keyframe");
});

test("a picture's place on the preview, and moving a set of clips together", () => {
  const still = clip({ id: "s", asset_id: "logo" }) as T.Clip;
  assert.deepEqual(T.placeBox(still, 1), { left: 0, top: 0, right: 1, bottom: 1 }, "no keyframes: the whole frame");
  const small = clip({ id: "p", asset_id: "pip", keys: [{ t: 0, opacity: 1, scale: 0.4, x: 0.25, y: -0.2 }] }) as T.Clip;
  const b = T.placeBox(small, 1);
  assert.ok(Math.abs(b.left - 0.55) < 1e-9 && Math.abs(b.right - 0.95) < 1e-9 && Math.abs(b.top - 0.1) < 1e-9 && Math.abs(b.bottom - 0.5) < 1e-9, JSON.stringify(b));
  let tl = T.addClip(T.emptyTimeline(), "V1", small);
  tl = T.addTrack(tl, "audio");
  const aud = tl.tracks.find(t => t.kind === "audio")!.id;
  tl = T.addClip(tl, aud, clip({ asset_id: "music" }));
  const t = T.addText(tl, 0); tl = t.tl;
  const pip = tl.tracks.find(x => x.id === "V1")!.clips[0].id, music = tl.tracks.find(x => x.id === aud)!.clips[0].id;
  const out = T.moveSet(tl, [pip, music, t.id], -0.1, 0.05);
  assert.deepEqual(T.findClip(out, pip)!.clip.keys!.map(k => [k.x, k.y]), [[0.15, -0.15]]);
  const tx = T.findClip(out, t.id)!.clip.text!, was = T.findClip(tl, t.id)!.clip.text!;
  assert.ok(Math.abs(tx.offset_x! - ((was.offset_x ?? 0) - 0.1)) < 1e-9 && Math.abs((tx.offset_y ?? 0) - ((was.offset_y ?? 0) + 0.05)) < 1e-9, "the title came along");
  assert.equal(T.findClip(out, music)!.clip.keys, undefined, "audio stays");
  assert.equal(T.moveSet(tl, [pip], 0, 0), tl, "no move, nothing changes");
  const locked = { ...tl, tracks: tl.tracks.map(x => x.id === "V1" ? { ...x, locked: true } : x) };
  assert.deepEqual(T.findClip(T.moveSet(locked, [pip], 0.1, 0), pip)!.clip.keys!.map(k => k.x), [0.25], "a locked track's clip stays");
});

test("clips snap to markers too", () => {
  let tl = T.emptyTimeline();
  tl = T.toggleMarker(tl, 7);
  assert.deepEqual(T.snapPoint(tl, 7.04, 0.1, 99), { t: 7, at: 7 });
  assert.deepEqual(T.snapPoint(T.emptyTimeline(), 7.04, 0.1, 99), { t: 7.04, at: null }, "without the marker there is nothing to snap to");
  assert.equal(T.snap(tl, 6.96, 0.1, 99), 7);
});

test("marker colours: default, set, validate, survive other marker edits", () => {
  let tl = T.toggleMarker(T.toggleMarker(T.emptyTimeline(), 2), 5);
  assert.equal(T.markerColor(tl.markers![0]), "#facc15", "yellow by default");
  tl = T.colorMarker(tl, 1, "#f87171");
  assert.equal(T.markerColor(T.sortedMarkers(tl)[1]), "#f87171"); assert.equal(T.markerColor(T.sortedMarkers(tl)[0]), "#facc15");
  assert.equal(T.colorMarker(tl, 1, "red"), tl, "only #rrggbb is accepted"); assert.equal(T.colorMarker(tl, 9, "#112233"), tl);
  assert.equal(T.markerColor({ t: 1, label: "", color: "javascript:x" }), "#facc15", "a bad stored colour falls back");
  const named = T.labelMarker(tl, 1, "Hook");
  assert.equal(T.sortedMarkers(named)[1].color, "#f87171", "relabelling keeps the colour");
  assert.equal(T.sortedMarkers(T.removeMarker(named, 0))[0].color, "#f87171");
  assert.ok(T.MARKER_COLORS.every(c => /^#[0-9a-f]{6}$/i.test(c.hex)));
  const own = T.colorMarker(tl, 0, "#8b5cf6");
  assert.equal(T.markerColor(T.sortedMarkers(own)[0]), "#8b5cf6", "any #rrggbb colour is kept");
  assert.equal(T.markerColorName("#8b5cf6"), "Custom");
  assert.equal(T.markerColorName("#F87171"), "Red", "named colours are found whatever the case");
});

test("group ducking reaches only clips on audio tracks", () => {
  const base = { in_point: 0, speed: 1, volume: 1, muted: false };
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "V1", { asset_id: "v", start: 0, duration: 4, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "m", start: 0, duration: 4, ...base });
  tl = T.addClip(tl, "A1", { asset_id: "m2", start: 5, duration: 4, ...base });
  const all = T.allClipIds(tl);
  const au = T.audioClipIds(tl, all);
  assert.equal(au.length, 2);
  const d = T.setClips(tl, au, { duck: true });
  assert.ok(d.tracks.find(t => t.kind === "audio")!.clips.every(c => c.duck === true));
  assert.ok(d.tracks.find(t => t.kind === "video")!.clips.every(c => !c.duck), "the video clip is untouched");
  assert.deepEqual(T.audioClipIds(tl, ["nope"]), []);
});

test("volume envelope drawing: dB scale and points across the clip", () => {
  assert.equal(T.gainHeight(0), 0);
  assert.equal(T.gainHeight(4), 1, "+12 dB is the top");
  assert.ok(Math.abs(T.gainHeight(1) - 30 / 42) < 1e-9, "0 dB sits at about 71%");
  assert.equal(T.gainHeight(0.01), 0, "-40 dB clamps to the bottom");
  assert.ok(T.gainHeight(0.5) < T.gainHeight(1) && T.gainHeight(1) < T.gainHeight(2));
  assert.equal(T.volEnvelopePoints(undefined, 4, 400, 42), null);
  assert.equal(T.volEnvelopePoints([], 4, 400, 42), null);
  // points at 1 s (gain 1) and 3 s (gain 0): held flat to both ends, drawn on a 400 x 42 box
  assert.equal(T.volEnvelopePoints([{ t: 3, gain: 0 }, { t: 1, gain: 1 }], 4, 400, 42), "0,12 100,12 300,42 400,42");
  // a point past the end is pulled in (same as the exporter)
  assert.equal(T.volEnvelopePoints([{ t: 9, gain: 4 }], 4, 100, 10), "0,0 100,0 100,0");
});

test("dragging a volume point: height to gain, snap to normal, labels", () => {
  assert.equal(T.heightGain(0), 0);
  assert.equal(T.heightGain(0.04), 0, "the bottom 5% is silence");
  assert.equal(T.heightGain(1), 4);
  assert.equal(T.heightGain(1.5), 4, "above the top clamps");
  assert.equal(T.heightGain(30 / 42), 1);
  assert.equal(T.heightGain(30 / 42 + 0.5 / 42), 1, "within 0.75 dB snaps to exactly 100%");
  for (const g of [0.1, 0.5, 2, 3.5]) assert.ok(Math.abs(T.heightGain(T.gainHeight(g)) - g) < 0.002, `round trip ${g}`);
  assert.equal(T.gainLabel(0), "0% (silent)");
  assert.equal(T.gainLabel(1), "100% (+0.0 dB)");
  assert.equal(T.gainLabel(0.5), "50% (-6.0 dB)");
  // the drag itself goes through updateVolKey, which keeps a point between its neighbours
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "A1", { asset_id: "m", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false });
  const id = T.allClipIds(tl)[0];
  tl = T.addVolKey(T.addVolKey(tl, id, 2), id, 6);
  const moved = T.updateVolKey(tl, id, 1, { t: 9, gain: T.heightGain(0) });
  assert.deepEqual(T.findClip(moved, id)!.clip.vol_keys![1], { t: 5.99, gain: 0 }, "cannot pass the next point");
});

test("adding a volume point with its own level keeps the clip's start at full volume", () => {
  let tl = T.emptyTimeline();
  tl = T.addClip(tl, "A1", { asset_id: "m", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false });
  const id = T.allClipIds(tl)[0];
  const ks = T.findClip(T.addVolKey(tl, id, 3, 0.37), id)!.clip.vol_keys;
  assert.deepEqual(ks, [{ t: 0, gain: 1 }, { t: 3, gain: 0.37 }], "anchor holds the old level, not the new one");
  assert.deepEqual(T.findClip(T.addVolKey(tl, id, 3), id)!.clip.vol_keys, [{ t: 0, gain: 1 }, { t: 3, gain: 1 }], "without a level: unchanged behaviour");
});

test("edge scrolling speed while dragging", () => {
  assert.equal(T.edgeSpeed(500, 100, 900), 0, "middle: no scrolling");
  assert.equal(T.edgeSpeed(100 + 48, 100, 900), 0, "just inside the zone edge");
  assert.equal(T.edgeSpeed(900, 100, 900), 24, "at the right edge: full speed");
  assert.equal(T.edgeSpeed(2000, 100, 900), 24, "past the edge: capped");
  assert.equal(T.edgeSpeed(100, 100, 900), -24);
  assert.equal(T.edgeSpeed(-50, 100, 900), -24);
  assert.equal(T.edgeSpeed(900 - 24, 100, 900), 12, "halfway into the zone: half speed");
  assert.equal(T.edgeSpeed(130, 100, 160), 0, "a narrow timeline shrinks the zones so the middle still exists");
});

test("text nudge: centre, clamping, labels and restyle", () => {
  assert.equal(T.textCentre({ position: "bottom" }), 0.88);
  assert.equal(+T.textCentre({ position: "bottom", offset_y: -0.1 }).toFixed(4), 0.78);
  assert.equal(+T.textCentre({ position: "top", offset_y: 0.9 }).toFixed(4), 0.62, "clamped to the server's 0.5");
  assert.equal(T.clampNudge(-0.123), -0.12);
  assert.equal(T.clampNudge(NaN), 0);
  assert.equal(T.nudgeLabel(undefined), "None");
  assert.equal(T.nudgeLabel(-0.05), "Up 5%");
  assert.equal(T.nudgeLabel(0.12), "Down 12%");
  const tl: T.Timeline = { width: 1920, height: 1080, fps: 30, tracks: [{ id: "T", kind: "text", clips: [
    { id: "a", asset_id: "", start: 0, duration: 1, in_point: 0, speed: 1, volume: 1, text: { content: "A", size: 72, color: "#ffffff", position: "bottom", box: true, offset_y: -0.2 } },
    { id: "b", asset_id: "", start: 2, duration: 1, in_point: 0, speed: 1, volume: 1, text: { content: "B", size: 72, color: "#ffffff", position: "bottom", box: true } }] }] } as unknown as T.Timeline;
  const r = T.restyleTrack(tl, "a");
  assert.equal(r.tracks[0].clips[1].text!.offset_y, -0.2, "Match style copies the nudge too");
  assert.equal(r.tracks[0].clips[1].text!.content, "B");
  const fancy = T.restyleTrack(T.setText(tl, "a", { font: "georgia", bold: true, italic: true }), "a");
  assert.deepEqual([fancy.tracks[0].clips[1].text!.font, fancy.tracks[0].clips[1].text!.bold, fancy.tracks[0].clips[1].text!.italic], ["georgia", true, true], "and the font");
});

test("3D sides can darken towards the back", () => {
  assert.deepEqual(T.extrusionColors({ extrude: 3, extrude_color: "#ff8040" }), ["#ff8040", "#ff8040", "#ff8040"]);
  // farthest first: full shade at the back, a third of it on the nearest layer
  assert.deepEqual(T.extrusionColors({ extrude: 3, extrude_color: "#ff8040", extrude_shade: 1 }), ["#000000", "#552b15", "#aa552b"]);
  assert.deepEqual(T.extrusionColors({ extrude: 4, extrude_color: "#7a1f0f", extrude_shade: 0.5 }), ["#3d1008", "#4c1309", "#5c170b", "#6b1b0d"]);
  assert.deepEqual(T.extrusionColors({}), []);
  const css = T.textShadowCss({ extrude: 2, extrude_color: "#ffffff", extrude_shade: 1 }, n => `${n}px`)!;
  assert.equal(css, "1px 1px 0 #808080, 2px 2px 0 #000000");   // CSS paints the first on top: nearest, lighter
});

test("3D extrusion, glow and looks", () => {
  assert.deepEqual(T.extrusion({}), []);
  const e = T.extrusion({ extrude: 24, extrude_dir: "down-left" });
  assert.equal(e.length, 16);
  assert.deepEqual(e[0], [-24, 24], "farthest first, at the full depth");
  assert.deepEqual(e[15], [-1.5, 1.5], "even steps, as the export draws them");
  assert.deepEqual(T.extrusion({ extrude: 3, extrude_dir: "up" }), [[0, -3], [0, -2], [0, -1]]);
  const unit = (px: number) => `${px}px`;
  const css = T.textShadowCss({ extrude: 2, extrude_color: "#ff0000", glow: 10, glow_color: "#00ffff" }, unit)!;
  assert.equal(css, "1px 1px 0 #ff0000, 2px 2px 0 #ff0000, 0 0 5px #00ffff, 0 0 10px #00ffff", "nearest side on top, glow under everything");
  assert.equal(T.textShadowCss({}, unit), undefined);
  assert.equal(T.TEXT_LOOKS.neon.spec.glow, 28);
  assert.equal(T.textShadowCss({ glow: 10, glow_color: "#00ffff", glow_outer: "#ff0000" }, unit), "0 0 5px #00ffff, 0 0 10px #00ffff, 0 0 20px #ff0000, 0 0 20px #ff0000", "an outer colour adds a halo twice as wide, underneath");
  assert.equal(T.textShadowCss({ glow: 0, glow_outer: "#ff0000" }, unit), undefined, "no glow, no halo");
  assert.equal(T.TEXT_LOOKS["neon-duo"].spec.glow_outer, "#c026d3"); assert.equal(T.TEXT_LOOKS.neon.spec.glow_outer, "", "plain neon clears it");
  assert.equal(T.TEXT_LOOKS.flat.spec.extrude, 0);
  const tl: T.Timeline = { width: 1920, height: 1080, fps: 30, tracks: [{ id: "T", kind: "text", clips: [
    { id: "a", asset_id: "", start: 0, duration: 1, in_point: 0, speed: 1, volume: 1, text: { content: "A", size: 72, color: "#ffffff", position: "bottom", box: true, extrude: 20, extrude_color: "#123456", extrude_dir: "up-left", glow: 9, glow_color: "#abcdef", line_spacing: 30 } },
    { id: "b", asset_id: "", start: 2, duration: 1, in_point: 0, speed: 1, volume: 1, text: { content: "B", size: 72, color: "#ffffff", position: "bottom", box: true } }] }] } as unknown as T.Timeline;
  const b = T.restyleTrack(tl, "a").tracks[0].clips[1].text!;
  assert.deepEqual([b.extrude, b.extrude_color, b.extrude_dir, b.glow, b.glow_color, b.line_spacing], [20, "#123456", "up-left", 9, "#abcdef", 30], "the look carries the effects");
  assert.deepEqual(b.gradient, [], "no gradient copied as none");
  const g = T.restyleTrack(T.setText(tl, "a", { gradient: ["#ff0000", "#0000ff"] }), "a").tracks[0].clips[1].text!;
  assert.deepEqual(g.gradient, ["#ff0000", "#0000ff"]);
  assert.equal(T.gradientCss({}), undefined);
  assert.equal(T.gradientCss({ gradient: ["#ff0000"] }), undefined, "one colour is no gradient");
  assert.equal(T.gradientCss({ gradient: ["#ff0000", "#0000ff"] })!.backgroundImage, "linear-gradient(to bottom, #ff0000, #0000ff)");
  assert.equal(T.gradientCss({ gradient: ["#ff0000", "#0000ff"], gradient_dir: "radial" })!.backgroundImage,
    "radial-gradient(circle farthest-corner at 50% 50%, #ff0000, #0000ff)", "out from the middle, as the export's circle to the block's corners");
  assert.equal(T.TEXT_LOOKS.chrome.spec.gradient!.length, 4);
  assert.deepEqual(T.TEXT_LOOKS.flat.spec.gradient, []);
});

test("dragging a title on the preview", () => {
  assert.equal(T.dragNudge("bottom", 0, -0.2), -0.2);
  assert.equal(T.dragNudge("bottom", -0.2, 0.19), 0, "snaps back onto the line within 1.5%");
  assert.equal(T.dragNudge("bottom", 0, 0.5), 0.09, "the centre stays inside the picture (97%)");
  assert.equal(T.dragNudge("top", 0, -0.5), -0.09, "and above 3%");
  assert.equal(T.dragNudge("center", 0, -0.9), -0.47);
  assert.equal(T.dragNudge("center", 0.1, 0.004), 0.1, "small moves are kept, rounded to 1%");
  assert.equal(T.dragNudge("top", 0, 0.123), 0.12);
});

test("dropping a media file on the timeline picks a suitable track", () => {
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30, tracks: [
    { id: "V1", kind: "video", clips: [], locked: true }, { id: "V2", kind: "video", clips: [] }, { id: "T1", kind: "text", clips: [] },
    { id: "A1", kind: "audio", clips: [] }, { id: "A2", kind: "audio", clips: [] }] };
  assert.equal(T.dropTrack(tl, "video", "V2"), "V2");
  assert.equal(T.dropTrack(tl, "image", "V1"), "V2", "a locked track passes it on");
  assert.equal(T.dropTrack(tl, "audio", "A2"), "A2");
  assert.equal(T.dropTrack(tl, "audio", "V2"), "A1", "sound dropped on a video track goes to the first audio track");
  assert.equal(T.dropTrack(tl, "video", "T1"), "V2");
  assert.equal(T.dropTrack(tl, "video", null), "V2");
  assert.equal(T.dropTrack({ ...tl, tracks: tl.tracks.filter(x => x.kind !== "audio") }, "audio", null), null);
});

test("several dropped files go on one after another as one change", () => {
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30, tracks: [
    { id: "V1", kind: "video", clips: [] }, { id: "A1", kind: "audio", clips: [{ id: "x", asset_id: "s", start: 4, duration: 1, in_point: 0, speed: 1, volume: 1, muted: false }] }] };
  const r = T.placeMedia(tl, [{ id: "a", media_type: "audio", duration: 2 }, { id: "b", media_type: "audio", duration: 3 }, { id: "i", media_type: "image" }], 1, "A1");
  const a1 = r.tl.tracks[1].clips, v1 = r.tl.tracks[0].clips;
  assert.deepEqual(a1.filter(c => c.id !== "x").map(c => [c.asset_id, c.start, c.duration]), [["a", 1, 2], ["b", 5, 3]], "an audio clip in the way pushes the next one after it");
  assert.deepEqual(v1.map(c => [c.asset_id, c.start, c.duration]), [["i", 8, 5]], "an image goes on the video track, after the last placed file");
  assert.equal(r.ids.length, 3);
  const fresh = T.placeMedia({ ...tl, tracks: [tl.tracks[0]] }, [{ id: "a", media_type: "audio", duration: 2, name: "a.wav" }], 0, null);
  assert.deepEqual(fresh.tl.tracks.map(x => [x.id, x.kind, x.clips.length]), [["V1", "video", 0], ["A1", "audio", 1]], "no audio track yet: one is made");
  assert.deepEqual(fresh.skipped, []);
  const none = T.placeMedia({ ...tl, tracks: [tl.tracks[0], { ...tl.tracks[1], locked: true }] }, [{ id: "a", media_type: "audio", duration: 2, name: "a.wav" }], 0, null);
  assert.deepEqual(none.skipped, ["a.wav"]); assert.equal(none.tl.tracks.length, 2, "a locked track is respected: nothing added");
  assert.equal(none.ids.length, 0);
});

test("keyframe curves: speed up, slow down and overshoot, the same maths as the exporter", () => {
  assert.equal(T.curveAt("in", 0.5), 0.125); assert.equal(T.curveAt("out", 0.5), 0.875); assert.equal(T.curveAt("linear", 0.3), 0.3);
  assert.equal(T.curveAt("smooth", 0.25), T.easeInOut(0.25));
  const peak = Math.max(...Array.from({ length: 101 }, (_, i) => T.curveAt("back", i / 100)));
  assert.ok(Math.abs(peak - 1.1) < 0.005 && Math.abs(T.curveAt("back", 1) - 1) < 1e-9, "back passes the target by about 10%");
  assert.equal(T.shapeOf({ ease: true }), "smooth"); assert.equal(T.shapeOf({ ease: true, curve: "out" }), "out"); assert.equal(T.shapeOf({}), "linear");
  assert.deepEqual(T.curveFields("smooth"), { ease: true, curve: undefined }, "smooth keeps the older switch");
  assert.deepEqual(T.curveFields("back"), { ease: undefined, curve: "back" });
  const k = (t: number, x: number, opacity: number, curve?: T.Curve): T.Keyframe => ({ t, opacity, scale: 1, x, y: 0, ...(curve ? { curve } : {}) });
  const clip = (keys: T.Keyframe[]) => ({ id: "c", asset_id: "a", start: 0, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false, keys });
  const back = clip([k(0, 0, 1, "back"), k(2, 0.25, 0)]);
  assert.ok(T.evalKeys(back, 1.4).x > 0.265, "goes past the target on the way");
  assert.equal(T.evalKeys(back, 1.4).opacity, 0, "opacity can't go past clear");
  assert.equal(T.spinAt({ content: "x", size: 1, color: "#fff", position: "center", box: false, spin: [{ t: 0, angle: 0, curve: "in" }, { t: 2, angle: 80 }] }, 1), 10, "turns use the curves too");
});

test("overshoot comes a little, as usual or a lot: about 5%, 10% and 20% past, matching the exporter", () => {
  for (const [shape, peak] of [["back_small", 1.05], ["back", 1.1], ["back_big", 1.2]] as const) {
    const top = Math.max(...Array.from({ length: 1001 }, (_, i) => T.curveAt(shape, i / 1000)));
    assert.ok(Math.abs(top - peak) < 0.003, `${shape}: ${top}`);
    assert.ok(Math.abs(T.curveAt(shape, 1) - 1) < 1e-9);
  }
  assert.deepEqual(T.CURVE_CHOICES.map(c => c[0]), ["linear", "smooth", "in", "out", "back_small", "back", "back_big"]);
  assert.deepEqual(T.curveFields("back_big"), { ease: undefined, curve: "back_big" });
  assert.equal(T.shapeOf({ curve: "back_small" }), "back_small");
});

test("eased keyframes start and stop slowly, the same curve as the exporter", () => {
  const k = (t: number, opacity: number, ease?: boolean): T.Keyframe => ({ t, opacity, scale: 1, x: 0, y: 0, ...(ease ? { ease } : {}) });
  const clip = (keys: T.Keyframe[]) => ({ id: "c", asset_id: "a", start: 0, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false, keys });
  const lin = clip([k(0, 1), k(2, 0)]), eased = clip([k(0, 1, true), k(2, 0)]);
  assert.equal(T.evalKeys(lin, 0.5).opacity, 0.75);
  assert.ok(Math.abs(T.evalKeys(eased, 0.5).opacity - (1 - T.easeInOut(0.25))) < 1e-9);
  assert.ok(T.evalKeys(eased, 0.5).opacity > 0.84 && T.evalKeys(eased, 1.5).opacity < 0.16, "slower at both ends");
  assert.equal(T.evalKeys(eased, 1).opacity, 0.5, "half way at the midpoint");
  assert.equal("ease" in T.evalKeys(eased, 0), false, "the look has no ease flag");
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30, tracks: [{ id: "V1", kind: "video", clips: [lin] }] };
  const on = T.updateKeyframe(tl, "c", 0, { ease: true });
  assert.equal(on.tracks[0].clips[0].keys![0].ease, true);
  assert.equal(T.applyPreset(tl, "c", "slide-in-left").tracks[0].clips[0].keys![0].ease, true, "the slide-in preset glides to a stop");
});

test("silences are listed as the clip plays them", () => {
  const c = { id: "c", asset_id: "a", start: 10, duration: 5, in_point: 2, speed: 2, volume: 1, muted: false };  // plays source 2..12
  const r = T.silencesInClip([[8, 9], [0, 3], [11.5, 20], [30, 31], [5, 5.04]], c);
  assert.deepEqual(r.map(x => x.src), [[2, 3], [8, 9], [11.5, 12]], "clipped to the used part, sorted, slivers and outside ones dropped");
  assert.deepEqual(r.map(x => x.at), [10, 13, 14.75], "timeline start, speed applied");
  assert.deepEqual(r.map(x => x.len), [0.5, 0.5, 0.25]);
});

test("silences can leave a short pause", () => {
  assert.deepEqual(T.leavePause([[2, 5], [7, 7.3]], 0.4), [[2.2, 4.8]], "0.2 s kept each side; a pause shorter than that is left alone");
  assert.deepEqual(T.leavePause([[2, 5]], 0.4, 2), [[2.4, 4.6]], "at 2x speed, 0.4 s as played is 0.8 s of source");
  assert.deepEqual(T.leavePause([[2, 5]], 0), [[2, 5]]);
});

test("markers become a chapter list for a video description", () => {
  const v = (dur: number, markers: T.Marker[]): T.Timeline => ({ version: 1, width: 1280, height: 720, fps: 30, markers,
    tracks: [{ id: "V1", kind: "video", clips: [{ id: "c", asset_id: "a", start: 0, duration: dur, in_point: 0, speed: 1, volume: 1, muted: false }] }] });
  const r = T.chapterText(v(4000, [{ t: 65.7, label: " Intro " }, { t: 3725, label: "" }, { t: 65.9, label: "dup" }, { t: 9999, label: "past the end" }]));
  assert.equal(r.text, "0:00 Start\n1:05 Intro\n1:02:05 Chapter 3", "Start added, labels trimmed, near-duplicates and markers past the end left out");
  assert.deepEqual(r.problems, []);
  const few = T.chapterText(v(30, [{ t: 0, label: "Only" }, { t: 25, label: "Late" }]));
  assert.equal(few.text, "0:00 Only\n0:25 Late");
  assert.deepEqual(few.problems, ["YouTube needs at least 3 chapters", "YouTube needs every chapter to be at least 10 s long (1 is shorter)"]);
  assert.deepEqual(T.chapterText(v(30, [])).problems, ["No markers inside the video"]);
  assert.equal(T.chapterClock(59.99), "0:59"); assert.equal(T.chapterClock(3600), "1:00:00");
});

test("a pasted chapter list becomes markers", () => {
  const r = T.parseChapters("Chapters:\n0:00 Intro\n[1:05] - Setup the mic\n01:02:05 Q&A\nOutro • 12:30\n\n5:75 bad\nsee you at 3pm");
  assert.deepEqual(r.points, [{ t: 0, label: "Intro" }, { t: 65, label: "Setup the mic" }, { t: 3725, label: "Q&A" }, { t: 750, label: "Outro" }]);
  assert.equal(r.skipped, 3, "a heading, an impossible time and a line with no time");
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30, tracks: [], markers: [{ t: 65, label: "", color: "#f87171" }] };
  const im = T.importChapters(tl, r.points, 900);
  assert.deepEqual(im.tl.markers, [{ t: 0, label: "Intro" }, { t: 65, label: "Setup the mic", color: "#f87171" }, { t: 750, label: "Outro" }]);
  assert.deepEqual([im.added, im.renamed, im.ignored], [2, 1, 1], "the marker at 1:05 keeps its colour and gets the label; 1:02:05 is past the end");
  assert.equal(T.importChapters(tl, [], 900).tl, tl, "nothing to do: same timeline");
});

test("centred follow keeps the playhead in the middle of the lanes", () => {
  // lanes are 1000 px wide after a 100 px label column; the playhead at content x 2100 sits mid-view when scrolled to 1500
  assert.equal(T.centreScroll(0, 1100, 100, 2100), 1500);
  assert.equal(T.centreScroll(1500, 1100, 100, 2100), null, "already centred");
  assert.equal(T.centreScroll(1500.5, 1100, 100, 2100), null, "within a pixel");
  assert.equal(T.centreScroll(800, 1100, 100, 300), 0, "near the start it cannot centre: scrolls to 0");
  assert.equal(T.centreScroll(0, 1100, 100, 9000, 6000), 6000, "near the end it stops at the last scroll position");
});

test("thumbnail sizes match the server's presets", async () => {
  const { readFileSync } = await import("node:fs");
  const py = readFileSync(new URL("../../api/app/renderer.py", import.meta.url), "utf8");
  const block = py.slice(py.indexOf("PRESETS = {"), py.indexOf("}\n", py.indexOf("PRESETS = {")) + 1);
  for (const s of T.THUMB_SIZES.filter(s => s.key)) {
    assert.match(block, new RegExp(`"${s.key}":\\s*\\{"width": ${s.w}, "height": ${s.h}`), `${s.key} is a server preset of the same size`);
  }
  assert.deepEqual(T.thumbSize("", 1920, 1080), { w: 1280, h: 720 }, "project shape, short side 720");
  assert.deepEqual(T.thumbSize("", 1080, 1920), { w: 720, h: 1280 });
  assert.deepEqual(T.thumbSize("", 640, 360), { w: 640, h: 360 }, "small projects are not enlarged");
  assert.deepEqual(T.thumbSize("vertical-1080", 1920, 1080), { w: 1080, h: 1920 });
  assert.deepEqual(T.thumbSize("nope", 1920, 1080), { w: 1280, h: 720 });
});

test("the preview mixes every audio track and ducks music under the rest", () => {
  const c = (id: string, o: Partial<T.Clip> = {}) => ({ ...clip(o), id }) as T.Clip;
  const tl: T.Timeline = { ...T.emptyTimeline(), tracks: [
    { id: "V1", kind: "video", clips: [c("v", { asset_id: "cam", start: 0, duration: 4 })] },
    { id: "A1", kind: "audio", clips: [c("voice", { asset_id: "mic", start: 2, duration: 2 })] },
    { id: "A2", kind: "audio", clips: [c("music", { asset_id: "song", start: 0, duration: 10, duck: true })] },
    { id: "A3", kind: "audio", hidden: true, clips: [c("hidden", { start: 0, duration: 10 })] },
  ] };
  const silentCam = (_id: string): boolean => false, soundCam = (id: string): boolean => id === "cam";
  const at = (t: number, has: (id: string) => boolean = silentCam) => T.previewAudio(tl, t, has).map(x => `${x.trackId}:${x.clip.id}${x.ducked ? " ducked" : ""}`);
  assert.deepEqual(at(1), ["A2:music"], "music alone (camera has no sound) plays at full level; hidden tracks are left out");
  assert.deepEqual(at(3), ["A1:voice", "A2:music ducked"], "both tracks play; the music dips under the voice");
  assert.deepEqual(at(1, soundCam), ["A2:music ducked"], "a video clip with sound also ducks the music");
  assert.deepEqual(at(5, soundCam), ["A2:music"], "after the video and voice end, the music comes back up");
  const mutedVoice: T.Timeline = { ...tl, tracks: tl.tracks.map(tr => tr.id === "A1" ? { ...tr, clips: [{ ...tr.clips[0], muted: true }] } : tr) };
  assert.deepEqual(T.previewAudio(mutedVoice, 3, silentCam).map(x => x.ducked), [false, false], "a muted clip doesn't duck anything");
  assert.ok(T.PREVIEW_DUCK_GAIN > 0 && T.PREVIEW_DUCK_GAIN < 1);
  assert.equal(T.previewDuckGain(), T.PREVIEW_DUCK_GAIN);
  assert.ok(T.previewDuckGain("deep") < T.PREVIEW_DUCK_GAIN && T.PREVIEW_DUCK_GAIN < T.previewDuckGain("light") && T.previewDuckGain("light") < 1, "light dips less, deep more");
  assert.ok(Math.abs(T.previewDuckGain("light") - (1 / 3 + (2 / 3) * 0.35)) < 1e-9 && Math.abs(T.previewDuckGain("deep") - 0.35 ** 2) < 1e-9, "built as the export builds them");
});

test("the preview draws layers down to the first one that covers the frame", () => {
  const v = (id: string, o: Partial<T.Clip> = {}) => ({ id, ...clip(o) }) as T.Clip;
  const tl = (...tracks: T.Clip[][]) => ({ version: 1, width: 1920, height: 1080, fps: 30, tracks: tracks.map((clips, i) => ({ id: `V${i}`, kind: "video" as const, clips })) }) as T.Timeline;
  const ids = (cs: T.Clip[]) => cs.map(c => c.id);
  // a plain full-frame clip on top hides the rest
  assert.deepEqual(ids(T.previewLayers(tl([v("bg")], [v("mid")], [v("top")]), 1)), ["top"]);
  // a picture-in-picture (scaled) top clip and a half-transparent middle one: all three show
  const pip = v("pip", { keys: [{ t: 0, opacity: 1, scale: 0.3, x: 0.3, y: 0.3 }] as T.Keyframe[] });
  const half = v("half", { keys: [{ t: 0, opacity: 0.5, scale: 1, x: 0, y: 0 }] as T.Keyframe[] });
  assert.deepEqual(ids(T.previewLayers(tl([v("bg")], [half], [pip]), 1)), ["bg", "half", "pip"]);
  // a fading top clip shows what is beneath it only while fading
  const fading = v("fade", { fade_in: 2 });
  assert.deepEqual(ids(T.previewLayers(tl([v("bg")], [fading]), 1)), ["bg", "fade"]);
  assert.deepEqual(ids(T.previewLayers(tl([v("bg")], [fading]), 3)), ["fade"]);
  // keyed, cropped or quarter-turned clips don't cover
  for (const fx of [{ key_color: "#00ff00" }, { crop_w: 0.5 }, { rotate: 90 as const }] as Partial<T.Fx>[])
    assert.equal(T.coversFrame(v("x", { fx: { ...T.DEFAULT_FX, ...fx } }), 1), false, JSON.stringify(fx));
  assert.equal(T.coversFrame(v("x", { fx: { ...T.DEFAULT_FX, fit: "contain" } }), 1), true, "letterboxed clips are padded with black in the export");
  // never more than the cap
  const many = tl(...Array.from({ length: 6 }, (_, i) => [v(`p${i}`, { keys: [{ t: 0, opacity: 0.5, scale: 1, x: 0, y: 0 }] as T.Keyframe[] })]));
  assert.deepEqual(ids(T.previewLayers(many, 1)), ["p2", "p3", "p4", "p5"]);
});

test("peak volume tells the preview when a clip goes above 100%", () => {
  assert.equal(T.peakVolume({ volume: 1 }), 1);
  assert.equal(T.peakVolume({ volume: 1.5 }), 1.5);
  assert.equal(T.peakVolume({ volume: 0.8, vol_keys: [{ t: 0, gain: 0.5 }, { t: 1, gain: 2 }] }), 1.6);
  assert.equal(T.peakVolume({ volume: 2, vol_keys: [{ t: 0, gain: 0.25 }] }), 0.5, "a point can bring a loud clip back under 100%");
});

test("edge scrolling goes up and down too, for drags that can change track", () => {
  const box = { left: 100, right: 900, top: 200, bottom: 600 };
  assert.deepEqual(T.edgeStep(500, 400, box, 140, 24, true), [0, 0], "middle: still");
  assert.deepEqual(T.edgeStep(500, 600, box, 140, 24, true), [0, 12], "at the bottom: scroll down at full speed");
  assert.deepEqual(T.edgeStep(500, 224, box, 140, 24, true), [0, -12], "just under the ruler: scroll up");
  assert.deepEqual(T.edgeStep(500, 260, box, 140, 24, true), [0, 0], "below the top zone");
  assert.deepEqual(T.edgeStep(500, 600, box, 140, 24, false), [0, 0], "the playhead never scrolls up or down");
  assert.deepEqual(T.edgeStep(900, 600, box, 140, 24, true), [24, 12], "a corner scrolls both ways");
  assert.equal(T.edgeStep(240, 400, box, 140, 24, true)[0], -24, "the left edge is past the track labels");
});

test("transcript and silence cuts can cut every unlocked track, keeping them in sync", () => {
  const voice: T.Clip = { ...clip({ duration: 10, in_point: 5 }), id: "voice" };   // timeline 0-10 plays source 5-15
  const cam: T.Clip = { ...clip({ duration: 10 }), id: "cam" };
  const song: T.Clip = { ...clip({ duration: 10 }), id: "song" };
  let tl: T.Timeline = { ...T.emptyTimeline(), tracks: [
    { id: "V1", kind: "video", clips: [cam] }, { id: "A1", kind: "audio", clips: [voice] }, { id: "A2", kind: "audio", clips: [song], locked: true },
  ] } as T.Timeline;
  const out = T.cutRangesEverywhere(tl, "voice", [[7, 8], [11, 13]]);            // source 7-8 and 11-13 = timeline 2-3 and 6-8
  const trk = (x: T.Timeline, id: string) => x.tracks.find(t => t.id === id)!;
  const len = (id: string) => trk(out, id).clips.reduce((n, c) => Math.max(n, c.start + c.duration), 0);
  assert.equal(len("A1"), 7, "the voice loses 3 s");
  assert.equal(len("V1"), 7, "the camera loses the same 3 s");
  assert.deepEqual(trk(out, "V1").clips.map(c => [c.start, c.in_point, c.duration]), [[0, 0, 2], [2, 3, 3], [5, 8, 2]], "the same moments are gone");
  assert.equal(len("A2"), 10, "locked tracks are left alone");
  const fast = { ...voice, speed: 2, duration: 5 };                            // source 5-15 in 5 s of timeline
  tl = { ...tl, tracks: tl.tracks.map(t => t.id === "A1" ? { ...t, clips: [fast] } : t) };
  assert.equal(trk(T.cutRangesEverywhere(tl, "voice", [[7, 9]]), "V1").clips.reduce((n, c) => n + c.duration, 0), 9, "speed is taken into account (2 s of source = 1 s)");
  assert.equal(T.cutRangesEverywhere(tl, "voice", [[0, 2]]), tl, "outside the clip: nothing");
  assert.equal(T.cutRangesEverywhere(tl, "voice", [[30, 40]]), tl);
});


test("loading a document with clip fields left out fills the server's defaults", () => {
  const tl = T.normalize({ tracks: [{ id: "V1", kind: "video", clips: [{ id: "a", asset_id: "x", start: 0, duration: 30 } as never] }] });
  const c = tl.tracks[0].clips[0];
  assert.deepEqual([c.speed, c.volume, c.in_point, c.muted], [1, 1, 0, false]);
  const odd = T.normalize({ tracks: [{ id: "V1", kind: "video", clips: [{ id: "b", asset_id: "x", start: 2, duration: 3, speed: 0, volume: 0.5 } as never] }] });
  assert.deepEqual([odd.tracks[0].clips[0].speed, odd.tracks[0].clips[0].volume, odd.tracks[0].clips[0].start], [1, 0.5, 2]);
});

test("transitions and title animations follow the export's curves", () => {
  const clip = (p: Partial<T.Clip>): T.Clip => ({ id: "c", asset_id: "a", start: 10, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false, ...p });
  const near = (a: number, b: number, msg?: string) => assert.ok(Math.abs(a - b) < 1e-3, `${msg ?? ""} ${a} vs ${b}`);
  const sl = clip({ fade_in: 1, in_style: "slide-left", fade_out: 1, out_style: "slide-up" });
  near(T.clipMotion(sl, 10.2).dx, 0.512, "comes in from the right, (1-u)^3 still to go");
  near(T.clipMotion(sl, 10.5).dx, 0.125);
  near(T.clipMotion(sl, 11.5).dy, -0.125, "leaves upwards, u^3");
  assert.equal(T.clipMotion(sl, 10.2).opacity, 1, "slides don't fade");
  const fd = clip({ fade_in: 1, fade_out: 0.5 });
  near(T.clipMotion(fd, 10.25).opacity, 0.25);
  near(T.clipMotion(fd, 11.75).opacity, 0.5);
  const z = clip({ fade_in: 1, in_style: "zoom" });
  near(T.clipMotion(z, 10.2).scale, 0.6 + 0.4 * (1 + 2.70158 * -0.512 + 1.70158 * 0.64), "pop: 88% at 0.2 s");
  assert.ok(T.clipMotion(z, 10.5).scale > 1, "with a small overshoot");
  near(T.clipMotion(z, 10.15).opacity, 0.5, "shows itself within the first 30%");
  near(T.clipMotion(z, 11.5).scale, 1);
  assert.equal(T.clipMotion(clip({ fade_in: 1, in_style: "zoom", keys: [{ t: 0, opacity: 1, scale: 1, x: 0, y: 0 }] }), 10.2).scale, 1, "keyframed clips keep their own size");
  assert.ok(!T.coversFrame(sl, 10.5) && T.coversFrame(sl, 11), "a sliding clip doesn't hide what's under it");
  // Canva-style entrances, wipes, turning (the export's curves)
  const tt = (p: Partial<T.Clip>, tx: Partial<T.TextSpec> = {}) => clip({ fade_in: 1, ...p, text: { content: "HI", size: 72, color: "#fff", position: "bottom", box: false, ...tx } });
  near(T.clipMotion(tt({ in_style: "stomp" }), 10.5).scale, 2.125, "stomp lands from 2.5x");
  near(T.clipMotion(tt({ in_style: "bounce" }), 10.12).dy, -0.3 * (1 - 7.5625 * 0.0144), "bounce drops from above");
  near(T.titleAngle(tt({ in_style: "tumble" }), 10.5), -22.5, "tumbling in");
  assert.equal(T.clipMotion(tt({ in_style: "flicker" }), 10.22).opacity, 0, "neon off");
  assert.equal(T.clipMotion(tt({ in_style: "flicker" }), 10.3).opacity, 1, "neon on");
  near(T.clipMotion(tt({ fade_in: 0 }, { loop: "breathe" }), 10.6).scale, 1.04, "breathing");
  near(T.titleAngle(tt({ fade_in: 0 }, { spin: [{ t: 0.2, angle: 0 }, { t: 0.6, angle: 90 }] }), 10.4), 45, "angle keyframes");
  near(T.titleAngle(tt({ fade_in: 0 }, { spin: [{ t: 0, angle: 0, ease: true }, { t: 1, angle: 100 }] }), 10.25), 100 * 0.15625, "eased");
  assert.equal(T.typedChars(tt({ in_style: "lines" }, { content: "AB\nCD" }), 0.25), 2, "line by line");
  // half-way through: the edge is at 0.5 x 1.015 and fades over the 1.5% before it, as the export's mask does
  assert.equal(T.clipWipe(clip({ fade_in: 1, in_style: "wipe-right" }), 10.5)?.show, "linear-gradient(to right, #000 49.25%, transparent 50.75%)");
  assert.equal(T.clipWipe(clip({ fade_out: 1, out_style: "wipe-up", duration: 2 }), 11.5)?.show, "linear-gradient(to top, transparent 49.25%, #000 50.75%)");
  const cw = T.clipWipe(clip({ fade_in: 1, in_style: "color-left", wipe_color: "#00ff00" }), 10.5)!;
  assert.equal(cw.band, "linear-gradient(to left, transparent 35.75%, #000 37.25%, #000 64.25%, transparent 65.75%)");
  assert.equal(cw.show, "linear-gradient(to left, #000 35.75%, transparent 37.25%)", "the clip shows behind the band");
  assert.equal(cw.color, "#00ff00");
  assert.equal(T.clipWipe(clip({ fade_in: 1, in_style: "circle" }), 10.5)?.show, "radial-gradient(circle farthest-corner at 50% 50%, #000 49.25%, transparent 50.75%)");
  assert.deepEqual(T.maskCss(undefined), {});
  assert.equal(T.clipWipe(clip({ fade_in: 1, in_style: "wipe-right" }), 11.5), null);
  let rt = T.addSpinKey(T.setAngleAt({ width: 1920, height: 1080, fps: 30, tracks: [{ id: "t", kind: "text", clips: [tt({ fade_in: 0 })] }] } as unknown as T.Timeline, "c", 0, 30), "c", 1);
  assert.deepEqual(T.findClip(rt, "c")!.clip.text!.spin, [{ t: 0, angle: 30 }, { t: 1, angle: 30 }]);
  rt = T.setAngleAt(rt, "c", 1.02, 400);
  assert.deepEqual(T.findClip(rt, "c")!.clip.text!.spin!.map(k => k.angle), [30, 400]);
  const ts = clip({ fade_in: 1, in_style: "slide-up", fade_out: 1, out_style: "slide-left", text: { content: "Hi", size: 72, color: "#fff", position: "bottom", box: false } });
  near(T.clipMotion(ts, 10.3).dy, 0.343 * 0.25, "titles slide a quarter of the frame");
  near(T.clipMotion(ts, 10.3).opacity, 0.3, "fading in as they go");
  near(T.clipMotion(ts, 11.5).dx, -0.125 * 0.25);
  near(T.clipMotion(ts, 11.5).opacity, 0.5);
  const tw = clip({ fade_in: 1, in_style: "typewriter", text: { content: "HELLO", size: 72, color: "#fff", position: "bottom", box: false } });
  assert.deepEqual([0, 0.1, 0.2, 0.5, 0.99, 1].map(l => T.typedChars(tw, l)), [1, 1, 2, 3, 5, 5], "a letter every 0.2 s, H first");
  const wd = clip({ fade_in: 0.9, in_style: "words", text: { content: "A BB\nCCC", size: 72, color: "#fff", position: "bottom", box: false } });
  assert.deepEqual([0.1, 0.45, 0.7].map(l => T.typedChars(wd, l)), [2, 4, 8], "word by word, across lines");
  assert.equal(T.typedChars(clip({ text: { content: "Hi", size: 72, color: "#fff", position: "bottom", box: false } }), 0), 2);
});

test("titles rise in word by word, on the export's times", () => {
  const c = { id: "r", start: 0, duration: 3, fade_in: 2, in_style: "rise", text: { content: "HH HH\nHH" } } as unknown as T.Clip;
  assert.equal(T.riseWords(c, 2), null, "landed");
  assert.equal(T.riseWords({ ...c, in_style: "words" } as T.Clip, 0.5), null);
  const at = (s: number) => T.riseWords(c, s)!.filter(p => p.word);
  assert.deepEqual(T.riseWords(c, 0)!.map(p => p.s), ["HH", " ", "HH", "\n", "HH"]);
  const [a, b, d] = at(0.8);   // words start at 0, 0.6, 1.2 and take 0.8 s
  assert.equal(a.opacity, 1); assert.equal(a.dy, 0);
  assert.ok(Math.abs(b.opacity - 0.25) < 1e-9 && Math.abs(b.dy - 0.6 * 0.75 ** 3) < 1e-9, JSON.stringify(b));
  assert.equal(d.opacity, 0); assert.equal(d.dy, 0.6);
  assert.ok(T.TITLE_ONLY.includes("rise") && T.TITLE_IN_STYLES.rise === "Rise word by word" && !T.TITLE_OUT_STYLES.rise);
});

test("words burst in one by one, on the export's times and curve", () => {
  const c = { id: "b", start: 0, duration: 3, fade_in: 2, in_style: "burst", text: { content: "HH HH HH" } } as unknown as T.Clip;
  assert.equal(T.riseWords(c, 2), null, "all in");
  const [a, b, d] = T.riseWords(c, 0.7)!.filter(p => p.word);   // words start at 0, 0.6, 1.2 and take 0.8 s
  assert.ok(a.scale > 1, "word 1 still settling after its overshoot");
  assert.ok(Math.abs(b.scale - T.burstScale(0.125)) < 1e-12 && b.scale > 0.45 && b.scale < 0.55, JSON.stringify(b));   // as the export's 12-of-20 rows
  assert.ok(Math.abs(b.opacity - 0.125 / 0.3) < 1e-9 && b.dy === 0);
  assert.ok(Math.abs(d.scale) < 1e-9); assert.equal(d.opacity, 0);
  assert.ok(Math.abs(T.burstScale(0)) < 1e-9 && T.burstScale(1) === 1 && T.burstScale(0.4375) > 1.05, "past full size at 0.95 s, as the export");
  assert.ok(T.TITLE_ONLY.includes("burst") && T.TITLE_IN_STYLES.burst === "Burst (words pop in)" && !T.TITLE_OUT_STYLES.burst);
  // a rising title's words keep their size
  assert.ok(T.riseWords({ ...c, in_style: "rise" } as T.Clip, 0.7)!.every(p => p.scale === 1));
});

test("titles blur into and out of focus, as the export does", () => {
  const c = { id: "b", start: 2, duration: 3, fade_in: 1, fade_out: 1, in_style: "blur", out_style: "blur", text: { content: "x" } } as unknown as T.Clip;
  assert.equal(T.blurAt(c, 2), 0.25); assert.equal(T.blurAt(c, 2.5), 0.25 * 0.25); assert.equal(T.blurAt(c, 3.5), 0);
  assert.equal(T.blurAt(c, 4.5), 0.25 * 0.25); assert.equal(T.blurAt({ ...c, in_style: "fade" } as T.Clip, 2), 0);
  assert.equal(T.clipMotion(c, 2.5).opacity, 0.5); assert.equal(T.clipMotion(c, 4.5).opacity, 0.5);
  assert.ok(T.TITLE_ONLY.includes("blur") && T.TITLE_IN_STYLES.blur && T.TITLE_OUT_STYLES.blur && !T.OUT_STYLES.blur);
});

test("letters fade in and out one by one, on the export's times", () => {
  const c = { id: "l", start: 0, duration: 3, fade_in: 1, fade_out: 1, in_style: "letters", out_style: "letters", text: { content: "ab\ncd" } } as unknown as T.Clip;
  assert.equal(T.letterFades(c, 1.5), null);
  const f = T.letterFades(c, 0.5)!;   // letters start at 0, 0.233, 0.467, 0.7 and take 0.3 s
  assert.equal(f.length, 5); assert.equal(f[0], 1); assert.equal(f[2], 1, "the line break");
  assert.ok(Math.abs(f[1] - 0.889) < 0.01 && Math.abs(f[3] - 0.111) < 0.01 && f[4] === 0, JSON.stringify(f));
  const g = T.letterFades(c, 2.5)!;   // going out: the first letters leave first
  assert.equal(g[0], 0); assert.equal(g[4], 1);
  assert.ok(T.TITLE_IN_STYLES.letters && T.TITLE_OUT_STYLES.letters && T.TITLE_ONLY.includes("letters"));
});

test("a dragged title can go anywhere from top to bottom, changing its anchor when it must", () => {
  assert.deepEqual(T.dragPlace("top", 0, 0.3), { position: "top", offset_y: 0.3 }, "within the nudge: keeps its anchor");
  assert.deepEqual(T.dragPlace("top", 0, 0.7), { position: "bottom", offset_y: -0.06 }, "a top title dragged near the bottom");
  assert.deepEqual(T.dragPlace("top", 0.1, 0.7), { position: "bottom", offset_y: 0.04 });
  assert.deepEqual(T.dragPlace("bottom", 0, -0.78), { position: "top", offset_y: -0.02 });
  assert.deepEqual(T.dragPlace("top", 0, 0.375), { position: "center", offset_y: 0 }, "snaps onto the middle line");
  assert.deepEqual(T.dragPlace("bottom", 0, 0.5), { position: "bottom", offset_y: 0.09 }, "stays inside the picture (97%)");
  assert.deepEqual(T.dragPlace("top", 0, -0.5), { position: "top", offset_y: -0.09 }, "and above 3%");
  for (const [pos, start, dy] of [["top", 0, 0.81], ["center", -0.2, 0.6], ["bottom", 0.05, -0.9]] as const) {
    const p = T.dragPlace(pos, start, dy);
    assert.ok(Math.abs(T.textCentre(p) - Math.max(0.03, Math.min(0.97, T.textCentre({ position: pos, offset_y: start }) + dy))) < 0.006, `${pos} ${dy}`);
  }
  assert.equal(T.placeLabel({ position: "bottom", offset_y: -0.06 }), "Bottom, up 6%");
  assert.equal(T.placeLabel({ position: "center", offset_y: 0 }), "Middle");
});

test("titles can be dragged sideways too, anywhere across the picture", () => {
  const tx = { content: "Hi", size: 80, color: "#fff", position: "top", box: false, offset_y: 0, offset_x: 0.1 } as T.TextSpec;
  assert.deepEqual(T.dragTitle(tx, 0.2, 0.7), { position: "bottom", offset_y: -0.06, offset_x: 0.3 }, "down and right together");
  assert.deepEqual(T.dragTitle(tx, -0.105, 0), { position: "top", offset_y: 0, offset_x: 0 }, "snaps back to the middle");
  assert.deepEqual(T.dragTitle(tx, 0.9, 0), { position: "top", offset_y: 0, offset_x: 0.47 }, "the centre stays inside (97%)");
  assert.deepEqual(T.dragTitle(tx, 0.2, 0.3, "y"), { position: "top", offset_y: 0.3, offset_x: 0.1 }, "Shift: straight down");
  assert.deepEqual(T.dragTitle(tx, 0.2, 0.3, "x"), { position: "top", offset_y: 0, offset_x: 0.3 }, "Shift: straight across");
  const cap = { ...tx, highlight: "#ff0", words: [[0, 1], [1, 2]] } as unknown as T.TextSpec;
  assert.equal(T.dragTitle(cap, 0.3, 0).offset_x, 0.4, "spoken-word captions move sideways too (since v1.245.0)");
  assert.equal(T.textShiftX(cap), 0.1); assert.equal(T.textShiftX(tx), 0.1);
  assert.equal(T.placeLabel({ position: "bottom", offset_y: -0.06, offset_x: -0.2 } as never), "Bottom, up 6%, left 20%");
  assert.equal(T.sideLabel(0), ""); assert.equal(T.sideLabel(0.05), "Right 5%");
});

test("dragging a title's corner grows or shrinks it about its centre", () => {
  assert.equal(T.cornerSize(100, 50, 75), 150, "half as far again from the centre: half as big again");
  assert.equal(T.cornerSize(100, 50, 25), 50);
  assert.equal(T.cornerSize(100, 50, 1), 8, "no smaller than the server takes");
  assert.equal(T.cornerSize(100, 50, 500), 400, "nor bigger");
  assert.equal(T.cornerSize(72, 0, 30), 72, "a click right on the centre changes nothing");
});

test("words typed into a title on the preview are kept as typed", () => {
  assert.equal(T.cleanTitleText("Hello\r\nthere"), "Hello\nthere");
  assert.equal(T.cleanTitleText("   "), " ", "a title can't be empty");
  assert.equal(T.cleanTitleText("x".repeat(600)).length, 500);
});

test("a title's box colour, solidness and padding, and where its box sits when lined up left or right", () => {
  const u = (px: number) => `${px}u`;
  assert.deepEqual(T.boxCss({ box: false }, u), {});
  assert.deepEqual(T.boxCss({ box: true }, u), { background: "rgba(0, 0, 0, 0.55)", padding: "0.1em 0.3em" }, "as before");
  assert.deepEqual(T.boxCss({ box: true, box_color: "#c8102e", box_opacity: 1, box_pad: 14 }, u), { background: "rgba(200, 16, 46, 1)", padding: "14u" });
  assert.equal(T.alignShift({}), "-50%"); assert.equal(T.alignShift({ align: "left" }), "0%"); assert.equal(T.alignShift({ align: "right" }), "-100%");
  assert.equal(T.alignShift({ align: "left", highlight: "#ff0", words: [[0, 1]] }), "-50%", "spoken-word captions stay centred");
  assert.equal(T.tooManySpaced({ content: "x".repeat(121), letter_spacing: 4 }), true);
  assert.equal(T.tooManySpaced({ content: "x".repeat(121), letter_spacing: 0 }), false);
});

test("dragging several titles moves each by the same amount (a video in the set too) and leaves locked clips alone", () => {
  let tl = T.emptyTimeline();
  const a = T.addText(tl, 0); tl = a.tl;
  tl = T.setText(tl, a.id, { position: "bottom", offset_x: -0.42, offset_y: -0.07, align: "left" });
  const b = T.addText(tl, 0); tl = b.tl;
  tl = T.setText(tl, b.id, { position: "bottom", offset_x: -0.42, offset_y: 0.002, align: "left" });
  const v = tl.tracks.find(t => t.kind === "video")!.id;
  tl = T.addClip(tl, v, { asset_id: "x", start: 0, duration: 5, in_point: 0, speed: 1, volume: 1, muted: false });
  const vid = tl.tracks.find(t => t.id === v)!.clips[0].id;
  const out = T.dragTitles(tl, [a.id, b.id, vid], a.id, 0.2, -0.1);
  const ta = T.findClip(out, a.id)!.clip.text!, tb = T.findClip(out, b.id)!.clip.text!;
  assert.ok(Math.abs(ta.offset_x! - -0.22) < 1e-9 && Math.abs(tb.offset_x! - -0.22) < 1e-9);
  assert.ok(Math.abs((tb.offset_y! - ta.offset_y!) - 0.072) < 1e-4);   // still the same distance apart
  // a drag that takes the lead title to the middle line snaps it there, and the other comes along by the same amount
  const mid = T.dragTitles(tl, [a.id, b.id], a.id, 0, T.TEXT_LINE.center - (T.TEXT_LINE.bottom - 0.07) + 0.005);
  const ma = T.findClip(mid, a.id)!.clip.text!, mb = T.findClip(mid, b.id)!.clip.text!;
  const line = (x: T.TextSpec) => T.TEXT_LINE[x.position] + (x.offset_y ?? 0);
  assert.equal(ma.position, "center"); assert.equal(ma.offset_y, 0);
  assert.ok(Math.abs(line(mb) - line(ma) - 0.072) < 1e-4);
  const k = T.findClip(out, vid)!.clip.keys!;   // the video comes along by the lead's move
  assert.ok(Math.abs(k[0].x - (ta.offset_x! - -0.42)) < 1e-4 && Math.abs(k[0].y - (ta.offset_y! - -0.07)) < 1e-4, JSON.stringify(k));
  const locked = { ...tl, tracks: tl.tracks.map(t => t.clips.some(c => c.id === b.id) ? { ...t, locked: true } : t) };
  assert.equal(T.findClip(T.dragTitles(locked, [a.id, b.id], a.id, 0.2, 0), b.id)!.clip.text!.offset_x, -0.42);
});

test("spoken-word captions animate with the caption styles; any other fades, and they turn but don't breathe", () => {
  const cap: T.Clip = { id: "c", asset_id: "", start: 2, duration: 3, in_point: 0, speed: 1, volume: 1, muted: false, fade_in: 1, fade_out: 1,
    in_style: "typewriter", out_style: "letters",
    text: { ...T.emptyTimeline().tracks[0].clips[0]?.text as T.TextSpec, content: "hello there", size: 60, color: "#ffffff", position: "bottom",
      highlight: "#ffe600", words: [[0, 0.5], [0.5, 1]], loop: "breathe", rotate: 20 } as T.TextSpec };
  assert.ok(T.isSpokenCaption(cap));
  const a = T.asCaption(cap);
  assert.equal(a.in_style, "fade"); assert.equal(a.out_style, "fade"); assert.equal(a.text!.loop, "none"); assert.equal(a.text!.rotate, 20, "keeps its angle");
  assert.equal(T.clipMotion(a, 2.5).opacity, 0.5);
  const slid = T.asCaption({ ...cap, in_style: "slide-up" });
  assert.equal(slid.in_style, "slide-up");
  assert.ok(T.clipMotion(slid, 2.25).dy > 0 && T.clipMotion(slid, 3).dy === 0);
  assert.equal(T.clipMotion(T.asCaption(cap), 3.5).angle, 20);
  const spun = T.asCaption({ ...cap, text: { ...cap.text!, rotate: 0, spin: [{ t: 0, angle: 0 }, { t: 2, angle: 90 }] } });
  assert.equal(T.clipMotion(spun, 3).angle, 45, "and its angle keyframes");
  assert.ok(!T.isSpokenCaption({ ...cap, text: { ...cap.text!, highlight: "" } }));
  assert.ok(T.CAPTION_OUT.every(s => T.CAPTION_IN.includes(s)));
});

test("a title saved without some settings opens with the server's defaults, so the preview matches the export", () => {
  const tl = T.normalize({ tracks: [{ id: "T1", kind: "text", clips: [
    { id: "a", asset_id: "", start: 0, duration: 2, text: { content: "hand made" } } as never,
    { id: "b", asset_id: "", start: 2, duration: 2, text: { content: "no box", box: false, size: 40, box_opacity: null, position: "top" } } as never] }] });
  const [a, b] = tl.tracks[0].clips.map(c => c.text!);
  assert.equal(a.box, true); assert.equal(a.size, 72); assert.equal(a.position, "bottom"); assert.equal(a.color, "#ffffff"); assert.equal(a.box_opacity, 0.55);
  assert.equal(b.box, false, "a setting that is there is kept"); assert.equal(b.size, 40); assert.equal(b.position, "top");
  assert.equal(b.box_opacity, 0.55, "null counts as left out");
  assert.equal(tl.tracks[0].clips[0].text!.content, "hand made");
});

test("a gradient title's preview runs the way the export does: down, across or diagonally", () => {
  const g = ["#ff0000", "#0000ff"];
  assert.match(T.gradientCss({ gradient: g })!.backgroundImage, /^linear-gradient\(to bottom, #ff0000, #0000ff\)$/);
  assert.match(T.gradientCss({ gradient: g, gradient_dir: "across" })!.backgroundImage, /^linear-gradient\(to right,/);
  assert.match(T.gradientCss({ gradient: g, gradient_dir: "diagonal" })!.backgroundImage, /^linear-gradient\(to bottom right,/);
  assert.equal(T.gradientCss({ gradient: [], gradient_dir: "across" }), undefined);
});

test("a title's box is sized as the export draws it: one box round the block, the letters' ink plus the padding", () => {
  const fake = (asc: number, desc: number) => ({ measureText: (s: string) => ({ actualBoundingBoxAscent: s === "here" ? 70 : asc, actualBoundingBoxDescent: s === "here" ? 1 : desc, fontBoundingBoxAscent: 90.5, fontBoundingBoxDescent: 21.2 }) });
  const ink = T.measureInk(fake(73, 0), "Box Size");
  assert.deepEqual(ink, { asc: 0.73, desc: 0, fontAsc: 0.905, fontDesc: 0.212 });
  // one line, size 100: 73 of ink plus a quarter of the size above and below
  assert.deepEqual(T.exportBox({ content: "Box Size", size: 100 }, ink), { pad: 25, height: 73 + 50 });
  // two lines: first line's ink top to the last line's ink bottom, lines a font height (plus spacing) apart
  const two = T.measureInk(fake(72, 0), "Two lines\nhere");
  assert.equal(two.desc, 0.01);
  const b = T.exportBox({ content: "Two lines\nhere", size: 60, line_spacing: 6 }, two);
  assert.ok(Math.abs(b.height - ((0.905 + 0.212) * 60 + 6 + (0.72 + 0.01) * 60 + 30)) < 1e-9);
  assert.equal(T.exportBox({ content: "x", size: 100, box_pad: 12 }, ink).pad, 12);
  // the CSS: one inline block, the export's padding at the sides, a band the export's height (shorter than the lines here)
  const css = T.boxBlockCss({ content: "Box Size", size: 100, box: true, box_color: "#00ff00", box_opacity: 1 }, ink, px => `${px}px`);
  assert.equal(css.display, "inline-block");
  assert.equal(css.padding, "0px 25px", "the lines (125) are taller than the export's box (123), so no padding above or below");
  assert.match(css.background, /^linear-gradient\(rgba\(0, 255, 0, 1\), rgba\(0, 255, 0, 1\)\) center \/ 100% 123px no-repeat$/);
  const tall = T.boxBlockCss({ content: "Gy", size: 100, box: true, box_pad: 40 }, { asc: 0.9, desc: 0.25, fontAsc: 0.9, fontDesc: 0.25 }, px => `${px}px`);
  assert.equal(tall.padding, "35px 40px", "a box taller than the lines pads them evenly above and below");
  assert.deepEqual(T.boxBlockCss({ content: "x", size: 100, box: false }, ink, px => `${px}px`), {});
});

test("a title fading letter by letter fades its box with it, through the export's mask", () => {
  // "AB\n\nCD": two lines with letters and an empty one between
  const fades = [0.25, 0.5, 1, 1, 0, 1];
  const m = T.letterMask("AB\n\nCD", fades, [{ left: 10, right: 50, mid: 20 }, null, { left: 20, right: 60, mid: 80 }], 100);
  assert.equal(m.maskImage, "linear-gradient(to right, rgba(0,0,0,0.250) 20.0px, rgba(0,0,0,0.500) 40.0px), linear-gradient(to right, rgba(0,0,0,0.000) 30.0px, rgba(0,0,0,1.000) 50.0px)");
  assert.equal(m.maskSize, "100% 50.0px, 100% 50.0px", "bands meet half-way between the lines with letters");
  assert.equal(m.maskPosition, "0 0.0px, 0 50.0px");
  assert.equal(m.maskRepeat, "no-repeat, no-repeat");
  assert.equal(m.WebkitMaskImage, m.maskImage);
  assert.deepEqual(T.letterMask("", [], [null], 10), {});
});

test("a rising title's box is cut into one tile per word, as the export cuts its layer", () => {
  const tiles = T.riseTiles([
    { words: [{ left: 10, right: 50 }, { left: 60, right: 90 }], mid: 20 },
    { words: [], mid: 50 },
    { words: [{ left: 30, right: 70 }], mid: 80 },
  ], 100, 100);
  assert.deepEqual(tiles, [
    { x: 0, y: 0, w: 55, h: 35, word: 0 },      // cut half-way through the space between the words
    { x: 55, y: 0, w: 45, h: 35, word: 1 },     // the last word reaches the right edge
    { x: 0, y: 35, w: 100, h: 30, word: -1 },   // a line with no words stays still
    { x: 0, y: 65, w: 100, h: 35, word: 2 },    // the last line reaches the bottom
  ]);
});

test("keyframes saved with only some settings get the server's defaults, so the keyframe list can show them", () => {
  const tl = T.normalize({ tracks: [{ id: "V1", kind: "video", clips: [{ id: "a", asset_id: "x", start: 0, duration: 2, keys: [{ t: 0, x: -0.2 }, { t: 2, scale: 0.6, curve: "back_big" }] }] }] } as never);
  const keys = tl.tracks[0].clips[0].keys!;
  assert.deepEqual(keys[0], { t: 0, x: -0.2, opacity: 1, scale: 1, y: 0 });
  assert.deepEqual(keys[1], { t: 2, scale: 0.6, curve: "back_big", opacity: 1, x: 0, y: 0 });
  assert.equal(T.normalize({ tracks: [{ id: "V1", kind: "video", clips: [{ id: "a", asset_id: "x", start: 0, duration: 2 }] }] } as never).tracks[0].clips[0].keys, undefined, "no keys: left alone");
});

test("a filled clip's focus can pan at a steady speed to its end point, as the export does", () => {
  const fx = { focus_x: 0, focus_y: 0.5, focus_x_end: 1, focus_y_end: null };
  assert.deepEqual(T.coverFocus(fx, 0, 2), { x: 0, y: 0.5 });
  assert.deepEqual(T.coverFocus(fx, 1, 2), { x: 0.5, y: 0.5 }, "half-way");
  assert.deepEqual(T.coverFocus(fx, 5, 2), { x: 1, y: 0.5 }, "held at the end point");
  assert.deepEqual(T.coverFocus({ focus_x: 0.3, focus_y: 0.7 }, 1, 2), { x: 0.3, y: 0.7 }, "no end point: still");
});

test("the pan can start and stop smoothly: the keyframes' smooth curve, as the export does", () => {
  const fx = { focus_x: 0, focus_y: 0.5, focus_x_end: 1, focus_ease: true };
  assert.equal(T.coverFocus(fx, 0.5, 2).x, T.curveAt("smooth", 0.25), "a quarter in: only about 16% of the way");
  assert.equal(T.coverFocus(fx, 1, 2).x, 0.5, "half-way is still half-way");
  assert.equal(T.coverFocus({ ...fx, focus_ease: false }, 0.5, 2).x, 0.25);
});

test("the fade at audio cuts is one of the offered lengths, saved with the project", () => {
  const tl = T.emptyTimeline();
  assert.equal(T.setJoinFade(tl, 0.05).join_fade, 0.05);
  assert.equal(T.setJoinFade(tl, 0.3), tl, "an unoffered length changes nothing");
  assert.deepEqual(T.JOIN_FADES.map(f => f.s), [0.012, 0.05, 0.15]);
});

test("a title's drop shadow can fall any of six ways and be anything from faint to solid, as the export draws it", () => {
  const px = (n: number) => `${n}px`;
  assert.equal(T.textShadowCss({ shadow: 4 }, px), "4px 4px 0 #000000bf", "down-right and 75% unless set");
  assert.equal(T.textShadowCss({ shadow: 4, shadow_dir: "up-left", shadow_opacity: 1 }, px), "-4px -4px 0 #000000ff");
  assert.equal(T.textShadowCss({ shadow: 4, shadow_dir: "down", shadow_opacity: 0.3 }, px), "0px 4px 0 #0000004d");
});

test("a gradient title can run at any angle (CSS degrees), unless it spreads out from the middle", () => {
  assert.equal(T.gradientCss({ gradient: ["#ff0000", "#0000ff"], gradient_dir: "down", gradient_angle: 30 })!.backgroundImage, "linear-gradient(30deg, #ff0000, #0000ff)");
  assert.equal(T.gradientCss({ gradient: ["#ff0000", "#0000ff"], gradient_dir: "across", gradient_angle: null })!.backgroundImage, "linear-gradient(to right, #ff0000, #0000ff)");
  assert.match(T.gradientCss({ gradient: ["#ff0000", "#0000ff"], gradient_dir: "radial", gradient_angle: 30 })!.backgroundImage, /^radial-gradient/);
});

test("with an In/Out range, the chapter list covers only that part, timed from its start (as a range export)", () => {
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30,
    markers: [{ t: 5, label: "Before" }, { t: 70, label: "Setup" }, { t: 100.6, label: "Demo" }, { t: 130, label: "Q&A" }, { t: 200, label: "After" }],
    tracks: [{ id: "V1", kind: "video", clips: [{ id: "c", asset_id: "a", start: 0, duration: 300, in_point: 0, speed: 1, volume: 1, muted: false }] }] };
  const r = T.chapterText(tl, [60, 180]);
  assert.equal(r.text, "0:00 Start\n0:10 Setup\n0:40 Demo\n1:10 Q&A");
  assert.deepEqual(r.problems, []);
  assert.deepEqual(T.chapterText(tl, [10, 20]).problems, ["No markers inside the In/Out range"]);
  assert.equal(T.chapterText(tl).text.split("\n").length, 6, "without a range: the whole timeline (with Start), as before");
});

test("each pause can leave its own amount, the rest the shared one", () => {
  assert.deepEqual(T.leaveEach([[2, 5], [10, 12], [20, 21]], [undefined, 0, 0.8], 0.4), [[2.2, 4.8], [10, 12], [20.4, 20.6]]);
  assert.deepEqual(T.leaveEach([[2, 3]], [1.2], 0), [], "a pause no longer than what it leaves is left alone");
  assert.deepEqual(T.leaveEach([[2, 5]], [0.4], 0, 2), [[2.4, 4.6]], "as played: speed applies");
});

test("a clip's sound can dip between two times, with short ramps, leaving the rest of its level alone", () => {
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30,
    tracks: [{ id: "A1", kind: "audio", clips: [{ id: "m", asset_id: "a", start: 10, duration: 20, in_point: 0, speed: 1, volume: 1, muted: false }] }] };
  const keys = T.findClip(T.dipVolume(tl, "m", 15, 20, 0.3), "m")!.clip.vol_keys!;
  assert.deepEqual(keys.map(k => [+k.t.toFixed(2), k.gain]), [[0, 1], [4.7, 1], [5, 0.3], [10, 0.3], [10.3, 1], [20, 1]]);
  assert.equal(T.evalVol(keys, 7), 0.3); assert.equal(T.evalVol(keys, 2), 1); assert.equal(T.evalVol(keys, 15), 1);
  // a second dip keeps the first; one that reaches past the clip's end is clipped to it
  const two = T.findClip(T.dipVolume(T.dipVolume(tl, "m", 15, 20, 0.3), "m", 25, 40, 0.5), "m")!.clip.vol_keys!;
  assert.equal(T.evalVol(two, 7), 0.3); assert.equal(T.evalVol(two, 18), 0.5); assert.equal(T.evalVol(two, 20), 0.5);
  assert.equal(T.dipVolume(tl, "m", 40, 50, 0.3), tl, "a stretch outside the clip changes nothing");
});

test("a dip can be applied to several selected clips at once, skipping titles and clips it misses", () => {
  const tl: T.Timeline = { version: 1, width: 1280, height: 720, fps: 30, tracks: [
    { id: "A1", kind: "audio", clips: [{ id: "voice", asset_id: "a", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false },
                                      { id: "late", asset_id: "a", start: 30, duration: 5, in_point: 0, speed: 1, volume: 1, muted: false }] },
    { id: "A2", kind: "audio", clips: [{ id: "music", asset_id: "b", start: 2, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false }] },
    { id: "T1", kind: "video", clips: [{ id: "title", asset_id: "", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false, text: { content: "Hi" } as T.TextSpec }] }] };
  const r = T.dipVolumeMany(tl, ["voice", "music", "late", "title"], 4, 6, 0.2);
  assert.equal(r.count, 2);
  assert.equal(T.evalVol(T.findClip(r.tl, "voice")!.clip.vol_keys, 5), 0.2, "voice dips at 4–6 s of the timeline");
  assert.equal(T.evalVol(T.findClip(r.tl, "music")!.clip.vol_keys, 3), 0.2, "music (starting at 2 s) dips at its own 2–4 s");
  assert.equal(T.findClip(r.tl, "late")!.clip.vol_keys, undefined);
  assert.equal(T.findClip(r.tl, "title")!.clip.vol_keys, undefined);
});

test("the section around the playhead runs from the marker before it to the next one", () => {
  const tl = { version: 1, width: 1280, height: 720, fps: 30, tracks: [], markers: [{ t: 2 }, { t: 5 }, { t: 9 }] } as unknown as T.Timeline;
  assert.deepEqual(T.sectionAt(tl, 1, 12), [0, 2], "before the first marker: from the start");
  assert.deepEqual(T.sectionAt(tl, 3.5, 12), [2, 5]);
  assert.deepEqual(T.sectionAt(tl, 5, 12), [5, 9], "on a marker: that marker's section");
  assert.deepEqual(T.sectionAt(tl, 10, 12), [9, 12], "after the last marker: to the end");
  assert.deepEqual(T.sectionAt({ ...tl, markers: [] }, 4, 12), [0, 12], "no markers: the whole timeline");
  assert.equal(T.sectionAt({ ...tl, markers: [] }, 0, 0), null);
});

test("each marker's own section, as the marker list's range button sets it", () => {
  const tl = { version: 1, width: 1280, height: 720, fps: 30, tracks: [], markers: [{ t: 0 }, { t: 4 }, { t: 7 }] } as unknown as T.Timeline;
  assert.deepEqual(T.sortedMarkers(tl).map(m => T.sectionAt(tl, m.t, 10)), [[0, 4], [4, 7], [7, 10]]);
});

test("a title's shadow can fall at any angle, matching the diagonal directions at 45° steps", () => {
  assert.deepEqual(T.shadowUnit({ shadow_angle: 45 }), [1, 1]);
  assert.deepEqual(T.shadowUnit({ shadow_angle: 225 }), T.EXTRUDE_DIRS["up-left"]);
  assert.deepEqual(T.shadowUnit({ shadow_angle: 0 }), [1.4142, 0]);
  assert.deepEqual(T.shadowUnit({ shadow_dir: "up", shadow_angle: null }), [0, -1], "no angle: the direction");
  const css = T.textShadowCss({ shadow: 10, shadow_angle: 90 } as T.TextSpec, px => `${px.toFixed(1)}px`);
  assert.match(css ?? "", /0\.0px 14\.1px 0 #000000bf/);
});

test("several volume points at once: set, nudge and delete", async () => {
  let tl = T.addClip(T.emptyTimeline(), "A1", clip({ duration: 10 }));
  const id = tl.tracks.find(t => t.clips.length)!.clips[0].id;
  for (const t of [0, 3, 5, 7]) tl = T.addVolKey(tl, id, t);
  const keys = () => T.findClip(tl, id)!.clip.vol_keys!.map(k => k.gain);
  tl = T.setVolKeysGain(tl, id, [1, 2], { gain: 0.3 });
  assert.deepEqual(keys(), [1, 0.3, 0.3, 1]);
  tl = T.setVolKeysGain(tl, id, [0, 1, 2, 3], { by: -0.4 });
  assert.deepEqual(keys(), [0.6, 0, 0, 0.6], "nudged, never below 0");
  tl = T.setVolKeysGain(tl, id, [3], { by: 4 });
  assert.equal(keys()[3], 4, "never above 400%");
  tl = T.deleteVolKeys(tl, id, [0, 2]);
  assert.deepEqual(T.findClip(tl, id)!.clip.vol_keys!.map(k => k.t), [3, 7]);
  tl = T.deleteVolKeys(tl, id, [1]);
  assert.equal(T.findClip(tl, id)!.clip.vol_keys, undefined, "one point left is just a level: dropped");
});

test("ticked volume points move earlier or later together, within the clip and their neighbours", async () => {
  let tl = T.addClip(T.emptyTimeline(), "A1", clip({ duration: 10 }));
  const id = tl.tracks.find(t => t.clips.length)!.clips[0].id;
  for (const t of [0, 3, 5, 7]) tl = T.addVolKey(tl, id, t);
  const times = (x: T.Timeline) => T.findClip(x, id)!.clip.vol_keys!.map(k => k.t);
  let r = T.shiftVolKeys(tl, id, [1, 2], 0.5);
  assert.deepEqual([times(r.tl), r.moved], [[0, 3.5, 5.5, 7], 0.5]);
  r = T.shiftVolKeys(tl, id, [1, 2], 5);
  assert.deepEqual([times(r.tl), r.moved], [[0, 4.99, 6.99, 7], 1.99], "stops short of the next point");
  r = T.shiftVolKeys(tl, id, [3], 10);
  assert.deepEqual(times(r.tl), [0, 3, 5, 10], "not past the clip's end");
  r = T.shiftVolKeys(tl, id, [0], -1);
  assert.equal(r.moved, 0, "nothing before the start");
  assert.equal(r.tl, tl);
});

test("markers can be moved, keep time order, and don't land on another marker", () => {
  let tl = T.emptyTimeline();
  for (const t of [2, 5, 9]) tl = T.toggleMarker(tl, t);
  tl = T.labelMarker(tl, 0, "Intro");
  const at = (x: T.Timeline) => T.sortedMarkers(x).map(m => [m.t, m.label]);
  assert.deepEqual(at(T.moveMarker(tl, 0, 7.12345)), [[5, ""], [7.123, "Intro"], [9, ""]], "moves, keeps its label, re-sorts");
  assert.equal(T.moveMarker(tl, 0, 5.02), tl, "not onto another marker");
  assert.equal(T.moveMarker(tl, 1, 5), tl, "same place is no change");
  assert.deepEqual(at(T.moveMarker(tl, 2, -3)), [[0, ""], [2, "Intro"], [5, ""]], "not before 0");
  assert.equal(T.moveMarker(tl, 7, 1), tl);
});

test("markers can be cleared all at once or only inside a range", () => {
  let tl = T.emptyTimeline();
  for (const t of [1, 2, 4, 8]) tl = T.toggleMarker(tl, t);
  let r = T.clearMarkers(tl, [2, 4]);
  assert.deepEqual([T.sortedMarkers(r.tl).map(m => m.t), r.removed], [[1, 8], 2], "range ends included");
  r = T.clearMarkers(tl, [5, 3]);
  assert.deepEqual([T.sortedMarkers(r.tl).map(m => m.t), r.removed], [[1, 2, 8], 1], "either order");
  r = T.clearMarkers(tl);
  assert.deepEqual([r.tl.markers, r.removed], [[], 4]);
  r = T.clearMarkers(tl, [5, 7]);
  assert.equal(r.tl, tl); assert.equal(r.removed, 0);
});

test("markers from the playhead on shift together, not past the marker before them", () => {
  let tl = T.emptyTimeline();
  for (const t of [1, 4, 6]) tl = T.toggleMarker(tl, t);
  const at = (x: T.Timeline) => T.sortedMarkers(x).map(m => m.t);
  let r = T.shiftMarkersFrom(tl, 4, 2.5);
  assert.deepEqual([at(r.tl), r.moved, r.count], [[1, 6.5, 8.5], 2.5, 2], "a marker at the playhead moves too");
  r = T.shiftMarkersFrom(tl, 3, -10);
  assert.deepEqual([at(r.tl), r.moved], [[1, 1.051, 3.051], -2.949], "stops just after the marker before");
  r = T.shiftMarkersFrom(tl, 0, -5);
  assert.equal(r.moved, -1, "the first marker stops at 0");
  r = T.shiftMarkersFrom(tl, 7, 1);
  assert.deepEqual([r.tl, r.count], [tl, 0], "nothing after the playhead");
});

test("a marker at the start of each clip on a track, skipping spots already marked", () => {
  let tl = T.emptyTimeline();
  const v = tl.tracks.find(t => t.kind === "video")!.id;
  tl = T.addClip(tl, v, clip({ duration: 4 }));
  tl = T.addClip(tl, v, clip({ start: 4, duration: 3 }));
  tl = T.addClip(tl, v, clip({ start: 9, duration: 2 }));
  tl = T.labelMarker(T.toggleMarker(tl, 4.02), 0, "Mine");
  const names: Record<number, string> = { 0: "Intro.mp4", 9: "  Outro.mp4  " };
  const r = T.markersFromClips(tl, v, c => names[c.start] ?? "");
  assert.equal(r.added, 2);
  assert.deepEqual(T.sortedMarkers(r.tl).map(m => [m.t, m.label]), [[0, "Intro.mp4"], [4.02, "Mine"], [9, "Outro.mp4"]]);
  assert.equal(T.markersFromClips(r.tl, v).added, 0, "a second run adds nothing");
  assert.equal(T.markersFromClips(tl, "nope").tl, tl);
});

test("find and replace in titles: plain text, case and whole-word options, locked tracks left alone", () => {
  let tl = T.addTrack(T.emptyTimeline(), "text");
  const txt = tl.tracks.find(t => t.kind === "text")!.id;
  const title = (start: number, content: string) => clip({ start, duration: 1, asset_id: "", text: { content, size: 48, color: "#ffffff", position: "bottom", box: false } });
  tl = T.addClip(tl, txt, title(0, "Welcome to DataYade. Datayade is local."));
  tl = T.addClip(tl, txt, title(2, "Data first (v1.0)"));
  tl = T.addClip(tl, txt, title(4, "Datayade"));
  const texts = (x: T.Timeline) => x.tracks.find(t => t.id === txt)!.clips.map(c => c.text!.content);
  assert.deepEqual(T.countInTitles(tl, "datayade"), { hits: 3, titles: 2 });
  assert.deepEqual(T.countInTitles(tl, "Data", { matchCase: true, wholeWord: true }), { hits: 1, titles: 1 });
  assert.deepEqual(T.countInTitles(tl, "(v1.0)"), { hits: 1, titles: 1 }, "brackets and dots are plain text");
  let r = T.replaceInTitles(tl, "datayade", "DataYade $1");
  assert.equal(r.titles, 2);
  assert.deepEqual(texts(r.tl), ["Welcome to DataYade $1. DataYade $1 is local.", "Data first (v1.0)", "DataYade $1"]);
  r = T.replaceInTitles(tl, "Datayade", "", { matchCase: true });
  assert.deepEqual(texts(r.tl), ["Welcome to DataYade.  is local.", "Data first (v1.0)", "Datayade"], "a title left empty keeps its text");
  const locked = { ...tl, tracks: tl.tracks.map(t => t.id === txt ? { ...t, locked: true } : t) };
  assert.deepEqual([T.replaceInTitles(locked, "data", "x").titles, T.countInTitles(locked, "data").hits], [0, 0]);
  assert.equal(T.replaceInTitles(tl, "", "x").tl, tl);
});

test("stepping through the titles that match, in timeline order, wrapping round", () => {
  let tl = T.addTrack(T.addTrack(T.emptyTimeline(), "text"), "text");
  const [t1, t2] = tl.tracks.filter(t => t.kind === "text").map(t => t.id);
  const title = (start: number, content: string) => clip({ start, duration: 1, asset_id: "", text: { content, size: 48, color: "#ffffff", position: "bottom", box: false } });
  tl = T.addClip(tl, t2, title(0, "Hello world"));
  tl = T.addClip(tl, t1, title(0, "Hello there"));
  tl = T.addClip(tl, t1, title(3, "Goodbye"));
  tl = T.addClip(tl, t2, title(5, "hello again"));
  const m = T.titleMatches(tl, "hello");
  assert.deepEqual(m.map(x => [x.start, x.track]), [[0, t1], [0, t2], [5, t2]], "start time, then track order");
  assert.deepEqual([T.stepMatch(m, null, 1), T.stepMatch(m, null, -1)], [0, 2]);
  assert.deepEqual([T.stepMatch(m, m[2].id, 1), T.stepMatch(m, m[0].id, -1), T.stepMatch(m, m[0].id, 1)], [0, 2, 1]);
  assert.equal(T.stepMatch([], null, 1), null);
  assert.deepEqual(T.titleMatches(tl, "hello", { matchCase: true }).map(x => x.start), [5], "only the lower-case one");
});

test("replace in one title only", () => {
  let tl = T.addTrack(T.emptyTimeline(), "text");
  const txt = tl.tracks.find(t => t.kind === "text")!.id;
  const title = (start: number, content: string) => clip({ start, duration: 1, asset_id: "", text: { content, size: 48, color: "#ffffff", position: "bottom", box: false } });
  tl = T.addClip(tl, txt, title(0, "cat and cat"));
  tl = T.addClip(tl, txt, title(2, "a cat"));
  const [a, b] = tl.tracks.find(t => t.id === txt)!.clips.map(c => c.id);
  const r = T.replaceInTitles(tl, "cat", "dog", { only: b });
  assert.equal(r.titles, 1);
  assert.deepEqual(r.tl.tracks.find(t => t.id === txt)!.clips.map(c => c.text!.content), ["cat and cat", "a dog"]);
  assert.deepEqual(T.replaceInTitles(tl, "cat", "dog", { only: a }).tl.tracks.find(t => t.id === txt)!.clips[0].text!.content, "dog and dog", "every match in that title");
  assert.equal(T.replaceInTitles(tl, "cat", "dog", { only: "nope" }).titles, 0);
});

test("find & replace in chapter marker labels", () => {
  let tl = T.emptyTimeline();
  tl = { ...tl, markers: [{ t: 0, label: "Intro" }, { t: 5, label: "Demo of the demo" }, { t: 9, label: "demo" }, { t: 12, label: "Outro" }] };
  assert.equal(T.countInMarkers(tl, "demo"), 2);
  assert.equal(T.countInMarkers(tl, "Demo", { matchCase: true }), 1);
  assert.equal(T.countInMarkers(tl, "", {}), 0);
  let r = T.replaceInMarkers(tl, "demo", "Walkthrough $1");
  assert.equal(r.markers, 2);
  assert.deepEqual(r.tl.markers!.map(m => m.label), ["Intro", "Walkthrough $1 of the Walkthrough $1", "Walkthrough $1", "Outro"]);
  assert.equal(tl.markers![1].label, "Demo of the demo");              // the original is untouched
  r = T.replaceInMarkers(tl, "demo", "", { wholeWord: true });          // "demo" alone would be left empty: kept
  assert.equal(r.markers, 1);
  assert.deepEqual(r.tl.markers!.map(m => m.label), ["Intro", " of the ", "demo", "Outro"]);
  r = T.replaceInMarkers(tl, "nothing", "x");
  assert.equal(r.markers, 0); assert.equal(r.tl, tl);
});

test("changeCase: upper, lower, sentence and title case", () => {
  const s = "the BEST of local-first software. it's here!\nwelcome to the show";
  assert.equal(T.changeCase(s, "upper"), "THE BEST OF LOCAL-FIRST SOFTWARE. IT'S HERE!\nWELCOME TO THE SHOW");
  assert.equal(T.changeCase(s, "lower"), "the best of local-first software. it's here!\nwelcome to the show");
  assert.equal(T.changeCase(s, "sentence"), "The best of local-first software. It's here!\nWelcome to the show");
  assert.equal(T.changeCase(s, "title"), "The Best of Local-First Software. It's Here!\nWelcome to the Show");
  assert.equal(T.changeCase("so i said hi", "sentence"), "So I said hi");
  assert.equal(T.changeCase("a tale of two cities", "title"), "A Tale of Two Cities");
  assert.equal(T.changeCase("élan vital", "title"), "Élan Vital");
  // names with capitals inside and short acronyms survive sentence and title case
  const n = "WELCOME to DataYade, the YouTube API on TV";
  assert.equal(T.changeCase(n, "sentence"), "Welcome to DataYade, the YouTube API on TV");
  assert.equal(T.changeCase(n, "title"), "Welcome to DataYade, the YouTube API on TV");
  assert.equal(T.changeCase("ALL CAPS API TEXT", "sentence"), "All caps api text");   // all in capitals: no telling, so all lowered
  assert.equal(T.changeCase("DataYade", "lower"), "datayade");
});

test("caseTitles changes the chosen titles and leaves locked tracks alone", () => {
  let r0 = T.addText(T.emptyTimeline(), 0);
  let tl = T.setText(r0.tl, r0.id, { content: "hello world" });
  r0 = T.addText(tl, 5); tl = T.setText(r0.tl, r0.id, { content: "second one" });
  const tid = tl.tracks.find(t => t.kind === "text")!.id;
  const [a, b] = tl.tracks.find(t => t.id === tid)!.clips;
  let r = T.caseTitles(tl, [a.id], "upper");
  assert.equal(r.titles, 1);
  assert.deepEqual(r.tl.tracks.find(t => t.id === tid)!.clips.map(c => c.text!.content), ["HELLO WORLD", "second one"]);
  r = T.caseTitles(tl, [a.id, b.id], "lower");
  assert.equal(r.titles, 0); assert.equal(r.tl, tl);                    // already lower case: nothing to do
  const locked = { ...tl, tracks: tl.tracks.map(t => t.id === tid ? { ...t, locked: true } : t) };
  assert.equal(T.caseTitles(locked, [a.id, b.id], "upper").titles, 0);
});

test("tidyText cleans spaces, punctuation and quotes", () => {
  assert.equal(T.tidyText("  Hello   world ,how are you ?  "), "Hello world, how are you?");
  assert.equal(T.tidyText("Wait...what"), "Wait… what");
  assert.equal(T.tidyText(`She said "it's fine" and 'ok'`), "She said “it’s fine” and ‘ok’");
  assert.equal(T.tidyText("line one  \n\n\n\n  line two"), "line one\n\nline two");
  assert.equal(T.tidyText("Version 2.5 at 10:30, e.g. now"), "Version 2.5 at 10:30, e.g. now");   // numbers keep their . and :
  assert.equal(T.tidyText("Already tidy."), "Already tidy.");
  assert.equal(T.tidyText("see https://example.com/a?b=1,c"), "see https://example.com/a?b=1,c");
});

test("tidyTitles skips locked tracks and unchanged titles", () => {
  let r0 = T.addText(T.emptyTimeline(), 0);
  let tl = T.setText(r0.tl, r0.id, { content: "a  b" });
  const id = r0.id;
  let r = T.tidyTitles(tl, [id]);
  assert.equal(r.titles, 1); assert.equal(T.findClip(r.tl, id)!.clip.text!.content, "a b");
  assert.equal(T.tidyTitles(r.tl, [id]).titles, 0);
  const locked = { ...tl, tracks: tl.tracks.map(t => t.kind === "text" ? { ...t, locked: true } : t) };
  assert.equal(T.tidyTitles(locked, [id]).titles, 0);
});

test("reading speed and making a title readable", () => {
  assert.equal(T.readingSpeed("  ab   cd ", 1), 5);                 // "ab cd"
  assert.equal(T.readableDuration("short"), 1);                       // never under a second
  assert.equal(T.readableDuration("x".repeat(51)), 3);                // 51 / 17
  assert.equal(T.readableDuration("x".repeat(52)), 3.1);              // rounded up to a tenth
  let r0 = T.addText(T.emptyTimeline(), 0);                          // titles are 3 s long
  let tl = T.setText(r0.tl, r0.id, { content: "x".repeat(85) });     // needs 5 s
  const id = r0.id;
  let r = T.makeReadable(tl, id);
  assert.equal(r.changed, true); assert.equal(r.short, false); assert.equal(r.duration, 5);
  assert.equal(T.makeReadable(r.tl, id).changed, false);             // already readable
  const r1 = T.addText(tl, 4);                                       // another title at 4 s: only 1 s of room
  r = T.makeReadable(r1.tl, id);
  assert.equal(r.changed, true); assert.equal(r.short, true); assert.equal(r.duration, 4);
  const r2 = T.addText(tl, 3);                                       // butted right up: no room at all
  r = T.makeReadable(r2.tl, id);
  assert.equal(r.changed, false); assert.equal(r.short, true); assert.equal(r.tl, r2.tl);
});

test("makeAllReadable lengthens every fast title it has room for", () => {
  let r0 = T.addText(T.emptyTimeline(), 0); let tl = T.setText(r0.tl, r0.id, { content: "x".repeat(85) });   // 0–3 s, needs 5
  const a = r0.id;
  r0 = T.addText(tl, 3); tl = T.setText(r0.tl, r0.id, { content: "y".repeat(68) });                             // 3–6 s, needs 4
  const b = r0.id;
  r0 = T.addText(tl, 10); tl = T.setText(r0.tl, r0.id, { content: "fine" });                                    // readable already
  assert.deepEqual(T.fastTitles(tl), [a, b]);
  const r = T.makeAllReadable(tl);
  assert.equal(r.fixed, 1);                 // b grows to 4 s; a is butted up against b and has no room
  assert.equal(r.left, 1);
  assert.equal(T.findClip(r.tl, b)!.clip.duration, 4);
  assert.equal(T.findClip(r.tl, a)!.clip.duration, 3);
  assert.equal(T.makeAllReadable(T.emptyTimeline()).fixed, 0);
});

test("splitTitleText picks a natural break near the middle", () => {
  assert.deepEqual(T.splitTitleText("Welcome to the show. Today we talk about local software."), ["Welcome to the show.", "Today we talk about local software."]);
  assert.deepEqual(T.splitTitleText("First line\nsecond line"), ["First line", "second line"]);
  assert.deepEqual(T.splitTitleText("If it rains tomorrow, we will stay at home and read"), ["If it rains tomorrow,", "we will stay at home and read"]);
  assert.deepEqual(T.splitTitleText("one two three four"), ["one two", "three four"]);
  assert.equal(T.splitTitleText("Supercalifragilistic"), null);
  assert.equal(T.splitTitleText("   "), null);
});

test("splitTitle makes two titles that share the time by length", () => {
  const r0 = T.addText(T.emptyTimeline(), 2);                           // 2–5 s
  const tl = T.setText(r0.tl, r0.id, { content: "Short one here now. And the second part is a bit longer." });
  const r = T.splitTitle(tl, r0.id)!;
  const a = T.findClip(r.tl, r.ids[0])!.clip, b = T.findClip(r.tl, r.ids[1])!.clip;
  assert.equal(a.text!.content, "Short one here now."); assert.equal(b.text!.content, "And the second part is a bit longer.");
  assert.equal(a.start, 2); assert.ok(Math.abs(a.start + a.duration - b.start) < 1e-9); assert.ok(Math.abs(b.start + b.duration - 5) < 1e-9);
  assert.ok(a.duration < b.duration);
  assert.equal(T.splitTitle(T.setText(tl, r0.id, { content: "Word" }), r0.id), null);
});

test("joinTitles merges a title with the next one on its track", () => {
  let r0 = T.addText(T.emptyTimeline(), 0); let tl = T.setText(r0.tl, r0.id, { content: "Today we are talking " });   // 0–3
  const a = r0.id;
  r0 = T.addText(tl, 4); tl = T.setText(r0.tl, r0.id, { content: " about software." });                                      // 4–7
  const b = r0.id;
  assert.equal(T.nextTitle(tl, a)!.id, b);
  assert.equal(T.nextTitle(tl, b), null);
  const r = T.joinTitles(tl, a)!;
  assert.equal(r.joined, b);
  const c = T.findClip(r.tl, a)!.clip;
  assert.equal(c.text!.content, "Today we are talking about software.");
  assert.equal(c.start, 0); assert.equal(c.duration, 7);                // spans the gap and the second title
  assert.equal(T.findClip(r.tl, b), null);
  assert.equal(T.joinTitles(tl, b), null);                               // nothing after the last one
  // split then join gives the original text back
  const s0 = T.addText(T.emptyTimeline(), 0); const one = T.setText(s0.tl, s0.id, { content: "First half. Second half." });
  const sp = T.splitTitle(one, s0.id)!;
  assert.equal(T.findClip(T.joinTitles(sp.tl, sp.ids[0])!.tl, s0.id)!.clip.text!.content, "First half. Second half.");
});
