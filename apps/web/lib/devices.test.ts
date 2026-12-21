import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_PREFS, canPickSpeaker, level, loadPrefs, micOptions, present, savePrefs } from "./devices.ts";

function mem() { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; }

test("settings are remembered and bad values fall back to defaults", () => {
  const s = mem();
  assert.deepEqual(loadPrefs(s), DEFAULT_PREFS);
  savePrefs({ ...DEFAULT_PREFS, micId: "m1", noiseSuppression: false, mirror: false }, s);
  assert.deepEqual(loadPrefs(s), { ...DEFAULT_PREFS, micId: "m1", noiseSuppression: false, mirror: false });
  s.setItem("dy.studio.devices", JSON.stringify({ micId: 5, mirror: "no", speakerId: "sp" }));
  assert.deepEqual(loadPrefs(s), { ...DEFAULT_PREFS, speakerId: "sp" });
  s.setItem("dy.studio.devices", "{not json");
  assert.deepEqual(loadPrefs(s), DEFAULT_PREFS);
  assert.deepEqual(loadPrefs(null), DEFAULT_PREFS);
});

test("microphone options carry the device and the processing switches", () => {
  assert.deepEqual(micOptions({ ...DEFAULT_PREFS, micId: "m1", echoCancellation: false }),
    { deviceId: "m1", noiseSuppression: true, echoCancellation: false, autoGainControl: true });
  assert.equal("deviceId" in micOptions({ ...DEFAULT_PREFS, micId: "off" }), false);
  assert.equal("deviceId" in micOptions(DEFAULT_PREFS), false);
});

test("a device that was unplugged falls back to the default", () => {
  const list = [{ deviceId: "a" }];
  assert.equal(present("a", list), "a");
  assert.equal(present("gone", list), "");
  assert.equal(present("off", list, ["off"]), "off");
  assert.equal(present("", list), "");
});

test("level: silence is 0, loud is capped at 1", () => {
  assert.equal(level(new Uint8Array(64).fill(128)), 0);
  assert.equal(level([]), 0);
  const quiet = level(Uint8Array.from({ length: 64 }, (_, i) => (i % 2 ? 136 : 120)));
  assert.ok(quiet > 0.2 && quiet < 0.3, String(quiet));
  assert.equal(level(Uint8Array.from({ length: 64 }, (_, i) => (i % 2 ? 255 : 0))), 1);
});

test("speaker choice depends on setSinkId", () => {
  assert.equal(canPickSpeaker({ setSinkId() {} }), true);
  assert.equal(canPickSpeaker({}), false);
  assert.equal(canPickSpeaker(undefined), false);
});
