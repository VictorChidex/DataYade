import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_PREFS, parsePrefs, serializePrefs } from "./prefs.ts";

const styles = ["classic", "minimal", "pop"];

test("parsePrefs returns defaults for missing or corrupt data", () => {
  for (const raw of [null, undefined, "", "not json", "[]", "7", "null"]) assert.deepEqual(parsePrefs(raw, styles), DEFAULT_PREFS);
});

test("parsePrefs keeps valid values and repairs invalid ones field by field", () => {
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: false, pps: 120, captionStyle: "pop" }), styles), { snap: false, pps: 120, captionStyle: "pop" });
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: "no", pps: 9999, captionStyle: "gone" }), styles), { snap: true, pps: 240, captionStyle: "classic" });
  assert.equal(parsePrefs(JSON.stringify({ pps: 1 }), styles).pps, 10);
  assert.equal(parsePrefs(JSON.stringify({ pps: "fast" }), styles).pps, 60);
  assert.equal(parsePrefs(JSON.stringify({ pps: null }), styles).pps, 60);
});

test("serialize then parse round-trips and stores nothing else", () => {
  const p = { snap: false, pps: 33, captionStyle: "minimal" };
  assert.deepEqual(parsePrefs(serializePrefs(p), styles), p);
  assert.deepEqual(Object.keys(JSON.parse(serializePrefs(p))).sort(), ["captionStyle", "pps", "snap"]);
});
