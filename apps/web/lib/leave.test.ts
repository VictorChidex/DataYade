import test from "node:test";
import assert from "node:assert/strict";
import { joinError, leaveNotice, REASON } from "./leave.ts";

test("why someone left, in words", () => {
  assert.equal(leaveNotice(REASON.CLIENT_INITIATED, "guest"), "", "leaving on purpose needs no notice");
  assert.equal(leaveNotice(REASON.PARTICIPANT_REMOVED, "guest"), "The host removed you from the studio.");
  assert.equal(leaveNotice(REASON.ROOM_DELETED, "guest"), "The host closed the studio.");
  assert.match(leaveNotice(REASON.DUPLICATE_IDENTITY, "host"), /another tab or device/);
  assert.match(leaveNotice(REASON.SERVER_SHUTDOWN, "host"), /restarted/);
  assert.match(leaveNotice(undefined, "guest"), /connection .* lost/);
  assert.match(leaveNotice(99, "guest"), /connection .* lost/, "an unknown reason reads as a lost connection");
});

test("a join that never connects explains the unreachable live server, not a network problem", () => {
  const host = joinError("could not establish signal connection: Failed to fetch", "host");
  assert.match(host, /live studio server/); assert.match(host, /Docker Desktop/); assert.doesNotMatch(host, /network/i);
  assert.match(joinError("could not establish signal connection: Failed to fetch", "guest"), /Ask the host/);
  assert.equal(joinError("permission denied", "host"), "permission denied", "other errors are shown as they are");
  assert.match(joinError("", "guest"), /Try again/);
});
