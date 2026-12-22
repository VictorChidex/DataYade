import { test } from "node:test";
import assert from "node:assert/strict";

test("qr helpers", async () => {
  const { qrOk, qrPath, qrFilename, QR_STREAM_URL } = await import("./qr.ts");
  assert.ok(qrOk("https://x.test/e/abc")); assert.ok(!qrOk("javascript:alert(1)")); assert.ok(!qrOk("https://a b")); assert.ok(!qrOk("https://x.test/" + "a".repeat(300)));
  assert.equal(qrPath("http://localhost:3000/e/a?x=1&y=2"), "/qr?d=http%3A%2F%2Flocalhost%3A3000%2Fe%2Fa%3Fx%3D1%26y%3D2&format=png");
  assert.equal(qrFilename("Launch night!"), "qr-launch-night.png"); assert.equal(qrFilename("", "svg"), "qr-code.svg");
  assert.ok(QR_STREAM_URL.test("/qr/" + "a".repeat(32) + ".png?d=https%3A%2F%2Fx.test%2Fe"));
  assert.ok(!QR_STREAM_URL.test("https://evil.test/x.png")); assert.ok(!QR_STREAM_URL.test("/qr/" + "a".repeat(32) + ".png?d=x\"onerror"));
});
