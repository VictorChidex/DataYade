import { test } from "node:test";
import assert from "node:assert/strict";
import { autoMoveIn, clockText, rundownClock } from "./rundown.ts";

const T = (s: number) => new Date(Date.UTC(2026, 0, 1, 10, 0, 0) + s * 1000).toISOString();
const ms = (s: number) => Date.parse(T(s));

test("clock text", () => {
  assert.equal(clockText(0), "0:00"); assert.equal(clockText(65.9), "1:05"); assert.equal(clockText(3725), "1:02:05"); assert.equal(clockText(-4), "0:00");
});

test("show clock: on time, running over, ahead, and steps without a length", () => {
  const steps = [{ minutes: 1 }, { minutes: 5 }, { minutes: null }, { minutes: 2 }];
  assert.equal(rundownClock(steps, -1, null, null, ms(0)), null, "not started");
  // step 1 began at 0; 30 s in
  let c = rundownClock(steps, 0, T(0), T(0), ms(30))!;
  assert.deepEqual(c.step, { elapsed: 30, planned: 60, over: false });
  assert.deepEqual(c.show, { elapsed: 30, planned: 480 }); assert.equal(c.behind, 0);
  // step 1 ran 90 s (30 over) and is still on: 30 s behind
  c = rundownClock(steps, 0, T(0), T(0), ms(90))!;
  assert.ok(c.step.over); assert.equal(c.behind, 30);
  // step 2 started at 90 s (planned at 60): 30 s behind while within its own 5 min
  c = rundownClock(steps, 1, T(0), T(90), ms(150))!;
  assert.equal(c.behind, 30); assert.equal(c.step.over, false);
  // step 3 (no length) started at 300 s, planned start 360 s: 60 s ahead, and its time never counts as overrun
  c = rundownClock(steps, 2, T(0), T(300), ms(900))!;
  assert.equal(c.step.planned, null); assert.equal(c.behind, -60);
  assert.equal(rundownClock([{}, {}], 1, T(0), T(10), ms(20))!.behind, null, "no lengths at all: no plan to compare");
});

test("a step that moves on by itself", () => {
  const t0 = "2026-01-01T10:00:00Z", at = (s: number) => Date.parse(t0) + s * 1000;
  const steps = [{ minutes: 0.5, auto: true }, { minutes: 2 }, { minutes: 1, auto: true }];
  assert.equal(autoMoveIn(steps, 0, t0, at(10)), 20);
  assert.equal(autoMoveIn(steps, 0, t0, at(45)), 0, "overdue: now");
  assert.equal(autoMoveIn(steps, 1, t0, at(500)), null, "not automatic");
  assert.equal(autoMoveIn(steps, 2, t0, at(500)), null, "the last step has nowhere to go");
  assert.equal(autoMoveIn(steps, -1, t0, at(5)), null);
  assert.equal(autoMoveIn(steps, 0, null, at(5)), null);
});
