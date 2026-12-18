import { test } from "node:test";
import assert from "node:assert/strict";
import { HOST_MEMORY_HOURS, parseHostMemory } from "./hostmemory.ts";

const q = (id: string) => ({ id, text: `q ${id}`, name: "Ada", votes: 2, answered: false, at: 5 });

test("host memory reads back what was saved, and forgets it after the time limit", () => {
  const now = 10_000_000;
  const saved = JSON.stringify({ muted: ["guest-a"], slow: 10, words: ["spam"], questions: [q("1")], voters: [["1", ["guest-a", "guest-b"]]], at: now - 1000 });
  const m = parseHostMemory(saved, now);
  assert.deepEqual(m, { muted: ["guest-a"], slow: 10, words: ["spam"], questions: [q("1")], voters: [["1", ["guest-a", "guest-b"]]], poll: null, pollVotes: [], at: now - 1000 });
  assert.deepEqual(parseHostMemory(saved, now + HOST_MEMORY_HOURS * 3_600_000).questions, [], "too old: forgotten");
  assert.deepEqual(parseHostMemory(null, now).muted, []);
  assert.deepEqual(parseHostMemory("not json", now).slow, 0);
});

test("host memory drops what is malformed", () => {
  const now = 10_000_000;
  const m = parseHostMemory(JSON.stringify({
    muted: ["guest-a", 4, "host-b"], slow: 9999, words: ["SPAM", "spam", 2],
    questions: [q("1"), { id: "2", text: "no votes" }, null], voters: [["1", ["g", 3]], ["gone", ["g"]], "x"], at: now,
  }), now);
  assert.deepEqual(m.muted, ["guest-a"], "hosts can't be muted");
  assert.equal(m.slow, 300);
  assert.deepEqual(m.words, ["spam"]);
  assert.deepEqual(m.questions.map(x => x.id), ["1"]);
  assert.deepEqual(m.voters, [["1", ["g"]]], "votes for questions that are gone are dropped");
});

test("host memory keeps the poll, with counts worked out again from the saved votes", () => {
  const now = 10_000_000;
  const poll = { id: "p1", question: "Pizza?", options: ["Yes", "No"], counts: [9, 9], closed: false };
  const m = parseHostMemory(JSON.stringify({ poll, pollVotes: [["guest-a", 0], ["guest-b", 0], ["host-x", 1], ["guest-c", 7], ["guest-d", "1"]], at: now }), now);
  assert.deepEqual(m.poll, { ...poll, counts: [2, 1] }, "stored counts are not trusted; bad votes are dropped");
  assert.deepEqual(m.pollVotes, [["guest-a", 0], ["guest-b", 0], ["host-x", 1]]);
  assert.equal(parseHostMemory(JSON.stringify({ poll: { ...poll, options: ["only one"] }, at: now }), now).poll, null);
});
