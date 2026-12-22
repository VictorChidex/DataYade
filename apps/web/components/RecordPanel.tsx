"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { recordedSeconds } from "@/lib/recording";

type Rec = { id: string; status: "starting" | "recording" | "paused" | "processing" | "ingesting" | "ready" | "failed"; asset_id: string | null; error: string;
  started_at: string; parts?: number; paused_at?: string | null; paused_s?: number };
const OPEN = ["starting", "recording", "paused", "processing", "ingesting"];
const label: Record<string, string> = { starting: "Starting…", recording: "● Recording", paused: "❚❚ Paused", processing: "Finishing the file…", ingesting: "Saving to library…", ready: "Saved", failed: "Failed" };

export default function RecordPanel({ ws, studio }: { ws: string; studio: string }) {
  const router = useRouter();
  const [recs, setRecs] = useState<Rec[]>([]);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState(""); const [now, setNow] = useState(Date.now());
  const base = `/workspaces/${ws}/studios/${studio}/recordings`;
  const load = useCallback(async () => { try { setRecs(await api<Rec[]>(base)); } catch (e) { setErr((e as Error).message); } }, [base]);
  useEffect(() => { load(); }, [load]);
  const cur = recs.find(r => OPEN.includes(r.status));
  useEffect(() => { if (!cur) return; const t = setInterval(() => { load(); setNow(Date.now()); }, 2000); return () => clearInterval(t); }, [cur, load]);

  async function act(path: string, body: object = {}) {
    setBusy(true); setErr("");
    try { await api(`${base}/${path}`, { method: "POST", body: JSON.stringify(body) }); } catch (e) { setErr((e as Error).message); }
    await load(); setBusy(false);
  }
  async function edit(r: Rec) {
    setBusy(true); setErr("");
    try { const p = await api<{ id: string }>(`/workspaces/${ws}/recordings/${r.id}/project`, { method: "POST" }); router.push(`/editor/${ws}/${p.id}`); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  }
  const secs = cur ? recordedSeconds(cur, now) : 0;
  const last = recs.find(r => !OPEN.includes(r.status));

  return (
    <section aria-label="Record" className="space-y-2" data-testid="record" data-status={cur?.status ?? last?.status ?? "none"}>
      <div className="uppercase tracking-wide text-mute">Record</div>
      {cur ? (
        <div className="space-y-2">
          <div className="flex items-center gap-2"><span className="rounded bg-accent px-2 py-0.5 text-[10px] font-bold uppercase text-black">{label[cur.status]}</span>
            {(cur.status === "recording" || cur.status === "paused") && <span className="font-mono" data-testid="record-time">{String(Math.floor(secs / 60)).padStart(2, "0")}:{String(secs % 60).padStart(2, "0")}</span>}
            {(cur.parts ?? 1) > 1 && <span className="text-mute">part {cur.parts}</span>}</div>
          {(cur.status === "starting" || cur.status === "recording" || cur.status === "paused") && <div className="flex gap-2">
            {cur.status === "paused"
              ? <button disabled={busy} onClick={() => act("resume")} className="flex-1 rounded border border-line py-1.5 hover:border-accent disabled:opacity-50">● Resume</button>
              : <button disabled={busy || cur.status !== "recording"} onClick={() => act("pause")} title={cur.status === "starting" ? "Available once recording has started" : "Nothing is recorded while paused"} className="flex-1 rounded border border-line py-1.5 hover:border-accent disabled:opacity-50">❚❚ Pause</button>}
            <button disabled={busy} onClick={() => act("stop")} className="flex-1 rounded border border-accent py-1.5 text-accent disabled:opacity-50">Stop</button></div>}
          {cur.status === "paused" && <p className="text-mute">Nothing is being recorded. Resume carries on in the same file; Stop saves what you have.</p>}
        </div>
      ) : (
        <button disabled={busy} onClick={() => act("start", { quality: "720p" })} className="w-full rounded border border-line py-1.5 hover:border-accent disabled:opacity-50">● Start recording</button>
      )}
      <p className="text-mute">Records the stream picture (your scenes and overlays) with everyone's audio, and saves it to your media library.</p>
      {last?.status === "failed" && !cur && <p role="alert" className="text-accent">Last recording failed: {last.error}</p>}
      {last?.status === "ready" && !cur && <div className="flex gap-2"><span className="flex-1 text-mute">Last recording saved to the library.</span>
        <button disabled={busy} onClick={() => edit(last)} className="rounded bg-accent px-2 py-1 font-medium text-black disabled:opacity-50">Edit it →</button></div>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
