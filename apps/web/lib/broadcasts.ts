// Broadcast history (GET /workspaces/{w}/broadcasts): wording for the dashboard list.
export type BroadcastItem = {
  id: string; studio: string; status: "starting" | "live" | "ended" | "failed"; quality: string; restarts: number; error: string;
  started_by: string; started_at: string; ended_at: string | null; minutes: number; destinations: { name: string; platform: string }[];
};

/** "45 s", "12 min", "1 h 05 min". */
export function durationText(minutes: number): string {
  if (minutes < 1) return `${Math.round(minutes * 60)} s`;
  const m = Math.round(minutes);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`;
}

/** How it went, in a few words. */
export function outcomeText(b: BroadcastItem): string {
  const re = b.restarts ? ` · reconnected ${b.restarts} time${b.restarts === 1 ? "" : "s"}` : "";
  if (b.status === "starting" || b.status === "live") return "Live now" + re;
  if (b.status === "failed") return `Stopped on an error${b.error ? `: ${b.error}` : ""}` + re;
  return "Ended" + re;
}

export function destinationsText(b: BroadcastItem): string {
  return b.destinations.length ? b.destinations.map(d => d.platform && d.platform !== "custom" ? `${d.name} (${d.platform[0].toUpperCase()}${d.platform.slice(1)})` : d.name).join(", ") : "no destinations";
}

/** The history's date range: from the start of the "from" day to the end of the "to" day, in this computer's time zone,
 * as the server's start / end (end not included). Either may be empty. Dates are "yyyy-mm-dd" from a date input. */
export function dayRange(from: string, to: string): { start?: string; end?: string; error?: string } {
  const day = (s: string) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; };
  const a = from ? day(from) : null, b = to ? day(to) : null;
  if ((from && !a) || (to && !b)) return { error: "Pick a date" };
  if (a && b && b < a) return { error: "The last day is before the first" };
  const out: { start?: string; end?: string } = {};
  if (a) out.start = a.toISOString();
  if (b) out.end = new Date(b.getFullYear(), b.getMonth(), b.getDate() + 1).toISOString();
  return out;
}

/** "3 broadcasts match, 1 h 20 min on air". */
export const matchingText = (m: { count: number; minutes: number }, duration: (min: number) => string) =>
  m.count === 0 ? "No broadcasts match" : `${m.count} broadcast${m.count === 1 ? "" : "s"} match${m.count === 1 ? "es" : ""}, ${duration(m.minutes)} on air`;
