import test from "node:test";
import assert from "node:assert/strict";
import { exportNotice, isDesktop, notify } from "./native.ts";

test("on the web there is no desktop and notifying does nothing", async () => {
  assert.equal(isDesktop({}), false);
  assert.equal(await notify("Export finished", "", {}), false);
});

test("in the desktop app notify calls the native command", async () => {
  const calls: unknown[] = [];
  const win = { __TAURI_INTERNALS__: { invoke: async (cmd: string, args: unknown) => { calls.push([cmd, args]); } } };
  assert.equal(isDesktop(win), true);
  assert.equal(await notify("Export finished", "Promo is ready", win), true);
  assert.deepEqual(calls, [["notify", { title: "Export finished", body: "Promo is ready" }]]);
  const failing = { __TAURI_INTERNALS__: { invoke: async () => { throw new Error("denied"); } } };
  assert.equal(await notify("x", "", failing), false, "a refused command is reported, not thrown");
});

test("only an export that just ended gets a notice", () => {
  assert.deepEqual(exportNotice("running", "done", "Promo"), { title: "Export finished", body: "Promo is ready to download." });
  assert.deepEqual(exportNotice("queued", "failed", "", "FFmpeg failed"), { title: "Export failed", body: "Your project: FFmpeg failed" });
  assert.equal(exportNotice("running", "running", "Promo"), null);
  assert.equal(exportNotice(undefined, "done", "Promo"), null, "a finished job seen on page load is old news");
  assert.equal(exportNotice("done", "done", "Promo"), null);
  assert.equal(exportNotice("running", "cancelled", "Promo"), null, "the person cancelled it themselves");
});
