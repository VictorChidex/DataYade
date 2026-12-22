"use client";
// Admin: the spending limit (pause new heavy work once this month's projection passes the budget) and the emergency
// stop (halt exports, broadcasts, recordings and queued transcriptions now). Both are audit-logged on the server.
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { adminChange } from "@/lib/adminConfirm";
import { Alerts, alertText } from "@/lib/admin";

type Guard = {
  emergency: { on: boolean; reason: string; at: string | null };
  spend_limit: boolean;
  projection: { projected: number; budget: number; state: "ok" | "near" | "over" | "no_rates" };
  blocked: string;
  alerts: Alerts;
  just_sent?: number[];
  stopped?: { exports: number; broadcasts: number; recordings: number; transcriptions: number; errors: number } | null;
};

const usd = (n: number) => `$${n.toFixed(2)}`;

export default function SpendingGuard({ card }: { card: string }) {
  const [g, setG] = useState<Guard | null>(null);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState("");

  const load = useCallback(async () => setG(await api<Guard>("/admin/guard")), []);
  useEffect(() => { load().catch(e => setErr((e as Error).message)); }, [load]);

  const run = async (fn: () => Promise<Guard>, ok: (r: Guard) => string) => {
    setBusy(true); setErr(""); setMsg("");
    try { const r = await fn(); setG(r); setMsg(ok(r)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const stopNow = (e: React.FormEvent) => {
    e.preventDefault();
    run(() => adminChange<Guard>("/admin/guard/emergency", { method: "POST", body: JSON.stringify({ on: true, reason }) }), r => {
      setConfirming(false); setReason("");
      const s = r.stopped;
      return s ? `Stopped ${s.broadcasts} broadcast(s), ${s.recordings} recording(s), ${s.exports} export(s) and ${s.transcriptions} queued transcription(s)${s.errors ? `; ${s.errors} could not be reached and were marked stopped` : ""}.` : "Stopped.";
    });
  };

  if (!g) return err ? <p role="alert" className="text-accent">{err}</p> : null;
  const p = g.projection;
  return (
    <section className={card} data-testid="spending-guard" aria-label="Spending guard">
      <h2 className="font-medium uppercase tracking-wide text-mute">Spending guard</h2>
      <p data-testid="guard-state" className={g.blocked ? "text-accent" : "text-ok"}>
        {g.blocked ? `New exports, transcriptions, broadcasts and recordings are paused: ${g.blocked}.` : "New heavy work is allowed."}
      </p>
      {msg && <p role="status" className="rounded border border-line bg-raised p-2">{msg}</p>}
      {err && <p role="alert" className="rounded border border-accent p-2 text-accent">{err}</p>}

      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" data-testid="spend-limit" checked={g.spend_limit} disabled={busy}
          onChange={e => {
            const on = e.target.checked;
            run(() => adminChange<Guard>("/admin/guard/spend-limit", { method: "PUT", body: JSON.stringify({ on }) }),
              () => on ? "Spending limit on." : "Spending limit off: nothing pauses work when the budget is passed.");
          }} />
        <span>Pause new heavy work when this month&apos;s projected cost passes the budget
          <span className="block text-xs text-mute">
            {p.state === "no_rates" ? "No cost rates are set, so the projection is $0 and this never triggers." : `Projected ${usd(p.projected)} of ${usd(p.budget)}.`}
            {" "}Work already running carries on; uploads and editing are never paused.
          </span>
        </span>
      </label>

      <div className="flex items-start gap-3 border-t border-line pt-3">
        <p className="flex-1" data-testid="alert-text">{alertText(g.alerts)}</p>
        <button className="shrink-0 rounded border border-line px-3 py-1 text-sm hover:border-accent" disabled={busy}
          onClick={() => run(() => adminChange<Guard>("/admin/guard/alerts/check", { method: "POST" }),
            r => r.just_sent?.length ? `Alert sent for ${r.just_sent.map(p => `${p}%`).join(", ")}.` : "Checked: no new threshold reached.")}>Check now</button>
      </div>

      <div className="space-y-2 border-t border-line pt-3">
        {g.emergency.on ? <>
          <p data-testid="emergency-on" className="font-medium text-accent">
            Emergency stop is on{g.emergency.reason ? `: ${g.emergency.reason}` : ""}{g.emergency.at ? ` (since ${new Date(g.emergency.at).toLocaleString()})` : ""}.
          </p>
          <button className="rounded border border-line px-3 py-1.5 text-sm hover:border-accent" disabled={busy}
            onClick={() => run(() => adminChange<Guard>("/admin/guard/emergency", { method: "POST", body: JSON.stringify({ on: false }) }),
              () => "Resumed: new heavy work is allowed again (unless the spending limit applies).")}>Resume</button>
        </> : !confirming ? <>
          <p className="text-mute">Emergency stop ends every live broadcast, stops recordings (what was recorded is kept), cancels exports and queued transcriptions, and refuses new ones until you resume.</p>
          <button className="rounded bg-accent px-3 py-1.5 text-sm font-medium text-black" onClick={() => setConfirming(true)}>Emergency stop…</button>
        </> : <form className="space-y-2" onSubmit={stopNow}>
          <p className="font-medium text-accent">Stop everything now? Live audiences will see the stream end.</p>
          <input aria-label="Reason" data-testid="emergency-reason" className="w-full rounded border border-line bg-raised p-2 text-sm" maxLength={200} required
            placeholder="Reason (shown to people whose work is refused)" value={reason} onChange={e => setReason(e.target.value)} />
          <div className="flex gap-2">
            <button className="rounded bg-accent px-3 py-1.5 text-sm font-medium text-black disabled:opacity-40" disabled={busy || !reason.trim()}>Stop everything</button>
            <button type="button" className="rounded border border-line px-3 py-1.5 text-sm" onClick={() => { setConfirming(false); setReason(""); }}>Cancel</button>
          </div>
        </form>}
      </div>
    </section>
  );
}
