/** Time actually recorded so far: from the start, less the pauses (and, while paused, up to the pause). */
export function recordedSeconds(r: { started_at: string; paused_at?: string | null; paused_s?: number }, now: number): number {
  const t = (s: string) => new Date(/Z|[+-]\d\d:?\d\d$/.test(s) ? s : s + "Z").getTime();
  const until = r.paused_at ? t(r.paused_at) : now;
  return Math.max(0, Math.floor((until - t(r.started_at)) / 1000 - (r.paused_s ?? 0)));
}
