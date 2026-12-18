/** Admin page helpers: plan limit labels and turning the edit form into the changes to send. */
export const LIMIT_LABELS: Record<string, { label: string; unit: string }> = {
  storage_mb: { label: "Storage", unit: "MB" },
  exports: { label: "Exports a month", unit: "" },
  max_export_height: { label: "Export resolution", unit: "px high" },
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
    if (v !== saved[k]) changes[k] = v;
  }
  return { changes, error: "" };
}

/** "1.2 GB" style for storage shown in MB. */
export function mbText(mb: number): string {
  return mb >= 1024 ? `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB` : `${mb} MB`;
}
