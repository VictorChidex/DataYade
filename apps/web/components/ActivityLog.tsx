"use client";
// Owners/admins: the workspace's activity history (who did what, when), 50 at a time.
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { ACTIVITY_KINDS, ActivityItem, activityMatches, activityPath, activityPeople, activityText, activityWho } from "@/lib/activity";

export default function ActivityLog({ ws, onClose }: { ws: string; onClose: () => void }) {
  const [items, setItems] = useState<ActivityItem[]>([]);
  const [more, setMore] = useState(false); const [busy, setBusy] = useState(true); const [err, setErr] = useState("");
  const [kind, setKind] = useState(""); const [actor, setActor] = useState(""); const [search, setSearch] = useState("");
  const [people, setPeople] = useState<[string, string][]>([]);   // everyone seen so far, so the menu keeps them while filtered
  const page = (before?: string) => {
    setBusy(true); setErr("");
    api<{ items: ActivityItem[]; more: boolean }>(activityPath(ws, { kind, actor, before }))
      .then(r => { setItems(l => before ? [...l, ...r.items] : r.items); setMore(r.more);
        setPeople(p => activityPeople([...p.map(([id, name]) => ({ actor: { id, name, email: "" } }) as ActivityItem), ...r.items])); },
        e => setErr((e as Error).message)).finally(() => setBusy(false));
  };
  useEffect(() => { page(); }, [ws, kind, actor]);  // eslint-disable-line react-hooks/exhaustive-deps
  const shown = useMemo(() => items.filter(i => activityMatches(i, search)), [items, search]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="Activity" data-testid="activity-log" className="max-h-[85vh] w-[640px] max-w-[95vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Activity</h2>
          <button aria-label="Close" className="text-mute hover:text-ink" onClick={onClose}>✕</button></div>
        <div className="mb-2 flex flex-wrap gap-2">
          <select aria-label="Kind of activity" className="rounded border border-line bg-raised px-1 py-1" value={kind} onChange={e => setKind(e.target.value)}>
            {ACTIVITY_KINDS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select>
          <select aria-label="Who" className="rounded border border-line bg-raised px-1 py-1" value={actor} onChange={e => setActor(e.target.value)}>
            <option value="">Anyone</option>{people.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
          <input aria-label="Search activity" type="search" placeholder="Search (names, files, projects)" className="min-w-0 flex-1 rounded border border-line bg-raised px-2 py-1" value={search} onChange={e => setSearch(e.target.value)} />
        </div>
        {search.trim() && <p className="mb-1 text-xs text-mute">{shown.length} of the {items.length} loaded entr{items.length === 1 ? "y" : "ies"} match{more ? "; \u201cShow older\u201d searches further back" : ""}.</p>}
        {err && <p role="alert" className="text-accent">{err}</p>}
        <ul className="space-y-1">
          {shown.map(i => { const who = activityWho(i); return <li key={i.id} className="flex gap-3 border-t border-line pt-1">
            <time className="w-36 shrink-0 text-xs text-mute" dateTime={i.at}>{new Date(i.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</time>
            <span>{who && <span className="font-medium" title={i.actor?.email}>{who} </span>}{activityText(i)}</span></li>; })}
        </ul>
        {!busy && !shown.length && !err && <p className="text-mute">{items.length ? "No loaded entries match the search." : kind || actor ? "Nothing of this kind." : "Nothing yet."}</p>}
        {busy && <p className="text-mute">Loading…</p>}
        {more && !busy && <button className="mt-2 text-xs underline" onClick={() => page(items[items.length - 1].at)}>Show older</button>}
        <p className="mt-3 text-xs text-mute">Projects, files, members, studios, broadcasts, recordings and webinars in this workspace. Sign-ins and account changes aren&apos;t listed here. Kept as long as the audit log (see the privacy notice).</p>
      </div>
    </div>
  );
}
