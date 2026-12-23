import { test } from "node:test";
import assert from "node:assert/strict";
import { aboutText, audioBusy, canClean, estimateSeconds, scriptFromClip, voiceAllowance, voiceBlocked, waitForJob, type AiAudioStatus } from "./aiaudio.ts";
import * as A from "./aiaudio.ts";

const S = (v: Partial<AiAudioStatus["voice"]> = {}): AiAudioStatus => ({
  voice: { ready: true, reason: "", licence: "x", voices: [], used_seconds: 0, limit_minutes: 10, max_text: 3000, ...v },
  clean: { ready: true, reason: "", max_minutes: 120 }, jobs: [] });

test("script length estimate and wording", () => {
  assert.equal(estimateSeconds("a".repeat(150), 1), 10);
  assert.equal(estimateSeconds("a".repeat(150), 2), 5);
  assert.equal(aboutText(12.4), "About 12 s");
  assert.equal(aboutText(80), "About 1 min 20 s");
  assert.equal(aboutText(120), "About 2 min");
  assert.equal(voiceAllowance(210, 10), "3.5 of 10 minutes used this month");
  assert.equal(voiceAllowance(0, 0), "Your plan doesn't include AI voice");
});

test("why Make voiceover is off", () => {
  assert.equal(voiceBlocked(null, "hi there", 1), "Loading…");
  assert.equal(voiceBlocked(S({ ready: false, reason: "No voice model on this computer yet" }), "hi there", 1), "No voice model on this computer yet");
  assert.equal(voiceBlocked(S(), " ", 1), "Write what should be said first");
  assert.equal(voiceBlocked(S({ used_seconds: 595 }), "a".repeat(150), 1), "Not enough AI voice minutes left this month");
  assert.equal(voiceBlocked(S(), "Welcome to the show", 1), "");
});

test("which files can be cleaned up", () => {
  assert.equal(canClean({ media_type: "audio", meta: { duration: 60 } }), true);
  assert.equal(canClean({ media_type: "video", meta: { has_audio: true, duration: 60 } }), true);
  assert.equal(canClean({ media_type: "video", meta: { has_audio: false } }), false);
  assert.equal(canClean({ media_type: "image" }), false);
  assert.equal(canClean({ media_type: "audio", meta: { duration: 121 * 60 } }), false);
  assert.equal(audioBusy([{ status: "running" } as never]), true);
});

test("waiting for a job", async () => {
  const seen = ["queued", "running", "ready"]; let n = 0;
  const done = await waitForJob(async () => ({ status: seen[n++], error: "", asset_id: "a1" }), { sleep: async () => {} });
  assert.deepEqual([done?.status, done?.asset_id, n], ["ready", "a1", 3]);
  const failed = await waitForJob(async () => ({ status: "failed", error: "No model" }), { sleep: async () => {} });
  assert.equal(failed?.error, "No model");
  assert.equal(await waitForJob(async () => ({ status: "running", error: "" }), { tries: 3, sleep: async () => {} }), null);
});

test("a selected title starts the script", () => {
  assert.equal(scriptFromClip({ text: { content: "Chapter one:\n  the  beginning" } }), "Chapter one: the beginning");
  assert.equal(scriptFromClip({}), "");
  assert.equal(scriptFromClip(null), "");
});

test("voices are grouped by accent in a familiar order", () => {
  const v = (id: string, accent?: string) => ({ id, label: id, accent });
  const g = A.accentGroups([v("a", "Indian"), v("b", "Korean speaker"), v("c", "American"), v("d", "Indian"), v("e", "Scottish"), v("f", "Arabic speaker"), v("g")]);
  assert.deepEqual(g.map(x => x.accent), ["American", "Scottish", "Indian", "Arabic speaker", "Korean speaker", "Other"]);
  assert.deepEqual(g.find(x => x.accent === "Indian")!.voices.map(x => x.id), ["a", "d"]);
});

test("voices for a use: only those that suit it, in the server's order; any use lists them all", () => {
  const v = (id: string, good_for?: string[]) => ({ id, label: id, good_for });
  const vs = [v("onyx", ["motivation", "story"]), v("heart", ["story", "ads"]), v("old"), v("fenrir", ["motivation"])];
  assert.deepEqual(A.voicesFor(vs, "motivation").map(x => x.id), ["onyx", "fenrir"]);
  assert.deepEqual(A.voicesFor(vs, "").map(x => x.id), ["onyx", "heart", "old", "fenrir"]);
  assert.deepEqual(A.voicesFor(vs, "calm"), []);
  assert.ok(A.VOICE_USES.every(u => u.speed >= 0.5 && u.speed <= 2));
});
