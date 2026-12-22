import { test } from "node:test";
import assert from "node:assert/strict";
import { recordedSeconds } from "./recording.ts";

test("recorded time leaves pauses out and stands still while paused", () => {
  const start = "2026-01-01T10:00:00Z", t0 = Date.parse(start);
  assert.equal(recordedSeconds({ started_at: start }, t0 + 65_000), 65);
  assert.equal(recordedSeconds({ started_at: "2026-01-01T10:00:00" }, t0 + 5_000), 5, "a time without a zone is UTC (the API's style)");
  // paused at 1:00, 20 s earlier pauses: the clock shows 0:40 however long the pause lasts
  const p = { started_at: start, paused_at: "2026-01-01T10:01:00Z", paused_s: 20 };
  assert.equal(recordedSeconds(p, t0 + 90_000), 40);
  assert.equal(recordedSeconds(p, t0 + 900_000), 40);
  // resumed: 30 s paused so far, now 2:00 after the start
  assert.equal(recordedSeconds({ started_at: start, paused_s: 30 }, t0 + 120_000), 90);
  assert.equal(recordedSeconds({ started_at: start }, t0 - 3_000), 0, "never negative with a clock behind");
});
