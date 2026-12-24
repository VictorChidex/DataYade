// The dashboard calendar: webinars (planned and past) and broadcasts laid out on a month grid, in the viewer's zone.
export type CalEvent = { id: string; kind: "webinar" | "broadcast"; title: string; start: string; minutes: number; status: string; href?: string };
export type CalDay = { key: string; day: number; inMonth: boolean; today: boolean; events: CalEvent[] };

const pad = (n: number) => String(n).padStart(2, "0");
/** "2027-07-01" for a local date. */
export const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** Weeks (Monday first) covering the month, each day with its events in start order. */
export function monthGrid(year: number, month: number, events: CalEvent[], now = new Date()): CalDay[][] {
  const first = new Date(year, month, 1);
  const start = new Date(year, month, 1 - ((first.getDay() + 6) % 7));
  const byDay = new Map<string, CalEvent[]>();
  for (const e of [...events].sort((a, b) => Date.parse(a.start) - Date.parse(b.start))) {
    const k = dayKey(new Date(e.start));
    byDay.set(k, [...(byDay.get(k) ?? []), e]);
  }
  const weeks: CalDay[][] = [];
  const d = new Date(start);
  while (weeks.length < 6) {
    const week: CalDay[] = [];
    for (let i = 0; i < 7; i++) {
      const k = dayKey(d);
      week.push({ key: k, day: d.getDate(), inMonth: d.getMonth() === month, today: k === dayKey(now), events: byDay.get(k) ?? [] });
      d.setDate(d.getDate() + 1);
    }
    weeks.push(week);
    if (d.getMonth() !== month && d > first) break;
  }
  return weeks;
}

type Web = { id: string; title: string; starts_at: string; duration_minutes: number; status: string; path: string };
type Cast = { id: string; studio: string; started_at: string; minutes: number; status: string };

/** Webinars and broadcasts as calendar events. */
export function toEvents(webinars: Web[], broadcasts: Cast[]): CalEvent[] {
  return [
    ...webinars.map(w => ({ id: "w" + w.id, kind: "webinar" as const, title: w.title, start: w.starts_at, minutes: w.duration_minutes, status: w.status, href: w.path })),
    ...broadcasts.map(b => ({ id: "b" + b.id, kind: "broadcast" as const, title: `Broadcast · ${b.studio}`, start: b.started_at, minutes: b.minutes, status: b.status })),
  ];
}

/** The next things planned, soonest first (for the list under the grid). */
export function upcoming(events: CalEvent[], now = new Date(), n = 5): CalEvent[] {
  return events.filter(e => e.status === "scheduled" && Date.parse(e.start) >= now.getTime() - 3600_000)
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start)).slice(0, n);
}

/** A webinar dragged to another day: the same local time of day on that day (ISO), or null when it can't go there
 *  (only scheduled webinars move, not onto the day they're already on, and not into the past). */
export function moveToDay(e: Pick<CalEvent, "kind" | "status" | "start">, day: string, now = new Date()): string | null {
  if (e.kind !== "webinar" || e.status !== "scheduled" || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return null;
  const from = new Date(e.start);
  if (dayKey(from) === day) return null;
  const [y, m, d] = day.split("-").map(Number);
  const to = new Date(y, m - 1, d, from.getHours(), from.getMinutes(), from.getSeconds());
  if (to.getMonth() !== m - 1 || to.getTime() < now.getTime()) return null;
  return to.toISOString();
}

/** The drag type a webinar chip carries on the calendar. */
export const CAL_DRAG = "application/x-dy-webinar";

/** A webinar planned on a calendar day: that day at "HH:MM" local time (ISO), or null for a time already past or a bad value. */
export function dayAt(day: string, hhmm: string, now = new Date()): string | null {
  const dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day), tm = /^(\d{1,2}):(\d{2})$/.exec(hhmm);
  if (!dm || !tm || +tm[1] > 23 || +tm[2] > 59) return null;
  const t = new Date(+dm[1], +dm[2] - 1, +dm[3], +tm[1], +tm[2]);
  if (t.getMonth() !== +dm[2] - 1 || t.getTime() <= now.getTime()) return null;
  return t.toISOString();
}

/** The time a new webinar on that day starts at by default: 10:00, or on today the next whole hour (null when today is nearly over). */
export function defaultTime(day: string, now = new Date()): string | null {
  if (day !== dayKey(now)) return "10:00";
  const h = now.getHours() + 1;
  return h <= 23 ? `${String(h).padStart(2, "0")}:00` : null;
}
