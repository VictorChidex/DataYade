/** Admin page helpers: plan limit labels and turning the edit form into the changes to send. */
export const LIMIT_LABELS: Record<string, { label: string; unit: string }> = {
  storage_mb: { label: "Storage", unit: "MB" },
  exports: { label: "Exports a month", unit: "" },
  max_export_height: { label: "Export resolution", unit: "px high" },
  max_export_minutes: { label: "Longest export", unit: "min" },
  queue_priority: { label: "Export queue priority", unit: "higher first" },
  transcription_minutes: { label: "Transcription a month", unit: "min" },
  broadcast_minutes: { label: "Live a month", unit: "min" },
  max_upload_mb: { label: "Largest upload", unit: "MB" },
  ai_generations: { label: "AI generations a month", unit: "" },
};
export const LIMIT_MAX = 10_000_000;

/** The limits that differ from the saved plan, as whole numbers; or the first problem in the form. */
export function limitChanges(saved: Record<string, number>, draft: Record<string, string>): { changes: Record<string, number>; error: string } {
  const changes: Record<string, number> = {};
  for (const [k, raw] of Object.entries(draft)) {
    const label = LIMIT_LABELS[k]?.label ?? k;
    const t = raw.trim().replace(/[ ,_]/g, "");
    if (!/^\d+$/.test(t)) return { changes: {}, error: `${label}: enter a whole number` };
    const v = Number(t);
    if (v > LIMIT_MAX) return { changes: {}, error: `${label}: at most ${LIMIT_MAX.toLocaleString("en")}` };
    if (k === "max_export_height" && v < 240) return { changes: {}, error: `${label}: at least 240` };
    if (k === "max_export_minutes" && v < 1) return { changes: {}, error: `${label}: at least 1 minute` };
    if (v !== saved[k]) changes[k] = v;
  }
  return { changes, error: "" };
}

/** "1.2 GB" style for storage shown in MB. */
export function mbText(mb: number): string {
  return mb >= 1024 ? `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB` : `${mb} MB`;
}

/** "$4.20"; small amounts keep a cent so a cost never shows as a misleading $0. */
export function usd(n: number): string {
  if (n > 0 && n < 0.01) return "<$0.01";
  return `$${n.toFixed(2)}`;
}

export type Projection = { fixed: number; storage: number; activity_so_far: number; projected: number; budget: number; month_gone: number; state: "ok" | "near" | "over" | "no_rates" };

/** One line about this month against the budget. */
export function budgetText(p: Projection): string {
  const pct = Math.round(p.month_gone * 100);
  if (p.state === "no_rates") return `No cost rates are set, so costs show as $0. Set the DY_COST_* values in .env to match where DataYade runs (budget ${usd(p.budget)} a month).`;
  const head = `${usd(p.projected)} expected this month at the current pace (${pct}% of the month gone), against a ${usd(p.budget)} budget`;
  return p.state === "over" ? `${head}: over budget by ${usd(p.projected - p.budget)}.` : p.state === "near" ? `${head}: close to the budget.` : `${head}.`;
}

export type Units = {
  registered_users: number; active_users: number; exports: number; recording_minutes: number;
  per_registered_user: number | null; per_active_user: number | null; per_export: number | null; per_recording_minute: number | null;
  per_transcription_minute: number; per_broadcast_minute: number; per_storage_gb_month: number; per_ai_generation: number | null;
};

/** A unit cost: "nothing yet" when there is no count to divide by. Under a dollar, up to four decimals (trailing
 *  zeros dropped, at least cents) so small rates show as set: $0.015, $0.0032, $0.02. */
export function unitText(v: number | null, none = "nothing yet"): string {
  if (v === null || v === undefined) return none;
  if (v > 0 && v < 1) return `$${v.toFixed(4).replace(/0{1,2}$/, "")}`;
  return `$${v.toFixed(2)}`;
}

/** The rows of the "what one unit costs" table, in reading order. */
export function unitRows(u: Units): { label: string; value: string; basis: string }[] {
  return [
    { label: "Per registered user", value: unitText(u.per_registered_user), basis: `${u.registered_users} accounts` },
    { label: "Per monthly active user", value: unitText(u.per_active_user), basis: `${u.active_users} active this month` },
    { label: "Per export", value: unitText(u.per_export), basis: `${u.exports} exports this month` },
    { label: "Per recording minute", value: unitText(u.per_recording_minute), basis: `${u.recording_minutes} min recorded` },
    { label: "Per minute live", value: unitText(u.per_broadcast_minute), basis: "rate" },
    { label: "Per minute transcribed", value: unitText(u.per_transcription_minute), basis: "rate" },
    { label: "Per GB stored a month", value: unitText(u.per_storage_gb_month), basis: "rate" },
    { label: "Per AI generation", value: unitText(u.per_ai_generation, "not built yet"), basis: "" },
  ];
}

export type Alerts = { percents: number[]; sent: number[]; last: { percent: number; projected: number; at: string; admins: number } | null };

/** One line about the spending alerts: which thresholds exist and which went out this month. */
export function alertText(a: Alerts): string {
  if (!a.percents.length) return "No spending alerts are set (DY_COST_ALERT_PERCENTS).";
  const list = a.percents.map(p => `${p}%`).join(", ");
  if (!a.sent.length) return `Admins are emailed when the expected cost reaches ${list} of the budget. None sent this month.`;
  const who = a.last ? ` (latest: ${a.last.percent}%, $${a.last.projected.toFixed(2)} expected, ${a.last.admins} admin${a.last.admins === 1 ? "" : "s"} emailed)` : "";
  return `Admins are emailed when the expected cost reaches ${list} of the budget. Sent this month: ${a.sent.map(p => `${p}%`).join(", ")}${who}.`;
}

/** Whether an admin confirmation that runs out at `validUntil` (ms) still covers a request made now (30 s margin). */
export function confirmValid(validUntil: number, now: number): boolean {
  return validUntil - now > 30_000;
}
