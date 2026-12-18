import test from "node:test";
import assert from "node:assert/strict";
import { SHORTCUT_GROUPS } from "./shortcuts.ts";

test("every shortcut has keys and a description, and no key combination is listed twice", () => {
  const seen = new Set<string>();
  for (const g of SHORTCUT_GROUPS) {
    assert.ok(g.title && g.items.length, `group ${g.title} is not empty`);
    for (const s of g.items) {
      assert.ok(s.keys.trim() && s.does.trim(), `${g.title}: entry is complete`);
      assert.ok(!seen.has(s.keys), `${s.keys} is listed twice`);
      seen.add(s.keys);
    }
  }
  assert.ok(seen.has("?") && seen.has("Space"), "the help key and play are documented");
});
