import { test } from "node:test";
import assert from "node:assert/strict";

test("reviewBadge", async () => {
  const { reviewBadge } = await import("./review.ts");
  assert.equal(reviewBadge({ revision: 3 }), null);
  assert.deepEqual(reviewBadge({ revision: 3, review_status: "review", review_revision: 3 }), { text: "In review", tone: "wait" });
  assert.equal(reviewBadge({ revision: 4, review_status: "review", review_revision: 3 })?.text, "In review (edited since)");
  assert.deepEqual(reviewBadge({ revision: 3, review_status: "approved", review_revision: 3 }), { text: "Approved ✓", tone: "ok" });
  assert.deepEqual(reviewBadge({ revision: 5, review_status: "approved", review_revision: 3 }), { text: "Edited since approval", tone: "stale" });
  assert.equal(reviewBadge({ revision: 3, review_status: "changes", review_revision: 3 })?.text, "Changes asked");
});

test("reviewActions by role and state", async () => {
  const { reviewActions, needsReview } = await import("./review.ts");
  const waiting = { revision: 2, review_status: "review", review_revision: 2 };
  assert.deepEqual(reviewActions({ revision: 1 }, "editor"), ["request"]);
  assert.deepEqual(reviewActions({ revision: 1 }, "viewer"), []);
  assert.deepEqual(reviewActions(waiting, "editor"), ["withdraw"]);
  assert.deepEqual(reviewActions(waiting, "admin"), ["approve", "changes", "withdraw"]);
  assert.deepEqual(reviewActions({ revision: 2, review_status: "approved", review_revision: 2 }, "owner"), []);
  assert.deepEqual(reviewActions({ revision: 3, review_status: "approved", review_revision: 2 }, "editor"), ["request"], "edited after approval: ask again");
  assert.deepEqual(reviewActions({ revision: 2, review_status: "changes", review_revision: 2 }, "editor"), ["request"]);
  assert.equal(needsReview([waiting, { revision: 1 }, waiting]), 2);
});

test("only a project approved as it is now passes an approval-only workspace", async () => {
  const { approvedNow } = await import("./review.ts");
  assert.equal(approvedNow({ revision: 3, review_status: "approved", review_revision: 3 }), true);
  assert.equal(approvedNow({ revision: 4, review_status: "approved", review_revision: 3 }), false, "edited since");
  assert.equal(approvedNow({ revision: 3, review_status: "review", review_revision: 3 }), false);
  assert.equal(approvedNow({ revision: 1 }), false);
});

test("review history lines", async () => {
  const { stepLine } = await import("./review.ts");
  assert.equal(stepLine({ step: "approve", by: "Sam", note: "ship it", revision: 4, at: "" }), "Sam approved revision 4: “ship it”");
  assert.equal(stepLine({ step: "request", by: "Ann", note: "", revision: 2, at: "" }), "Ann asked for a review of revision 2");
  assert.equal(stepLine({ step: "withdraw", by: "Ann", note: "", revision: null, at: "" }), "Ann withdrew the review of it");
});
