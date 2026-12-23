// Loads font library families into the page (browser only): each file once, shared by every preview that needs it.
import { api, BASE } from "./api";
import { faceName, fileUrl, type LibFont, type LibStyle } from "./fontLibrary.ts";

const faces = new Map<string, Promise<boolean>>();
const families = new Map<string, Promise<LibFont | null>>();

/** Load one style file of a family under the family's page name; resolves false if it can't be loaded. */
export function loadStyle(id: string, s: Pick<LibStyle, "weight" | "style" | "filename">): Promise<boolean> {
  const key = `${id}/${s.filename}`;
  let p = faces.get(key);
  if (!p) {
    const face = new FontFace(faceName(id), `url(${fileUrl(BASE, `/api/v1/fontfiles/${id}/${encodeURIComponent(s.filename)}`)})`,
      { weight: String(s.weight), style: s.style === "italic" ? "italic" : "normal" });
    p = face.load().then(f => { document.fonts.add(f); return true; }, () => { faces.delete(key); return false; });
    faces.set(key, p);
  }
  return p;
}

/** The regular style (or the nearest there is), enough for a preview. */
export function loadRegular(f: Pick<LibFont, "id" | "styles">): Promise<boolean> {
  const s = [...f.styles].sort((a, b) => Number(a.style !== "normal") - Number(b.style !== "normal") || Math.abs(a.weight - 400) - Math.abs(b.weight - 400))[0];
  return s ? loadStyle(f.id, s) : Promise.resolve(false);
}

/** Every style, so bold and italic previews use the real ones. */
export const loadAll = (f: Pick<LibFont, "id" | "styles">) => Promise.all(f.styles.map(s => loadStyle(f.id, s))).then(r => r.every(Boolean));

/** One family's details (cached for the page's life). */
export function family(id: string): Promise<LibFont | null> {
  let p = families.get(id);
  if (!p) { p = api<LibFont>(`/fonts/library/${encodeURIComponent(id)}`).catch(() => { families.delete(id); return null; }); families.set(id, p); }
  return p;
}

/** Make sure a title's library font is drawn in the editor preview (all its styles: bold and italic come from them). */
export async function ensureFamily(id: string): Promise<LibFont | null> {
  const f = await family(id);
  if (f) await loadAll(f);
  return f;
}
