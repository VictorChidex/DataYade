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
/** Folders can hold folders: "Clients / Acme" is Acme inside Clients (up to 4 levels, as the server keeps them). */
export const FOLDER_SEP = " / ";
export const cleanFolder = (v: string) =>
  v.split("/").map(p => p.split(/\s+/).filter(Boolean).join(" ")).filter(Boolean).slice(0, 4).join(FOLDER_SEP).slice(0, 80).replace(/^[ /]+|[ /]+$/g, "");

/** Whether something filed in `folder` is in `under` or one of its subfolders. */
export const isUnder = (folder: string, under: string) => folder === under || folder.startsWith(under + FOLDER_SEP);
/** The folder's own name, without the folders it is in. */
export const folderLeaf = (folder: string) => folder.split(FOLDER_SEP).pop() ?? folder;
/** The folder and the folders it is in, outermost first: "A / B" gives ["A", "A / B"]. */
export const folderTrail = (folder: string) => folder.split(FOLDER_SEP).map((_, i, a) => a.slice(0, i + 1).join(FOLDER_SEP));

/** The folders (A–Z) directly inside `parent` (the top level by default), each with how many projects it and its
 *  subfolders hold and whether it has subfolders, plus how many are in no folder. */
export function folderList<P extends { folder?: string }>(projects: P[], parent = ""): { folders: { name: string; count: number; sub?: boolean }[]; loose: number } {
  const m = new Map<string, { count: number; sub: boolean }>(); let loose = 0;
  for (const p of projects) {
    const f = p.folder || "";
    if (!f) { loose++; continue; }
    if (parent && !f.startsWith(parent + FOLDER_SEP)) continue;
    const rest = parent ? f.slice(parent.length + FOLDER_SEP.length) : f, cut = rest.indexOf(FOLDER_SEP);
    const name = (parent ? parent + FOLDER_SEP : "") + (cut < 0 ? rest : rest.slice(0, cut));
    const e = m.get(name) ?? { count: 0, sub: false };
    m.set(name, { count: e.count + 1, sub: e.sub || cut >= 0 });
  }
  const folders = [...m].map(([name, e]) => ({ name, count: e.count, ...(e.sub ? { sub: true } : {}) }))
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }));
  return { folders, loose };
}

/** The projects in a folder, its subfolders included. */
export const inFolder = <P extends { folder?: string }>(projects: P[], folder: string): P[] =>
  folder === ALL_FOLDERS ? projects : folder === NO_FOLDER ? projects.filter(p => !p.folder) : projects.filter(p => isUnder(p.folder || "", folder));

/** A folder filter that still makes sense once projects have moved (a folder that emptied falls back to All). */
export const validFolder = <P extends { folder?: string }>(projects: P[], folder: string): string =>
  folder === ALL_FOLDERS || folder === NO_FOLDER || projects.some(p => isUnder(p.folder || "", folder)) ? folder : ALL_FOLDERS;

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
