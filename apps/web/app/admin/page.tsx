"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ensureSession } from "@/lib/api";
import SpendingGuard from "@/components/SpendingGuard";
import AdminConfirm from "@/components/AdminConfirm";
import { adminChange } from "@/lib/adminConfirm";
import { budgetText, LIMIT_LABELS, limitChanges, mbText, Projection, unitRows, Units, usd } from "@/lib/admin";

type CostMonth = { month: string; exports: number; render_minutes: number; transcription_minutes: number; broadcast_minutes: number; uploaded_gb: number; cost: number; current: boolean };
type Costs = { rates: Record<string, number>; budget: number; now: { users: number; workspaces: number; library_gb: number; media_on_disk_gb: number; database_mb: number }; this_month: Projection; months: CostMonth[]; units: Units; top_workspaces: TopWs[] };
type TopWs = { id: string; name: string; plan_key: string; cost: number; render_minutes: number; transcription_minutes: number; live_minutes: number; storage_gb: number };
type PlanRow = { key: string; name: string; limits: Record<string, number>; workspaces: number };
type WsRow = { id: string; name: string; kind: string; plan_key: string; owner: string; members: number; created_at: string; storage_mb: number; exports: number; transcription_minutes: number; broadcast_minutes: number; cost_usd: number };

const card = "space-y-3 rounded-xl border border-line bg-panel p-5";

export default function Admin() {
  const router = useRouter();
  const [ok, setOk] = useState<boolean | null>(null);
  const [plans, setPlans] = useState<PlanRow[]>([]);
  const [rows, setRows] = useState<WsRow[]>([]);
  const [costs, setCosts] = useState<Costs | null>(null);
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<{ key: string; name: string; limits: Record<string, string> } | null>(null);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState("");

  const load = useCallback(async (query = "") => {
    const [p, w, k] = await Promise.all([api<PlanRow[]>("/admin/plans"), api<WsRow[]>(`/admin/workspaces?q=${encodeURIComponent(query)}`), api<Costs>("/admin/costs?months=6")]);
    setPlans(p); setRows(w); setCosts(k);
  }, []);
  useEffect(() => {
    (async () => {
      if (!(await ensureSession())) { router.replace("/"); return; }
      const me = await api<{ is_admin?: boolean }>("/auth/me");
      setOk(!!me.is_admin);
      if (me.is_admin) await load();
    })().catch(e => setErr((e as Error).message));
  }, [router, load]);
  useEffect(() => { if (!ok) return; const t = setTimeout(() => load(q).catch(e => setErr((e as Error).message)), 250); return () => clearTimeout(t); }, [q, ok, load]);

  async function changePlan(w: WsRow, key: string) {
    setErr(""); setMsg("");
    const to = plans.find(p => p.key === key)?.name ?? key;
    if (!confirm(`Move “${w.name}” (${w.owner || "no owner"}) to the ${to} plan? Its limits change at once.`)) return;
    try { await adminChange(`/admin/workspaces/${w.id}/plan`, { method: "PUT", body: JSON.stringify({ plan_key: key }) }); setMsg(`“${w.name}” is now on ${to}.`); await load(q); }
    catch (x) { setErr((x as Error).message); }
  }

  async function savePlan(e: React.FormEvent) {
    e.preventDefault(); if (!edit) return; setErr(""); setMsg("");
    const p = plans.find(x => x.key === edit.key)!;
    const { changes, error } = limitChanges(p.limits, edit.limits);
    if (error) { setErr(error); return; }
    const name = edit.name.trim();
    if (!name) { setErr("The plan needs a name"); return; }
    if (!Object.keys(changes).length && name === p.name) { setEdit(null); return; }
    try {
      const r = await adminChange<{ changed: string[] }>(`/admin/plans/${p.key}`, { method: "PUT", body: JSON.stringify({ name, limits: changes }) });
      setMsg(`Saved ${name}: ${r.changed.map(k => LIMIT_LABELS[k]?.label ?? k).join(", ") || "no changes"}. Workspaces on it (${p.workspaces}) get the new limits at once.`);
      setEdit(null); await load(q);
    } catch (x) { setErr((x as Error).message); }
  }

  if (ok === false) return <main className="mx-auto max-w-xl p-8 text-sm"><p>This page is for DataYade admins.</p><Link className="underline" href="/dashboard">Back to the dashboard</Link></main>;

  return (
    <main className="mx-auto max-w-6xl space-y-6 p-6 text-sm" data-testid="admin">
      <AdminConfirm />
      <header className="flex items-center gap-3"><Link href="/dashboard" className="text-mute hover:text-ink">←</Link><h1 className="text-lg font-semibold">Admin</h1>
        <span className="text-xs text-mute">Plans and workspaces. Every change is written to the audit log.</span></header>
      {(msg || err) && <p role={err ? "alert" : "status"} className={err ? "text-accent" : "text-ok"}>{err || msg}</p>}
      {!err && (ok === null || !costs) && <p className="text-mute" data-testid="admin-loading">Loading plans, workspaces and costs…</p>}

      {costs && <section className={card} data-testid="costs">
        <h2 className="font-medium uppercase tracking-wide text-mute">Running costs</h2>
        <p data-testid="budget-text" className={costs.this_month.state === "over" ? "text-accent" : ""}>{budgetText(costs.this_month)}</p>
        {costs.this_month.state !== "no_rates" && <div className="space-y-1">
          <div className="h-2 w-full overflow-hidden rounded bg-raised" role="meter" aria-label="Expected cost this month against the budget" aria-valuemin={0} aria-valuemax={costs.budget} aria-valuenow={costs.this_month.projected}>
            <div className={`h-full ${costs.this_month.state === "over" ? "bg-accent" : costs.this_month.state === "near" ? "bg-yellow-400" : "bg-ok"}`} style={{ width: `${Math.min(100, (costs.this_month.projected / Math.max(costs.budget, 0.01)) * 100)}%` }} /></div>
          <p className="text-xs text-mute">Fixed {usd(costs.this_month.fixed)} · storage {usd(costs.this_month.storage)} · exports, transcription and live so far {usd(costs.this_month.activity_so_far)}</p></div>}
        <p className="text-xs text-mute">{costs.now.users} accounts · {costs.now.workspaces} workspaces · media library {mbText(Math.round(costs.now.library_gb * 1024))} ({mbText(Math.round(costs.now.media_on_disk_gb * 1024))} on disk) · database {costs.now.database_mb} MB</p>
        <div className="overflow-x-auto"><table className="w-full text-left text-xs" data-testid="cost-months">
          <thead className="text-mute"><tr><th className="py-1 pr-3">Month</th><th className="pr-3">Exports</th><th className="pr-3">Export work</th><th className="pr-3">Transcription</th><th className="pr-3">Live</th><th className="pr-3">Uploaded</th><th className="pr-3">Cost</th></tr></thead>
          <tbody>{costs.months.map(m => <tr key={m.month} className="border-t border-line tabular-nums">
            <td className="py-1.5 pr-3">{m.month}{m.current && <span className="text-mute"> (so far)</span>}</td><td className="pr-3">{m.exports}</td><td className="pr-3">{m.render_minutes} min</td>
            <td className="pr-3">{m.transcription_minutes} min</td><td className="pr-3">{m.broadcast_minutes} min</td><td className="pr-3">{mbText(Math.round(m.uploaded_gb * 1024))}</td><td className="pr-3">{usd(m.cost)}</td></tr>)}</tbody>
        </table></div>
        <h3 className="pt-2 font-medium">What one unit costs this month</h3>
        <div className="overflow-x-auto"><table className="w-full text-left text-xs" data-testid="unit-costs">
          <tbody>{unitRows(costs.units).map(r => <tr key={r.label} className="border-t border-line tabular-nums">
            <td className="py-1.5 pr-3">{r.label}</td><td className="pr-3 font-medium">{r.value}</td><td className="text-mute">{r.basis}</td></tr>)}</tbody>
        </table></div>
        <p className="text-xs text-mute">Per user figures divide this month&apos;s expected total (fixed costs included) by the accounts or the active users (signed in or used something metered this month). Per export is the export work only. A recording minute is priced at the live rate plus the storage it takes.</p>
        <h3 className="pt-2 font-medium">Most expensive workspaces this month</h3>
        <div className="overflow-x-auto"><table className="w-full text-left text-xs" data-testid="top-workspaces">
          <thead className="text-mute"><tr><th className="py-1 pr-3">Workspace</th><th className="pr-3">Plan</th><th className="pr-3">Export work</th><th className="pr-3">Transcription</th><th className="pr-3">Live and recording</th><th className="pr-3">Stored</th><th className="pr-3">Cost</th></tr></thead>
          <tbody>{costs.top_workspaces.map(t => <tr key={t.id} className="border-t border-line tabular-nums">
            <td className="py-1.5 pr-3">{t.name}</td><td className="pr-3">{t.plan_key}</td><td className="pr-3">{t.render_minutes} min</td><td className="pr-3">{t.transcription_minutes} min</td>
            <td className="pr-3">{t.live_minutes} min</td><td className="pr-3">{mbText(Math.round(t.storage_gb * 1024))}</td><td className="pr-3">{usd(t.cost)}</td></tr>)}</tbody>
        </table></div>
        <p className="text-xs text-mute">Usage-driven cost only; fixed costs (server, domain) are not shared out between workspaces.</p>
        <p className="text-xs text-mute">Rates (from .env): fixed {usd(costs.rates.fixed_month)}/month · storage {usd(costs.rates.storage_gb_month)}/GB-month · export {usd(costs.rates.render_minute)}/min · transcription {usd(costs.rates.transcription_minute)}/min · live {usd(costs.rates.broadcast_minute)}/min. Storage counts in the current month only.</p>
      </section>}

      {ok && <SpendingGuard card={card} />}

      <section className={card}>
        <h2 className="font-medium uppercase tracking-wide text-mute">Plans</h2>
        <div className="overflow-x-auto"><table className="w-full text-left text-xs" data-testid="plans">
          <thead className="text-mute"><tr><th className="py-1 pr-3">Plan</th>{Object.keys(LIMIT_LABELS).map(k => <th key={k} className="pr-3">{LIMIT_LABELS[k].label}{LIMIT_LABELS[k].unit && <span className="font-normal"> ({LIMIT_LABELS[k].unit})</span>}</th>)}<th className="pr-3">Workspaces</th><th /></tr></thead>
          <tbody>{plans.map(p => edit?.key === p.key ? (
            <tr key={p.key} className="border-t border-line align-top">
              <td className="py-1.5 pr-3"><input aria-label="Plan name" form="plan-edit" value={edit.name} maxLength={64} onChange={e => setEdit({ ...edit, name: e.target.value })} className="w-28 rounded border border-line bg-raised px-1.5 py-0.5" /></td>
              {Object.keys(LIMIT_LABELS).map(k => <td key={k} className="pr-3"><input aria-label={LIMIT_LABELS[k].label} form="plan-edit" inputMode="numeric" value={edit.limits[k] ?? ""}
                onChange={e => setEdit({ ...edit, limits: { ...edit.limits, [k]: e.target.value } })} className="w-24 rounded border border-line bg-raised px-1.5 py-0.5" /></td>)}
              <td className="pr-3">{p.workspaces}</td>
              <td className="whitespace-nowrap"><form id="plan-edit" onSubmit={savePlan} className="flex gap-2">
                <button className="rounded bg-accent px-2 py-0.5 font-medium text-black">Save</button><button type="button" className="underline" onClick={() => setEdit(null)}>Cancel</button></form></td>
            </tr>) : (
            <tr key={p.key} className="border-t border-line" data-testid="plan-row">
              <td className="py-1.5 pr-3 font-medium">{p.name} <span className="font-normal text-mute">{p.key}</span></td>
              {Object.keys(LIMIT_LABELS).map(k => <td key={k} className="pr-3 tabular-nums">{k === "storage_mb" || k === "max_upload_mb" ? mbText(p.limits[k]) : p.limits[k].toLocaleString("en")}</td>)}
              <td className="pr-3 tabular-nums">{p.workspaces}</td>
              <td><button className="underline hover:text-ink" onClick={() => { setErr(""); setEdit({ key: p.key, name: p.name, limits: Object.fromEntries(Object.entries(p.limits).map(([k, v]) => [k, String(v)])) }); }}>Edit</button></td>
            </tr>))}</tbody>
        </table></div>
      </section>

      <section className={card}>
        <div className="flex items-center gap-3"><h2 className="font-medium uppercase tracking-wide text-mute">Workspaces</h2>
          <input type="search" aria-label="Search workspaces" placeholder="Search by name or owner email" value={q} onChange={e => setQ(e.target.value)} className="w-72 rounded border border-line bg-raised px-2 py-1" />
          <span className="text-xs text-mute">{rows.length}{rows.length >= 500 ? "+" : ""} shown · usage is this month</span></div>
        <div className="overflow-x-auto"><table className="w-full text-left text-xs" data-testid="workspaces">
          <thead className="text-mute"><tr><th className="py-1 pr-3">Workspace</th><th className="pr-3">Owner</th><th className="pr-3">Members</th><th className="pr-3">Storage</th><th className="pr-3">Exports</th><th className="pr-3">Transcription</th><th className="pr-3">Live</th><th className="pr-3">Cost</th><th className="pr-3">Plan</th></tr></thead>
          <tbody>{rows.map(w => { const lim = plans.find(p => p.key === w.plan_key)?.limits ?? {}; const over = (used: number, k: string) => lim[k] !== undefined && used >= lim[k] ? "text-accent" : "";
            return <tr key={w.id} className="border-t border-line" data-testid="ws-row">
              <td className="py-1.5 pr-3"><span className="font-medium">{w.name}</span> <span className="text-mute">{w.kind}</span></td>
              <td className="pr-3">{w.owner || <span className="text-mute">none</span>}</td>
              <td className="pr-3 tabular-nums">{w.members}</td>
              <td className={`pr-3 tabular-nums ${over(w.storage_mb, "storage_mb")}`}>{mbText(w.storage_mb)}</td>
              <td className={`pr-3 tabular-nums ${over(w.exports, "exports")}`}>{w.exports} / {lim.exports ?? "?"}</td>
              <td className={`pr-3 tabular-nums ${over(w.transcription_minutes, "transcription_minutes")}`}>{w.transcription_minutes} / {lim.transcription_minutes ?? "?"} min</td>
              <td className={`pr-3 tabular-nums ${over(w.broadcast_minutes, "broadcast_minutes")}`}>{w.broadcast_minutes} / {lim.broadcast_minutes ?? "?"} min</td>
              <td className="pr-3 tabular-nums">{usd(w.cost_usd)}</td>
              <td className="pr-3"><select aria-label={`Plan of ${w.name}`} value={w.plan_key} onChange={e => changePlan(w, e.target.value)} className="rounded border border-line bg-raised px-1 py-0.5">
                {plans.map(p => <option key={p.key} value={p.key}>{p.name}</option>)}</select></td>
            </tr>; })}
            {!rows.length && <tr><td colSpan={9} className="py-2 text-mute">{q ? "No workspace matches." : "No workspaces."}</td></tr>}</tbody>
        </table></div>
      </section>
    </main>
  );
}
