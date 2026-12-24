"use client";
// The workspace's calendar: webinars (planned, live and past) and broadcasts by month, in this browser's time zone.
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { CAL_DRAG, CalEvent, dayAt, dayKey, defaultTime, monthGrid, moveToDay, toEvents, upcoming } from "@/lib/calendar";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const time = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const chip = (e: CalEvent) => e.kind === "broadcast" ? "bg-raised text-mute" : e.status === "live" ? "bg-ok/20 text-ok" : e.status === "ended" ? "bg-raised text-mute" : "bg-accent/20 text-accent";

/** `onChange`: a webinar was planned or moved here (the dashboard's Webinars list reloads). */
export default function ContentCalendar({ ws, canEdit, onClose, onChange }: { ws: string; canEdit: boolean; onClose: () => void; onChange?: () => void }) {
  const now = new Date();
  const [ym, setYm] = useState({ y: now.getFullYear(), m: now.getMonth() });
  const [events, setEvents] = useState<CalEvent[] | null>(null); const [err, setErr] = useState("");
  const [move, setMove] = useState<{ e: CalEvent; to: string } | null>(null);   // a dropped webinar waiting for "Move"
  const [over, setOver] = useState(""); const [msg, setMsg] = useState("");
  const [n, setN] = useState(0);   // reloads the events after a move
  const [plan, setPlan] = useState<{ day: string; title: string; time: string; studio: string; minutes: number } | null>(null);
  const [studios, setStudios] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => { if (canEdit) api<{ id: string; name: string }[]>(`/workspaces/${ws}/studios`).then(setStudios).catch(() => {}); }, [ws, canEdit]);
  const openPlan = (day: string) => { const t = defaultTime(day); if (t) { setPlan({ day, title: "", time: t, studio: studios[0]?.id ?? "", minutes: 60 }); setMove(null); setMsg(""); } };
  async function doPlan(e: React.FormEvent) {
    e.preventDefault();
    if (!plan) return;
    const at = dayAt(plan.day, plan.time);
    if (!at) { setMsg("Pick a time that hasn't passed yet."); return; }
    try {
      await api(`/workspaces/${ws}/webinars`, { method: "POST", body: JSON.stringify({ studio_id: plan.studio || studios[0]?.id, title: plan.title.trim(), starts_at: at, duration_minutes: plan.minutes }) });
      setMsg(`Planned “${plan.title.trim()}” for ${when(at)}. Its event page and registration are ready in the Webinars section.`); setPlan(null); setN(x => x + 1); onChange?.();
    } catch (x) { setErr((x as Error).message); }
  }
  useEffect(() => {
    Promise.all([
      api<Parameters<typeof toEvents>[0]>(`/workspaces/${ws}/webinars`),
      canEdit ? api<{ items: Parameters<typeof toEvents>[1] }>(`/workspaces/${ws}/broadcasts?limit=200`).then(r => r.items) : Promise.resolve([]),
    ]).then(([w, b]) => setEvents(toEvents(w, b)), e => setErr((e as Error).message));
  }, [ws, canEdit, n]);
  const when = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  async function doMove() {
    if (!move) return;
    try {
      await api(`/workspaces/${ws}/webinars/${move.e.id.slice(1)}`, { method: "PATCH", body: JSON.stringify({ starts_at: move.to }) });
      setMsg(`Moved “${move.e.title}” to ${when(move.to)}. Reminder emails will go out for the new time.`); setMove(null); setN(x => x + 1); onChange?.();
    } catch (x) { setErr((x as Error).message); setMove(null); }
  }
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
        {move && <div className="mb-2 flex flex-wrap items-center gap-2 rounded border border-accent/60 bg-accent/10 px-2 py-1 text-xs" data-testid="calendar-move">
          <span>Move “{move.e.title}” from {when(move.e.start)} to <b>{when(move.to)}</b>? Registered people get reminders for the new time.</span>
          <button className="rounded bg-accent px-2 py-0.5 font-medium text-black" onClick={doMove}>Move</button>
          <button className="underline" onClick={() => setMove(null)}>Cancel</button></div>}
        {plan && <form onSubmit={doPlan} className="mb-2 flex flex-wrap items-center gap-2 rounded border border-line bg-raised px-2 py-1.5 text-xs" data-testid="calendar-plan">
          <span className="font-medium">New webinar on {new Date(plan.day + "T12:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</span>
          <input required autoFocus maxLength={140} aria-label="Webinar title" placeholder="Title" value={plan.title} onChange={e => setPlan({ ...plan, title: e.target.value })} className="w-48 rounded border border-line bg-panel px-1.5 py-0.5" />
          <input type="time" required aria-label="Start time" value={plan.time} onChange={e => setPlan({ ...plan, time: e.target.value })} className="rounded border border-line bg-panel px-1 py-0.5" />
          <select aria-label="Length" value={plan.minutes} onChange={e => setPlan({ ...plan, minutes: +e.target.value })} className="rounded border border-line bg-panel px-1 py-0.5">
            {[30, 45, 60, 90, 120].map(m => <option key={m} value={m}>{m} min</option>)}</select>
          {studios.length > 1 && <select aria-label="Studio" value={plan.studio} onChange={e => setPlan({ ...plan, studio: e.target.value })} className="max-w-40 rounded border border-line bg-panel px-1 py-0.5">
            {studios.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
          <button disabled={!plan.title.trim() || !studios.length} className="rounded bg-accent px-2 py-0.5 font-medium text-black disabled:opacity-50">Schedule</button>
          <button type="button" className="underline" onClick={() => setPlan(null)}>Cancel</button>
          {!studios.length && <span className="text-accent">Create a studio first: webinars are streamed from one.</span>}
        </form>}
        {msg && !move && <p className="mb-2 text-xs text-mute" aria-live="polite" data-testid="calendar-msg">{msg}</p>}
        <div className="grid grid-cols-7 gap-px overflow-hidden rounded border border-line bg-line">
          {DAYS.map(d => <div key={d} className="bg-panel px-1 py-0.5 text-center text-xs text-mute">{d}</div>)}
          {weeks.flat().map(d => <div key={d.key} data-day={d.key} className={`min-h-20 p-1 ${over === d.key ? "bg-accent/15" : "bg-panel"} ${d.inMonth ? "" : "opacity-40"}`}
            onDragOver={e => { if (!canEdit || !e.dataTransfer.types.includes(CAL_DRAG)) return; e.preventDefault(); e.dataTransfer.dropEffect = "move"; setOver(d.key); }}
            onDragLeave={() => setOver(o => (o === d.key ? "" : o))}
            onDrop={e => { e.preventDefault(); setOver(""); const ev = (events ?? []).find(x => x.id === e.dataTransfer.getData(CAL_DRAG)); if (!ev) return;
              const to = moveToDay(ev, d.key); if (to) { setMove({ e: ev, to }); setMsg(""); } else setMsg("That webinar can't move there (only scheduled webinars move, and not into the past)."); }}>
            <div className={`group mb-0.5 flex items-center justify-end gap-1 text-xs ${d.today ? "font-semibold text-accent" : "text-mute"}`}>
              {canEdit && d.key >= dayKey(now) && defaultTime(d.key) && <button aria-label={`Plan a webinar on ${d.key}`} title="Plan a webinar on this day"
                className="rounded px-1 leading-none text-mute opacity-0 hover:bg-raised hover:text-ink focus:opacity-100 group-hover:opacity-100" onClick={() => openPlan(d.key)}>+</button>}
              {d.day}</div>
            {d.events.map(e => {
              const label = <span className={`block truncate rounded px-1 text-[11px] ${chip(e)}`} title={`${time(e.start)} · ${e.title} (${e.kind === "webinar" ? e.status : `${Math.round(e.minutes)} min`})`}>{time(e.start)} {e.title}</span>;
              const drag = canEdit && e.kind === "webinar" && e.status === "scheduled"
                ? { draggable: true, onDragStart: (x: React.DragEvent) => { x.dataTransfer.setData(CAL_DRAG, e.id); x.dataTransfer.effectAllowed = "move"; }, title: "Drag to another day to move it" } : {};
              return e.href ? <a key={e.id} href={e.href} target="_blank" rel="noreferrer" className="mb-0.5 block" {...drag}>{label}</a> : <div key={e.id} className="mb-0.5" {...drag}>{label}</div>;
            })}
          </div>)}
        </div>
        <h3 className="mb-1 mt-3 font-medium">Coming up</h3>
        {next.length ? <ul className="space-y-0.5" data-testid="calendar-upcoming">{next.map(e => <li key={e.id}>
          {new Date(e.start).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })} · {e.href ? <a className="underline" href={e.href} target="_blank" rel="noreferrer">{e.title}</a> : e.title}</li>)}</ul>
          : <p className="text-mute">{events ? "Nothing scheduled. Plan a webinar in the Webinars section." : "Loading…"}</p>}
        <p className="mt-3 text-xs text-mute">Times are in this computer&apos;s time zone. Webinars link to their event page{canEdit ? "; past broadcasts are shown too. Drag a scheduled webinar to another day to move it (same time of day), or use + on a day to plan one" : ""}.</p>
      </div>
    </div>
  );
}
