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
