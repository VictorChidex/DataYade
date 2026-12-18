"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { historyCells, monthLabel, type UsageHistory as History } from "@/lib/usage";

const HEAD = ["Exports", "Transcription", "Live", "Added"];

/** Month-by-month usage for the workspace and, for owners and admins, who used what this month. */
export default function UsageHistory({ ws, onClose }: { ws: string; onClose: () => void }) {
  const [h, setH] = useState<History | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<History>(`/workspaces/${ws}/usage/history?months=6`).then(setH, e => setErr((e as Error).message)); }, [ws]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const th = "px-2 py-1 text-right font-normal text-mute", td = "px-2 py-1 text-right tabular-nums";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="Usage history" data-testid="usage-history" className="max-h-[85vh] w-[560px] max-w-[95vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Usage history</h2>
          <button aria-label="Close" className="text-mute hover:text-ink" onClick={onClose}>✕</button></div>
        {err && <p role="alert" className="text-accent">{err}</p>}
        {!h && !err && <p className="text-mute">Loading…</p>}
        {h && <>
          <table className="w-full" data-testid="history-months">
            <thead><tr><th className="px-2 py-1 text-left font-normal text-mute">Month</th>{HEAD.map(x => <th key={x} className={th}>{x}</th>)}</tr></thead>
            <tbody>{h.months.map((m, i) => <tr key={m.month} className="border-t border-line">
              <td className="px-2 py-1">{monthLabel(m.month)}{i === 0 && <span className="text-mute"> (so far)</span>}</td>
              {historyCells(m).map((c, j) => <td key={j} className={td}>{c}</td>)}</tr>)}</tbody>
          </table>
          {h.members && <>
            <h3 className="mb-1 mt-4 font-medium">This month by member</h3>
            {h.members.length ? <table className="w-full" data-testid="history-members">
              <thead><tr><th className="px-2 py-1 text-left font-normal text-mute">Member</th>{HEAD.map(x => <th key={x} className={th}>{x}</th>)}</tr></thead>
              <tbody>{h.members.map(m => <tr key={m.user_id} className="border-t border-line">
                <td className="px-2 py-1" title={m.email}>{m.name}</td>
                {historyCells(m).map((c, j) => <td key={j} className={td}>{c}</td>)}</tr>)}</tbody>
            </table> : <p className="text-mute">Nobody has used anything yet this month.</p>}
          </>}
          <p className="mt-3 text-xs text-mute">Months are calendar months in UTC. Live counts time on air; Added is media uploaded, recorded or generated. Storage in use is shown in the sidebar.</p>
        </>}
      </div>
    </div>
  );
}
