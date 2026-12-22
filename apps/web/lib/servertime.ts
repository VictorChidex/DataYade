// The server's clock for timed things on the stage (countdown, clips) and the rundown. Every screen asks the server
// for the time and works out how far its own clock is off, so a wrong computer clock no longer moves anything.

/** How far the server's clock is ahead of ours (ms), from a request sent at t0 and answered at t1 (our clock):
 * the server's reply is taken to be from the middle of the round trip. */
export function offsetFrom(t0: number, serverIso: string, t1: number): number | null {
  const s = Date.parse(serverIso);
  return Number.isNaN(s) || t1 < t0 ? null : Math.round(s - (t0 + t1) / 2);
}

/** Of several samples, the one with the shortest round trip (the least uncertain). */
export function bestOffset(samples: { offset: number; rtt: number }[]): number | null {
  return samples.length ? samples.reduce((a, b) => (b.rtt < a.rtt ? b : a)).offset : null;
}

let offset = 0;
let started = "";
/** Now, on the server's clock (ms). Before the first answer it is this computer's clock. */
export const serverNow = () => Date.now() + offset;
export const clockOffset = () => offset;

/** Start keeping in step with the API at `apiBase` (…/api/v1): three quick samples now, one every 5 minutes after,
 * and three fresh ones whenever the page is shown again.
 * Safe to call from every component; only the first call per address starts anything. */
export function syncServerTime(apiBase: string): void {
  if (typeof window === "undefined" || started === apiBase) return;
  started = apiBase;
  const samples: { offset: number; rtt: number }[] = [];
  const once = async () => {
    const t0 = Date.now();
    try {
      const r = await fetch(`${apiBase}/system/time`, { cache: "no-store" });
      const t1 = Date.now();
      const o = offsetFrom(t0, (await r.json()).now, t1);
      if (o === null) return;
      samples.push({ offset: o, rtt: t1 - t0 });
      if (samples.length > 6) samples.shift();
      offset = bestOffset(samples) ?? offset;
    } catch { /* offline for a moment: keep the last offset */ }
  };
  const burst = async () => { for (let i = 0; i < 3; i++) await once(); };
  burst();
  window.setInterval(once, 5 * 60_000);
  // back from sleep or another tab: this computer's clock may have jumped, so start again from fresh samples
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") { samples.length = 0; burst(); } });
}
