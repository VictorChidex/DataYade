import { test } from "node:test";
import assert from "node:assert/strict";
import { START, step, type Director } from "./director.ts";

function run(events: [number, string[]][], eligible = ["a", "b", "c"], from: Director = START) {
  let d = from; const cuts: [number, string][] = [];
  for (const [t, sp] of events) { const r = step(d, sp, eligible, t); d = r.d; if (r.cut) cuts.push([t, r.cut]); }
  return { d, cuts };
}

test("first speaker is featured at once", () => {
  assert.deepEqual(run([[0, ["a"]]]).cuts, [[0, "a"]]);
});

test("a new speaker must hold the floor, and cuts are spaced", () => {
  const { cuts } = run([[0, ["a"]], [5000, ["b"]], [5500, ["b"]], [6400, ["b"]], [6600, ["b", "a"]], [7000, ["a"]], [7500, ["a"]], [9000, ["a"]]]);
  assert.deepEqual(cuts, [[0, "a"], [6600, "b"]]);   // b held 1.6 s; a back at 7.0 s but too soon after the cut
  const later = run([[0, ["a"]], [5000, ["b"]], [6600, ["b"]], [7000, ["a"]], [9000, ["a"]], [10700, ["a"]]]);
  assert.deepEqual(later.cuts, [[0, "a"], [6600, "b"], [10700, "a"]]);  // a held 3.7 s, gap since last cut 4.1 s
});

test("a quick interjection does not cut", () => {
  const { cuts } = run([[0, ["a"]], [5000, ["b"]], [5800, ["a"]], [6000, ["a"]], [7000, ["b"]], [7400, ["a"]]]);
  assert.deepEqual(cuts, [[0, "a"]]);
});

test("silence keeps the shot; people off stage are ignored", () => {
  assert.deepEqual(run([[0, ["a"]], [3000, []], [9000, []]]).cuts, [[0, "a"]]);
  assert.deepEqual(run([[0, ["x", "b"]]], ["a", "b"]).cuts, [[0, "b"]]);
});

test("if the featured person leaves the stage, the next speaker is taken at once", () => {
  const { d } = run([[0, ["a"]]]);
  assert.deepEqual(run([[500, ["b"]]], ["b"], d).cuts, [[500, "b"]]);
});
