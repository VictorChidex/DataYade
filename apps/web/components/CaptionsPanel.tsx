"use client";
import { useCallback, useEffect, useState } from "react";
import { api, Asset, download } from "@/lib/api";
import { captionsForClip, CaptionClip, Seg } from "@/lib/captions";
import type { Clip } from "@/lib/timeline";

type Tr = { status: "queued" | "running" | "ready" | "failed"; progress: number; segments: (Seg & { id: number })[]; error: string; edited: boolean; language: string };

export default function CaptionsPanel({ ws, asset, clip, btn, onAdd }: { ws: string; asset: Asset; clip: Clip; btn: string; onAdd: (caps: CaptionClip[]) => number }) {
  const url = `/workspaces/${ws}/assets/${asset.id}/transcript`;
  const [tr, setTr] = useState<Tr | null>(null);
  const [draft, setDraft] = useState<Seg[] | null>(null);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const [open, setOpen] = useState(false);

  const load = useCallback(async () => {
    try { const t = await api<Tr>(url); setTr(t); setDraft(d => (d && t.status === "ready" ? d : t.status === "ready" ? t.segments : null)); }
    catch { setTr(null); setDraft(null); }
  }, [url]);
  useEffect(() => { setTr(null); setDraft(null); setMsg(""); setErr(""); load(); }, [load]);
  const running = tr?.status === "queued" || tr?.status === "running";
  useEffect(() => { if (!running) return; const t = setInterval(load, 1500); return () => clearInterval(t); }, [running, load]);

  const run = async (fn: () => Promise<void>) => { setBusy(true); setErr(""); setMsg(""); try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  const dirty = !!(tr && draft && JSON.stringify(draft.map(s => [s.start, s.end, s.text])) !== JSON.stringify(tr.segments.map(s => [s.start, s.end, s.text])));
  const save = async () => { const t = await api<Tr>(url, { method: "PUT", body: JSON.stringify({ segments: draft }) }); setTr(t); setDraft(t.segments); return t; };

  return (
    <section aria-label="Captions" className="space-y-2 border-t border-line pt-3" data-testid="captions" data-status={tr?.status ?? "none"}>
      <div className="uppercase tracking-wide text-mute">Captions</div>
      {!tr || tr.status === "failed" ? <>
        {tr?.status === "failed" && <p role="alert" className="text-accent">Transcription failed: {tr.error}</p>}
        <button className={btn + " w-full"} disabled={busy} onClick={() => run(async () => { await api(url, { method: "POST" }); await load(); })}>Transcribe speech</button>
        <p className="text-mute">Runs on this computer; the audio never leaves it.</p>
      </> : running ? <>
        <div className="h-2 overflow-hidden rounded bg-raised"><div className="h-full bg-accent" style={{ width: `${Math.round((tr.progress || 0) * 100)}%` }} /></div>
        <p className="text-mute">{tr.status === "queued" ? "Waiting its turn…" : `Transcribing… ${Math.round((tr.progress || 0) * 100)}%`}</p>
      </> : <>
        <p className="text-mute">{tr.segments.length} captions{tr.edited ? " · edited" : ""}. Check names and spelling before using them.</p>
        <button className={btn + " w-full !bg-accent !text-black"} disabled={busy} onClick={() => run(async () => {
          if (dirty) await save();
          const caps = captionsForClip(draft ?? tr.segments, clip);
          if (!caps.length) { setMsg(clip.reverse || clip.freeze ? "Reversed or frozen clips have no matching speech." : "No speech in the part of the clip you kept."); return; }
          setMsg(`Added ${onAdd(caps)} captions on a new text track.`);
        })}>Add captions to timeline</button>
        <div className="flex gap-2">
          <button className={btn + " flex-1"} onClick={() => run(() => download(`${url}/srt`, `${asset.filename.replace(/\.[^.]+$/, "")}.srt`))}>SRT</button>
          <button className={btn + " flex-1"} onClick={() => run(() => download(`${url}/vtt`, `${asset.filename.replace(/\.[^.]+$/, "")}.vtt`))}>VTT</button>
          <button className={btn + " flex-1"} disabled={busy} onClick={() => confirm(tr.edited ? "Transcribe again? Your edits will be replaced." : "Transcribe again?") && run(async () => { await api(url, { method: "POST" }); await load(); })}>Redo</button>
        </div>
        <button className="text-mute underline" onClick={() => setOpen(o => !o)}>{open ? "Hide" : "Show / edit"} text</button>
        {open && draft && <div className="max-h-64 space-y-1 overflow-y-auto">
          {draft.map((s, i) => (
            <div key={i} className="rounded border border-line p-1">
              <div className="font-mono text-[10px] text-mute">{s.start.toFixed(1)}s – {s.end.toFixed(1)}s</div>
              <textarea aria-label={`Caption ${i + 1}`} className="w-full rounded border border-line bg-raised p-1" rows={2} maxLength={500} value={s.text}
                onChange={e => setDraft(draft.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
            </div>))}
          {dirty && <button className={btn + " w-full"} disabled={busy} onClick={() => run(async () => { await save(); setMsg("Saved."); })}>Save edits</button>}
        </div>}
      </>}
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
