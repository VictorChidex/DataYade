"use client";
import { ReactNode, useState } from "react";
import { ALL_FOLDERS, cleanFolder, folderLeaf, folderList, folderTrail, isUnder, NO_FOLDER } from "@/lib/projects";

/** A row of folder buttons (All, No folder, each top-level folder with its count) that filters a list, and under it a row of
 *  subfolders for each level of the chosen folder that has any; optionally renames (or moves, by changing the path) the chosen folder. */
export default function FolderChips({ items, value, onChange, onRename, onDropItem, dragType, small, label = "Folders", testId = "media-folders", renameHint, children }: {
  items: { folder?: string }[]; value: string; onChange: (folder: string) => void;
  onRename?: (from: string, to: string) => Promise<void>; small?: boolean; label?: string;
  /** With `dragType`: an item of that type dropped on a folder button (not "All") is filed there. */
  onDropItem?: (id: string, folder: string) => void; dragType?: string;
  testId?: string; /** shown next to the rename box */ renameHint?: string; /** after the top row's buttons (a tip or message) */ children?: ReactNode;
}) {
  const [edit, setEdit] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const fl = folderList(items);
  if (!fl.folders.length) return null;
  type Chip = { key: string; label: string; n: number; sub?: boolean };
  const chips: Chip[] = [{ key: ALL_FOLDERS, label: "All", n: items.length }, ...(fl.loose ? [{ key: NO_FOLDER, label: "No folder", n: fl.loose }] : []),
    ...fl.folders.map(f => ({ key: f.name, label: f.name, n: f.count, sub: f.sub }))];
  const named = value !== ALL_FOLDERS && value !== NO_FOLDER;
  // one more row per level of the chosen folder that holds subfolders: Clients → Acme, Zed → …
  const subRows = named ? folderTrail(value).map(parent => ({ parent, chips: folderList(items, parent).folders.map(f => ({ key: f.name, label: folderLeaf(f.name), n: f.count, sub: f.sub })) }))
    .filter(r => r.chips.length) : [];
  const chip = (f: Chip) => (
        <button key={f.key} aria-pressed={value === f.key} title={f.key !== ALL_FOLDERS && f.key !== NO_FOLDER ? f.key : undefined} onClick={() => { onChange(f.key); setEdit(null); }}
          onDragOver={e => { if (!onDropItem || !dragType || f.key === ALL_FOLDERS || !e.dataTransfer.types.includes(dragType)) return; e.preventDefault(); e.dataTransfer.dropEffect = "move"; setOver(f.key); }}
          onDragLeave={() => setOver(o => (o === f.key ? null : o))}
          onDrop={e => { if (!onDropItem || !dragType || f.key === ALL_FOLDERS) return; e.preventDefault(); setOver(null); const id = e.dataTransfer.getData(dragType); if (id) onDropItem(id, f.key); }}
          className={`rounded-full border ${small ? "px-1.5 py-0.5" : "px-2.5 py-1"} ${over === f.key ? "border-accent bg-accent/20 text-fg" : value === f.key ? "border-accent text-fg" : named && f.key !== ALL_FOLDERS && f.key !== NO_FOLDER && isUnder(value, f.key) ? "border-accent/50 text-fg" : "border-line text-mute hover:text-fg"}`}>
          {f.key !== ALL_FOLDERS && f.key !== NO_FOLDER ? "📁 " : ""}{f.label} <span className="opacity-60">{f.n}</span>{f.sub ? <span className="opacity-60"> ›</span> : null}</button>);
  return (
    <div className={`mb-2 ${small ? "text-[11px]" : "text-xs"}`} role="group" aria-label={label} data-testid={testId}>
    <div className="flex flex-wrap items-center gap-1">
      {chips.map(chip)}
      {onRename && named && (edit === null
        ? <button className="text-mute underline hover:text-fg" onClick={() => setEdit(value)}>Rename folder</button>
        : <form className="flex items-center gap-1" onSubmit={async e => { e.preventDefault(); await onRename(value, cleanFolder(edit)); setEdit(null); }}>
            <input aria-label="Folder name" title="Use / to put it inside another folder: Clients / Acme" autoFocus maxLength={80} value={edit} onChange={e => setEdit(e.target.value)} onKeyDown={e => { if (e.key === "Escape") setEdit(null); }}
              className="w-36 rounded border border-line bg-raised px-2 py-0.5" />
            <button className="rounded bg-accent px-2 py-0.5 font-medium text-black">Save</button>
            <button type="button" className="underline" onClick={() => setEdit(null)}>Cancel</button>
            {renameHint && <span className="text-mute">{renameHint}</span>}</form>)}
      {children}
    </div>
    {subRows.map(r => <div key={r.parent} className="mt-1 flex flex-wrap items-center gap-1 border-l border-line pl-2" role="group" aria-label={`Folders in ${r.parent}`} data-testid="subfolders">
      <span className="text-mute">In {folderLeaf(r.parent)}:</span>{r.chips.map(chip)}</div>)}
    </div>);
}
