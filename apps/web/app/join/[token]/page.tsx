"use client";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import LobbyPanel from "@/components/LobbyPanel";
import LocalTakesPanel from "@/components/LocalTakesPanel";
import ScenesPanel from "@/components/ScenesPanel";
import StudioRoom from "@/components/StudioRoom";
import { BASE } from "@/lib/api";
import { GuestJoin, keyApi, waitStep, WaitReply } from "@/lib/lobby";

export default function GuestJoinPage() {
  const { token } = useParams<{ token: string }>();
  const [name, setName] = useState("");
  const [info, setInfo] = useState<GuestJoin | null>(null);
  const [waitFor, setWaitFor] = useState<GuestJoin | null>(null);   // in the waiting room
  const [waitMsg, setWaitMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await fetch(`${BASE}/guest/join`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, name }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Could not join");
      if (j.waiting) { setWaitFor(j); setWaitMsg(waitStep({ status: "waiting" }).message); } else setInfo(j);
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }

  useEffect(() => {
    if (!waitFor) return;
    let stop = false;
    const t = window.setInterval(async () => {
      try {
        const r = await fetch(`${BASE}/guest/wait`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ request_id: waitFor.request_id, wait_token: waitFor.wait_token }) });
        if (stop || !r.ok) return;
        const step = waitStep(await r.json() as WaitReply);
        setWaitMsg(step.message);
        if (step.done) { clearInterval(t); setWaitFor(null); if (step.join) setInfo(step.join); else setErr(step.message); }
      } catch { /* network blip: try again on the next tick */ }
    }, 2000);
    return () => { stop = true; clearInterval(t); };
  }, [waitFor]);

  const call = useMemo(() => info?.cohost_key ? keyApi(BASE, info.cohost_key) : null, [info]);
  if (info) {
    const base = `/workspaces/${info.workspace_id}/studios/${info.studio_id}`;
    return <StudioRoom info={info} role="guest" cohost={!!call}
      onRemove={call ? async identity => { await call(`${base}/participants/${identity}/remove`, { method: "POST" }); } : undefined}
      panel={call ? ({ room, tick }) => <><LobbyPanel base={base} call={call} /><LocalTakesPanel base={base} call={call} /><ScenesPanel ws={info.workspace_id} studio={info.studio_id} room={room} tick={tick} call={call} /></> : undefined} />;
  }
  if (waitFor) return (
    <main className="grid min-h-screen place-items-center p-6">
      <div className="w-full max-w-sm space-y-3 rounded-xl border border-line bg-panel p-8 text-center" data-testid="waiting">
        <h1 className="text-xl font-semibold">{waitFor.studio_name}</h1>
        <p role="status" className="text-sm text-mute">{waitMsg}</p>
        <p className="text-xs text-mute">Keep this page open. You'll join as soon as you're let in.</p>
      </div>
    </main>
  );
  return (
    <main className="grid min-h-screen place-items-center p-6">
      <form onSubmit={go} className="w-full max-w-sm space-y-4 rounded-xl border border-line bg-panel p-8">
        <h1 className="text-xl font-semibold">Join the studio</h1>
        <p className="text-sm text-mute">You have been invited as a guest. Pick a display name to continue.</p>
        <input aria-label="Your name" required maxLength={60} value={name} onChange={e => setName(e.target.value)} placeholder="Your name" className="w-full rounded-md border border-line bg-raised px-3 py-2 text-sm" />
        {err && <p role="alert" className="text-sm text-accent">{err}</p>}
        <button disabled={busy || !name.trim()} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : "Continue"}</button>
      </form>
    </main>
  );
}
