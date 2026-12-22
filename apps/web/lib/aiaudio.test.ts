import { test } from "node:test";
import assert from "node:assert/strict";
import { aboutText, audioBusy, canClean, estimateSeconds, voiceAllowance, voiceBlocked, type AiAudioStatus } from "./aiaudio.ts";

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
