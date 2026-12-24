import { test } from "node:test";
import assert from "node:assert/strict";
import * as T from "./timeline.ts";
import { addCaptionTrack, captionsForClip, lineCaptions, CAPTION_STYLES, splitText, wordCaptions, alignWords, wordCutRanges, wordsInClip, wordOnTimeline, wordAt, findWords, bareWord } from "./captions.ts";
import type { Word } from "./captions.ts";
import * as C from "./captions.ts";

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

test("text outline and shadow: preview CSS, presets and restyle carry them", () => {
  const u = (px: number) => `${px.toFixed(1)}px`;
  assert.equal(T.textShadowCss({}, u), undefined);
  const o = T.textShadowCss({ outline: 4, outline_color: "#ff0000" }, u)!;
  assert.equal(o.split(", ").length, 12, "a ring of 12 shadows");
  assert.ok(o.includes("#ff0000") && o.startsWith("4.0px 0.0px 0 #ff0000"));
  const both = T.textShadowCss({ outline: 2, shadow: 3 }, u)!;
  assert.equal(both.split(", ").length, 13); assert.ok(both.endsWith("3.0px 3.0px 0 #000000bf"), "75% black, as the export");
  assert.equal(T.textShadowCss({ shadow: 3, shadow_color: "#ff0000", shadow_blur: 10 }, u), "3.0px 3.0px 10.0px #ff0000bf", "a coloured, soft shadow");
  assert.equal(CAPTION_STYLES.pop.style.outline, 5); assert.equal(CAPTION_STYLES.outlined.style.box, false);
  for (const v of Object.values(CAPTION_STYLES)) { assert.ok((v.style.outline ?? 0) >= 0 && (v.style.outline ?? 0) <= 12); assert.ok((v.style.shadow ?? 0) <= 12); }
  const r = addCaptionTrack(T.addClip(T.emptyTimeline(), "V1", { asset_id: "a", start: 0, duration: 4, in_point: 0, speed: 1, volume: 1, muted: false }),
    [{ start: 0, duration: 1, text: "A" }, { start: 1, duration: 1, text: "B" }], CAPTION_STYLES.pop.style);
  const tr = r.tl.tracks[r.tl.tracks.length - 1];
  assert.ok(tr.clips.every(c => c.text!.outline === 5 && c.text!.shadow === 4 && c.text!.outline_color === "#000000"));
  const edited = T.setText(r.tl, tr.clips[0].id, { outline: 9, outline_color: "#00ff00", shadow: 0 });
  const all = T.restyleTrack(edited, tr.clips[0].id).tracks.find(t => t.id === tr.id)!.clips;
  assert.ok(all.every(c => c.text!.outline === 9 && c.text!.outline_color === "#00ff00" && c.text!.shadow === 0), "Apply to all copies the outline and shadow too");
});

test("word-by-word captions follow each word's timing", () => {
  const words: Word[] = [[0, 0.3, "So"], [0.3, 0.6, "today"], [0.6, 0.9, "we"], [0.9, 1.2, "begin."], [1.3, 1.5, "Then"], [3.0, 3.4, "later"], [3.4, 3.8, "on"]];
  const clip = { start: 10, duration: 5, in_point: 0, speed: 1 };
  const one = wordCaptions(words, clip, 1);
  assert.deepEqual(one.map(c => c.text), ["So", "today", "we", "begin.", "Then", "later", "on"]);
  assert.deepEqual([one[0].start, one[0].duration], [10, 0.3], "on the timeline, held until the next word");
  assert.equal(one[4].start + one[4].duration, 11.75, "before a long pause it stays a moment, not until the next word");
  assert.equal(one[6].start + one[6].duration, 13.8 + 0.25);
  const two = wordCaptions(words, clip, 2);
  assert.deepEqual(two.map(c => c.text), ["So today", "we begin.", "Then", "later on"], "a sentence end or a pause ends a group early");
  const three = wordCaptions(words, clip, 3);
  assert.deepEqual(three.map(c => c.text), ["So today we", "begin.", "Then", "later on"]);
  for (const list of [one, two, three]) list.slice(1).forEach((c, i) => assert.ok(c.start >= list[i].start + list[i].duration - 1e-9, "captions never overlap"));
  // trimmed and sped-up clip: only words inside the window, on the clip's clock
  const cut = wordCaptions(words, { start: 0, duration: 1, in_point: 0.3, speed: 2 }, 1);   // source 0.3-2.3
  assert.deepEqual(cut.map(c => c.text), ["today", "we", "begin.", "Then"]);
  assert.deepEqual([cut[0].start, cut[0].duration], [0, 0.15], "2x speed halves the times");
  assert.ok(cut.every(c => c.start + c.duration <= 1 + 1e-9), "nothing runs past the clip's end");
  assert.deepEqual(wordCaptions(words, { ...clip, reverse: true }, 1), []);
  assert.deepEqual(wordCaptions([[0, 0.05, "a"], [0.05, 0.1, "b"]], clip, 1).map(c => [c.text, c.duration]), [["a", 0.05], ["b", 0.3]], "very short words: the last one gets the minimum time");
});

test("word-by-word captions follow corrected caption text", () => {
  const words: Word[] = [[0, 0.4, "Welcome"], [0.4, 0.6, "to"], [0.6, 1, "Sundy"], [1, 1.4, "show."], [2, 2.4, "Local"], [2.4, 2.8, "first"], [3, 3.5, "bye"]];
  // same count: the fixed spelling, the spoken timing
  assert.deepEqual(alignWords([{ start: 0, end: 1.5, text: "Welcome to Sunday show." }], words).map(w => w[2]), ["Welcome", "to", "Sunday", "show."]);
  assert.deepEqual(alignWords([{ start: 0, end: 1.5, text: "Welcome to Sunday show." }], words)[2], [0.6, 1, "Sunday"]);
  // a different count: spread through the speech in order, no overlaps, inside the spoken time
  const merged = alignWords([{ start: 1.9, end: 2.9, text: "Local-first" }], words);
  assert.deepEqual(merged, [[2, 2.8, "Local-first"]]);
  const split = alignWords([{ start: 1.9, end: 2.9, text: "Local first software" }], words);
  assert.deepEqual(split.map(w => w[2]), ["Local", "first", "software"]);
  assert.equal(split[0][0], 2); assert.equal(split[2][1], 2.8);
  split.slice(1).forEach((w, i) => assert.ok(w[0] >= split[i][1] - 1e-9 && w[1] > w[0]));
  // a caption typed by hand over silence: even spread over its own time; a deleted caption's words are gone
  assert.deepEqual(alignWords([{ start: 5, end: 6, text: "Thanks all" }], words), [[5, 5.5, "Thanks"], [5.5, 6, "all"]]);
  assert.deepEqual(alignWords([{ start: 0, end: 1.5, text: "Welcome to Sunday show." }], words).some(w => w[2] === "bye"), false);
  // and it feeds wordCaptions as before
  const caps = wordCaptions(alignWords([{ start: 0, end: 1.5, text: "Welcome to Sunday show." }], words), { start: 0, duration: 4, in_point: 0, speed: 1 }, 2);
  assert.deepEqual(caps.map(c => c.text), ["Welcome to", "Sunday show."]);
});

test("cutting single words from the transcript", () => {
  const words: Word[] = [[0, 0.4, "Welcome"], [0.4, 0.6, "to"], [0.6, 1, "the"], [1, 1.4, "show."], [2, 2.4, "Local"], [2.6, 3, "first"]];
  assert.deepEqual(wordCutRanges(words, [2]), [[0.6, 1]], "touching neighbours: no padding into them");
  assert.deepEqual(wordCutRanges(words, [4]), [[1.95, 2.5]], "padding into the pauses around it, never into the next word");
  assert.deepEqual(wordCutRanges(words, [3, 4]), [[1, 2.5]], "neighbouring picks are one cut, the pause between them too");
  assert.deepEqual(wordCutRanges(words, [5, 1, 1]), [[0.4, 0.6], [2.55, 3.1]], "order and repeats don't matter");
  assert.deepEqual(wordCutRanges(words, [0], 0.2, 10), [[0.2, 0.4]], "clamped to the clip's window");
  assert.deepEqual(wordCutRanges(words, [9, -1]), [], "out of range picks are ignored");
  assert.deepEqual(wordsInClip(words, { duration: 1, in_point: 0.5, speed: 2 }).map(w => w[2]), ["to", "the", "show.", "Local"], "words whose middle is inside source 0.5-2.5");
});

test("the word list follows the playhead", () => {
  assert.deepEqual(wordOnTimeline([3, 3.5, "hi"], { start: 10, in_point: 2, speed: 1 }), [11, 11.5]);
  assert.deepEqual(wordOnTimeline([3, 3.5, "hi"], { start: 10, in_point: 2, speed: 2 }), [10.5, 10.75], "speed shortens it");
  const spans: [number, number][] = [[2, 2.4], [2.4, 2.6], [3, 3.5]];
  assert.equal(wordAt(spans, 2), 0);
  assert.equal(wordAt(spans, 2.4), 1, "a word starts where the last ends");
  assert.equal(wordAt(spans, 2.8), -1, "nothing during a pause");
  assert.equal(wordAt(spans, 3.49), 2);
  assert.equal(wordAt(spans, 3.5), -1);
});

test("finding a word or phrase in the transcript", () => {
  const ws: Word[] = ["So,", "basically", "we", "basically", "start.", "We", "Start", "now", "don't", "stop"].map((w, i) => [i, i + 0.5, w] as Word);
  assert.deepEqual(findWords(ws, "basically"), [[1, 1], [3, 1]]);
  assert.deepEqual(findWords(ws, "  WE start "), [[5, 2]], "case and punctuation ignored; a phrase must be consecutive");
  assert.deepEqual(findWords(ws, "we"), [[2, 1], [5, 1]]);
  assert.deepEqual(findWords(ws, "don't"), [[8, 1]], "apostrophes inside a word count");
  assert.deepEqual(findWords(ws, "start, now!"), [[6, 2]]);
  assert.deepEqual(findWords(ws, ""), []);
  assert.deepEqual(findWords(ws, " ,,, "), [], "punctuation alone finds nothing");
  assert.deepEqual(findWords([[0, 1, "na"], [1, 2, "na"], [2, 3, "na"]], "na na"), [[0, 2]], "matches don't overlap");
  assert.equal(bareWord("'Hello!'"), "hello");
  assert.equal(bareWord("Café,"), "café", "accented letters kept");
});


test("word-by-word captions carry when each word is said, from the caption's start", () => {
  const words: Word[] = [[1, 1.3, "Hello"], [1.4, 1.8, "there"], [1.9, 2.2, "friend."], [3.5, 3.8, "Next"]];
  const caps = wordCaptions(words, { start: 10, duration: 10, in_point: 0.5, speed: 1, reverse: false, freeze: false }, 5);
  assert.equal(caps[0].text, "Hello there friend.", "a sentence end still closes the group");
  assert.deepEqual(caps[0].words, [[0, 0.3], [0.4, 0.8], [0.9, 1.2]]);
  assert.equal(caps[0].start, 10.5);
  const fast = wordCaptions(words, { start: 0, duration: 10, in_point: 0, speed: 2, reverse: false, freeze: false }, 2);
  assert.deepEqual(fast[0].words, [[0, 0.15], [0.2, 0.4]], "times follow the clip's speed");
});

test("captions get a highlight only when their words are timed", () => {
  const tl0 = T.emptyTimeline();
  const caps = [{ start: 1, duration: 2, text: "one two", words: [[0, 0.5], [0.6, 1]] as [number, number][] }, { start: 4, duration: 1, text: "plain" }];
  const r = addCaptionTrack(tl0, caps, { highlight: "#ffe600" });
  const [a, b] = r.tl.tracks[r.tl.tracks.length - 1].clips;
  assert.equal(a.text!.highlight, "#ffe600"); assert.deepEqual(a.text!.words, [[0, 0.5], [0.6, 1]]);
  assert.equal(b.text!.highlight, undefined, "no timings: no highlight"); assert.equal(b.text!.words, undefined);
  const offTl = addCaptionTrack(tl0, caps).tl, off = offTl.tracks[offTl.tracks.length - 1].clips[0];
  assert.equal(off.text!.words, undefined, "highlight off: no timings stored");
});

test("highlightPieces colours the word being spoken, and follows trims", () => {
  const c = { start: 10, in_point: 0, speed: 1, text: { content: "Local  first\nsoftware", size: 44, color: "#fff", position: "bottom" as const, box: true, highlight: "#ffe600", words: [[0, 0.4], [0.5, 0.9], [1, 1.5]] as [number, number][] } };
  assert.deepEqual(T.highlightPieces(c, 10.1), [["Local", true], ["  first\nsoftware", false]]);
  assert.deepEqual(T.highlightPieces(c, 10.6), [["Local  ", false], ["first", true], ["\nsoftware", false]], "spacing and line breaks kept");
  assert.deepEqual(T.highlightPieces(c, 10.45), [["Local  first\nsoftware", false]], "between words nothing is highlighted");
  assert.deepEqual(T.highlightPieces({ ...c, start: 10.5, in_point: 0.5 }, 10.6), [["Local  ", false], ["first", true], ["\nsoftware", false]], "a trimmed start keeps the timing");
  assert.deepEqual(T.highlightPieces({ ...c, text: { ...c.text, content: "Local first" } }, 10.1), [["Local first", false]], "edited to fewer words: plain");
  assert.deepEqual(T.highlightPieces({ ...c, text: { ...c.text, highlight: "" } }, 10.1), [["Local  first\nsoftware", false]]);
});

test("the clip panel explains a highlight that an edit switched off; restyling a track carries the colour", () => {
  const tx = { content: "one two", size: 44, color: "#fff", position: "bottom" as const, box: true, highlight: "#ffe600", words: [[0, 0.5], [0.6, 1]] as [number, number][] };
  assert.equal(T.highlightProblem(tx), "");
  assert.match(T.highlightProblem({ ...tx, content: "one two three" }), /3 words but the speech timing has 2/);
  assert.equal(T.highlightProblem({ ...tx, highlight: "" , content: "x" }), "", "no highlight asked for: nothing to explain");
  const caps = [{ start: 1, duration: 1, text: "one two", words: tx.words }, { start: 3, duration: 1, text: "three four", words: tx.words }, { start: 5, duration: 1, text: "typed" }];
  let tl = addCaptionTrack(T.emptyTimeline(), caps, { highlight: "#ffe600" }).tl;
  const track = tl.tracks[tl.tracks.length - 1], [a, b, c] = track.clips;
  tl = T.setText(tl, a.id, { highlight: "#00e5ff", size: 60 });
  tl = T.restyleTrack(tl, a.id);
  const after = tl.tracks[tl.tracks.length - 1].clips;
  assert.equal(after.find(x => x.id === b.id)!.text!.highlight, "#00e5ff");
  assert.deepEqual(after.find(x => x.id === b.id)!.text!.words, tx.words, "timings untouched");
  assert.equal(after.find(x => x.id === c.id)!.text!.size, 60);
  assert.deepEqual(T.highlightPieces(after.find(x => x.id === c.id)!, 5.2), [["typed", false]], "no timings: still plain");
  tl = T.restyleTrack(T.setText(tl, a.id, { highlight: "" }), a.id);
  assert.ok(tl.tracks[tl.tracks.length - 1].clips.every(x => !x.text!.highlight), "Off turns it off for the whole track");
});

test("full-line captions can be timed word by word: one per transcript line, split at the character limit", () => {
  const segs = [{ start: 0, end: 2, text: "Welcome to the show." }, { start: 2.5, end: 6, text: "Today we talk about local first software and why it matters" }];
  const words: Word[] = [[0, 0.3, "Welcome"], [0.4, 0.6, "to"], [0.7, 0.9, "the"], [1, 1.5, "show."],
    ...["Today", "we", "talk", "about", "local", "first", "software", "and", "why", "it", "matters"].map((w, i) => [2.6 + i * 0.3, 2.85 + i * 0.3, w] as Word)];
  const clip = { start: 10, duration: 8, in_point: 0, speed: 1, reverse: false, freeze: false };
  const caps = lineCaptions(segs, words, clip, 30);
  assert.deepEqual(caps.map(c => c.text), ["Welcome to the show.", "Today we talk about local", "first software and why it", "matters"]);
  assert.equal(caps[0].start, 10); assert.deepEqual(caps[0].words, [[0, 0.3], [0.4, 0.6], [0.7, 0.9], [1, 1.5]]);
  assert.equal(caps[0].start + caps[0].duration, 11.75, "held a moment after its last word before the pause");
  assert.equal(caps[1].start, 12.6, "starts with its first word, not the line's start");
  assert.equal(caps[1].start + caps[1].duration, caps[2].start, "pieces of one line follow on");
  assert.ok(caps.every(c => c.words!.length === T.titleWords(c.text).length), "one timing per word, so the highlight works");
  assert.deepEqual(lineCaptions(segs, words, { ...clip, in_point: 2.4, duration: 1 }).map(c => c.text), ["Today we talk"], "trimmed clip keeps only its words");
  assert.deepEqual(lineCaptions(segs, words, { ...clip, reverse: true }), []);
});


test("a title's look can be saved as your own caption style and read back, in one short checked line", () => {
  const tx = { content: "Hello", size: 64.4, color: "#FFE600", position: "center" as const, box: false, outline: 5, outline_color: "#000000", shadow: 4,
    shadow_color: "#112233", font: "gf-roboto", bold: true, italic: false, box_color: "#000000", box_opacity: 0.555 };
  const line = C.encodeCaptionStyle(tx);
  assert.equal(line, "c3|64|#ffe600|center|0|5|#000000|4|#112233|gf-roboto|1|0|#000000|0.56|0|down-right|0.75|");
  assert.ok(line.length <= 200);
  assert.deepEqual(C.decodeCaptionStyle(line), { size: 64, color: "#ffe600", position: "center", box: false, outline: 5, outline_color: "#000000", shadow: 4,
    shadow_color: "#112233", font: "gf-roboto", bold: true, italic: false, box_color: "#000000", box_opacity: 0.56, shadow_blur: 0, shadow_dir: "down-right", shadow_opacity: 0.75 });
  const soft = C.decodeCaptionStyle(C.encodeCaptionStyle({ ...tx, shadow_blur: 12, shadow_dir: "up-left", shadow_opacity: 1 }));
  assert.deepEqual([soft?.shadow_blur, soft?.shadow_dir, soft?.shadow_opacity], [12, "up-left", 1], "the shadow's softness, direction and strength come back");
  const angled = C.decodeCaptionStyle(C.encodeCaptionStyle({ ...tx, shadow_angle: 200 }));
  assert.equal(angled?.shadow_angle, 200, "a shadow angle comes back too");
  assert.equal(C.decodeCaptionStyle("c2|64|#ffe600|center|0|5|#000000|4|#112233|gf-roboto|1|0|#000000|0.56|0|up|0.75")?.shadow_dir, "up", "a c2 style still reads");
  assert.equal(C.decodeCaptionStyle(line.replace(/\|$/, "|400")), null, "an angle past 359 is refused");
  assert.equal(C.decodeCaptionStyle("c1|64|#ffe600|center|0|5|#000000|4|#112233|gf-roboto|1|0|#000000|0.56")?.size, 64, "a style saved before them still reads");
  for (const bad of ["", "c2|64", line.replace("down-right", "sideways"), line.replace(/0\.75\|$/, "0|"), line.replace("center", "middle"), line.replace("#ffe600", "red"), line.replace("|64|", "|9999|"), line.replace("gf-roboto", "../x")])
    assert.equal(C.decodeCaptionStyle(bad), null, bad);
  assert.ok(C.CAPTION_STYLE_KEYS.includes("mine") && C.CAPTION_STYLE_KEYS.includes("classic"));
});
