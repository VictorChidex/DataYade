import { test } from "node:test";
import assert from "node:assert/strict";

test("postText and tagsFor", async () => {
  const { postText, tagsFor } = await import("./copyideas.ts");
  const c = { titles: ["3 Editing Tips", "Why save often?"], description: "Three tips that save hours.", hashtags: ["#editing", "#Captions"] };
  assert.deepEqual(tagsFor(c), ["#editing", "#captions"]);
  assert.deepEqual(tagsFor({ ...c, hashtags: ["#shorts"] }, true), ["#shorts"], "no duplicate #shorts");
  assert.equal(postText(c), "3 Editing Tips\n\nThree tips that save hours.\n\n#editing #captions");
  assert.equal(postText(c, "Why save often?", true), "Why save often?\n\nThree tips that save hours.\n\n#editing #captions #shorts");
  assert.equal(postText({ titles: [], description: "", hashtags: [] }), "");
});
