"use client";
// Editors and up: the workspace's broadcasts, newest first, with this month's total time on air.
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BroadcastItem, dayRange, destinationsText, durationText, matchingText, outcomeText } from "@/lib/broadcasts";

type Hist = { items: BroadcastItem[]; more: boolean; studios: { id: string; name: string }[]; this_month: { count: number; minutes: number }; matching: { count: number; minutes: number } | null };
const PAGE = 50;

export default function BroadcastHistory({ ws, onClose }: { ws: string; onClose: () => void }) {
  const [h, setH] = useState<Hist | null>(null); const [err, setErr] = useState("");
  const [studio, setStudio] = useState(""); const [failed, setFailed] = useState(false); const [busy, setBusy] = useState(false);
  const [typed, setTyped] = useState(""); const [words, setWords] = useState(""); const [from, setFrom] = useState(""); const [to, setTo] = useState("");
  useEffect(() => { const t = setTimeout(() => setWords(typed.trim()), 300); return () => clearTimeout(t); }, [typed]);   // search as you type, without a request per key
  const range = dayRange(from, to);
  const url = useCallback((before?: string) => {
    const q = new URLSearchParams({ limit: String(PAGE) });
    if (studio) q.set("studio", studio);
    if (failed) q.set("failed", "true");
    if (words) q.set("q", words);
    if (range.start) q.set("start", range.start);
    if (range.end) q.set("end", range.end);
    if (before) q.set("before", before);
    return `/workspaces/${ws}/broadcasts?${q}`;
  }, [ws, studio, failed, words, range.start, range.end]);
  useEffect(() => { if (range.error) return; setErr(""); api<Hist>(url()).then(setH, e => setErr((e as Error).message)); }, [url, range.error]);
  const filtered = !!(studio || failed || words || range.start || range.end);
  async function older() {
    if (!h?.items.length) return;
    setBusy(true);
    try { const r = await api<Hist>(url(h.items[h.items.length - 1].id)); setH({ ...r, items: [...h.items, ...r.items] }); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="Broadcasts" data-testid="broadcast-history" className="max-h-[85vh] w-[720px] max-w-[95vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Broadcasts</h2>
          <button aria-label="Close" className="text-mute hover:text-ink" onClick={onClose}>✕</button></div>
        {err && <p role="alert" className="text-accent">{err}</p>}
        {!h && !err && <p className="text-mute">Loading…</p>}
        {h && <>
          <p className="mb-2 text-xs text-mute" data-testid="broadcast-month">This month: {h.this_month.count} broadcast{h.this_month.count === 1 ? "" : "s"}, {durationText(h.this_month.minutes)} on air.</p>
          <div className="mb-2 flex flex-wrap items-center gap-3 text-xs">
            {h.studios.length > 1 && <select aria-label="Studio" className="rounded border border-line bg-raised px-1.5 py-1" value={studio} onChange={e => setStudio(e.target.value)}>
              <option value="">All studios</option>{h.studios.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
            <label className="flex items-center gap-1"><input type="checkbox" checked={failed} onChange={e => setFailed(e.target.checked)} /> Only the ones that failed</label>
            <span className="ml-auto text-mute" data-testid="broadcast-count">{h.items.length} shown</span></div>
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <input aria-label="Search broadcasts" type="search" maxLength={80} className="min-w-40 flex-1 rounded border border-line bg-raised px-2 py-1" placeholder="Search: studio, destination, platform, who, error…" value={typed} onChange={e => setTyped(e.target.value)} />
            <label className="flex items-center gap-1">From <input aria-label="From day" type="date" className="rounded border border-line bg-raised px-1 py-0.5" value={from} max={to || undefined} onChange={e => setFrom(e.target.value)} /></label>
            <label className="flex items-center gap-1">to <input aria-label="To day" type="date" className="rounded border border-line bg-raised px-1 py-0.5" value={to} min={from || undefined} onChange={e => setTo(e.target.value)} /></label>
            {filtered && <button className="underline hover:text-ink" onClick={() => { setStudio(""); setFailed(false); setTyped(""); setWords(""); setFrom(""); setTo(""); }}>Clear filters</button>}
          </div>
          {range.error && <p role="alert" className="mb-2 text-xs text-accent">{range.error}</p>}
          {h.matching && <p className="mb-2 text-xs" data-testid="broadcast-matching">{matchingText(h.matching, durationText)}.</p>}
          {h.items.length ? <table className="w-full">
            <thead><tr className="text-left text-xs text-mute"><th className="py-1 pr-2 font-normal">Started</th><th className="pr-2 font-normal">Studio</th><th className="pr-2 font-normal">Length</th><th className="pr-2 font-normal">To</th><th className="font-normal">How it went</th></tr></thead>
            <tbody>{h.items.map(b => <tr key={b.id} className="border-t border-line align-top">
              <td className="py-1 pr-2 text-xs">{new Date(b.started_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}<div className="text-mute">by {b.started_by || "someone"}</div></td>
              <td className="pr-2">{b.studio}<div className="text-xs text-mute">{b.quality}</div></td>
              <td className="pr-2 tabular-nums">{durationText(b.minutes)}</td>
              <td className="pr-2 text-xs">{destinationsText(b)}</td>
              <td className={`text-xs ${b.status === "failed" ? "text-accent" : b.status === "ended" ? "text-mute" : "text-ok"}`}>{outcomeText(b)}</td>
            </tr>)}</tbody>
          </table> : <p className="text-mute">{filtered ? "No broadcasts match." : "No broadcasts yet."}</p>}
          {h.more && <button className="mt-2 w-full rounded border border-line py-1 text-xs hover:border-accent disabled:opacity-50" disabled={busy} onClick={older}>{busy ? "Loading…" : "Show older"}</button>}
          <p className="mt-3 text-xs text-mute">Newest first. This month&apos;s total covers every studio, whatever the filters; the line above the list counts what the filters match. Days are in this computer&apos;s time zone. Time on air counts from going live to stopping; viewer numbers come from each platform and aren&apos;t shown here.</p>
        </>}
      </div>
    </div>
  );
}
