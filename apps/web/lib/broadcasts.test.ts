import { test } from "node:test";
import assert from "node:assert/strict";

const b = (over = {}) => ({ id: "1", studio: "S", status: "ended" as const, quality: "720p", restarts: 0, error: "", started_by: "Ada",
  started_at: "2026-12-22T10:00:00+00:00", ended_at: "2026-12-22T10:12:00+00:00", minutes: 12, destinations: [{ name: "Main", platform: "youtube" }], ...over });

test("durationText reads seconds, minutes and hours", async () => {
  const { durationText } = await import("./broadcasts.ts");
  assert.equal(durationText(0.75), "45 s");
  assert.equal(durationText(12.2), "12 min");
  assert.equal(durationText(65), "1 h 05 min");
});

test("outcomeText and destinationsText", async () => {
  const { outcomeText, destinationsText } = await import("./broadcasts.ts");
  assert.equal(outcomeText(b()), "Ended");
  assert.equal(outcomeText(b({ status: "live", restarts: 1 })), "Live now · reconnected 1 time");
  assert.equal(outcomeText(b({ status: "failed", error: "Egress ran out of CPU" })), "Stopped on an error: Egress ran out of CPU");
  assert.equal(destinationsText(b()), "Main (Youtube)");
  assert.equal(destinationsText(b({ destinations: [{ name: "My server", platform: "custom" }, { name: "a removed destination", platform: "" }] })), "My server, a removed destination");
  assert.equal(destinationsText(b({ destinations: [] })), "no destinations");
});

test("the history's date range covers whole local days", async () => {
  const { dayRange } = await import("./broadcasts.ts");
  assert.deepEqual(dayRange("", ""), {});
  assert.deepEqual(dayRange("2026-05-10", "2026-05-11"), { start: new Date(2026, 4, 10).toISOString(), end: new Date(2026, 4, 12).toISOString() });
  assert.deepEqual(dayRange("2026-05-31", ""), { start: new Date(2026, 4, 31).toISOString() });
  assert.deepEqual(dayRange("", "2026-12-31"), { end: new Date(2027, 0, 1).toISOString() });   // across a year
  assert.equal(dayRange("2026-05-12", "2026-05-10").error, "The last day is before the first");
  assert.equal(dayRange("12/05/2026", "").error, "Pick a date");
});

test("how many broadcasts match the filters", async () => {
  const { matchingText, durationText } = await import("./broadcasts.ts");
  assert.equal(matchingText({ count: 0, minutes: 0 }, durationText), "No broadcasts match");
  assert.equal(matchingText({ count: 1, minutes: 30 }, durationText), `1 broadcast matches, ${durationText(30)} on air`);
  assert.equal(matchingText({ count: 3, minutes: 80 }, durationText), `3 broadcasts match, ${durationText(80)} on air`);
});
