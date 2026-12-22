import test from "node:test";
import assert from "node:assert/strict";
import { alertText, limitChanges, LIMIT_MAX, mbText, unitRows, unitText } from "./admin.ts";

test("spending alert text", () => {
  assert.match(alertText({ percents: [50, 80, 100], sent: [], last: null }), /reaches 50%, 80%, 100% of the budget\. None sent this month/);
  const t = alertText({ percents: [50, 80, 100], sent: [50, 80], last: { percent: 80, projected: 9, at: "", admins: 1 } });
  assert.match(t, /Sent this month: 50%, 80% \(latest: 80%, \$9\.00 expected, 1 admin emailed\)/);
  assert.match(alertText({ percents: [], sent: [], last: null }), /No spending alerts/);
});

const saved = { storage_mb: 2048, exports: 10, max_export_height: 1080 };

test("only changed limits are sent", () => {
  assert.deepEqual(limitChanges(saved, { storage_mb: "2048", exports: "10", max_export_height: "1080" }), { changes: {}, error: "" });
  assert.deepEqual(limitChanges(saved, { storage_mb: "4 096", exports: "25", max_export_height: "1080" }).changes, { storage_mb: 4096, exports: 25 },
    "spaces and commas in numbers are allowed");
  assert.deepEqual(limitChanges(saved, { exports: "0" }).changes, { exports: 0 }, "0 turns a feature off");
});

test("bad limits are explained and nothing is sent", () => {
  assert.equal(limitChanges(saved, { exports: "-1" }).error, "Exports a month: enter a whole number");
  assert.equal(limitChanges(saved, { exports: "2.5" }).error, "Exports a month: enter a whole number");
  assert.equal(limitChanges(saved, { storage_mb: "" }).error, "Storage: enter a whole number");
  assert.match(limitChanges(saved, { storage_mb: String(LIMIT_MAX + 1) }).error, /at most 10,000,000/);
  assert.equal(limitChanges(saved, { max_export_height: "200" }).error, "Export resolution: at least 240");
  assert.equal(limitChanges(saved, { max_export_minutes: "0" }).error, "Longest export: at least 1 minute");
  assert.deepEqual(limitChanges(saved, { exports: "5", storage_mb: "x" }).changes, {});
});

test("storage text", () => {
  assert.equal(mbText(500), "500 MB");
  assert.equal(mbText(2048), "2.0 GB");
  assert.equal(mbText(20480), "20 GB");
});

test("cost text", async () => {
  const { usd, budgetText } = await import("./admin.ts");
  assert.equal(usd(4.2), "$4.20");
  assert.equal(usd(0), "$0.00");
  assert.equal(usd(0.004), "<$0.01");
  const p = { fixed: 5, storage: 1, activity_so_far: 2, projected: 22.5, budget: 20, month_gone: 0.5, state: "over" as const };
  assert.equal(budgetText(p), "$22.50 expected this month at the current pace (50% of the month gone), against a $20.00 budget: over budget by $2.50.");
  assert.match(budgetText({ ...p, projected: 17, state: "near" }), /close to the budget\.$/);
  assert.match(budgetText({ ...p, projected: 3, state: "ok" }), /\$20\.00 budget\.$/);
  assert.match(budgetText({ ...p, state: "no_rates" }), /^No cost rates are set/);
});

test("unit costs: nothing to divide by, sub-cent rates and AI not built", () => {
  assert.equal(unitText(null), "nothing yet");
  assert.equal(unitText(0), "$0.00");
  assert.equal(unitText(0.0035), "$0.0035");
  assert.equal(unitText(0.015), "$0.015", "a rate is shown as set, not rounded down");
  assert.equal(unitText(0.02), "$0.02");
  assert.equal(unitText(0.5), "$0.50");
  assert.equal(unitText(1.234), "$1.23");
  const rows = unitRows({ registered_users: 4, active_users: 2, exports: 0, recording_minutes: 0, per_registered_user: 2.5, per_active_user: 5,
    per_export: null, per_recording_minute: null, per_transcription_minute: 0.002, per_broadcast_minute: 0.05, per_storage_gb_month: 0.015, per_ai_generation: null });
  const by = Object.fromEntries(rows.map(r => [r.label, r]));
  assert.equal(by["Per registered user"].value, "$2.50");
  assert.equal(by["Per monthly active user"].basis, "2 active this month");
  assert.equal(by["Per export"].value, "nothing yet");
  assert.equal(by["Per AI generation"].value, "not built yet");
  assert.equal(by["Per minute transcribed"].value, "$0.002");
});

test("confirmValid: an admin confirmation stops counting 30 s before it runs out", async () => {
  const { confirmValid } = await import("./admin.ts");
  assert.equal(confirmValid(0, 1000), false);
  assert.equal(confirmValid(100_000, 60_000), true);
  assert.equal(confirmValid(100_000, 75_000), false);
});
