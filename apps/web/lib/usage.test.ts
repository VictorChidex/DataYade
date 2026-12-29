import test from "node:test";
import assert from "node:assert/strict";
import { liveLeftText, resetText, UNLIMITED, usageMeters } from "./usage.ts";

test("usage meters: text, percent and warning colours", () => {
  const m = usageMeters({ plan: "free", storage_used_mb: 0.5, storage_limit_mb: 2048, exports_used: 8, exports_limit: 10, transcription_minutes_used: 120, transcription_minutes_limit: 120 });
  assert.deepEqual(m.map(x => [x.key, x.text, x.tone, x.monthly]), [
    ["storage", "0.5 / 2048 MB", "ok", false],
    ["exports", "8 / 10", "warn", true],
    ["transcription", "120 / 120 min", "full", true],
  ]);
  assert.equal(m[1].pct, 80);
  const over = usageMeters({ plan: "x", storage_used_mb: 3000, storage_limit_mb: 2048, exports_used: 1, exports_limit: 0 });
  assert.equal(over[0].pct, 100, "capped");
  assert.equal(over[1].tone, "full", "a zero limit with use is full");
  assert.equal(over.length, 2, "older servers without transcription numbers show what they have");
  assert.equal(usageMeters({ plan: "x", storage_used_mb: 0, storage_limit_mb: 10 })[0].pct, 0);
  assert.equal(usageMeters({ plan: "x", storage_used_mb: 0.04, storage_limit_mb: 10 })[0].text, "<0.1 / 10 MB", "a little use does not read as 0.0");
  assert.equal(usageMeters({ plan: "x", storage_used_mb: 0, storage_limit_mb: 10 })[0].text, "0 / 10 MB");
  assert.equal(usageMeters({ plan: "x", storage_used_mb: 1, storage_limit_mb: 10, transcription_minutes_used: 2.25, transcription_minutes_limit: 60 })[1].text, "2.3 / 60 min");
});

test("live minutes: meter and minutes left", () => {
  const u = { plan: "free", storage_used_mb: 0, storage_limit_mb: 10, broadcast_minutes_used: 7.6, broadcast_minutes_limit: 120 };
  assert.deepEqual(usageMeters(u).map(m => m.key), ["storage", "broadcast"]);
  assert.equal(usageMeters(u)[1].text, "7.6 / 120 min");
  assert.equal(liveLeftText(u), "112 of 120 live minutes left this month");
  assert.equal(liveLeftText({ ...u, broadcast_minutes_used: 119.5 }), "No live minutes left this month (120 per month)");
  assert.equal(liveLeftText({ ...u, broadcast_minutes_used: 130 }), "No live minutes left this month (120 per month)");
  assert.equal(liveLeftText({ plan: "x", storage_used_mb: 0, storage_limit_mb: 1 }), "", "older servers: nothing shown");
  assert.equal(liveLeftText(null), "");
});

test("reset date text", () => {
  assert.equal(resetText("2027-01-01"), "Monthly counts reset on 1 Jan");
  assert.equal(resetText(""), "");
  assert.equal(resetText("garbage"), "");
});

test("usage history labels and cells", async () => {
  const { monthLabel, historyCells } = await import("./usage.ts");
  assert.equal(monthLabel("2026-12"), "Dec 2026");
  assert.equal(monthLabel("2027-01"), "Jan 2027");
  assert.equal(monthLabel("2026-13"), "2026-13");
  assert.deepEqual(historyCells({ exports: 4, transcription_minutes: 1.5, broadcast_minutes: 0, uploaded_mb: 0.01 }), ["4", "1.5 min", "–", "<0.1 MB"]);
  assert.deepEqual(historyCells({ exports: 0, transcription_minutes: 0, broadcast_minutes: 0, uploaded_mb: 0 }), ["–", "–", "–", "–"]);
});

test("the Internal plan's huge limits read as no limit, with empty bars", () => {
  const u = { plan: "internal", storage_used_mb: 1234.5, storage_limit_mb: UNLIMITED, exports_used: 3, exports_limit: UNLIMITED,
    transcription_minutes_used: 12, transcription_minutes_limit: UNLIMITED, broadcast_minutes_used: 0, broadcast_minutes_limit: UNLIMITED };
  const m = usageMeters(u);
  assert.deepEqual(m.map(x => x.text), ["1234.5 MB · no limit", "3 · no limit", "12 min · no limit", "0 min · no limit"]);
  assert.ok(m.every(x => x.pct === 0 && x.tone === "ok"));
  assert.equal(liveLeftText(u), "No limit on live minutes");
  // one below the line is still an ordinary limit
  assert.equal(usageMeters({ plan: "x", storage_used_mb: 5, storage_limit_mb: UNLIMITED - 1 })[0].text, `5 / ${UNLIMITED - 1} MB`);
});
