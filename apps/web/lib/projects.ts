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

/** The folder last chosen on the dashboard, remembered per workspace in this browser ("All" is the default and is not stored). */
type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
export type FolderList = "projects" | "media";
const folderKey = (ws: string, list: FolderList) => `${list === "media" ? "dy_mfolder" : "dy_folder"}:${ws}`;
export function loadFolder(store: Store, ws: string, list: FolderList = "projects"): string {
  try { const v = store.getItem(folderKey(ws, list)); return v !== null && v.length <= 80 ? v : ALL_FOLDERS; } catch { return ALL_FOLDERS; }
}
export function saveFolder(store: Store, ws: string, folder: string, list: FolderList = "projects"): void {
  try { if (folder === ALL_FOLDERS) store.removeItem(folderKey(ws, list)); else store.setItem(folderKey(ws, list), folder); } catch { /* storage full or blocked: not remembered */ }
}

/** The drag type a project card carries when it is dragged onto a folder button. */
export const PROJECT_DRAG = "application/x-dy-project";

/** Templates apart from projects: templates sorted by name, projects in the order given (the dashboard's folders, search
 * and sorting only see projects). */
export function splitTemplates<P extends { is_template?: boolean; name: string }>(all: P[]): { projects: P[]; templates: P[] } {
  const projects: P[] = [], templates: P[] = [];
  for (const p of all) (p.is_template ? templates : projects).push(p);
  templates.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }));
  return { projects, templates };
}

/** Project types: what a project is for. Audio projects export MP3 by default. */
export type ProjectType = "video" | "audio";
export const TYPE_LABELS: Record<ProjectType, string> = { video: "🎬 Video", audio: "🎙️ Audio" };
export const typeLabel = (kind: string) => TYPE_LABELS[kind as ProjectType] ?? kind;
export type TypeFilter = "all" | ProjectType;

/** Projects of one type ("all" keeps every one), plus the counts for the filter buttons. */
export function byType<P extends { kind: string }>(projects: P[], t: TypeFilter): P[] {
  return t === "all" ? projects : projects.filter(p => (p.kind === "audio" ? "audio" : "video") === t);
}
export function typeCounts(projects: { kind: string }[]): Record<TypeFilter, number> {
  const audio = projects.filter(p => p.kind === "audio").length;
  return { all: projects.length, audio, video: projects.length - audio };
}

/** The export format an editor should start with for a project of this type. */
export const defaultExport = (kind: string): "mp4" | "mp3" => kind === "audio" ? "mp3" : "mp4";
