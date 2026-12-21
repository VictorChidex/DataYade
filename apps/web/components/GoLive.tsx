"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { liveLeftText, type UsageInfo } from "@/lib/usage";

type Dest = { id: string; name: string; platform: string; rtmp_url: string; key_hint: string };
type Cast = { id: string; status: "starting" | "live" | "ended" | "failed"; layout: string; error: string; restarts?: number; retry_in?: number; started_at: string } | null;

export default function GoLive({ ws, studio }: { ws: string; studio: string }) {
  const [dests, setDests] = useState<Dest[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [cast, setCast] = useState<Cast>(null);
  const [quality, setQuality] = useState("720p");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [f, setF] = useState({ name: "", platform: "youtube", rtmp_url: "", stream_key: "" });
  const [now, setNow] = useState(Date.now());
  const [use, setUse] = useState<UsageInfo | null>(null);

  const load = useCallback(async () => {
    // a failed check keeps what is shown (a server restart or network blip must not make an on-air stream look stopped)
    const keep = Symbol();
    const d = await api<Dest[]>(`/workspaces/${ws}/destinations`).catch(() => keep);
    if (d !== keep) setDests(d as Dest[]);
    const c = await api<Cast>(`/workspaces/${ws}/studios/${studio}/broadcast`).catch(() => keep);
    if (c !== keep) setCast(c as Cast);
    const u = await api<UsageInfo>(`/workspaces/${ws}/usage`).catch(() => keep);
    if (u !== keep) setUse(u as UsageInfo);
  }, [ws, studio]);
  useEffect(() => { load(); }, [load]);
  const active = cast?.status === "starting" || cast?.status === "live";
  useEffect(() => { if (!active) return; const t = setInterval(() => { load(); setNow(Date.now()); }, 3000); return () => clearInterval(t); }, [active, load]);

  async function start() {
    setBusy(true); setErr("");
    try { setCast(await api<Cast>(`/workspaces/${ws}/studios/${studio}/broadcast/start`, { method: "POST", body: JSON.stringify({ destination_ids: picked, layout: "grid", quality }) })); }
    catch (e) { setErr((e as Error).message); load(); } finally { setBusy(false); }
  }
  async function stop() {
    setBusy(true); setErr("");
    try { setCast(await api<Cast>(`/workspaces/${ws}/studios/${studio}/broadcast/stop`, { method: "POST" })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  async function add(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const d = await api<Dest>(`/workspaces/${ws}/destinations`, { method: "POST", body: JSON.stringify(f) });
      setF({ name: "", platform: "youtube", rtmp_url: "", stream_key: "" }); setAdding(false); setPicked(p => [...p, d.id]); load();
    } catch (x) { setErr((x as Error).message); }
  }
  const inp = "w-full rounded border border-line bg-raised p-1.5";
  const secs = cast && active ? Math.max(0, Math.floor((now - new Date(/Z|[+-]\d\d:?\d\d$/.test(cast.started_at) ? cast.started_at : cast.started_at + "Z").getTime()) / 1000)) : 0;

  return (
    <section aria-label="Go live" className="space-y-2" data-testid="golive" data-status={cast?.status ?? "none"}>
      <div className="uppercase tracking-wide text-mute">Go live</div>
      {active ? (
        <div className="space-y-2">
          <div className="flex items-center gap-2"><span className="rounded bg-accent px-2 py-0.5 text-[10px] font-bold uppercase text-black">{cast!.status === "live" ? "● On air" : cast!.restarts ? "Reconnecting…" : "Starting…"}</span>
            <span className="font-mono">{String(Math.floor(secs / 60)).padStart(2, "0")}:{String(secs % 60).padStart(2, "0")}</span></div>
          {!!cast!.restarts && <p role="status" className="text-mute" data-testid="live-reconnects">{cast!.status === "live"
            ? `The stream dropped and was reconnected (${cast!.restarts} time${cast!.restarts > 1 ? "s" : ""}). Viewers may have seen a short gap.`
            : cast!.retry_in ? `${cast!.error}: next try in ${cast!.retry_in} s` : cast!.error}</p>}
          {cast!.error.startsWith("Not reaching: ") && <p role="alert" className="text-accent" data-testid="live-partial">{cast!.error}</p>}
          <button disabled={busy} onClick={stop} className="w-full rounded border border-accent py-1.5 text-accent disabled:opacity-50">Stop broadcast</button>
        </div>
      ) : (
        <div className="space-y-2">
          {cast?.status === "failed" && <p role="alert" className="text-accent">Last stream failed: {cast.error}</p>}
          {cast?.status === "ended" && (cast.error && !cast.error.startsWith("Not reaching: ") ? <p role="alert" className="text-accent" data-testid="live-stopped">{cast.error}</p> : <p className="text-mute">Last broadcast ended.</p>)}
          {dests.map(d => (
            <label key={d.id} className="flex items-center gap-2">
              <input type="checkbox" checked={picked.includes(d.id)} onChange={e => setPicked(p => e.target.checked ? [...p, d.id] : p.filter(x => x !== d.id))} />
              <span className="truncate">{d.name} <span className="text-mute">({d.platform} · key …{d.key_hint})</span></span>
            </label>
          ))}
          {!dests.length && !adding && <p className="text-mute">Add where to stream (YouTube, Twitch or any RTMP server).</p>}
          <div className="flex gap-2">
            <select aria-label="Quality" className={inp} value={quality} onChange={e => setQuality(e.target.value)}><option value="720p">720p</option><option value="1080p">1080p</option></select>
          </div>
          {liveLeftText(use) && <p className="text-mute" data-testid="live-left">{liveLeftText(use)}</p>}
          <button disabled={busy || !picked.length} onClick={start} className="w-full rounded bg-accent py-1.5 font-medium text-black disabled:opacity-50">{busy ? "Starting…" : "Go live"}</button>
          <button className="text-mute underline" onClick={() => setAdding(a => !a)}>{adding ? "Cancel" : "+ Add destination"}</button>
          {adding && (
            <form onSubmit={add} className="space-y-1.5 rounded border border-line p-2">
              <input required aria-label="Destination name" className={inp} placeholder="Name (e.g. My channel)" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
              <select aria-label="Platform" className={inp} value={f.platform} onChange={e => setF({ ...f, platform: e.target.value })}>
                <option value="youtube">YouTube</option><option value="twitch">Twitch</option><option value="facebook">Facebook</option><option value="custom">Custom RTMP</option></select>
              {f.platform === "custom" && <input required aria-label="RTMP URL" className={inp} placeholder="rtmp://host/app" value={f.rtmp_url} onChange={e => setF({ ...f, rtmp_url: e.target.value })} />}
              <input required type="password" autoComplete="off" aria-label="Stream key" className={inp} placeholder="Stream key (stored encrypted)" value={f.stream_key} onChange={e => setF({ ...f, stream_key: e.target.value })} />
              <button className="w-full rounded border border-line py-1">Save destination</button>
            </form>
          )}
        </div>
      )}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
