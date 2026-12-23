// Fonts for titles: the list comes from the server (GET /workspaces/{id}/fonts: the families installed where exports
// are made). Library families (keys "gf-…", see lib/fontLibrary.ts) are loaded from the API. The preview draws with the same family by name, falling back to a generic one where it isn't installed.

import { isLibrary, libraryCss } from "./fontLibrary.ts";

export type FontInfo = { key: string; name: string; category: string; css: string; bold: boolean; italic: boolean; bold_italic: boolean };
export type FontList = { categories: string[]; fonts: FontInfo[] };

/** What the default (no font chosen) is drawn in: the server's default is Arial on Windows. */
export const DEFAULT_FONT_CSS = "Arial, sans-serif";

/** The CSS font-family for a title's font key ("" or unknown: the default). */
export function fontCss(list: FontInfo[], key: string | undefined): string {
  if (isLibrary(key)) return libraryCss(key);
  return (key && list.find(f => f.key === key)?.css) || DEFAULT_FONT_CSS;
}

/** The families grouped by kind, in the server's order (kinds with nothing installed are left out). */
export function fontGroups(l: FontList): { category: string; fonts: FontInfo[] }[] {
  return l.categories.map(category => ({ category, fonts: l.fonts.filter(f => f.category === category) })).filter(g => g.fonts.length);
}

/** A short note when the family has no real bold or italic: the export then uses the nearest style it has, so it can
 *  look different from the browser's made-up bold or slant in the preview. */
export function styleNote(f: FontInfo | undefined, bold: boolean, italic: boolean): string {
  if (!f) return "";
  const has = bold && italic ? f.bold_italic : bold ? f.bold : italic ? f.italic : true;
  if (has) return "";
  return `${f.name} has no ${bold && italic ? "bold italic" : bold ? "bold" : "italic"} style: the export uses its nearest style`;
}
