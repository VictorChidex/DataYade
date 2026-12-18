"use client";
import { useState } from "react";
import { api, Asset } from "@/lib/api";
import { parseTagInput } from "@/lib/media";

/** Inline box to edit one file's tags (comma-separated). The server tidies and checks them. */
export function TagEditor({ ws, asset, small, onDone }: { ws: string; asset: Asset; small?: boolean; onDone: (saved: boolean) => void }) {
  const [text, setText] = useState((asset.tags ?? []).join(", "));
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const fs = small ? "text-[11px]" : "text-xs";
  return (
    <div className="mt-1">
      <form className="flex gap-1.5" onSubmit={async e => {
        e.preventDefault(); setErr(""); setBusy(true);
        try { await api(`/workspaces/${ws}/assets/${asset.id}/tags`, { method: "PUT", body: JSON.stringify({ tags: parseTagInput(text) }) }); onDone(true); }
        catch (x) { setErr(x instanceof Error ? x.message : "Could not save tags"); }
        finally { setBusy(false); }
      }}>
        <input autoFocus aria-label="Tags, separated by commas" value={text} onChange={e => setText(e.target.value)} onKeyDown={e => { e.stopPropagation(); if (e.key === "Escape") onDone(false); }}
          placeholder="b-roll, intro, logo" className={`min-w-0 flex-1 rounded-md border border-line bg-raised px-2 py-1 ${fs}`} />
        <button disabled={busy} className={`rounded-md bg-accent px-2 py-1 text-black ${fs}`}>Save</button>
        <button type="button" className={`rounded-md border border-line px-2 py-1 ${fs}`} onClick={() => onDone(false)}>Cancel</button>
      </form>
      {err && <p className={`mt-1 text-red-400 ${fs}`} role="alert">{err}</p>}
    </div>
  );
}

/** Rename (or merge) and remove tags across every file in the workspace. */
export function TagManager({ ws, tags, onChanged }: { ws: string; tags: [string, number][]; onChanged: () => void }) {
  const [edit, setEdit] = useState<{ old: string; text: string } | null>(null);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const send = async (old: string, next: string) => {
    setErr(""); setMsg("");
    try {
      const r = await api<{ files: number; tag: string | null }>(`/workspaces/${ws}/assets/tags/rename`, { method: "POST", body: JSON.stringify({ old, new: next }) });
      setMsg(r.tag ? `Renamed on ${r.files} file${r.files === 1 ? "" : "s"}.` : `Removed from ${r.files} file${r.files === 1 ? "" : "s"}.`);
      setEdit(null); onChanged();
    } catch (x) { setErr(x instanceof Error ? x.message : "Could not change the tag"); }
  };
  return (
    <div className="mb-2 rounded-md border border-line p-2 text-xs" data-testid="tag-manager">
      <p className="mb-1 text-mute">Rename a tag on every file (renaming to an existing tag merges them), or remove it from every file.</p>
      <ul className="space-y-1">
        {tags.map(([t, k]) => <li key={t} className="flex items-center gap-2">
          {edit?.old === t
            ? <form className="flex flex-1 gap-1.5" onSubmit={e => { e.preventDefault(); send(t, edit.text); }}>
                <input autoFocus aria-label={`New name for ${t}`} value={edit.text} onChange={e => setEdit({ old: t, text: e.target.value })} className="min-w-0 flex-1 rounded-md border border-line bg-raised px-2 py-0.5" />
                <button className="rounded-md bg-accent px-2 text-black">Rename</button>
                <button type="button" className="rounded-md border border-line px-2" onClick={() => setEdit(null)}>Cancel</button></form>
            : <><span className="flex-1">{t} <span className="text-mute">({k} file{k === 1 ? "" : "s"})</span></span>
                <button className="text-accent hover:underline" aria-label={`Rename tag ${t}`} onClick={() => setEdit({ old: t, text: t })}>Rename</button>
                <button className="text-mute hover:text-red-400" aria-label={`Remove tag ${t}`} onClick={() => { if (confirm(`Remove the tag "${t}" from ${k} file${k === 1 ? "" : "s"}? The files themselves stay.`)) send(t, ""); }}>Remove</button></>}
        </li>)}
      </ul>
      {msg && <p className="mt-1 text-mute" role="status">{msg}</p>}
      {err && <p className="mt-1 text-red-400" role="alert">{err}</p>}
    </div>
  );
}
