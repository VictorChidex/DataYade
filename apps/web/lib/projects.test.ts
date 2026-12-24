import test from "node:test";
import assert from "node:assert/strict";
import { ALL_FOLDERS, cleanFolder, filterSortProjects, folderLeaf, folderList, folderTrail, inFolder, isSortKey, loadFolder, NO_FOLDER, saveFolder, validFolder } from "./projects.ts";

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

test("project folders", () => {
  const ps = [{ name: "a", folder: "Clients" }, { name: "b" }, { name: "c", folder: "archive" }, { name: "d", folder: "Clients" }, { name: "e", folder: "" }];
  assert.deepEqual(folderList(ps), { folders: [{ name: "archive", count: 1 }, { name: "Clients", count: 2 }], loose: 2 });
  assert.deepEqual(inFolder(ps, "Clients").map(p => p.name), ["a", "d"]);
  assert.deepEqual(inFolder(ps, NO_FOLDER).map(p => p.name), ["b", "e"]);
  assert.equal(inFolder(ps, ALL_FOLDERS).length, 5);
  assert.equal(validFolder(ps, "Clients"), "Clients");
  assert.equal(validFolder(ps, "Gone"), ALL_FOLDERS, "a folder that emptied falls back to All");
  assert.equal(validFolder(ps, NO_FOLDER), NO_FOLDER);
  assert.equal(cleanFolder("  Client \t work "), "Client work");
  assert.equal(cleanFolder("x".repeat(90)).length, 80);
});

test("folders can hold folders", () => {
  const ps = [{ name: "a", folder: "Clients / Acme" }, { name: "b", folder: "Clients" }, { name: "c", folder: "Clients / Acme / Raw" }, { name: "d", folder: "Clients / Zed" },
    { name: "e", folder: "Clientsville" }, { name: "f" }];
  assert.deepEqual(folderList(ps), { folders: [{ name: "Clients", count: 4, sub: true }, { name: "Clientsville", count: 1 }], loose: 1 }, "the top level counts what's inside");
  assert.deepEqual(folderList(ps, "Clients").folders, [{ name: "Clients / Acme", count: 2, sub: true }, { name: "Clients / Zed", count: 1 }]);
  assert.deepEqual(folderList(ps, "Clients / Acme").folders, [{ name: "Clients / Acme / Raw", count: 1 }]);
  assert.deepEqual(inFolder(ps, "Clients").map(p => p.name), ["a", "b", "c", "d"], "a folder shows its subfolders' items too, not a look-alike name");
  assert.deepEqual(inFolder(ps, "Clients / Acme").map(p => p.name), ["a", "c"]);
  assert.equal(validFolder([{ folder: "Clients / Acme" }], "Clients"), "Clients", "a folder holding only a subfolder still exists");
  assert.equal(cleanFolder(" Clients//Acme /  Raw  "), "Clients / Acme / Raw");
  assert.equal(cleanFolder("a/b/c/d/e"), "a / b / c / d", "4 levels at most");
  assert.equal(cleanFolder(" / "), "");
  assert.deepEqual([folderLeaf("Clients / Acme"), folderLeaf("Solo")], ["Acme", "Solo"]);
  assert.deepEqual(folderTrail("A / B / C"), ["A", "A / B", "A / B / C"]);
});

test("the chosen folder is remembered per workspace", () => {
  const m = new Map<string, string>();
  const store = { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
  assert.equal(loadFolder(store, "w1"), ALL_FOLDERS);
  saveFolder(store, "w1", "Clients"); saveFolder(store, "w2", NO_FOLDER);
  assert.equal(loadFolder(store, "w1"), "Clients");
  assert.equal(loadFolder(store, "w2"), NO_FOLDER, "No folder is remembered too");
  saveFolder(store, "w1", ALL_FOLDERS);
  assert.equal(m.has("dy_folder:w1"), false, "All is the default and is not stored");
  m.set("dy_folder:w3", "x".repeat(81));
  assert.equal(loadFolder(store, "w3"), ALL_FOLDERS, "a damaged value is ignored");
  const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, removeItem: () => {} };
  assert.equal(loadFolder(broken, "w1"), ALL_FOLDERS); saveFolder(broken, "w1", "x");
});

test("media and projects remember their folders separately", () => {
  const m = new Map<string, string>();
  const store = { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
  saveFolder(store, "w1", "Clients"); saveFolder(store, "w1", "B-roll", "media");
  assert.equal(loadFolder(store, "w1"), "Clients");
  assert.equal(loadFolder(store, "w1", "media"), "B-roll");
  saveFolder(store, "w1", ALL_FOLDERS, "media");
  assert.equal(loadFolder(store, "w1", "media"), ALL_FOLDERS);
  assert.equal(loadFolder(store, "w1"), "Clients", "clearing one leaves the other");
});

test("templates are kept apart from projects", async () => {
  const { splitTemplates } = await import("./projects.ts");
  const all = [{ name: "B", is_template: false }, { name: "show 10", is_template: true }, { name: "C" }, { name: "Show 9", is_template: true }];
  const r = splitTemplates(all);
  assert.deepEqual(r.projects.map(p => p.name), ["B", "C"], "projects keep their order");
  assert.deepEqual(r.templates.map(p => p.name), ["Show 9", "show 10"], "templates by name, numbers in order");
});

test("project types: labels, filter, counts and default export", async () => {
  const { byType, typeCounts, typeLabel, defaultExport } = await import("./projects.ts");
  const ps = [{ name: "a", kind: "video" }, { name: "b", kind: "audio" }, { name: "c", kind: "video" }];
  assert.deepEqual(byType(ps, "audio").map(p => p.name), ["b"]);
  assert.deepEqual(byType(ps, "video").map(p => p.name), ["a", "c"]);
  assert.equal(byType(ps, "all").length, 3);
  assert.deepEqual(typeCounts(ps), { all: 3, audio: 1, video: 2 });
  assert.equal(typeLabel("audio"), "🎙️ Audio"); assert.equal(typeLabel("video"), "🎬 Video");
  assert.equal(defaultExport("audio"), "mp3"); assert.equal(defaultExport("video"), "mp4");
});
