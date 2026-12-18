import test from "node:test";
import assert from "node:assert/strict";
import { noMatchText, proxyBadge, proxyWaiting, captionBadge, captionsPending, filterAssets, isMediaFilter, isMediaSort, parseTagInput, sortAssets, tagCounts, tagQuery, pickDropped } from "./media.ts";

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

test("tags: search matches tags, #tag matches a whole tag, counts and typed input", () => {
  const xs = [
    { filename: "a.mp4", media_type: "video", tags: ["b roll", "city"] },
    { filename: "b.mp4", media_type: "video", tags: ["city night"] },
    { filename: "city.png", media_type: "image" },
  ];
  const n = (q: string) => filterAssets(xs, q, "all").map(a => a.filename);
  assert.deepEqual(n("city"), ["a.mp4", "b.mp4", "city.png"], "plain words look in names and tags");
  assert.deepEqual(n("#city"), ["a.mp4"], "#tag needs the whole tag");
  assert.deepEqual(n(tagQuery("b roll")), ["a.mp4"]);
  assert.deepEqual(n("#b-roll mp4"), ["a.mp4"]);
  assert.deepEqual(n("#"), ["a.mp4", "b.mp4", "city.png"], "a lone # is ignored");
  assert.deepEqual(filterAssets(xs, "#city", "image"), []);
  assert.deepEqual(tagCounts([...xs, { tags: ["city", "city"] }]), [["city", 2], ["b roll", 1], ["city night", 1]]);
  assert.deepEqual(parseTagInput(" B-Roll, intro   shot,, b-roll ,"), ["b-roll", "intro shot"]);
  assert.deepEqual(parseTagInput(""), []);
});

test("caption badges and pending check", () => {
  assert.equal(captionBadge(null), null);
  assert.equal(captionBadge(undefined), null);
  assert.equal(captionBadge({ status: "queued", progress: 0, count: 0 })!.label, "CC queued");
  assert.equal(captionBadge({ status: "running", progress: 0.426, count: 0 })!.label, "CC 43%");
  assert.equal(captionBadge({ status: "running", progress: 7, count: 0 })!.label, "CC 100%", "clamped");
  const ok = captionBadge({ status: "ready", progress: 1, count: 1 })!;
  assert.deepEqual([ok.label, ok.tone, ok.title], ["CC", "ok", "1 caption ready"]);
  assert.equal(captionBadge({ status: "ready", progress: 1, count: 12 })!.title, "12 captions ready");
  assert.equal(captionBadge({ status: "failed", progress: 0, count: 0 })!.tone, "bad");
  assert.equal(captionBadge({ status: "weird", progress: 0, count: 0 }), null);
  assert.equal(captionsPending([{ captions: null }, {}, { captions: { status: "ready", progress: 1, count: 2 } }]), false);
  assert.equal(captionsPending([{ captions: { status: "running", progress: 0.1, count: 0 } }]), true);
});

test("noMatchText says which search and filter hide everything", () => {
  assert.equal(noMatchText("  intro ", "audio"), 'No audio matches "intro".');
  assert.equal(noMatchText("intro", "all"), 'No media matches "intro".');
  assert.equal(noMatchText("", "image"), "No images.");
  assert.equal(noMatchText("", "video"), "No video files.");
  assert.equal(noMatchText("logo", "render"), 'No export matches "logo".');
  assert.equal(noMatchText("", "render"), "No exports yet.");
  assert.equal(noMatchText(" ", "all"), "No media matches.");
});

test("preview copy badge", () => {
  const v = (height: number, proxy?: string) => ({ media_type: "video", meta: { height, ...(proxy ? { proxy } : {}) } });
  assert.equal(proxyBadge(v(1080, "pending"))!.label, "Preview…");
  assert.equal(proxyBadge(v(1080))!.tone, "busy", "older files without a state are still waiting");
  assert.equal(proxyBadge(v(1080, "failed"))!.label, "Preview copy failed");
  assert.equal(proxyBadge(v(1080, "ready")), null);
  assert.equal(proxyBadge(v(720)), null, "small videos never get one");
  assert.equal(proxyBadge({ media_type: "audio", meta: {} }), null);
  assert.equal(proxyWaiting(v(1080, "failed")), false, "a failed copy does not keep the list refreshing");
  assert.equal(proxyWaiting(v(2160)), true);
});

test("files dropped from the computer", () => {
  const f = (name: string, type = "") => ({ name, type });
  const r = pickDropped([f("clip.mp4", "video/mp4"), f("notes.txt", "text/plain"), f("song.FLAC"), f("logo.png", "image/png"), f("setup.exe")]);
  assert.deepEqual(r.ok.map(x => x.name), ["clip.mp4", "song.FLAC", "logo.png"], "a missing type falls back to the extension");
  assert.deepEqual(r.skipped, ["notes.txt", "setup.exe"]);
  const many = pickDropped(Array.from({ length: 12 }, (_, i) => f(`v${i}.mp4`, "video/mp4")));
  assert.equal(many.ok.length, 10); assert.deepEqual(many.skipped, ["v10.mp4", "v11.mp4"]);
});
