import { test } from "node:test";
import assert from "node:assert/strict";
import { ics, pickToken, reactionsText, startsIn, toLocalInput } from "./webinar.ts";

test("startsIn counts down and goes quiet once started", () => {
  const now = Date.parse("2027-01-01T10:00:00Z");
  assert.equal(startsIn("2027-01-04T10:00:00Z", now), "in 3 days");
  assert.equal(startsIn("2027-01-01T13:05:00Z", now), "in 3 h 5 min");
  assert.equal(startsIn("2027-01-01T10:02:30Z", now), "in 2 min 30 s");
  assert.equal(startsIn("2027-01-01T10:00:09Z", now), "in 9 s");
  assert.equal(startsIn("2027-01-01T09:00:00Z", now), "");
  assert.equal(startsIn("not a date", now), "");
});

test("toLocalInput round-trips through the local time zone", () => {
  const v = toLocalInput("2027-03-04T05:06:00Z");
  assert.match(v, /^\d{4}-\d\d-\d\dT\d\d:\d\d$/);
  assert.equal(new Date(v).toISOString(), "2027-03-04T05:06:00.000Z");
});

test("pickToken prefers the link, then the saved one", () => {
  assert.equal(pickToken("?t=abcdefghijkl", "saved-token"), "abcdefghijkl");
  assert.equal(pickToken("", "saved-token"), "saved-token");
  assert.equal(pickToken("?t=short", null), null);
});

test("ics has the event, an end time and escaped text", () => {
  const s = ics({ title: "Tips, tricks; more", description: "Line 1\nLine 2", starts_at: "2027-01-01T10:00:00Z", duration_minutes: 90 }, "http://x/e/abc");
  assert.match(s, /DTSTART:20270101T100000Z\r\n/);
  assert.match(s, /DTEND:20270101T113000Z\r\n/);
  assert.match(s, /SUMMARY:Tips\\, tricks\\; more\r\n/);
  assert.match(s, /DESCRIPTION:Line 1\\nLine 2\\n\\nWatch: http:\/\/x\/e\/abc\r\n/);
  assert.ok(s.startsWith("BEGIN:VCALENDAR\r\n") && s.endsWith("END:VCALENDAR\r\n"));
});

test("questionBanner uses the first name and fits the banner", async () => {
  const { questionBanner } = await import("./webinar.ts");
  assert.equal(questionBanner({ name: "Ada Lovelace", text: " How do you  cut? " }), "Ada asks: How do you cut?");
  assert.equal(questionBanner({ name: "  ", text: "Hi" }), "Someone asks: Hi");
  const long = questionBanner({ name: "Bob", text: "word ".repeat(80) });
  assert.equal(long.length <= 200, true);
  assert.ok(long.startsWith("Bob asks: word") && long.endsWith("…"));
});

test("zoneAt gives this computer's offset at that date and a short label", async () => {
  const { zoneAt } = await import("./webinar.ts");
  const z = zoneAt("2027-07-01T12:00:00Z", "en-US");
  assert.equal(z.tz_offset, -new Date("2027-07-01T12:00:00Z").getTimezoneOffset());
  assert.ok(z.tz_label.length > 0 && z.tz_label.length <= 16);
});

test("eventMeta builds preview text and keeps event pages out of search", async () => {
  const { eventMeta, utcWhen } = await import("./webinar.ts");
  assert.equal(utcWhen("2027-07-01T16:00:00Z"), "Thu 1 Jul 2027, 16:00 UTC");
  assert.equal(utcWhen("nope"), "");
  const m = eventMeta({ title: "Editing tips", host: "Ada's workspace", description: "  Three tips,\n then Q&A.  ", starts_at: "2027-07-01T16:00:00Z", status: "scheduled" });
  assert.equal(m.title, "Editing tips · Ada's workspace");
  assert.equal(m.description, "Thu 1 Jul 2027, 16:00 UTC · Three tips, then Q&A.");
  assert.deepEqual(m.robots, { index: false, follow: false });
  assert.equal(m.openGraph.title, m.title);
  assert.equal(eventMeta({ title: "T", host: "", description: "", starts_at: "2027-07-01T16:00:00Z", status: "live" }).description, "Live now");
  const long = eventMeta({ title: "T", host: "", description: "x".repeat(300), starts_at: "", status: "ended" }).description;
  assert.ok(long.startsWith("Replay · ") && long.endsWith("…") && long.length <= 9 + 160);
});

test("poll percentages add up to 100 and the banner reads well", async () => {
  const { percents, pollBanner } = await import("./webinar.ts");
  assert.deepEqual(percents([1, 1, 1]), [34, 33, 33]);
  assert.deepEqual(percents([2, 0, 1]), [67, 0, 33]);
  assert.deepEqual(percents([0, 0]), [0, 0]);
  assert.equal(percents([7, 3, 5, 1]).reduce((a, b) => a + b, 0), 100);
  assert.equal(pollBanner({ question: "Which tip next?", options: ["Cuts", "Colour", "Audio"], counts: [3, 2, 1] }), "Poll: Which tip next? · Cuts 50% · Colour 33% · Audio 17%");
  const { pollPercents, togglePick, myPicks } = await import("./webinar.ts");
  const multi = { question: "Which do you use?", options: ["Cuts", "Colour", "Audio"], counts: [4, 1, 3], multi: true, total: 4 };
  assert.deepEqual(pollPercents(multi), [100, 25, 75], "with several answers: the share of voters, which can add past 100");
  assert.equal(pollBanner(multi), "Poll (pick any): Which do you use? · Cuts 100% · Colour 25% · Audio 75%");
  assert.deepEqual(pollPercents({ ...multi, total: 0, counts: [0, 0, 0] }), [0, 0, 0]);
  assert.deepEqual(togglePick({ multi: true, my_votes: [0] }, 2), [0, 2]);
  assert.deepEqual(togglePick({ multi: true, my_votes: [0, 2] }, 0), [2]);
  assert.deepEqual(togglePick({ multi: true, my_votes: [2] }, 2), [2], "never down to no answer");
  assert.deepEqual(togglePick({ multi: false, my_vote: 1 }, 0), [0], "a single-answer poll just changes the vote");
  assert.deepEqual([myPicks({ my_vote: 1 }), myPicks({ my_vote: null }), myPicks({ my_votes: [0, 1] })], [[1], [], [0, 1]]);
});

test("mergeChat adds new messages once, in order, and drops removed ones", async () => {
  const { mergeChat } = await import("./webinar.ts");
  const m = (id: number) => ({ id, name: "A", text: `t${id}`, host: false, created_at: "" });
  const list = mergeChat([m(1), m(2)], [m(2), m(4), m(3)]);
  assert.deepEqual(list.map(x => x.id), [1, 2, 3, 4]);
  assert.deepEqual(mergeChat(list, [], [2, 9]).map(x => x.id), [1, 3, 4]);
  assert.deepEqual(mergeChat(list, [m(5)], [], 2).map(x => x.id), [4, 5]);
});

test("toFloat leaves out your own taps and caps bursts", async () => {
  const { toFloat } = await import("./webinar.ts");
  const mine: Record<string, number> = { "👏": 3 };
  assert.deepEqual(toFloat({ "👏": 5, "🎉": 20 }, mine), [["👏", 2], ["🎉", 8]]);
  assert.equal(mine["👏"], 0);
  assert.deepEqual(toFloat({ "👏": 1 }, mine), [["👏", 1]]);
  const m2: Record<string, number> = { "❤️": 4 };
  assert.deepEqual(toFloat({ "❤️": 2 }, m2), []);
  assert.equal(m2["❤️"], 2);   // the rest of your taps arrive next time
});

test("calendarLinks fills Google and Outlook with the public page, not a personal link", async () => {
  const { calendarLinks } = await import("./webinar.ts");
  const l = calendarLinks({ title: "Tips & tricks", description: "Q&A after", starts_at: "2027-07-01T16:00:00Z", duration_minutes: 90 }, "https://x.test/e/abc");
  const g = new URL(l.google);
  assert.equal(g.hostname, "calendar.google.com");
  assert.equal(g.searchParams.get("text"), "Tips & tricks");
  assert.equal(g.searchParams.get("dates"), "20270701T160000Z/20270701T173000Z");
  assert.equal(g.searchParams.get("location"), "https://x.test/e/abc");
  assert.ok(g.searchParams.get("details")!.endsWith("Watch: https://x.test/e/abc"));
  const o = new URL(l.outlook);
  assert.equal(o.hostname, "outlook.live.com");
  assert.equal(o.searchParams.get("startdt"), "2027-07-01T16:00:00.000Z");
  assert.equal(o.searchParams.get("enddt"), "2027-07-01T17:30:00.000Z");
  assert.equal(new URL(l.office).hostname, "outlook.office.com");
  assert.ok(!l.google.includes("t%3D") && !l.google.includes("?t="));
});

test("bannerStillMine: a panel lets go once the banner shows something else or is switched off", async () => {
  const { bannerStillMine } = await import("./webinar.ts");
  assert.equal(bannerStillMine({ visible: true, text: "Poll: X · A 50%" }, "Poll: X · A 50%"), true);
  assert.equal(bannerStillMine({ visible: true, text: "Ada asks: why?" }, "Poll: X · A 50%"), false);
  assert.equal(bannerStillMine({ visible: false, text: "Poll: X · A 50%" }, "Poll: X · A 50%"), false);
  assert.equal(bannerStillMine({ visible: true, text: "" }, null), false);
});

test("reactionStrip keeps the button order, skips untapped ones and marks recent taps", async () => {
  const { reactionStrip } = await import("./webinar.ts");
  assert.deepEqual(reactionStrip(["👏", "❤️", "🔥"], { "🔥": 3, "👏": 1 }, { "🔥": 2 }),
    [{ emoji: "👏", total: 1, recent: 0 }, { emoji: "🔥", total: 3, recent: 2 }]);
  assert.deepEqual(reactionStrip(["👏"], {}, {}), []);
});

test("reaction totals for the attendance line", () => {
  assert.equal(reactionsText({ "👏": 30, "🔥": 12 }), "42 reactions (👏 30, 🔥 12)");
  assert.equal(reactionsText({ "❤️": 1 }), "1 reaction (❤️ 1)");
  assert.equal(reactionsText({}), "");
  assert.equal(reactionsText(undefined), "");
  assert.equal(reactionsText({ "👏": 0 }), "");
});

test("a chat reply shows a short line about what it answers", async () => {
  const { quoteLine } = await import("./webinar.ts");
  assert.equal(quoteLine({ id: 1, name: "Ann", text: "How do I export a short?" }), "Ann: How do I export a short?");
  assert.equal(quoteLine({ id: 2, name: "Sam", host: true, text: "Use the Shorts preset" }), "Sam (host): Use the Shorts preset");
  assert.equal(quoteLine({ id: 3, name: "Ann", text: "word ".repeat(20) }), `Ann: ${"word ".repeat(12).trimEnd()}…`, "long ones are cut to 60 characters");
  assert.equal(quoteLine({ id: 4, gone: true }), "a removed message");
});

test("chat reactions: each poll's counts go onto the messages", async () => {
  const { withLikes, setLikes } = await import("./webinar.ts");
  const msg = (id: number, reactions?: { counts: Record<string, number>; mine: string[] }) => ({ id, name: "A", text: "t", host: false, created_at: "", ...(reactions ? { reactions } : {}) });
  const one = { counts: { "👍": 2 }, mine: ["👍"] };
  const l = withLikes([msg(1, { counts: { "🎉": 1 }, mine: [] }), msg(2), msg(3)], { "2": one });
  assert.deepEqual(l.map(m => m.reactions), [undefined, one, undefined], "a message left out of the poll has none any more");
  const many = Array.from({ length: 205 }, (_, i) => msg(i + 1, i === 0 ? one : undefined));
  assert.deepEqual(withLikes(many, {})[0].reactions, one, "older than the newest 200: kept as it was");
  assert.deepEqual(setLikes(l, 2, { counts: {}, mine: [] })[1].reactions, undefined);
  assert.deepEqual(setLikes(l, 3, one)[2].reactions, one);
});

test("quiz polls: marking right answers and showing them once closed", async () => {
  const { toggleCorrect, quizIndexes, pollBanner } = await import("./webinar.ts");
  assert.deepEqual(toggleCorrect([0], 2, false), [2], "one right answer");
  assert.deepEqual(toggleCorrect([2], 0, true), [0, 2]);
  assert.deepEqual(toggleCorrect([0, 2], 2, true), [0]);
  assert.deepEqual(quizIndexes(["A", "", "C", "D"], [2, 3]), [1, 2], "blank answers are left out");
  assert.deepEqual(quizIndexes(["A", "", "C"], [1]), [], "a blank answer can't be right");
  const p = { question: "Which codec?", options: ["H.264", "MP3"], counts: [3, 1], correct: [0] };
  assert.equal(pollBanner({ ...p, status: "open" }), "Poll: Which codec? · H.264 75% · MP3 25%", "not given away while open");
  assert.equal(pollBanner({ ...p, status: "closed" }), "Quiz: Which codec? · H.264 ✓ 75% · MP3 25%");
});

test("quiz scores: the viewer's line and the host's places", async () => {
  const { scoreLine, boardPlaces } = await import("./webinar.ts");
  assert.equal(scoreLine({ right: 0, of: 0 }), null);
  assert.equal(scoreLine({ right: 1, of: 3 }), "Quiz score: 1 of 3 right");
  assert.equal(scoreLine({ right: 3, of: 3 }), "Quiz score: 3 of 3 right — all of them!");
  assert.equal(scoreLine({ right: 1, of: 1 }), "Quiz score: 1 of 1 right");
  assert.deepEqual(boardPlaces([{ name: "A", right: 3 }, { name: "B", right: 2 }, { name: "C", right: 2 }, { name: "D", right: 1 }]).map(r => r.place), [1, 2, 2, 4]);
});
