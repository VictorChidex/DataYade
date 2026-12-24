import { test } from "node:test";
import assert from "node:assert/strict";

const item = (action: string, detail: Record<string, unknown> = {}, actor: { name: string; email: string } | null = { name: "Ada", email: "a@x" }) =>
  ({ id: "1", action, at: "2026-12-22T10:00:00+00:00", actor, detail });

test("activityText says what happened in plain words", async () => {
  const { activityText } = await import("./activity.ts");
  assert.equal(activityText(item("project.trashed", { name: "Launch" })), "moved project “Launch” to the trash");
  assert.equal(activityText(item("project.trash_emptied", { count: 1 })), "emptied the trash (1 project)");
  assert.equal(activityText(item("project.trash_emptied", { count: 3 })), "emptied the trash (3 projects)");
  assert.equal(activityText(item("workspace.role_changed", { from: "viewer", to: "editor", member: { name: "Mia", email: "m@x" } })), "changed Mia's role from viewer to editor");
  assert.equal(activityText(item("studio.invite_created", { studio: "Main", cohost: true })), "made a co-host link in studio “Main”");
  assert.equal(activityText(item("studio.host_join", { studio: "Main" })), "opened studio “Main”");
  assert.equal(activityText(item("broadcast.start")), "went live");
  assert.equal(activityText(item("something.new")), "something.new");
});

test("activityWho names the person, or the platform for automatic actions", async () => {
  const { activityWho } = await import("./activity.ts");
  assert.equal(activityWho(item("project.created")), "Ada");
  assert.equal(activityWho(item("recording.expired", {}, null)), "DataYade");
  assert.equal(activityWho(item("studio.guest_join", {}, null)), "");
});

test("the history can be narrowed by kind and person, and searched by words", async () => {
  const A = await import("./activity.ts");
  assert.equal(A.activityPath("w1", {}), "/workspaces/w1/activity");
  assert.equal(A.activityPath("w1", { kind: "projects", actor: "u2", before: "2026-12-22T10:00:00+00:00" }),
    "/workspaces/w1/activity?kind=projects&actor=u2&before=2026-12-22T10%3A00%3A00%2B00%3A00");
  const a = { ...item("project.created", { name: "Launch video" }), actor: { id: "u1", name: "Ada", email: "ada@x" } };
  const b = { ...item("asset.deleted", { name: "intro.mp4" }), actor: { id: "u2", name: "Ben", email: "ben@x" } };
  assert.ok(A.activityMatches(a, "launch ADA") && !A.activityMatches(a, "launch ben"), "every word, case ignored");
  assert.ok(A.activityMatches(b, "ben@x intro") && A.activityMatches(b, "  "));
  assert.deepEqual(A.activityPeople([b, a, b, item("recording.expired", {}, null)]), [["u1", "Ada"], ["u2", "Ben"]]);
  assert.deepEqual(A.ACTIVITY_KINDS.map(k => k[0]), ["", "projects", "files", "members", "studios", "live", "brand"]);
});

test("AI, studio template and recording pause entries read as plain words", async () => {
  const { activityText } = await import("./activity.ts");
  assert.equal(activityText(item("ai.voice")), "made an AI voiceover");
  assert.equal(activityText(item("image.generate")), "made an AI picture");
  assert.equal(activityText(item("recording.pause", { studio: "Booth" })), "paused the recording in studio “Booth”");
  assert.equal(activityText(item("studio_template.saved", { name: "Talk show" })), "saved the studio template “Talk show”");
  assert.equal(activityText(item("workspace.bookends")), "changed the workspace intro and outro");
});

test("renames and uploads read as plain words", async () => {
  const { activityText } = await import("./activity.ts");
  assert.equal(activityText(item("project.renamed", { from: "Draft", to: "Launch video" })), "renamed project “Draft” to “Launch video”");
  assert.equal(activityText(item("asset.uploaded", { name: "intro.mp4" })), "uploaded the file “intro.mp4”");
});
