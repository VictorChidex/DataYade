import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_PREFS, MEDIA_FILTERS, MEDIA_SORTS, PROJECT_SORTS, parsePrefs, serializePrefs, LOUDNESS_TARGETS, cleanArtist } from "./prefs.ts";
import { SORT_LABELS } from "./projects.ts";
import { MEDIA_FILTER_LABELS, MEDIA_SORT_LABELS } from "./media.ts";

const styles = ["classic", "minimal", "pop"];

test("parsePrefs returns defaults for missing or corrupt data", () => {
  for (const raw of [null, undefined, "", "not json", "[]", "7", "null"]) assert.deepEqual(parsePrefs(raw, styles), DEFAULT_PREFS);
});

test("parsePrefs keeps valid values and repairs invalid ones field by field", () => {
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: false, pps: 120, captionStyle: "pop", projectSort: "name", mediaFilter: "audio", follow: false, followCentre: false, chapters: false, mediaSort: "size", silenceLevel: "normal", silenceLeave: 0, snapPx: 16, cutAll: true, captionWords: 2, captionHighlight: "#39ff14", loudness: "podcast", artist: "The Show" }), styles), { snap: false, pps: 120, captionStyle: "pop", projectSort: "name", mediaFilter: "audio", follow: false, followCentre: false, chapters: false, mediaSort: "size", silenceLevel: "normal", silenceLeave: 0, snapPx: 16, cutAll: true, captionWords: 2, captionHighlight: "#39ff14", loudness: "podcast", artist: "The Show" });
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: "no", pps: 9999, captionStyle: "gone" }), styles), { snap: true, pps: 240, captionStyle: "classic", projectSort: "recent", mediaFilter: "all", follow: true, followCentre: false, chapters: true, mediaSort: "newest", silenceLevel: "normal", silenceLeave: 0, snapPx: 8, cutAll: false, captionWords: 0, captionHighlight: "", loudness: "", artist: "" });
  assert.equal(parsePrefs(JSON.stringify({ pps: 1 }), styles).pps, 10);
  assert.equal(parsePrefs(JSON.stringify({ pps: "fast" }), styles).pps, 60);
  assert.equal(parsePrefs(JSON.stringify({ pps: null }), styles).pps, 60);
});

test("serialize then parse round-trips and stores nothing else", () => {
  const p = { snap: false, pps: 33, captionStyle: "minimal", projectSort: "oldest", mediaFilter: "image", follow: false, followCentre: true, chapters: true, mediaSort: "duration", silenceLevel: "gentle", silenceLeave: 0.8, snapPx: 24, cutAll: true, captionWords: 1, captionHighlight: "#ffe600", loudness: "youtube", artist: "" };
  assert.deepEqual(parsePrefs(serializePrefs(p), styles), p);
  assert.deepEqual(Object.keys(JSON.parse(serializePrefs(p))).sort(), ["captionStyle", "chapters", "follow", "followCentre", "mediaFilter", "mediaSort", "pps", "projectSort", "captionWords", "captionHighlight", "cutAll", "silenceLeave", "silenceLevel", "snap", "snapPx", "loudness", "artist"].sort());
});

test("dashboard choices are validated and the allowed lists match the real sort and filter keys", () => {
  assert.deepEqual(PROJECT_SORTS.sort(), Object.keys(SORT_LABELS).sort());
  assert.deepEqual(MEDIA_FILTERS.sort(), Object.keys(MEDIA_FILTER_LABELS).sort());
  assert.deepEqual([...MEDIA_SORTS].sort(), Object.keys(MEDIA_SORT_LABELS).sort());
  const bad = parsePrefs(JSON.stringify({ projectSort: "random", mediaFilter: 5 }), styles);
  assert.equal(bad.projectSort, "recent"); assert.equal(bad.mediaFilter, "all");
  assert.equal(parsePrefs(JSON.stringify({ projectSort: "name-desc" }), styles).projectSort, "name-desc");
});

test("follow and chapters default to on and only accept booleans", () => {
  const d = parsePrefs(JSON.stringify({ follow: "no", chapters: 0 }), styles);
  assert.equal(d.follow, true); assert.equal(d.chapters, true);
  const off = parsePrefs(JSON.stringify({ follow: false, chapters: false }), styles);
  assert.equal(off.follow, false); assert.equal(off.chapters, false);
});

test("silence settings are remembered and validated, and the levels match the panel", async () => {
  const { readFileSync } = await import("node:fs");
  const P = await import("./prefs.ts");
  assert.equal(P.DEFAULT_PREFS.silenceLevel, "normal"); assert.equal(P.DEFAULT_PREFS.silenceLeave, 0);
  const p = P.parsePrefs(JSON.stringify({ silenceLevel: "tight", silenceLeave: 0.4 }), []);
  assert.equal(p.silenceLevel, "tight"); assert.equal(p.silenceLeave, 0.4);
  const bad = P.parsePrefs(JSON.stringify({ silenceLevel: "loud", silenceLeave: 0.3 }), []);
  assert.equal(bad.silenceLevel, "normal"); assert.equal(bad.silenceLeave, 0, "only the offered amounts are accepted");
  assert.equal(P.parsePrefs(P.serializePrefs(p), []).silenceLeave, 0.4);
  const panel = readFileSync(new URL("../components/SilencePanel.tsx", import.meta.url), "utf8");
  for (const k of P.SILENCE_LEVELS) assert.match(panel, new RegExp(`\\b${k}: \\{ label`), `panel offers ${k}`);
});

test("centred follow is off by default and only accepts a boolean", () => {
  assert.equal(parsePrefs(JSON.stringify({ followCentre: "yes" }), styles).followCentre, false);
  assert.equal(parsePrefs(JSON.stringify({ followCentre: true }), styles).followCentre, true);
});

test("snap distance is one of the offered choices", () => {
  assert.equal(parsePrefs(JSON.stringify({ snapPx: 4 }), []).snapPx, 4);
  assert.equal(parsePrefs(JSON.stringify({ snapPx: 7 }), []).snapPx, 8, "not offered: default");
  assert.equal(parsePrefs(JSON.stringify({ snapPx: "16" }), []).snapPx, 8);
});

test("the export loudness target is remembered only when it is a known one", () => {
  assert.equal(parsePrefs(JSON.stringify({ loudness: "broadcast" }), styles).loudness, "broadcast");
  assert.equal(parsePrefs(JSON.stringify({ loudness: "loud" }), styles).loudness, "");
  assert.equal(parsePrefs(JSON.stringify({ loudness: 3 }), styles).loudness, "");
  assert.deepEqual(LOUDNESS_TARGETS.map(t => t.key), ["", "podcast", "youtube", "broadcast"]);
});

test("the artist name is one line of at most 120 characters", () => {
  assert.equal(cleanArtist("The Sunday\nShow"), "The Sunday Show");
  assert.equal(cleanArtist("x".repeat(200)).length, 120);
  assert.equal(parsePrefs(JSON.stringify({ artist: 5 }), styles).artist, "");
  assert.equal(parsePrefs(JSON.stringify({ artist: "  DataYade Radio" }), styles).artist, "DataYade Radio");
});
