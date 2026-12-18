import { test } from "node:test";
import assert from "node:assert/strict";
import { HOST_MEMORY_HOURS, parseHostMemory } from "./hostmemory.ts";

const q = (id: string) => ({ id, text: `q ${id}`, name: "Ada", votes: 2, answered: false, at: 5 });

test("host memory reads back what was saved, and forgets it after the time limit", () => {
  const now = 10_000_000;
  const saved = JSON.stringify({ muted: ["guest-a"], slow: 10, words: ["spam"], questions: [q("1")], voters: [["1", ["guest-a", "guest-b"]]], at: now - 1000 });
  const m = parseHostMemory(saved, now);
  assert.deepEqual(m, { muted: ["guest-a"], slow: 10, words: ["spam"], questions: [q("1")], voters: [["1", ["guest-a", "guest-b"]]], at: now - 1000 });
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
