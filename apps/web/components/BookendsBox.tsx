"use client";
// The workspace's intro and outro: pick them once, then add both to any project in one click (one undoable change).
import { useCallback, useEffect, useState } from "react";
import { api, Asset } from "@/lib/api";
import type { Bookend } from "@/lib/timeline";

type Info = Bookend & { filename: string };
type Saved = { intro: Info | null; outro: Info | null; max_seconds: number };

export default function BookendsBox({ ws, assets, canEdit, onAdd }: { ws: string; assets: Asset[]; canEdit: boolean; onAdd: (intro: Info | null, outro: Info | null) => void }) {
  const [b, setB] = useState<Saved | null>(null);
  const [edit, setEdit] = useState(false); const [err, setErr] = useState("");
  const load = useCallback(() => api<Saved>(`/workspaces/${ws}/bookends`).then(setB, e => setErr((e as Error).message)), [ws]);
  useEffect(() => { load(); }, [load]);
  if (!b) return null;
  const max = b.max_seconds;
  const usable = assets.filter(a => (a.media_type === "video" || a.media_type === "audio") && (a.meta?.duration ?? 0) > 0 && (a.meta?.duration ?? 0) <= max);
  const save = async (k: "intro" | "outro", id: string) => {
    try { setB(await api<Saved>(`/workspaces/${ws}/bookends`, { method: "PUT", body: JSON.stringify({ intro: b.intro?.id ?? null, outro: b.outro?.id ?? null, [k]: id || null }) })); setErr(""); }
    catch (e) { setErr((e as Error).message); }
  };
  const name = (x: Info | null) => x ? `${x.filename} (${x.duration.toFixed(1)} s)` : "none";
  return (
    <div className="mt-3 space-y-1.5 rounded border border-line p-2 text-xs" data-testid="bookends">
      <div className="flex items-center"><span className="uppercase tracking-wide text-mute">Intro & outro</span>
        {canEdit && <button className="ml-auto text-mute underline hover:text-fg" onClick={() => setEdit(!edit)}>{edit ? "Done" : "Choose"}</button>}</div>
      {edit ? (["intro", "outro"] as const).map(k =>
        <label key={k} className="block capitalize">{k}
          <select aria-label={`Workspace ${k}`} className="mt-0.5 w-full rounded border border-line bg-raised p-1" value={b[k]?.id ?? ""} onChange={e => save(k, e.target.value)}>
            <option value="">None</option>{usable.map(a => <option key={a.id} value={a.id}>{a.filename} ({(a.meta?.duration ?? 0).toFixed(1)} s)</option>)}</select></label>)
        : <p className="text-mute">Intro: {name(b.intro)} · Outro: {name(b.outro)}</p>}
      {edit && <p className="text-mute">Video or audio from this workspace's library, up to {max} s. Shared by every project here.</p>}
      <button className="w-full rounded border border-line py-1 hover:border-accent disabled:opacity-40" disabled={!b.intro && !b.outro}
        title="Puts the intro at 0:00 (everything else moves later) and the outro at the end. Undo takes both back." onClick={() => onAdd(b.intro, b.outro)}>Add intro & outro to this project</button>
      {err && <p role="alert" className="text-accent">{err}</p>}
    </div>
  );
}
