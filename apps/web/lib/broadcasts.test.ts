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
