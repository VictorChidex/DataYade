"use client";
// Owners/admins: the workspace's activity history (who did what, when), 50 at a time.
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActivityItem, activityText, activityWho } from "@/lib/activity";

export default function ActivityLog({ ws, onClose }: { ws: string; onClose: () => void }) {
  const [items, setItems] = useState<ActivityItem[]>([]);
  const [more, setMore] = useState(false); const [busy, setBusy] = useState(true); const [err, setErr] = useState("");
  const page = (before?: string) => {
    setBusy(true);
    api<{ items: ActivityItem[]; more: boolean }>(`/workspaces/${ws}/activity${before ? `?before=${encodeURIComponent(before)}` : ""}`)
      .then(r => { setItems(l => before ? [...l, ...r.items] : r.items); setMore(r.more); }, e => setErr((e as Error).message)).finally(() => setBusy(false));
  };
  useEffect(() => { page(); }, [ws]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="Activity" data-testid="activity-log" className="max-h-[85vh] w-[640px] max-w-[95vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Activity</h2>
          <button aria-label="Close" className="text-mute hover:text-ink" onClick={onClose}>✕</button></div>
        {err && <p role="alert" className="text-accent">{err}</p>}
        <ul className="space-y-1">
          {items.map(i => { const who = activityWho(i); return <li key={i.id} className="flex gap-3 border-t border-line pt-1">
            <time className="w-36 shrink-0 text-xs text-mute" dateTime={i.at}>{new Date(i.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</time>
            <span>{who && <span className="font-medium" title={i.actor?.email}>{who} </span>}{activityText(i)}</span></li>; })}
        </ul>
        {!busy && !items.length && !err && <p className="text-mute">Nothing yet.</p>}
        {busy && <p className="text-mute">Loading…</p>}
        {more && !busy && <button className="mt-2 text-xs underline" onClick={() => page(items[items.length - 1].at)}>Show older</button>}
        <p className="mt-3 text-xs text-mute">Projects, files, members, studios, broadcasts, recordings and webinars in this workspace. Sign-ins and account changes aren&apos;t listed here. Kept as long as the audit log (see the privacy notice).</p>
      </div>
    </div>
  );
}
