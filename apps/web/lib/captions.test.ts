import { test } from "node:test";
import assert from "node:assert/strict";
import * as T from "./timeline.ts";
import { addCaptionTrack, captionsForClip, CAPTION_STYLES, splitText } from "./captions.ts";

const COLOR = /^#[0-9a-fA-F]{6}$/;
const base = () => T.addClip(T.emptyTimeline(), "V1", { asset_id: "a", start: 0, duration: 10, in_point: 0, speed: 1, volume: 1, muted: false });

test("every caption style is valid for the exporter's limits", () => {
  assert.ok(Object.keys(CAPTION_STYLES).length >= 5);
  for (const [k, v] of Object.entries(CAPTION_STYLES)) {
    assert.ok(v.style.size >= 8 && v.style.size <= 400, `${k} size`);
    assert.match(v.style.color, COLOR, `${k} colour`);
    assert.ok(["top", "center", "bottom"].includes(v.style.position), `${k} position`);
    assert.equal(typeof v.style.box, "boolean");
    assert.ok(v.label.length > 3);
  }
  assert.deepEqual(CAPTION_STYLES.classic.style, { size: 44, color: "#ffffff", position: "bottom", box: true }, "classic is the old default");
});

test("new captions use the chosen style", () => {
  const caps = [{ start: 0, duration: 2, text: "Hello there" }, { start: 2, duration: 2, text: "Second line" }];
  const r = addCaptionTrack(base(), caps, CAPTION_STYLES.shorts.style);
  assert.equal(r.added, 2);
  const track = r.tl.tracks[r.tl.tracks.length - 1];
  assert.equal(track.kind, "text");
  for (const c of track.clips) assert.deepEqual({ size: c.text!.size, color: c.text!.color, position: c.text!.position, box: c.text!.box }, CAPTION_STYLES.shorts.style);
  assert.deepEqual(track.clips.map(c => c.text!.content), ["Hello there", "Second line"]);
  const plain = addCaptionTrack(base(), caps).tl.tracks.at(-1)!.clips[0].text!;
  assert.equal(plain.size, 44, "no style given: the original look");
});

test("restyleTrack copies one title's look to its whole track and nothing else", () => {
  let tl = addCaptionTrack(base(), [{ start: 0, duration: 2, text: "One" }, { start: 2, duration: 2, text: "Two" }, { start: 4, duration: 2, text: "Three" }]).tl;
  tl = T.addTrack(tl, "text"); // a second text track with its own title
  tl = T.addClip(tl, tl.tracks[tl.tracks.length - 1].id, { asset_id: "", start: 0, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false, text: { content: "Other", size: 72, color: "#00ff00", position: "center", box: true } });
  const trackId = tl.tracks.find(t => t.clips.some(c => c.text?.content === "One"))!.id;
  const first = tl.tracks.find(t => t.id === trackId)!.clips[0];
  tl = T.setText(tl, first.id, { size: 90, color: "#ffe600", position: "top", box: false, content: "One!" });
  const out = T.restyleTrack(tl, first.id);
  const clips = out.tracks.find(t => t.id === trackId)!.clips;
  for (const c of clips) assert.deepEqual({ size: c.text!.size, color: c.text!.color, position: c.text!.position, box: c.text!.box }, { size: 90, color: "#ffe600", position: "top", box: false });
  assert.deepEqual(clips.map(c => c.text!.content), ["One!", "Two", "Three"], "the words are untouched");
  const untouched = out.tracks.find(t => t.id !== trackId && t.kind === "text" && t.clips.length)!.clips[0].text!;
  assert.deepEqual([untouched.content, untouched.size, untouched.color], ["Other", 72, "#00ff00"], "titles on another track keep their look");
  // not a title, locked track, unknown id: nothing happens
  const v = out.tracks[0].clips[0];
  assert.equal(T.restyleTrack(out, v.id), out);
  const locked = { ...out, tracks: out.tracks.map(t => (t.id === trackId ? { ...t, locked: true } : t)) };
  assert.equal(T.restyleTrack(locked, first.id), locked);
  assert.equal(T.restyleTrack(out, "nope"), out);
});

test("captions follow the clip's trim and speed and split long lines", () => {
  const segs = [{ start: 0, end: 4, text: "First sentence here." }, { start: 4, end: 8, text: "Second sentence here." }];
  // the clip shows source 2..8 s, placed at timeline 10 s, at normal speed: first segment is cut, second kept whole
  const caps = captionsForClip(segs, { start: 10, duration: 6, in_point: 2, speed: 1, reverse: false, freeze: false });
  assert.ok(caps.length >= 2);
  assert.ok(Math.abs(caps[0].start - 10) < 1e-6, "starts where the kept part starts");
  const last = caps[caps.length - 1];
  assert.ok(Math.abs(last.start + last.duration - 16) < 0.01, "ends where the clip ends");
  assert.equal(last.text, "Second sentence here.");
  // double speed: the same speech takes half as long on the timeline
  const fast = captionsForClip(segs, { start: 0, duration: 4, in_point: 0, speed: 2, reverse: false, freeze: false });
  assert.ok(Math.abs(fast[fast.length - 1].start + fast[fast.length - 1].duration - 4) < 0.01);
  assert.deepEqual(captionsForClip(segs, { start: 0, duration: 8, in_point: 0, speed: 1, reverse: true, freeze: false }), [], "reversed audio has no matching speech");
  const long = splitText("word ".repeat(30).trim(), 60);
  assert.ok(long.length >= 3 && long.every(p => p.length <= 60));
});
