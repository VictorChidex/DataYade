import test from "node:test";
import assert from "node:assert/strict";
import { makePoll, MAX_OPTIONS, percents, readMsg, tally, vote } from "./polls.ts";

test("making a poll", () => {
  assert.equal(makePoll("p", "  ", ["a", "b"]).error, "Write a question");
  assert.equal(makePoll("p", "Q?", ["a", "  "]).error, "Give at least 2 answers", "blank answers are dropped");
  assert.equal(makePoll("p", "Q?", ["Yes", "yes "]).error, "Two answers are the same");
  assert.equal(makePoll("p", "Q?", Array.from({ length: MAX_OPTIONS + 1 }, (_, i) => `o${i}`)).error, `At most ${MAX_OPTIONS} answers`);
  const { poll } = makePoll("p", " Next topic? ", ["Gear", "", "Editing "]);
  assert.deepEqual(poll, { id: "p", question: "Next topic?", options: ["Gear", "Editing"], counts: [0, 0], closed: false });
});

test("one vote per person, the latest counts", () => {
  let p = makePoll("p", "Q?", ["A", "B", "C"]).poll!;
  const votes = new Map<string, number>();
  p = vote(p, votes, "guest-1", 0, "p");
  p = vote(p, votes, "guest-2", 2, "p");
  p = vote(p, votes, "guest-1", 2, "p");
  assert.deepEqual(p.counts, [0, 0, 2], "guest-1 changed their mind");
  assert.equal(vote(p, votes, "guest-3", 7, "p"), p, "no such answer");
  assert.equal(vote(p, votes, "guest-3", 1, "other"), p, "a vote for another poll");
  assert.equal(vote({ ...p, closed: true }, votes, "guest-3", 1, "p").counts, p.counts, "closed: no more votes");
  assert.deepEqual(tally(2, new Map([["a", 1], ["b", 5]])), [0, 1]);
});

test("percentages add up to 100", () => {
  assert.deepEqual(percents([1, 1, 1]), [34, 33, 33]);
  assert.deepEqual(percents([0, 0]), [0, 0]);
  assert.deepEqual(percents([2, 1]), [67, 33]);
  assert.equal(percents([3, 3, 1, 0]).reduce((a, b) => a + b, 0), 100);
});

test("messages from the room are checked", () => {
  const poll = { id: "p", question: "Q?", options: ["A", "B"], counts: [1, 0], closed: false };
  const msg = JSON.stringify({ type: "poll", poll });
  assert.deepEqual(readMsg(msg, "host-abc"), { type: "poll", poll });
  assert.equal(readMsg(msg, "guest-1"), null, "a guest cannot show a poll to the room");
  assert.equal(readMsg("not json", "host-abc"), null);
  assert.equal(readMsg(JSON.stringify({ type: "poll", poll: { ...poll, options: ["only one"] } }), "host-x"), null);
  const bad = readMsg(JSON.stringify({ type: "poll", poll: { ...poll, counts: [-4, "x"] } }), "host-x");
  assert.deepEqual(bad?.type === "poll" ? bad.poll.counts : null, [0, 0], "bad counts become 0");
  assert.deepEqual(readMsg(JSON.stringify({ type: "vote", pollId: "p", option: 1 }), "guest-1"), { type: "vote", pollId: "p", option: 1 });
  assert.equal(readMsg(JSON.stringify({ type: "vote", pollId: "p", option: 1.5 }), "guest-1"), null);
  assert.equal(readMsg(JSON.stringify({ type: "hack" }), "host-x"), null);
});
