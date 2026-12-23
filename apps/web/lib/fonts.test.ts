import { test } from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_FONT_CSS, fontCss, fontGroups, styleNote, type FontInfo } from "./fonts.ts";

const f = (key: string, name: string, category: string, styles = true): FontInfo =>
  ({ key, name, category, css: `"${name}", serif`, bold: styles, italic: styles, bold_italic: styles });
const list = [f("times", "Times New Roman", "Classic serif"), f("georgia", "Georgia", "Classic serif"), f("impact", "Impact", "Bold display", false)];

test("css for a font key", () => {
  assert.equal(fontCss(list, "georgia"), '"Georgia", serif');
  assert.equal(fontCss(list, ""), DEFAULT_FONT_CSS);
  assert.equal(fontCss(list, "gone"), DEFAULT_FONT_CSS);
  assert.equal(fontCss([], undefined), DEFAULT_FONT_CSS);
  assert.equal(fontCss(list, "gf-lobster"), '"dy-gf-lobster", Arial, sans-serif');   // a library family, loaded from the API
});

test("grouped by kind, empty kinds left out", () => {
  const g = fontGroups({ categories: ["Classic serif", "Modern sans", "Bold display"], fonts: list });
  assert.deepEqual(g.map(x => [x.category, x.fonts.map(y => y.key)]), [["Classic serif", ["times", "georgia"]], ["Bold display", ["impact"]]]);
});

test("a style the family lacks is pointed out", () => {
  assert.equal(styleNote(list[0], true, true), "");
  assert.equal(styleNote(list[2], false, false), "");
  assert.equal(styleNote(list[2], true, false), "Impact has no bold style: the export uses its nearest style");
  assert.equal(styleNote(list[2], true, true), "Impact has no bold italic style: the export uses its nearest style");
  assert.equal(styleNote(undefined, true, false), "");
});
