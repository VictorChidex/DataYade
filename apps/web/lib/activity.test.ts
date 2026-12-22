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
