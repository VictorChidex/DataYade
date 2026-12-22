"use client";
// The workspace's calendar: webinars (planned, live and past) and broadcasts by month, in this browser's time zone.
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { CalEvent, monthGrid, toEvents, upcoming } from "@/lib/calendar";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const time = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const chip = (e: CalEvent) => e.kind === "broadcast" ? "bg-raised text-mute" : e.status === "live" ? "bg-ok/20 text-ok" : e.status === "ended" ? "bg-raised text-mute" : "bg-accent/20 text-accent";

export default function ContentCalendar({ ws, canEdit, onClose }: { ws: string; canEdit: boolean; onClose: () => void }) {
  const now = new Date();
  const [ym, setYm] = useState({ y: now.getFullYear(), m: now.getMonth() });
  const [events, setEvents] = useState<CalEvent[] | null>(null); const [err, setErr] = useState("");
  useEffect(() => {
    Promise.all([
      api<Parameters<typeof toEvents>[0]>(`/workspaces/${ws}/webinars`),
      canEdit ? api<{ items: Parameters<typeof toEvents>[1] }>(`/workspaces/${ws}/broadcasts?limit=200`).then(r => r.items) : Promise.resolve([]),
    ]).then(([w, b]) => setEvents(toEvents(w, b)), e => setErr((e as Error).message));
  }, [ws, canEdit]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const weeks = useMemo(() => monthGrid(ym.y, ym.m, events ?? []), [ym, events]);
  const step = (d: number) => setYm(({ y, m }) => { const t = new Date(y, m + d, 1); return { y: t.getFullYear(), m: t.getMonth() }; });
  const next = events ? upcoming(events) : [];
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="Calendar" data-testid="content-calendar" className="max-h-[90vh] w-[860px] max-w-[96vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center gap-2">
          <h2 className="font-semibold">Calendar</h2>
          <button aria-label="Previous month" className="ml-4 rounded border border-line px-2" onClick={() => step(-1)}>‹</button>
          <span className="w-36 text-center" data-testid="calendar-month">{new Date(ym.y, ym.m, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" })}</span>
          <button aria-label="Next month" className="rounded border border-line px-2" onClick={() => step(1)}>›</button>
          <button className="text-xs text-mute underline" onClick={() => setYm({ y: now.getFullYear(), m: now.getMonth() })}>Today</button>
          <button aria-label="Close" className="ml-auto text-mute hover:text-ink" onClick={onClose}>✕</button>
        </div>
        {err && <p role="alert" className="text-accent">{err}</p>}
        <div className="grid grid-cols-7 gap-px overflow-hidden rounded border border-line bg-line">
          {DAYS.map(d => <div key={d} className="bg-panel px-1 py-0.5 text-center text-xs text-mute">{d}</div>)}
          {weeks.flat().map(d => <div key={d.key} data-day={d.key} className={`min-h-20 bg-panel p-1 ${d.inMonth ? "" : "opacity-40"}`}>
            <div className={`mb-0.5 text-right text-xs ${d.today ? "font-semibold text-accent" : "text-mute"}`}>{d.day}</div>
            {d.events.map(e => {
              const label = <span className={`block truncate rounded px-1 text-[11px] ${chip(e)}`} title={`${time(e.start)} · ${e.title} (${e.kind === "webinar" ? e.status : `${Math.round(e.minutes)} min`})`}>{time(e.start)} {e.title}</span>;
              return e.href ? <a key={e.id} href={e.href} target="_blank" rel="noreferrer" className="mb-0.5 block">{label}</a> : <div key={e.id} className="mb-0.5">{label}</div>;
            })}
          </div>)}
        </div>
        <h3 className="mb-1 mt-3 font-medium">Coming up</h3>
        {next.length ? <ul className="space-y-0.5" data-testid="calendar-upcoming">{next.map(e => <li key={e.id}>
          {new Date(e.start).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })} · {e.href ? <a className="underline" href={e.href} target="_blank" rel="noreferrer">{e.title}</a> : e.title}</li>)}</ul>
          : <p className="text-mute">{events ? "Nothing scheduled. Plan a webinar in the Webinars section." : "Loading…"}</p>}
        <p className="mt-3 text-xs text-mute">Times are in this computer&apos;s time zone. Webinars link to their event page{canEdit ? "; past broadcasts are shown too" : ""}.</p>
      </div>
    </div>
  );
}
