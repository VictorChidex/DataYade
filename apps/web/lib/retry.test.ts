import { test } from "node:test";
import assert from "node:assert/strict";
import { whileUnreachable } from "./retry.ts";

const noSleep = async () => {};

test("a server that comes back after a restart is reached, not treated as signed out", async () => {
  let calls = 0;
  const r = await whileUnreachable(async () => { if (++calls < 3) throw new TypeError("Failed to fetch"); return "ok"; }, [1, 1, 1], noSleep);
  assert.equal(r, "ok"); assert.equal(calls, 3);
});

test("an answer from the server ends it at once, and a server that stays down gives up after the last delay", async () => {
  let calls = 0;
  assert.equal(await whileUnreachable(async () => { calls++; return false; }, [1, 1], noSleep), false);
  assert.equal(calls, 1);
  const waited: number[] = [];
  await assert.rejects(whileUnreachable(async () => { throw new TypeError("Failed to fetch"); }, [5, 10], async ms => { waited.push(ms); }), /Failed to fetch/);
  assert.deepEqual(waited, [5, 10]);
});
