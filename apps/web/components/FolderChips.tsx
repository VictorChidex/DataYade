"use client";
import { useState } from "react";
import { ALL_FOLDERS, cleanFolder, folderList, NO_FOLDER } from "@/lib/projects";

/** A row of folder buttons (All, No folder, each folder with its count) that filters a list; optionally renames the chosen folder. */
export default function FolderChips({ items, value, onChange, onRename, small, label = "Folders" }: {
  items: { folder?: string }[]; value: string; onChange: (folder: string) => void;
  onRename?: (from: string, to: string) => Promise<void>; small?: boolean; label?: string;
}) {
  const [edit, setEdit] = useState<string | null>(null);
  const fl = folderList(items);
  if (!fl.folders.length) return null;
  const chips = [{ key: ALL_FOLDERS, label: "All", n: items.length }, ...(fl.loose ? [{ key: NO_FOLDER, label: "No folder", n: fl.loose }] : []),
    ...fl.folders.map(f => ({ key: f.name, label: f.name, n: f.count }))];
  const named = value !== ALL_FOLDERS && value !== NO_FOLDER;
  return (
    <div className={`mb-2 flex flex-wrap items-center gap-1 ${small ? "text-[11px]" : "text-xs"}`} role="group" aria-label={label} data-testid="media-folders">
      {chips.map(f => (
        <button key={f.key} aria-pressed={value === f.key} onClick={() => { onChange(f.key); setEdit(null); }}
          className={`rounded-full border ${small ? "px-1.5 py-0.5" : "px-2.5 py-1"} ${value === f.key ? "border-accent text-fg" : "border-line text-mute hover:text-fg"}`}>
          {f.key !== ALL_FOLDERS && f.key !== NO_FOLDER ? "📁 " : ""}{f.label} <span className="opacity-60">{f.n}</span></button>))}
      {onRename && named && (edit === null
        ? <button className="text-mute underline hover:text-fg" onClick={() => setEdit(value)}>Rename folder</button>
        : <form className="flex items-center gap-1" onSubmit={async e => { e.preventDefault(); await onRename(value, cleanFolder(edit)); setEdit(null); }}>
            <input aria-label="Folder name" autoFocus maxLength={80} value={edit} onChange={e => setEdit(e.target.value)} onKeyDown={e => { if (e.key === "Escape") setEdit(null); }}
              className="w-36 rounded border border-line bg-raised px-2 py-0.5" />
            <button className="rounded bg-accent px-2 py-0.5 font-medium text-black">Save</button>
            <button type="button" className="underline" onClick={() => setEdit(null)}>Cancel</button></form>)}
    </div>);
}
