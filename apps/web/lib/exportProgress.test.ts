import { test } from "node:test";
import assert from "node:assert/strict";
import { exportLabel, nextSeen, secondsLeft, timeLeft } from "./exportProgress.ts";

test("time left reads naturally", () => {
  assert.equal(timeLeft(2), "about 5 s left");
  assert.equal(timeLeft(42), "about 40 s left");
  assert.equal(timeLeft(150), "about 3 min left");
  assert.equal(timeLeft(3900), "about 1 h 5 min left");
  assert.equal(timeLeft(Infinity), "");
});

test("the estimate needs a few seconds and a little progress first", () => {
  const seen = { at: 0, progress: 0.1 };
  assert.equal(secondsLeft(seen, 0.11, 10_000), null);   // only 1%
  assert.equal(secondsLeft(seen, 0.3, 2_000), null);     // under 3 s
  assert.equal(secondsLeft(seen, 0.3, 10_000), 35);      // 20% in 10 s, 70% to go
  assert.equal(secondsLeft(null, 0.5, 10_000), null);
});

test("the starting point resets when an export starts over", () => {
  const job = (status: string, progress: number) => ({ status, progress });
  const a = nextSeen(null, job("running", 0.2), 1000);
  assert.deepEqual(a, { at: 1000, progress: 0.2 });
  assert.equal(nextSeen(a, job("running", 0.5), 5000), a);                       // kept while it runs
  assert.deepEqual(nextSeen(a, job("running", 0.01), 9000), { at: 9000, progress: 0.01 }); // went back: restarted
  assert.equal(nextSeen(a, job("queued", 0), 9000), null);
});

test("the bar's words", () => {
  const seen = { at: 0, progress: 0 };
  assert.equal(exportLabel({ status: "queued", progress: 0 }, null, 0), "Export starting…");
  assert.equal(exportLabel({ status: "queued", progress: 0, ahead: 2 }, null, 0), "Export waiting: 2 exports ahead of yours");
  assert.equal(exportLabel({ status: "running", progress: 0.374 }, null, 0), "Exporting 37%");
  assert.equal(exportLabel({ status: "running", progress: 0.25 }, seen, 20_000), "Exporting 25% · about 1 min left");
  assert.equal(exportLabel({ status: "running", progress: 0.995 }, seen, 20_000), "Exporting 99% · finishing the file…");
  assert.equal(exportLabel({ status: "done", progress: 1 }, null, 0), "Export done: 100%");
  assert.equal(exportLabel({ status: "failed", progress: 0.4 }, null, 0), "Export failed");
});
