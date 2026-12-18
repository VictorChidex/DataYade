import test from "node:test";
import assert from "node:assert/strict";
import { addChat, chatTime, cleanChat, KEEP_CHAT, MAX_CHAT, readMod, removeChat, sameSender, showFrom, slowOk, slowWait, cleanWords, maskWords, HISTORY_MAX, historyOf, mergeHistory, readLines } from "./chat.ts";
import type { ChatMsg } from "./chat.ts";

test("only the host can moderate, and bad messages are dropped", () => {
  assert.deepEqual(readMod(JSON.stringify({ type: "delete", id: "m1" }), "host-abc"), { type: "delete", id: "m1" });
  assert.equal(readMod(JSON.stringify({ type: "delete", id: "m1" }), "guest-1"), null, "a guest cannot delete messages");
  assert.equal(readMod(JSON.stringify({ type: "muted", identities: ["host-abc"] }), "guest-1"), null, "or mute anyone");
  assert.deepEqual(readMod(JSON.stringify({ type: "muted", identities: ["guest-1", 5, "host-x", "guest-2"] }), "host-abc"),
    { type: "muted", identities: ["guest-1", "guest-2"] }, "hosts can't be muted; junk is dropped");
  assert.equal(readMod("{", "host-abc"), null);
  assert.equal(readMod(JSON.stringify({ type: "delete", id: "" }), "host-abc"), null);
  assert.equal(readMod(JSON.stringify({ type: "ban" }), "host-abc"), null);
});

test("deleting and muting", () => {
  const msg = (id: string, from: string): ChatMsg => ({ id, from, name: from, text: "x", at: 1, mine: false, host: false });
  const l = [msg("a", "guest-1"), msg("b", "guest-2")];
  assert.deepEqual(removeChat(l, "a").map(m => m.id), ["b"]);
  assert.equal(removeChat(l, "zzz"), l, "nothing to delete: same list");
  const muted = new Set(["guest-1"]);
  assert.equal(showFrom("guest-1", muted), false);
  assert.equal(showFrom("guest-2", muted), true);
  assert.equal(showFrom("host-1", new Set(["host-1"])), true, "the host is never hidden");
});

const m = (id: string, at: number, from = "guest-1", text = "hi"): ChatMsg => ({ id, from, name: from, text, at, mine: false, host: false });

test("chat messages are cleaned before sending", () => {
  assert.equal(cleanChat("   "), "");
  assert.equal(cleanChat("  hello \r\n"), "hello");
  assert.equal(cleanChat("a\n\n\n\n\nb"), "a\n\nb", "long blank runs shrink to one blank line");
  assert.equal(cleanChat("x".repeat(MAX_CHAT + 50)).length, MAX_CHAT);
  assert.equal(cleanChat("<b>not html</b>"), "<b>not html</b>", "text is shown as text, never parsed");
});

test("messages are added once, in time order, and capped", () => {
  let l: ChatMsg[] = [];
  l = addChat(l, m("a", 10)); l = addChat(l, m("b", 30)); l = addChat(l, m("c", 20));
  assert.deepEqual(l.map(x => x.id), ["a", "c", "b"], "a late arrival is put in its place");
  assert.equal(addChat(l, m("b", 30)), l, "the same message twice is shown once");
  assert.equal(addChat(l, m("d", 40, "x", "")), l, "empty messages are ignored");
  for (let i = 0; i < KEEP_CHAT + 5; i++) l = addChat(l, m(`n${i}`, 100 + i));
  assert.equal(l.length, KEEP_CHAT);
  assert.equal(l[l.length - 1].id, `n${KEEP_CHAT + 4}`, "the newest stay");
});

test("chat times and grouping", () => {
  const at = new Date(2026, 11, 18, 9, 5).getTime();
  assert.equal(chatTime(at), "09:05");
  assert.equal(sameSender(undefined, m("a", at)), false);
  assert.equal(sameSender(m("a", at), m("b", at + 60_000)), true);
  assert.equal(sameSender(m("a", at), m("b", at + 180_000)), false, "a long pause starts a new group");
  assert.equal(sameSender(m("a", at), m("b", at + 1000, "host-1")), false);
});

test("slow mode: hosts set it, every browser enforces it on guests", () => {
  assert.deepEqual(readMod(JSON.stringify({ type: "slow", seconds: 10 }), "host-a"), { type: "slow", seconds: 10 });
  assert.equal(readMod(JSON.stringify({ type: "slow", seconds: 10 }), "guest-b"), null, "only a host can set it");
  assert.deepEqual(readMod(JSON.stringify({ type: "slow", seconds: 9999 }), "host-a"), { type: "slow", seconds: 300 });
  assert.deepEqual(readMod(JSON.stringify({ type: "slow", seconds: -4 }), "host-a"), { type: "slow", seconds: 0 });
  assert.equal(readMod(JSON.stringify({ type: "slow", seconds: "10" }), "host-a"), null);
  const t0 = 1_000_000;
  assert.equal(slowOk("guest-b", t0, undefined, 10), true, "a first message always shows");
  assert.equal(slowOk("guest-b", t0 + 4000, t0, 10), false);
  assert.equal(slowOk("guest-b", t0 + 9500, t0, 10), true, "a little network delay is forgiven");
  assert.equal(slowOk("host-a", t0 + 100, t0, 10), true, "hosts are never slowed");
  assert.equal(slowOk("guest-b", t0 + 100, t0, 0), true, "off");
  assert.equal(slowWait(t0 + 2500, t0, 10), 8);
  assert.equal(slowWait(t0 + 10_000, t0, 10), 0);
  assert.equal(slowWait(t0, undefined, 10), 0);
});

test("word filter: the host's list is cleaned and every browser masks whole words", () => {
  assert.deepEqual(cleanWords(" Spam, scam\nSPAM ,, buy  now "), ["spam", "scam", "buy now"]);
  assert.equal(cleanWords(Array.from({ length: 150 }, (_, i) => `w${i}`).join(",")).length, 100);
  assert.deepEqual(readMod(JSON.stringify({ type: "words", words: ["Spam", 3, " scam "] }), "host-a"), { type: "words", words: ["spam", "scam"] });
  assert.equal(readMod(JSON.stringify({ type: "words", words: ["spam"] }), "guest-b"), null, "only a host can set it");
  const w = cleanWords("spam, buy now, c++");
  assert.equal(maskWords("SPAM here, spammy there", w), "**** here, spammy there", "whole words only, any case");
  assert.equal(maskWords("Buy   now!", w), "*********!", "phrases, with any spacing");
  assert.equal(maskWords("I like c++ a lot", w), "I like *** a lot", "regex characters are literal");
  assert.equal(maskWords("Spam", []), "Spam");
  assert.equal(maskWords("éspam spamé spam", w), "éspam spamé ****", "accented letters count as word letters");
});

test("recent chat for latecomers: only from a host, checked, at most HISTORY_MAX", () => {
  const m = (i: number, from = "g-ada", extra: Partial<ChatMsg> = {}): ChatMsg => ({ id: `m${i}`, from, name: "Ada", text: `hello ${i}`, at: 1000 + i, mine: false, host: from.startsWith("host-"), ...extra });
  const list = Array.from({ length: 60 }, (_, i) => m(i, i % 10 === 0 ? "g-bob" : i % 7 === 0 ? "host-1" : "g-ada"));
  const lines = historyOf(list, new Set(["g-bob"]));
  assert.equal(lines.length, HISTORY_MAX);
  assert.ok(lines.every(l => l.from !== "g-bob"), "muted people's messages are not passed on");
  assert.equal(lines.at(-1)!.id, "m59", "the newest are kept");
  assert.deepEqual(Object.keys(lines[0]).sort(), ["at", "from", "id", "name", "text"], "no 'mine' flag from the host's point of view");
  const sent = JSON.stringify({ type: "history", lines });
  assert.equal(readMod(sent, "g-ada"), null, "only a host can send history");
  const got = readMod(sent, "host-1");
  assert.ok(got && got.type === "history" && got.lines.length === HISTORY_MAX);
  // malformed or empty lines are dropped, text is cleaned, the order is by time
  assert.deepEqual(readLines([{ id: "b", from: "x", name: "X", text: "  two ", at: 2 }, { id: "a", from: "x", name: "X", text: "one", at: 1 },
    { id: "c", from: "x", name: "X", text: "   ", at: 3 }, { id: "", from: "x", name: "X", text: "no id", at: 4 }, { id: "d", text: "half" }, "junk", null]).map(l => [l.id, l.text]),
    [["a", "one"], ["b", "two"]]);
  assert.deepEqual(readLines("nope"), []);
  // merged into what the latecomer already sees: no repeats, their own messages marked as theirs, muted dropped
  const mine = m(100, "g-cy", { mine: true });
  const merged = mergeHistory([mine], [...lines.slice(-2), { ...mine, text: mine.text }, { id: "x1", from: "g-cy", name: "Cy", text: "earlier me", at: 5 }, { id: "x2", from: "g-dan", name: "Dan", text: "hidden", at: 6 }], "g-cy", new Set(["g-dan"]));
  assert.deepEqual(merged.map(x => x.id), ["x1", "m58", "m59", "m100"], "in time order, nothing twice");
  assert.equal(merged[0].mine, true, "something I said before rejoining shows as mine");
  assert.equal(merged.find(x => x.id === "m59")!.host, false);
});

