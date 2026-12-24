import { test } from "node:test";
import assert from "node:assert/strict";
import { linkParts, shortLink } from "./linkify.ts";

test("web addresses in a message become links; the rest stays text, and nothing is lost", () => {
  const msg = "Slides at https://example.com/deck?id=4 (see www.datayade.test/help). Thanks!";
  const p = linkParts(msg);
  assert.equal(p.map(x => x.text).join(""), msg);
  assert.deepEqual(p.filter(x => x.href).map(x => [x.text, x.href]),
    [["https://example.com/deck?id=4", "https://example.com/deck?id=4"], ["www.datayade.test/help", "https://www.datayade.test/help"]]);
});

test("a bracket that belongs to the address stays, one that closes the sentence doesn't", () => {
  assert.equal(linkParts("see https://en.wikipedia.org/wiki/Foo_(bar) now").find(x => x.href)!.text, "https://en.wikipedia.org/wiki/Foo_(bar)");
  assert.equal(linkParts("(at https://example.com/x)").find(x => x.href)!.text, "https://example.com/x");
});

test("only http and https become links", () => {
  for (const m of ["javascript:alert(1)", "data:text/html,hi", "ftp://example.com/a", "just text", "http://localhost", ""]) {
    assert.ok(linkParts(m).every(x => !x.href), m);
    assert.equal(linkParts(m).map(x => x.text).join(""), m);
  }
  assert.equal(linkParts("HTTPS://Example.com").find(x => x.href)!.href, "HTTPS://Example.com");
});

test("long addresses are shortened for display", () => {
  assert.equal(shortLink("x".repeat(80)).length, 60);
  assert.equal(shortLink("short"), "short");
});
