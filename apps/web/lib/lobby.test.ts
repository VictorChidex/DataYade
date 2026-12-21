import { test } from "node:test";
import assert from "node:assert/strict";
import { keyApi, waitingText, waitStep } from "./lobby.ts";

test("waitStep: keep waiting, get in, or stop with a reason", () => {
  assert.deepEqual(waitStep({ status: "waiting" }), { done: false, message: "Waiting for the host to let you in…" });
  const a = waitStep({ status: "admitted", token: "t", url: "ws://x" });
  assert.equal(a.done, true); assert.equal(a.join?.token, "t");
  assert.equal(waitStep({ status: "admitted" }).done, false, "admitted without a token is not usable yet");
  assert.match(waitStep({ status: "denied" }).message, /didn't let you in/);
  assert.match(waitStep({ status: "expired" }).message, /invite link again/);
});

test("waitingText", () => {
  assert.equal(waitingText([]), "Nobody is waiting.");
  assert.equal(waitingText(["Ada"]), "Ada is waiting");
  assert.equal(waitingText(["Ada", "Bo"]), "Ada and Bo are waiting");
  assert.equal(waitingText(["a", "b", "c"]), "3 people are waiting");
});

test("keyApi sends the co-host key and reports API errors", async () => {
  const seen: { url: string; key: string | null; ct: string | null }[] = [];
  const fake = (async (url: string, init: RequestInit) => {
    const h = new Headers(init.headers); seen.push({ url, key: h.get("X-Studio-Key"), ct: h.get("Content-Type") });
    if (url.endsWith("/bad")) return new Response(JSON.stringify({ detail: "Your co-host link was revoked" }), { status: 403 });
    if (url.endsWith("/none")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: 1 }), { status: 200 });
  }) as unknown as typeof fetch;
  const call = keyApi("http://api", "K", fake);
  assert.deepEqual(await call("/x", { method: "PUT", body: "{}" }), { ok: 1 });
  assert.deepEqual(seen[0], { url: "http://api/x", key: "K", ct: "application/json" });
  assert.equal(await call("/none", { method: "POST" }), undefined);
  await assert.rejects(call("/bad"), /revoked/);
});
