import { test } from "node:test";
import assert from "node:assert/strict";

const people = [{ identity: "a", name: "Alice Smith" }, { identity: "b", name: "Bob Jones" }, { identity: "c", name: "Carol King" }, { identity: "c2", name: "Carla Diaz" }];

test("layouts and people", async () => {
  const { runCommands } = await import("./commands.ts");
  const { DEFAULT_STAGE: D } = await import("./stage.ts");
  const ok = (cmd: string, s = D) => { const r = runCommands(cmd, s, people); assert.ok(r.ok && "state" in r, `${cmd}: ${!r.ok ? r.error : ""}`); return r as { ok: true; state: typeof D; said: string[] }; };
  assert.equal(ok("grid").state.layout, "grid");
  assert.equal(ok("Switch to speaker view").state.layout, "speaker");
  assert.equal(ok("side by side layout").state.layout, "side");
  let r = ok("focus on alice");
  assert.equal(r.state.focus, "a"); assert.equal(r.state.layout, "speaker"); assert.deepEqual(r.said, ["Featuring Alice Smith"]);
  r = ok("solo Jones"); assert.equal(r.state.layout, "solo"); assert.equal(r.state.focus, "b");
  r = ok("take carol k off stage"); assert.deepEqual(r.state.offstage, ["c"]);
  r = ok("bring Carol King back", r.state); assert.deepEqual(r.state.offstage, []);
  r = ok("hide bob", { ...D, focus: "b" }); assert.deepEqual(r.state.offstage, ["b"]); assert.equal(r.state.focus, null, "a hidden person stops being featured");
  const amb = runCommands("focus on car", D, people);
  assert.ok(!amb.ok && /Carol King or Carla Diaz/.test(amb.error));
  const none = runCommands("focus on zed", D, people);
  assert.ok(!none.ok && /Nobody called “zed”/.test(none.error) && /Alice Smith/.test(none.error));
  assert.deepEqual(ok("everyone back", { ...D, offstage: ["a", "b"], layout: "solo" }).state.offstage, []);
});

test("graphics, countdown, QR and chains", async () => {
  const { runCommands } = await import("./commands.ts");
  const { DEFAULT_STAGE: D } = await import("./stage.ts");
  const now = Date.parse("2026-12-22T12:00:00Z");
  const ok = (cmd: string, s = D) => { const r = runCommands(cmd, s, people, [], now); assert.ok(r.ok && "state" in r, `${cmd}: ${!r.ok ? r.error : ""}`); return r as { ok: true; state: typeof D; said: string[] }; };
  let r = ok("lower third Jane Doe, CEO of Acme");
  assert.deepEqual([r.state.lower_third.visible, r.state.lower_third.title, r.state.lower_third.subtitle], [true, "Jane Doe", "CEO of Acme"]);
  r = ok("Lower third: Sam Lee - Host"); assert.equal(r.state.lower_third.subtitle, "Host");
  assert.equal(ok("hide lower third", r.state).state.lower_third.visible, false);
  assert.equal(ok("show lower third", r.state).state.lower_third.title, "Sam Lee", "show again keeps the text");
  r = ok("banner Q&A starts now — send questions!"); assert.equal(r.state.banner.text, "Q&A starts now — send questions!"); assert.ok(r.state.banner.visible);
  r = ok("start a 5 minute countdown"); assert.equal(r.state.countdown.ends_at, "2026-12-22T12:05:00.000Z"); assert.equal(r.state.countdown.title, "Starting soon");
  r = ok("countdown 90 seconds Back soon"); assert.equal(r.state.countdown.ends_at, "2026-12-22T12:01:30.000Z"); assert.equal(r.state.countdown.title, "Back soon");
  assert.ok(!runCommands("countdown", D, people).ok);
  r = ok("show qr https://x.test/e/abc Scan to register");
  assert.deepEqual([r.state.qr.visible, r.state.qr.link, r.state.qr.label], [true, "https://x.test/e/abc", "Scan to register"]);
  const badQr = runCommands("qr javascript:alert(1)", D, people); assert.ok(!badQr.ok && /http/.test(badQr.error));
  r = ok("clean screen", { ...D, banner: { ...D.banner, visible: true }, qr: { ...D.qr, visible: true }, lower_third: { ...D.lower_third, visible: true } });
  assert.ok(!r.state.banner.visible && !r.state.qr.visible && !r.state.lower_third.visible);
  assert.equal(ok("names off").state.names, false);
  assert.ok(!runCommands("show logo", D, people).ok, "no logo picked yet");
  // chains are all-or-nothing
  r = ok("focus on Bob then lower third Bob Jones, Guest; banner Welcome");
  assert.equal(r.said.length, 3); assert.equal(r.state.focus, "b"); assert.ok(r.state.banner.visible && r.state.lower_third.visible);
  const bad = runCommands("grid; dance", D, people);
  assert.ok(!bad.ok && /“dance”/.test(bad.error) && /Nothing was changed/.test(bad.error));
  assert.ok(!runCommands("make it pop", D, people).ok);
});

test("scenes by name", async () => {
  const { runCommands } = await import("./commands.ts");
  const { DEFAULT_STAGE: D } = await import("./stage.ts");
  const scenes = [{ id: "1", name: "Intro" }, { id: "2", name: "Interview" }, { id: "3", name: "Outro" }];
  const r = runCommands("go to scene outro", D, people, scenes);
  assert.ok(r.ok && "scene" in r && r.scene.id === "3");
  const amb = runCommands("scene in", D, people, scenes); assert.ok(!amb.ok && /Intro or Interview/.test(amb.error));
  const exact = runCommands("scene Intro", D, people, scenes); assert.ok(exact.ok && "scene" in exact && exact.scene.id === "1");
});

test("polite and punctuated commands", async () => {
  const { runCommands } = await import("./commands.ts");
  const { DEFAULT_STAGE: D } = await import("./stage.ts");
  const r = runCommands("Please take Carol King off stage.", D, people);
  assert.ok(r.ok && "state" in r && r.state.offstage[0] === "c");
  const f = runCommands("Focus on Alice!", D, people);
  assert.ok(f.ok && "state" in f && f.state.focus === "a");
});

test("play and stop clips", async () => {
  const { runCommands } = await import("./commands.ts");
  const { DEFAULT_STAGE: D } = await import("./stage.ts");
  const now = Date.parse("2026-12-22T12:00:00Z");
  const media = { intro: { id: "i1", name: "intro.mp4" }, outro: null };
  const r = runCommands("roll the intro", D, people, [], now, media);
  assert.ok(r.ok && "state" in r && r.state.clip.asset_id === "i1" && r.state.clip.visible && r.state.clip.started_at === "2026-12-22T12:00:00.000Z");
  const none = runCommands("play outro", D, people, [], now, media);
  assert.ok(!none.ok && /No outro/.test(none.error));
  const stop = runCommands("stop clip", { ...D, clip: { ...D.clip, visible: true } }, people);
  assert.ok(stop.ok && "state" in stop && !stop.state.clip.visible);
});

test("rundown check: unknown commands block, show-time gaps only warn", async () => {
  const { checkSteps } = await import("./commands.ts");
  const { DEFAULT_STAGE: D } = await import("./stage.ts");
  const r = checkSteps([{ command: "roll the intro" }, { command: "focus on Zed" }, { command: "make it pop" }, { command: "grid; banner Hi" }, { command: "scene Finale" }], D, people, []);
  assert.deepEqual(r.map(x => x.level), ["warning", "warning", "blocking", "ok", "warning"]);
  // steps build on each other: "show lower third" works after an earlier step set its text
  const chain = checkSteps([{ command: "lower third Ana, Host" }, { command: "hide lower third" }, { command: "show lower third" }], D, people);
  assert.deepEqual(chain.map(x => x.level), ["ok", "ok", "ok"]);
});
