import { test } from "node:test";
import assert from "node:assert/strict";
import { allowanceText, blockedWhy, busy, jobState, type ImageJob, type ImageStatus } from "./images.ts";

const S = (o: Partial<ImageStatus> = {}): ImageStatus => ({ ready: true, reason: "", licence: "x", used: 1, limit: 5, jobs: [], ...o });
const J = (o: Partial<ImageJob> = {}): ImageJob => ({ id: "j", prompt: "p", negative: "", width: 512, height: 512, steps: 25, seed: 1,
  status: "ready", error: "", asset_id: "a", seconds: 7.4, created_at: "2026-01-01T00:00:00Z", ...o });

test("allowance wording", () => {
  assert.equal(allowanceText(1, 5), "1 of 5 pictures used this month");
  assert.equal(allowanceText(0, 1), "0 of 1 picture used this month");
  assert.equal(allowanceText(5, 5), "No pictures left this month (5 of 5 used)");
  assert.equal(allowanceText(0, 0), "Your plan doesn't include AI pictures");
});

test("why the Make button is off", () => {
  assert.equal(blockedWhy(null, "a fox"), "Loading…");
  assert.equal(blockedWhy(S({ ready: false, reason: "No image model on this computer yet" }), "a fox"), "No image model on this computer yet");
  assert.equal(blockedWhy(S({ used: 5 }), "a fox"), "No pictures left this month (5 of 5 used)");
  assert.equal(blockedWhy(S(), "  a "), "Describe the picture first");
  assert.equal(blockedWhy(S(), "a fox"), "");
});

test("job states", () => {
  assert.equal(busy([J(), J({ status: "running" })]), true);
  assert.equal(busy([J(), J({ status: "failed" })]), false);
  assert.equal(jobState(J()), "Made in 7 s");
  assert.equal(jobState(J({ status: "queued" })), "Waiting…");
  assert.equal(jobState(J({ status: "failed", error: "Blocked" })), "Blocked");
});
