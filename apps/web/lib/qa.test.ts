import test from "node:test";
import assert from "node:assert/strict";
import { ask, cleanQuestion, emptyQa, MAX_QUESTIONS, MAX_QUESTION_TEXT, readQa, removeQuestion, setAnswered, sortQuestions, upvote } from "./qa.ts";

test("asking and upvoting", () => {
  let s = emptyQa();
  s = ask(s, "q1", "  How do   you light this? ", "Ada", 1);
  s = ask(s, "q2", "Which mic?", "Bo", 2);
  assert.equal(ask(s, "q3", "   ", "Bo", 3), s, "an empty question is ignored");
  assert.equal(ask(s, "q1", "again", "Ada", 4), s, "same id twice is ignored");
  assert.deepEqual(s.questions.map(q => [q.text, q.votes]), [["How do you light this?", 0], ["Which mic?", 0]], "no votes yet");
  s = upvote(s, "q2", "guest-1"); s = upvote(s, "q2", "host-x");
  assert.equal(s.questions[1].votes, 2);
  s = upvote(s, "q2", "guest-1");
  assert.equal(s.questions[1].votes, 1, "pressing again takes the vote back");
  s = upvote(s, "q2", "guest-2");
  assert.equal(s.questions[1].votes, 2, "the asker can upvote their own question");
  assert.equal(upvote(s, "nope", "guest-1"), s);
  s = setAnswered(s, "q1", true);
  assert.equal(upvote(s, "q1", "guest-9"), s, "answered: no more votes");
  s = removeQuestion(s, "q2");
  assert.deepEqual(s.questions.map(q => q.id), ["q1"]); assert.equal(s.voters.has("q2"), false);
  assert.equal(cleanQuestion("x".repeat(MAX_QUESTION_TEXT + 50)).length, MAX_QUESTION_TEXT);
});

test("a full list makes room by dropping an answered question first", () => {
  let s = emptyQa();
  for (let i = 0; i < MAX_QUESTIONS; i++) s = ask(s, `q${i}`, `Q${i}`, "A", i);
  s = setAnswered(s, "q5", true);
  s = ask(s, "new", "New?", "A", 999);
  assert.equal(s.questions.length, MAX_QUESTIONS);
  assert.ok(!s.questions.some(q => q.id === "q5") && s.questions.some(q => q.id === "q0"));
  s = ask(s, "new2", "Newer?", "A", 1000);
  assert.ok(!s.questions.some(q => q.id === "q0"), "no answered ones left: the oldest goes");
});

test("order: open by votes, then answered", () => {
  const q = (id: string, votes: number, answered: boolean, at: number) => ({ id, text: id, name: "", votes, answered, at });
  assert.deepEqual(sortQuestions([q("a", 1, false, 1), q("b", 3, false, 2), q("c", 9, true, 3), q("d", 3, false, 0), q("e", 0, true, 9)]).map(x => x.id),
    ["d", "b", "a", "e", "c"]);
});

test("messages from the room are checked", () => {
  const list = { type: "list", questions: [{ id: "q1", text: "Hi?", name: "Ada", votes: 2, answered: false, at: 5 }, { id: 7 }, { id: "q2", text: "  " }] };
  assert.deepEqual(readQa(JSON.stringify(list), "host-a"), { type: "list", questions: [{ id: "q1", text: "Hi?", name: "Ada", votes: 2, answered: false, at: 5 }] });
  assert.equal(readQa(JSON.stringify(list), "guest-1"), null, "a guest cannot replace the list");
  assert.deepEqual(readQa(JSON.stringify({ type: "ask", text: " Why? " }), "guest-1"), { type: "ask", text: "Why?" });
  assert.equal(readQa(JSON.stringify({ type: "ask", text: "" }), "guest-1"), null);
  assert.deepEqual(readQa(JSON.stringify({ type: "up", id: "q1" }), "guest-1"), { type: "up", id: "q1" });
  assert.equal(readQa("{oops", "host-a"), null);
  const bad = readQa(JSON.stringify({ type: "list", questions: [{ id: "q", text: "t", votes: -3 }] }), "host-a");
  assert.equal(bad?.type === "list" ? bad.questions[0].votes : null, 0);
});
