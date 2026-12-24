import { test } from "node:test";
import assert from "node:assert/strict";

const at = (y: number, m: number, d: number, h = 10) => new Date(y, m, d, h).toISOString();
const ev = (id: string, start: string, status = "scheduled") => ({ id, kind: "webinar" as const, title: id, start, minutes: 60, status });

test("monthGrid: Monday-first weeks covering the month, events on their local day in order", async () => {
  const { monthGrid } = await import("./calendar.ts");
  const g = monthGrid(2027, 6, [ev("late", at(2027, 6, 1, 18)), ev("early", at(2027, 6, 1, 9)), ev("next", at(2027, 7, 2))], new Date(2027, 6, 15));
  assert.equal(g[0][0].key, "2027-06-28");            // 1 July 2027 is a Thursday
  assert.equal(g[0][3].key, "2027-07-01");
  assert.deepEqual(g[0][3].events.map(e => e.id), ["early", "late"]);
  assert.equal(g[0][0].inMonth, false);
  const last = g[g.length - 1];
  assert.equal(last[6].key, "2027-08-01") ;            // the grid stops after the week holding 31 July
  assert.ok(g.flat().some(d => d.today && d.key === "2027-07-15"));
  assert.ok(!g.flat().some(d => d.events.some(e => e.id === "next")), "2 August is outside this grid");
});

test("monthGrid: a month starting on a Monday has no leading days", async () => {
  const { monthGrid } = await import("./calendar.ts");
  const g = monthGrid(2027, 1, []);                      // February 2027 starts on a Monday, 28 days
  assert.equal(g[0][0].key, "2027-02-01");
  assert.equal(g.length, 4);
});

test("toEvents and upcoming", async () => {
  const { toEvents, upcoming } = await import("./calendar.ts");
  const now = new Date(2027, 6, 1, 12);
  const evs = toEvents(
    [{ id: "1", title: "Launch", starts_at: at(2027, 6, 3), duration_minutes: 45, status: "scheduled", path: "/e/abc" },
     { id: "2", title: "Old", starts_at: at(2027, 5, 1), duration_minutes: 30, status: "ended", path: "/e/old" },
     { id: "3", title: "Soon", starts_at: at(2027, 6, 2), duration_minutes: 30, status: "scheduled", path: "/e/s" }],
    [{ id: "9", studio: "Main", started_at: at(2027, 5, 20), minutes: 12, status: "ended" }]);
  assert.equal(evs.length, 4);
  assert.deepEqual(evs.find(e => e.id === "b9"), { id: "b9", kind: "broadcast", title: "Broadcast · Main", start: at(2027, 5, 20), minutes: 12, status: "ended" });
  assert.deepEqual(upcoming(evs, now).map(e => e.title), ["Soon", "Launch"]);
});

test("moveToDay keeps the time of day and refuses what can't move", async () => {
  const { moveToDay } = await import("./calendar.ts");
  const now = new Date(2027, 6, 10, 12);
  const w = { kind: "webinar" as const, status: "scheduled", start: new Date(2027, 6, 12, 16, 30).toISOString() };
  const to = moveToDay(w, "2027-07-20", now)!;
  assert.deepEqual([new Date(to).getDate(), new Date(to).getHours(), new Date(to).getMinutes()], [20, 16, 30]);
  assert.equal(moveToDay(w, "2027-07-12", now), null, "same day");
  assert.equal(moveToDay(w, "2027-07-09", now), null, "the past");
  assert.equal(new Date(moveToDay(w, "2027-07-10", now)!).getHours(), 16, "later today is fine");
  assert.equal(moveToDay({ ...w, status: "live" }, "2027-07-20", now), null, "a live webinar stays");
  assert.equal(moveToDay({ ...w, kind: "broadcast" }, "2027-07-20", now), null, "broadcasts are history");
  assert.equal(moveToDay(w, "2027-02-30", now), null, "no such day");
});

test("planning on a calendar day: the time on that day, never in the past", async () => {
  const { dayAt, defaultTime } = await import("./calendar.ts");
  const now = new Date(2027, 6, 10, 14, 20);
  const t = new Date(dayAt("2027-07-12", "09:30", now)!);
  assert.deepEqual([t.getDate(), t.getHours(), t.getMinutes()], [12, 9, 30]);
  assert.equal(dayAt("2027-07-10", "14:00", now), null, "earlier today");
  assert.ok(dayAt("2027-07-10", "15:00", now), "later today");
  assert.equal(dayAt("2027-07-09", "10:00", now), null);
  assert.equal(dayAt("2027-02-30", "10:00", now), null);
  assert.equal(dayAt("2027-07-12", "25:00", now), null);
  assert.deepEqual([defaultTime("2027-07-12", now), defaultTime("2027-07-10", now), defaultTime("2027-07-10", new Date(2027, 6, 10, 23, 30))], ["10:00", "15:00", null]);
});
