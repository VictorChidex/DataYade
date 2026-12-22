"use client";
// Editors and up: the workspace's broadcasts, newest first, with this month's total time on air.
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BroadcastItem, destinationsText, durationText, outcomeText } from "@/lib/broadcasts";

type Hist = { items: BroadcastItem[]; this_month: { count: number; minutes: number } };

export default function BroadcastHistory({ ws, onClose }: { ws: string; onClose: () => void }) {
  const [h, setH] = useState<Hist | null>(null); const [err, setErr] = useState("");
  useEffect(() => { api<Hist>(`/workspaces/${ws}/broadcasts`).then(setH, e => setErr((e as Error).message)); }, [ws]);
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
          {h.items.length ? <table className="w-full">
            <thead><tr className="text-left text-xs text-mute"><th className="py-1 pr-2 font-normal">Started</th><th className="pr-2 font-normal">Studio</th><th className="pr-2 font-normal">Length</th><th className="pr-2 font-normal">To</th><th className="font-normal">How it went</th></tr></thead>
            <tbody>{h.items.map(b => <tr key={b.id} className="border-t border-line align-top">
              <td className="py-1 pr-2 text-xs">{new Date(b.started_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}<div className="text-mute">by {b.started_by || "someone"}</div></td>
              <td className="pr-2">{b.studio}<div className="text-xs text-mute">{b.quality}</div></td>
              <td className="pr-2 tabular-nums">{durationText(b.minutes)}</td>
              <td className="pr-2 text-xs">{destinationsText(b)}</td>
              <td className={`text-xs ${b.status === "failed" ? "text-accent" : b.status === "ended" ? "text-mute" : "text-ok"}`}>{outcomeText(b)}</td>
            </tr>)}</tbody>
          </table> : <p className="text-mute">No broadcasts yet.</p>}
          <p className="mt-3 text-xs text-mute">The 50 most recent. Time on air counts from going live to stopping; viewer numbers come from each platform and aren&apos;t shown here.</p>
        </>}
      </div>
    </div>
  );
}
