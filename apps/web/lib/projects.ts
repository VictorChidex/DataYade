export type SortKey = "recent" | "oldest" | "name" | "name-desc";
export const SORT_LABELS: Record<SortKey, string> = { recent: "Recently edited", oldest: "Least recently edited", name: "Name A–Z", "name-desc": "Name Z–A" };
export const isSortKey = (v: string): v is SortKey => v in SORT_LABELS;

/**
 * Filter and order the dashboard's projects. The server already sends them most-recently-edited first, so "recent" keeps that order
 * and "oldest" reverses it. Search is case-insensitive and every word typed must appear in the name.
 */
export function filterSortProjects<P extends { name: string }>(projects: P[], query: string, sort: SortKey): P[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hit = projects.filter(p => { const n = p.name.toLowerCase(); return words.every(w => n.includes(w)); });
  const byName = (a: P, b: P) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });
  if (sort === "oldest") return [...hit].reverse();
  if (sort === "name") return [...hit].sort(byName);
  if (sort === "name-desc") return [...hit].sort((a, b) => byName(b, a));
  return hit;
}

/** Folder filter: every project, those in no folder, or one folder by name. */
export const ALL_FOLDERS = "\u0000all", NO_FOLDER = "";
export const cleanFolder = (v: string) => v.split(/\s+/).filter(Boolean).join(" ").slice(0, 80);

/** The workspace's folders (A–Z) with how many projects each holds, plus how many are in no folder. */
export function folderList<P extends { folder?: string }>(projects: P[]): { folders: { name: string; count: number }[]; loose: number } {
  const m = new Map<string, number>(); let loose = 0;
  for (const p of projects) { const f = p.folder || ""; if (f) m.set(f, (m.get(f) ?? 0) + 1); else loose++; }
  const folders = [...m].map(([name, count]) => ({ name, count })).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }));
  return { folders, loose };
}

export const inFolder = <P extends { folder?: string }>(projects: P[], folder: string): P[] =>
  folder === ALL_FOLDERS ? projects : projects.filter(p => (p.folder || "") === folder);

/** A folder filter that still makes sense once projects have moved (a folder that emptied falls back to All). */
export const validFolder = <P extends { folder?: string }>(projects: P[], folder: string): string =>
  folder === ALL_FOLDERS || folder === NO_FOLDER || projects.some(p => p.folder === folder) ? folder : ALL_FOLDERS;
