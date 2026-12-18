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
