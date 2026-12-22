// The rundown's show clock: pure maths over the server's timestamps, so every screen shows the same thing.
export type TimedStep = { minutes?: number | null };

/** Seconds as "m:ss" or "h:mm:ss" (whole seconds, never negative). */
export function clockText(sec: number): string {
  const s = Math.max(0, Math.floor(sec)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** Where the show stands at `now` (ms, already corrected to server time):
 * - step: time on the current step, its planned length (null = none) and whether it has run over;
 * - show: time since step 1 was run and the planned total (null when no step has a length);
 * - behind: seconds behind plan (negative = ahead), from when the current step actually started versus the sum of
 *   the planned lengths before it, plus any overrun on the current step. Steps without a length count as 0. */
export function rundownClock(steps: TimedStep[], at: number, showStarted: string | null, stepStarted: string | null, now: number) {
  if (at < 0 || !showStarted || !stepStarted) return null;
  const show0 = Date.parse(showStarted), step0 = Date.parse(stepStarted);
  if (Number.isNaN(show0) || Number.isNaN(step0)) return null;
  const mins = (i: number) => Number(steps[i]?.minutes) || 0;
  const stepElapsed = Math.max(0, (now - step0) / 1000);
  const planned = steps[at]?.minutes ? mins(at) * 60 : null;
  const hasPlan = steps.some(s => s.minutes);
  let plannedBefore = 0;
  for (let i = 0; i < at; i++) plannedBefore += mins(i) * 60;
  const behind = (step0 - show0) / 1000 - plannedBefore + (planned != null ? Math.max(0, stepElapsed - planned) : 0);
  return {
    step: { elapsed: stepElapsed, planned, over: planned != null && stepElapsed > planned },
    show: { elapsed: Math.max(0, (now - show0) / 1000), planned: hasPlan ? steps.reduce((t, _, i) => t + mins(i) * 60, 0) : null },
    behind: hasPlan ? behind : null,
  };
}

/** A step set to move on by itself: how many seconds until it does (0 = now), or null when the current step doesn't
 * (not started, not automatic, no length, or the last step). `now` is in server time (ms). */
export function autoMoveIn(steps: (TimedStep & { auto?: boolean })[], at: number, stepStarted: string | null, now: number): number | null {
  const st = steps[at];
  if (at < 0 || at + 1 >= steps.length || !st?.auto || !st.minutes || !stepStarted) return null;
  const t0 = Date.parse(stepStarted);
  if (Number.isNaN(t0)) return null;
  return Math.max(0, st.minutes * 60 - (now - t0) / 1000);
}
