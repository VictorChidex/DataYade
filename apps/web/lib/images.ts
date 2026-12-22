// AI pictures: wording helpers for GET /workspaces/{id}/images.
export type ImageJob = { id: string; prompt: string; negative: string; width: number; height: number; steps: number; seed: number;
  status: "queued" | "running" | "ready" | "failed"; error: string; asset_id: string; seconds: number; created_at: string };
export type ImageStatus = { ready: boolean; reason: string; licence: string; used: number; limit: number; jobs: ImageJob[] };

/** "3 of 5 pictures used this month" / "No pictures left this month (5 of 5)". */
export function allowanceText(used: number, limit: number): string {
  if (limit <= 0) return "Your plan doesn't include AI pictures";
  return used >= limit ? `No pictures left this month (${limit} of ${limit} used)` : `${used} of ${limit} picture${limit === 1 ? "" : "s"} used this month`;
}

/** Why the Make button is off, or "" when it can be pressed. */
export function blockedWhy(s: ImageStatus | null, prompt: string): string {
  if (!s) return "Loading…";
  if (!s.ready) return s.reason || "Image generation isn't set up on this computer";
  if (s.limit <= 0 || s.used >= s.limit) return allowanceText(s.used, s.limit);
  if (prompt.trim().length < 3) return "Describe the picture first";
  return "";
}

/** Whether any job is still waiting, so the list should keep checking. */
export const busy = (jobs: ImageJob[]) => jobs.some(j => j.status === "queued" || j.status === "running");

/** What a job's line says while it isn't a picture yet. */
export function jobState(j: ImageJob): string {
  return j.status === "queued" ? "Waiting…" : j.status === "running" ? "Making…" : j.status === "failed" ? j.error || "Failed" : `Made in ${j.seconds.toFixed(0)} s`;
}
