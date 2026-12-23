// What the editor's export bar says: the percentage done and, once there's enough to go on, roughly how long is left.

export type ExportJob = { status: string; progress: number; ahead?: number; error?: string };
/** When this browser first saw the export running, and how far along it was then (the estimate is measured from there). */
export type Seen = { at: number; progress: number };

/** "about 40 s left", "about 3 min left", "about 1 h 5 min left". */
export function timeLeft(seconds: number): string {
  if (!isFinite(seconds) || seconds < 0) return "";
  if (seconds < 60) return `about ${Math.max(5, Math.round(seconds / 5) * 5)} s left`;
  const m = Math.round(seconds / 60);
  return m < 60 ? `about ${m} min left` : `about ${Math.floor(m / 60)} h ${m % 60} min left`;
}

/** Seconds left at the speed seen so far, or null while that isn't known well enough (under 3 s or 2% of progress). */
export function secondsLeft(seen: Seen | null, progress: number, now: number): number | null {
  if (!seen) return null;
  const dt = (now - seen.at) / 1000, dp = progress - seen.progress;
  if (dt < 3 || dp < 0.02 || progress >= 1) return null;
  return (1 - progress) * dt / dp;
}

/** Where the estimate starts: kept while the export runs; started again if the progress goes back (an export that was
 *  started over after a server restart) or the export isn't running. */
export function nextSeen(prev: Seen | null, job: ExportJob, now: number): Seen | null {
  if (job.status !== "running") return null;
  if (!prev || job.progress < prev.progress) return { at: now, progress: job.progress };
  return prev;
}

/** The export bar's words, e.g. "Exporting 37% · about 1 min left". */
export function exportLabel(job: ExportJob, seen: Seen | null, now: number): string {
  const pct = Math.min(100, Math.max(0, Math.floor(job.progress * 100)));
  switch (job.status) {
    case "queued": return job.ahead ? `Export waiting: ${job.ahead} export${job.ahead === 1 ? "" : "s"} ahead of yours` : "Export starting…";
    case "running": {
      if (pct >= 99) return "Exporting 99% · finishing the file…";
      const left = secondsLeft(seen, job.progress, now);
      return `Exporting ${pct}%` + (left !== null ? ` · ${timeLeft(left)}` : "");
    }
    case "done": return "Export done: 100%";
    case "failed": return "Export failed";
    case "cancelled": return "Export cancelled";
    default: return `Export: ${job.status}`;
  }
}
