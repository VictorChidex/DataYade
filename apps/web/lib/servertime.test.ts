import { test } from "node:test";
import assert from "node:assert/strict";
import { bestOffset, offsetFrom } from "./servertime.ts";

test("clock offset from one round trip", () => {
  const t0 = Date.parse("2026-01-01T10:00:00.000Z");
  // the server says 10:02:00.100, our clock read 10:00:00.000 and 10:00:00.200: the server is 2 min ahead
  assert.equal(offsetFrom(t0, "2026-01-01T10:02:00.100Z", t0 + 200), 120_000);
  assert.equal(offsetFrom(t0, "2026-01-01T09:59:30.050+00:00", t0 + 100), -30_000, "server behind");
  assert.equal(offsetFrom(t0, "nonsense", t0 + 5), null);
  assert.equal(offsetFrom(t0, "2026-01-01T10:00:00Z", t0 - 1), null, "our clock jumped back mid-request");
});

test("the quickest round trip wins", () => {
  assert.equal(bestOffset([{ offset: 900, rtt: 400 }, { offset: 1000, rtt: 20 }, { offset: 1100, rtt: 90 }]), 1000);
  assert.equal(bestOffset([]), null);
});
