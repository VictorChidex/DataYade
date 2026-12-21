"use client";
// Host / co-host control for local recording: start and stop a take, and watch each participant's file arrive.
import { useCallback, useEffect, useState } from "react";
import { mb } from "@/lib/localrec";

type Track = { id: string; name: string; status: "uploading" | "saving" | "ready" | "failed"; received: number; asset_id: string | null; error: string };
type Take = { id: string; started_at: string; ended_at: string | null; tracks: Track[] };
type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

export default function LocalTakesPanel({ base, call, onEdit }: { base: string; call: Call; onEdit?: (takeId: string) => Promise<void> }) {
  const [takes, setTakes] = useState<Take[]>([]);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setTakes(await call<Take[]>(`${base}/local-takes`)); } catch (e) { setErr((e as Error).message); } }, [base, call]);
  useEffect(() => { void load(); }, [load]);
  const last = takes[0];
  const open = last && !last.ended_at;
  const moving = last?.tracks.some(t => t.status === "uploading");
  useEffect(() => { if (!open && !moving) return; const t = setInterval(load, 3000); return () => clearInterval(t); }, [open, moving, load]);

  async function act(path: string) {
    setBusy(true); setErr("");
    try { await call(`${base}/local-takes${path}`, { method: "POST" }); } catch (e) { setErr((e as Error).message); }
    await load(); setBusy(false);
  }
  return <div className="space-y-2 rounded border border-line p-2" data-testid="local-takes">
    <div className="uppercase tracking-wide text-mute">Local recording</div>
    <button disabled={busy} onClick={() => act(open ? `/${last.id}/stop` : "")}
      className={`w-full rounded border px-2 py-1 ${open ? "border-accent text-accent" : "border-line hover:border-accent"}`}>
      {open ? "Stop local recording" : "● Record everyone locally"}</button>
    <p className="text-mute">Each person's camera and microphone are recorded on their own computer at full quality and uploaded as you go, so a bad connection doesn't spoil the files. Everyone sees that they're being recorded.</p>
    {err && <p role="alert" className="text-accent">{err}</p>}
    {last && <ul className="space-y-1">
      {last.tracks.length === 0 && <li className="text-mute">{open ? "Waiting for the first upload…" : "Nobody was recorded."}</li>}
      {last.tracks.map(t => <li key={t.id} className="flex gap-2">
        <span className="truncate">{t.name}</span>
        <span className={`ml-auto shrink-0 ${t.status === "failed" ? "text-accent" : t.status === "ready" ? "text-ok" : "text-mute"}`} title={t.error}>
          {t.status === "ready" ? "Saved to library" : t.status === "failed" ? "Failed" : t.status === "saving" ? "Saving…" : `${mb(t.received)}…`}</span>
      </li>)}
    </ul>}
    {onEdit && last && !open && last.tracks.some(t => t.status === "ready") && <button disabled={busy}
      className="w-full rounded bg-accent px-2 py-1 font-medium text-black disabled:opacity-50"
      onClick={async () => { setBusy(true); setErr(""); try { await onEdit(last.id); } catch (e) { setErr((e as Error).message); setBusy(false); } }}>
      Edit together →</button>}
    {onEdit && last && !open && last.tracks.some(t => t.status === "ready") && <p className="text-mute">Opens one editor project with everyone's file side by side, each starting when they started recording.</p>}
  </div>;
}
