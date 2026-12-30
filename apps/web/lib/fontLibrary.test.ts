import { test } from "node:test";
import assert from "node:assert/strict";
import { classGroups, emptyLibraryText, libStyleNote, faceName, fileUrl, isLibrary, isUpload, uploadProblem, languagesLine, libraryCss, libraryQuery, licenceLine, NO_FILTERS, stylesLine, toggleCompare, type LibFont, type Taxonomy } from "./fontLibrary.ts";

test("query sends only what differs from the defaults", () => {
  assert.equal(libraryQuery(NO_FILTERS), "limit=48");
  assert.equal(libraryQuery({ ...NO_FILTERS, q: "  elegant script ", cls: "wedding", sort: "alpha", variable: true }, 96),
    "q=elegant+script&cls=wedding&sort=alpha&variable=true&offset=96&limit=48");
  assert.equal(libraryQuery({ ...NO_FILTERS, q: "x".repeat(200) }).length, "q=".length + 80 + "&limit=48".length);
});

test("library keys and names", () => {
  assert.ok(isLibrary("gf-lobster") && !isLibrary("georgia") && !isLibrary("") && !isLibrary(undefined));
  assert.ok(isLibrary("up-1234abcd-my-font") && isUpload("up-1234abcd-my-font") && !isUpload("gf-lobster"), "uploads draw like library fonts");
  assert.equal(uploadProblem("Brand.ttf", 50_000), "");
  assert.equal(uploadProblem("brand.WOFF", 50_000), "");
  assert.match(uploadProblem("brand.woff2", 50_000), /WOFF2/);
  assert.match(uploadProblem("brand.png", 50_000), /TTF, OTF or WOFF/);
  assert.match(uploadProblem("huge.otf", 26 * 1024 * 1024), /too large/);
  assert.match(uploadProblem("tiny.ttf", 10), /too small/);
  assert.match(licenceLine(font({ license: "upload" })), /Your upload/);
  assert.equal(faceName("gf-lobster"), "dy-gf-lobster");
  assert.equal(libraryCss("gf-lobster"), '"dy-gf-lobster", Arial, sans-serif');
  assert.equal(fileUrl("http://localhost:8000/api/v1", "/api/v1/fontfiles/gf-x/X.ttf"), "http://localhost:8000/api/v1/fontfiles/gf-x/X.ttf");
  assert.equal(fileUrl("https://api.example.com/api/v1", "/api/v1/fontfiles/a/b.ttf"), "https://api.example.com/api/v1/fontfiles/a/b.ttf");
});

test("classes grouped, typefaces before effects, empty ones left out", () => {
  const t: Taxonomy = { families: 3, groups: { A: "Traditional", I: "Effects", K: "Languages" }, classes: [
    { key: "neon", label: "Neon", group: "I", group_label: "Effects", kind: "effect", count: 1 },
    { key: "3d", label: "3D", group: "I", group_label: "Effects", kind: "typeface", count: 2 },
    { key: "serif", label: "Serif", group: "A", group_label: "Traditional", kind: "typeface", count: 5 },
    { key: "slab", label: "Slab", group: "A", group_label: "Traditional", kind: "typeface", count: 0 },
    { key: "thai", label: "Thai", group: "K", group_label: "Languages", kind: "typeface", count: 0 },
  ] };
  const g = classGroups(t);
  assert.deepEqual(g.map(x => x.group), ["A", "I"]);
  assert.deepEqual(g[0].classes.map(c => c.key), ["serif"]);
  assert.deepEqual(g[1].classes.map(c => c.key), ["3d", "neon"]);
});

const font = (o: Partial<LibFont>): LibFont => ({ id: "gf-x", name: "X", designer: "", category: "SERIF", classes: [], subsets: [], variable: false, styles: [],
  weights: [400], italic: false, license: "OFL", license_name: "SIL Open Font License 1.1", license_url: "", commercial: true, attribution: "",
  source_url: "", date_added: "", installed: false, favorite: false, uses: 0, preview_file: null, ...o });

test("licence, styles and languages lines", () => {
  assert.equal(licenceLine(font({})), "SIL Open Font License 1.1 · free for commercial use");
  assert.equal(licenceLine(font({ commercial: false })), "SIL Open Font License 1.1 · personal use only");
  assert.equal(stylesLine(font({ weights: [400] })), "1 weight");
  assert.equal(stylesLine(font({ weights: [300, 400, 700], italic: true })), "3 weights · italic");
  assert.equal(stylesLine(font({ variable: true, weights: [100, 900] })), "Variable font");
  assert.equal(languagesLine(["latin", "latin-ext", "cyrillic"]), "latin, cyrillic");
  assert.equal(languagesLine(["latin", "greek", "cyrillic", "arabic", "hebrew", "thai"]), "latin, greek, cyrillic, arabic +2 more");
});

test("compare keeps up to four, toggling", () => {
  assert.deepEqual(toggleCompare([], "a"), ["a"]);
  assert.deepEqual(toggleCompare(["a", "b"], "a"), ["b"]);
  assert.deepEqual(toggleCompare(["a", "b", "c", "d"], "e"), ["b", "c", "d", "e"]);
});

test("style notes for library families", () => {
  const st = (weight: number, style = "normal") => ({ weight, style, filename: `${weight}${style}.ttf` });
  assert.equal(libStyleNote({ name: "Lobster", styles: [st(400)], variable: false }, false, false), "");
  assert.equal(libStyleNote({ name: "Lobster", styles: [st(400)], variable: false }, true, true), "Lobster has no bold or italic style: the export uses its nearest style");
  assert.equal(libStyleNote({ name: "Lora", styles: [st(400), st(700), st(400, "italic")], variable: false }, true, true), "");
  assert.equal(libStyleNote({ name: "Roboto", styles: [st(400), st(400, "italic")], variable: true }, true, false), "Roboto is a variable font: the export draws it at its regular weight");
  assert.equal(libStyleNote(null, true, true), "");
});

test("an empty search says no match only when the font list is there", () => {
  assert.match(emptyLibraryText({ indexed: 1500, indexing: false, index_error: "" }), /No fonts match/);
  assert.match(emptyLibraryText({}), /No fonts match/);                       // an older server that doesn't say
  assert.match(emptyLibraryText({ indexed: 0, indexing: true }), /Downloading the font list/);
  assert.match(emptyLibraryText({ indexed: 0, indexing: false, index_error: "" }), /isn't on this computer yet\. It downloads/);
  assert.match(emptyLibraryText({ indexed: 0, indexing: false, index_error: "timed out" }), /download failed: timed out/);
});
