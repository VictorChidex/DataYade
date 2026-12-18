import test from "node:test";
import assert from "node:assert/strict";
import { filterAssets, isMediaFilter, isMediaSort, sortAssets } from "./media.ts";

const as = [
  { filename: "Interview Take 1.mp4", media_type: "video" },
  { filename: "interview_voice.wav", media_type: "audio" },
  { filename: "Logo final.png", media_type: "image" },
  { filename: "Project export.mp4", media_type: "video", source: "render" },
];
const names = (x: { filename: string }[]) => x.map(a => a.filename);

test("no query and 'all' returns everything, as a new array", () => {
  assert.deepEqual(names(filterAssets(as, "", "all")), names(as));
  assert.notEqual(filterAssets(as, "", "all"), as);
});
test("the query is case-insensitive and needs every word", () => {
  assert.deepEqual(names(filterAssets(as, "INTERVIEW", "all")), ["Interview Take 1.mp4", "interview_voice.wav"]);
  assert.deepEqual(names(filterAssets(as, " interview  take ", "all")), ["Interview Take 1.mp4"]);
  assert.deepEqual(filterAssets(as, "zzz", "all"), []);
});
test("kind filters by media type, and 'render' means the app's own exports", () => {
  assert.deepEqual(names(filterAssets(as, "", "audio")), ["interview_voice.wav"]);
  assert.deepEqual(names(filterAssets(as, "", "video")), ["Interview Take 1.mp4", "Project export.mp4"]);
  assert.deepEqual(names(filterAssets(as, "", "render")), ["Project export.mp4"]);
  assert.deepEqual(names(filterAssets(as, "interview", "video")), ["Interview Take 1.mp4"]);
});
test("filter keys validate", () => { assert.ok(isMediaFilter("image")); assert.ok(!isMediaFilter("docs")); });

test("sortAssets: newest keeps server order, others sort with ties kept stable", () => {
  const xs = [
    { filename: "clip 10.mp4", size: 5, meta: { duration: 3 } },
    { filename: "Clip 2.mp4", size: 9, meta: { duration: 3 } },
    { filename: "logo.png", size: 1 },
    { filename: "a.wav", size: 9, meta: { duration: 60 } },
  ];
  const n = (x: { filename: string }[]) => x.map(a => a.filename);
  assert.deepEqual(n(sortAssets(xs, "newest")), n(xs));
  assert.deepEqual(n(sortAssets(xs, "oldest")), [...n(xs)].reverse());
  assert.deepEqual(n(sortAssets(xs, "name")), ["a.wav", "Clip 2.mp4", "clip 10.mp4", "logo.png"]);
  assert.deepEqual(n(sortAssets(xs, "size")), ["Clip 2.mp4", "a.wav", "clip 10.mp4", "logo.png"], "equal sizes keep server order");
  assert.deepEqual(n(sortAssets(xs, "duration")), ["a.wav", "clip 10.mp4", "Clip 2.mp4", "logo.png"], "images count as 0 s");
  assert.notEqual(sortAssets(xs, "newest"), xs);
  assert.ok(isMediaSort("size") && !isMediaSort("random"));
});
