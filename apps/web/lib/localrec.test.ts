import { test } from "node:test";
import assert from "node:assert/strict";
import { ChunkUploader, backoff, expectedOffset, mb, pickMime, type Sender } from "./localrec.ts";

const blob = (s: string) => new Blob([s]);
const noSleep = async () => {};

function server(behaviour: (off: number, len: number, have: number, n: number) => "ok" | "drop" | "lost-answer" | number) {
  let have = "", n = 0;
  const send: Sender = async (off, b) => {
    const text = await b.text(); const what = behaviour(off, text.length, have.length, n++);
    if (what === "drop") throw new Error("network down");
    if (typeof what === "number") return { ok: false, status: what, detail: "nope" };
    if (off + text.length <= have.length) return { ok: true, received: have.length };
    if (off !== have.length) return { ok: false, status: 409, detail: `Expected offset ${have.length}` };
    have += text;
    if (what === "lost-answer") throw new Error("answer lost");
    return { ok: true, received: have.length };
  };
  return { send, get have() { return have; } };
}

test("sends chunks in order and waits for them", async () => {
  const s = server(() => "ok"); const u = new ChunkUploader(s.send, noSleep);
  u.push(blob("abc")); u.push(blob("")); u.push(blob("def"));
  await u.idle();
  assert.equal(s.have, "abcdef"); assert.equal(u.sent, 6); assert.equal(u.queued, 0); assert.equal(u.error, "");
});

test("retries through network errors and a lost answer without duplicating bytes", async () => {
  const s = server((_o, _l, _h, n) => (n === 0 || n === 1 ? "drop" : n === 2 ? "lost-answer" : "ok"));
  const waits: number[] = []; const u = new ChunkUploader(s.send, async ms => { waits.push(ms); });
  u.push(blob("hello")); u.push(blob(" world"));
  await u.idle();
  assert.equal(s.have, "hello world"); assert.deepEqual(waits.slice(0, 2), [1000, 2000]);
});

test("resends only the part the server is missing", async () => {
  let calls: [number, string][] = [];
  const send: Sender = async (off, b) => { const t = await b.text(); calls.push([off, t]);
    return off === 0 ? { ok: false, status: 409, detail: "Expected offset 2" } : { ok: true, received: off + t.length }; };
  const u = new ChunkUploader(send, noSleep); u.push(blob("abcd")); await u.idle();
  assert.deepEqual(calls, [[0, "abcd"], [2, "cd"]]); assert.equal(u.sent, 4);
});

test("gives up on refusals and after too many failures", async () => {
  const refused = new ChunkUploader(server(() => 402).send, noSleep);
  refused.push(blob("x")); await refused.idle();
  assert.equal(refused.error, "nope");
  refused.push(blob("y")); await refused.idle(); assert.equal(refused.queued, 1);  // nothing more is taken
  const flaky = new ChunkUploader(server(() => 503).send, noSleep, 3);
  flaky.push(blob("x")); await flaky.idle();
  assert.match(flaky.error, /kept failing/);
});

test("helpers", () => {
  assert.equal(pickMime(t => t === "video/webm"), "video/webm");
  assert.equal(pickMime(t => t.startsWith("audio/webm"), false), "audio/webm;codecs=opus");
  assert.equal(pickMime(() => false), "");
  assert.equal(expectedOffset("Expected offset 4096"), 4096); assert.equal(expectedOffset("other"), null);
  assert.equal(backoff(0), 1000); assert.equal(backoff(10), 15000);
  assert.equal(mb(512), "1 KB"); assert.equal(mb(2_500_000), "2.5 MB");
});
