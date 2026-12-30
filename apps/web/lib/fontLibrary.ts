// The font library (Google Fonts' open-licence families, indexed by the API): the shapes the API returns, the query
// the Font Library screen sends, and how a library family is named and drawn in the browser.

export type LibStyle = { weight: number; style: string; filename: string };
export type LibFont = {
  id: string; name: string; designer: string; category: string; classes: string[]; subsets: string[];
  variable: boolean; styles: LibStyle[]; weights: number[]; italic: boolean;
  license: string; license_name: string; license_url: string; commercial: boolean; attribution: string; source_url: string;
  date_added: string; installed: boolean; favorite: boolean; uses: number; preview_file: string | null;
  license_note?: string; class_labels?: string[];
};
export type LibPage = { total: number; offset: number; fonts: LibFont[]; indexed?: number; indexing?: boolean; index_error?: string };

/** What the library says when a search finds nothing: "no match" only when the font list itself is there. */
export function emptyLibraryText(p: Pick<LibPage, "indexed" | "indexing" | "index_error">): string {
  if (p.indexed !== 0) return "No fonts match. Try fewer words or another class.";
  if (p.indexing) return "Downloading the font list (a minute or two, once). Come back shortly.";
  return `The font list isn't on this computer yet${p.index_error ? ` (the download failed: ${p.index_error})` : ""}. It downloads when DataYade starts with an internet connection.`;
}
export type LibClass = { key: string; label: string; group: string; group_label: string; kind: string; count: number };
export type Taxonomy = { groups: Record<string, string>; classes: LibClass[]; families: number };

export type LibFilters = {
  q: string; cls: string; category: string; sort: "popular" | "recent" | "alpha" | "added";
  commercial: boolean; variable: boolean; multilingual: boolean; favorites: boolean;
};
export const NO_FILTERS: LibFilters = { q: "", cls: "", category: "", sort: "popular", commercial: false, variable: false, multilingual: false, favorites: false };
export const PAGE = 48;

export const CATEGORIES: { key: string; label: string }[] = [
  { key: "", label: "Every kind" }, { key: "SERIF", label: "Serif" }, { key: "SANS_SERIF", label: "Sans serif" },
  { key: "DISPLAY", label: "Display" }, { key: "HANDWRITING", label: "Handwriting" }, { key: "MONOSPACE", label: "Monospace" },
];
export const SORTS: { key: LibFilters["sort"]; label: string }[] = [
  { key: "popular", label: "Most used" }, { key: "recent", label: "Recently used by me" }, { key: "alpha", label: "A to Z" }, { key: "added", label: "Newest" },
];
export const SAMPLES = ["The quick brown fox jumps over the lazy dog", "Welcome to the show", "ABCDEFGHIJKLM abcdefghijklm 0123456789", "Breaking news"];

/** The query string for GET /fonts/library: only what differs from the defaults, so the address stays short. */
export function libraryQuery(f: LibFilters, offset = 0, limit = PAGE): string {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q.trim().slice(0, 80));
  if (f.cls) p.set("cls", f.cls);
  if (f.category) p.set("category", f.category);
  if (f.sort !== "popular") p.set("sort", f.sort);
  for (const k of ["commercial", "variable", "multilingual", "favorites"] as const) if (f[k]) p.set(k, "true");
  if (offset) p.set("offset", String(offset));
  p.set("limit", String(limit));
  return p.toString();
}

/** True when a font key names a library family (the editor's own 27 system fonts have plain keys). */
export const isLibrary = (key: string | undefined): key is string => !!key && (key.startsWith("gf-") || key.startsWith("up-"));
/** A font this workspace uploaded (drawn like a library font, kept only in its workspace). */
export const isUpload = (key: string | undefined): boolean => !!key && key.startsWith("up-");

export const UPLOAD_TYPES = ".ttf,.otf,.woff";
/** Why this file can't be uploaded as a font, before sending it ("" when it can be). The server checks the contents. */
export function uploadProblem(name: string, size: number): string {
  const ext = name.toLowerCase().split(".").pop() ?? "";
  if (ext === "woff2") return "WOFF2 files can't be read here yet: convert the font to TTF or OTF and upload that";
  if (!["ttf", "otf", "woff"].includes(ext)) return "Choose a TTF, OTF or WOFF font file";
  if (size > 25 * 1024 * 1024) return "Font file is too large (25 MB at most)";
  if (size < 100) return "That file is too small to be a font";
  return "";
}

/** The name the browser knows a library family by: prefixed, so a family installed on this computer with the same
 *  name isn't used instead (the export always uses the library's file). */
export const faceName = (id: string) => `dy-${id}`;
export const libraryCss = (id: string) => `"${faceName(id)}", Arial, sans-serif`;

/** The address of a family's preview file: the API answers with a path under the API's own origin. */
export function fileUrl(apiBase: string, path: string): string {
  return new URL(apiBase).origin + path;
}

/** The classes in the taxonomy's groups (A–K), each group with its typeface classes then its effects, empty classes left out. */
export function classGroups(t: Taxonomy): { group: string; label: string; classes: LibClass[] }[] {
  return Object.entries(t.groups).map(([group, label]) => ({
    group, label,
    classes: t.classes.filter(c => c.group === group && c.count > 0).sort((a, b) => Number(a.kind === "effect") - Number(b.kind === "effect")),
  })).filter(g => g.classes.length);
}

/** The licence in one line: what it is and whether it can be used commercially. */
export function licenceLine(f: LibFont): string {
  if (f.license === "upload") return "Your upload · make sure its licence lets you use it in videos";
  return `${f.license_name}${f.commercial ? " · free for commercial use" : " · personal use only"}`;
}

/** "Regular, Bold, Italic" style summary; variable fonts say so (every weight in one file). */
export function stylesLine(f: LibFont): string {
  const w = f.weights.length;
  const base = f.variable ? "Variable font" : `${w} weight${w === 1 ? "" : "s"}`;
  return base + (f.italic ? " · italic" : "");
}

/** Compare list: up to 4 families, toggled; picking a 5th drops the oldest. */
export function toggleCompare(list: string[], id: string, max = 4): string[] {
  if (list.includes(id)) return list.filter(x => x !== id);
  return [...list, id].slice(-max);
}

/** The languages line: a few names and a count. */
export function languagesLine(subsets: string[], show = 4): string {
  const nice = subsets.filter(s => !s.endsWith("-ext")).map(s => s.replace(/-/g, " "));
  if (nice.length <= show) return nice.join(", ");
  return `${nice.slice(0, show).join(", ")} +${nice.length - show} more`;
}

/** A note when a library family has no real bold or italic for what's asked: the export then uses its nearest style.
 *  Variable fonts export at their default weight, so bold doesn't get heavier there. */
export function libStyleNote(f: Pick<LibFont, "name" | "styles" | "variable"> | null | undefined, bold: boolean, italic: boolean): string {
  if (!f) return "";
  if (bold && f.variable && !f.styles.some(s => s.weight >= 600 && s.weight !== 400)) return `${f.name} is a variable font: the export draws it at its regular weight`;
  const hasBold = f.styles.some(s => s.weight >= 600), hasItalic = f.styles.some(s => s.style === "italic");
  const missing = [bold && !hasBold && "bold", italic && !hasItalic && "italic"].filter(Boolean).join(" or ");
  return missing ? `${f.name} has no ${missing} style: the export uses its nearest style` : "";
}
