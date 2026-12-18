import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_PREFS, MEDIA_FILTERS, PROJECT_SORTS, parsePrefs, serializePrefs } from "./prefs.ts";
import { SORT_LABELS } from "./projects.ts";
import { MEDIA_FILTER_LABELS } from "./media.ts";

const styles = ["classic", "minimal", "pop"];

test("parsePrefs returns defaults for missing or corrupt data", () => {
  for (const raw of [null, undefined, "", "not json", "[]", "7", "null"]) assert.deepEqual(parsePrefs(raw, styles), DEFAULT_PREFS);
});

test("parsePrefs keeps valid values and repairs invalid ones field by field", () => {
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: false, pps: 120, captionStyle: "pop", projectSort: "name", mediaFilter: "audio" }), styles), { snap: false, pps: 120, captionStyle: "pop", projectSort: "name", mediaFilter: "audio" });
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: "no", pps: 9999, captionStyle: "gone" }), styles), { snap: true, pps: 240, captionStyle: "classic", projectSort: "recent", mediaFilter: "all" });
  assert.equal(parsePrefs(JSON.stringify({ pps: 1 }), styles).pps, 10);
  assert.equal(parsePrefs(JSON.stringify({ pps: "fast" }), styles).pps, 60);
  assert.equal(parsePrefs(JSON.stringify({ pps: null }), styles).pps, 60);
});

test("serialize then parse round-trips and stores nothing else", () => {
  const p = { snap: false, pps: 33, captionStyle: "minimal", projectSort: "oldest", mediaFilter: "image" };
  assert.deepEqual(parsePrefs(serializePrefs(p), styles), p);
  assert.deepEqual(Object.keys(JSON.parse(serializePrefs(p))).sort(), ["captionStyle", "mediaFilter", "pps", "projectSort", "snap"]);
});

test("dashboard choices are validated and the allowed lists match the real sort and filter keys", () => {
  assert.deepEqual(PROJECT_SORTS.sort(), Object.keys(SORT_LABELS).sort());
  assert.deepEqual(MEDIA_FILTERS.sort(), Object.keys(MEDIA_FILTER_LABELS).sort());
  const bad = parsePrefs(JSON.stringify({ projectSort: "random", mediaFilter: 5 }), styles);
  assert.equal(bad.projectSort, "recent"); assert.equal(bad.mediaFilter, "all");
  assert.equal(parsePrefs(JSON.stringify({ projectSort: "name-desc" }), styles).projectSort, "name-desc");
});
