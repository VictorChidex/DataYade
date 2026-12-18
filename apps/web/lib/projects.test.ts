import test from "node:test";
import assert from "node:assert/strict";
import { filterSortProjects, isSortKey } from "./projects.ts";

const ps = [{ name: "Summer Vlog 10" }, { name: "podcast intro" }, { name: "Summer Vlog 2" }, { name: "Brand reel" }]; // newest first, as the server sends them
const names = (x: { name: string }[]) => x.map(p => p.name);

test("recent keeps the server order, oldest reverses it", () => {
  assert.deepEqual(names(filterSortProjects(ps, "", "recent")), names(ps));
  assert.deepEqual(names(filterSortProjects(ps, "", "oldest")), [...names(ps)].reverse());
});

test("name sorts ignore case and read numbers as numbers", () => {
  assert.deepEqual(names(filterSortProjects(ps, "", "name")), ["Brand reel", "podcast intro", "Summer Vlog 2", "Summer Vlog 10"]);
  assert.deepEqual(names(filterSortProjects(ps, "", "name-desc")), ["Summer Vlog 10", "Summer Vlog 2", "podcast intro", "Brand reel"]);
});

test("search is case-insensitive, needs every word, and combines with sorting", () => {
  assert.deepEqual(names(filterSortProjects(ps, "  vlog  ", "recent")), ["Summer Vlog 10", "Summer Vlog 2"]);
  assert.deepEqual(names(filterSortProjects(ps, "SUMMER 2", "recent")), ["Summer Vlog 2"]);
  assert.deepEqual(names(filterSortProjects(ps, "vlog", "name")), ["Summer Vlog 2", "Summer Vlog 10"]);
  assert.deepEqual(filterSortProjects(ps, "nothing like this", "recent"), []);
  assert.notEqual(filterSortProjects(ps, "", "recent"), ps, "never hands back the caller's own array to be mutated");
});

test("sort keys validate", () => { assert.ok(isSortKey("name")); assert.ok(!isSortKey("random")); });
