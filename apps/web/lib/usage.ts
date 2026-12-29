export type UsageInfo = {
  plan: string; storage_used_mb: number; storage_limit_mb: number;
  resets_on?: string; exports_used?: number; exports_limit?: number;
  transcription_minutes_used?: number; transcription_minutes_limit?: number;
  broadcast_minutes_used?: number; broadcast_minutes_limit?: number;
};
export type Meter = { key: string; label: string; text: string; pct: number; tone: "ok" | "warn" | "full"; monthly: boolean };

/** A plan limit this large means "no limit" (the Internal plan; same number as the API's UNLIMITED). */
export const UNLIMITED = 10_000_000;
const unlimited = (limit?: number) => limit !== undefined && limit >= UNLIMITED;

const tone = (pct: number): Meter["tone"] => (pct >= 100 ? "full" : pct >= 80 ? "warn" : "ok");
const pctOf = (used: number, limit: number) => (unlimited(limit) ? 0 : limit > 0 ? Math.min(100, (used / limit) * 100) : used > 0 ? 100 : 0);
const num = (n: number) => (Number.isInteger(n) ? String(n) : n > 0 && n < 0.05 ? "<0.1" : n.toFixed(1)); // a little use should not read as none

/** The bars shown under the plan name: storage (total) and this month's exports and transcription minutes. */
export function usageMeters(u: UsageInfo): Meter[] {
  const out: Meter[] = [];
  const s = pctOf(u.storage_used_mb, u.storage_limit_mb);
  out.push({ key: "storage", label: "Storage", text: unlimited(u.storage_limit_mb) ? `${num(u.storage_used_mb)} MB · no limit` : `${num(u.storage_used_mb)} / ${u.storage_limit_mb} MB`, pct: s, tone: tone(s), monthly: false });
  if (u.exports_limit !== undefined) {
    const p = pctOf(u.exports_used ?? 0, u.exports_limit);
    out.push({ key: "exports", label: "Exports", text: unlimited(u.exports_limit) ? `${u.exports_used ?? 0} · no limit` : `${u.exports_used ?? 0} / ${u.exports_limit}`, pct: p, tone: tone(p), monthly: true });
  }
  if (u.transcription_minutes_limit !== undefined) {
    const p = pctOf(u.transcription_minutes_used ?? 0, u.transcription_minutes_limit);
    out.push({ key: "transcription", label: "Transcription", text: unlimited(u.transcription_minutes_limit) ? `${num(u.transcription_minutes_used ?? 0)} min · no limit` : `${num(u.transcription_minutes_used ?? 0)} / ${u.transcription_minutes_limit} min`, pct: p, tone: tone(p), monthly: true });
  }
  if (u.broadcast_minutes_limit !== undefined) {
    const p = pctOf(u.broadcast_minutes_used ?? 0, u.broadcast_minutes_limit);
    out.push({ key: "broadcast", label: "Live", text: unlimited(u.broadcast_minutes_limit) ? `${num(u.broadcast_minutes_used ?? 0)} min · no limit` : `${num(u.broadcast_minutes_used ?? 0)} / ${u.broadcast_minutes_limit} min`, pct: p, tone: tone(p), monthly: true });
  }
  return out;
}

/** "112 of 120 live minutes left this month" (whole minutes, rounded down so it never promises more than there is). */
export function liveLeftText(u: UsageInfo | null): string {
  if (!u || u.broadcast_minutes_limit === undefined) return "";
  if (unlimited(u.broadcast_minutes_limit)) return "No limit on live minutes";
  const left = Math.max(0, Math.floor(u.broadcast_minutes_limit - (u.broadcast_minutes_used ?? 0)));
  return left < 1 ? `No live minutes left this month (${u.broadcast_minutes_limit} per month)` : `${left} of ${u.broadcast_minutes_limit} live minutes left this month`;
}

/** "Resets on 1 Jan" for the monthly counters (the date is the first of next month, UTC). */
export function resetText(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso + "T00:00:00Z");
  if (isNaN(d.getTime())) return "";
  return `Monthly counts reset on ${d.getUTCDate()} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getUTCMonth()]}`;
}

export type HistoryRow = { exports: number; transcription_minutes: number; broadcast_minutes: number; uploaded_mb: number };
export type UsageHistory = {
  months: (HistoryRow & { month: string })[];
  members: (HistoryRow & { user_id: string; name: string; email: string })[] | null;
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12" → "Dec 2026" (anything else is shown as given). */
export function monthLabel(ym: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(ym);
  const i = m ? +m[2] - 1 : -1;
  return m && i >= 0 && i < 12 ? `${MONTHS[i]} ${m[1]}` : ym;
}

/** The four numbers of a history row as table cells: a dash for nothing, otherwise the value (see num above). */
export function historyCells(r: HistoryRow): string[] {
  const cell = (n: number, unit = "") => (n ? num(n) + unit : "–");
  return [cell(r.exports), cell(r.transcription_minutes, " min"), cell(r.broadcast_minutes, " min"), cell(r.uploaded_mb, " MB")];
}
