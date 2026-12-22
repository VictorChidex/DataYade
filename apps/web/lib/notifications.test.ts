import { test } from "node:test";
import assert from "node:assert/strict";
import { icon } from "./notifications.ts";

test("timeAgo, badge and icon", async () => {
  const { timeAgo, badge } = await import("./notifications.ts");
  const now = Date.parse("2026-12-22T12:00:00Z");
  assert.equal(timeAgo("2026-12-22T11:59:30Z", now), "just now");
  assert.equal(timeAgo("2026-12-22T11:55:00Z", now), "5 min ago");
  assert.equal(timeAgo("2026-12-22T09:00:00Z", now), "3 h ago");
  assert.equal(timeAgo("2026-12-21T11:00:00Z", now), "1 day ago");
  assert.equal(timeAgo("2026-12-19T12:00:00Z", now), "3 days ago");
  assert.equal(timeAgo("2026-12-22T12:00:05Z", now), "just now", "a clock slightly behind the server is fine");
  assert.equal(badge(0), ""); assert.equal(badge(3), "3"); assert.equal(badge(12), "9+");
  assert.equal(icon("export.failed"), "⚠️"); assert.equal(icon("export.done"), "🎬"); assert.equal(icon("webinar.registration"), "🎟️");
});

test("broadcast notices have their own icons", () => {
  assert.equal(icon("broadcast.failed"), "⚠️");
  assert.equal(icon("broadcast.limit"), "📡");
});
