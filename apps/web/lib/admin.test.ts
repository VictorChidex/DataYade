import test from "node:test";
import assert from "node:assert/strict";
import { limitChanges, LIMIT_MAX, mbText } from "./admin.ts";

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
