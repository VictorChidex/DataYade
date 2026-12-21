// Rule-based production director: feature whoever is speaking, without flicker.
// A new speaker has to hold the floor for `hold` ms, and cuts are at least `gap` ms apart, so a cough or a quick
// "mm-hm" doesn't cause a cut. Silence keeps the current shot.

export type Director = { current: string | null; candidate: string | null; since: number; lastCut: number };
export const START: Director = { current: null, candidate: null, since: 0, lastCut: -Infinity };
export const HOLD_MS = 1500;
export const GAP_MS = 4000;

/** speakers: identities loudest first (LiveKit's active speakers); eligible: who may be featured (on stage). */
export function step(d: Director, speakers: string[], eligible: string[], now: number, hold = HOLD_MS, gap = GAP_MS): { d: Director; cut: string | null } {
  const ok = new Set(eligible);
  const top = speakers.find(s => ok.has(s)) ?? null;
  const currentGone = d.current !== null && !ok.has(d.current);
  if (!top) return { d: { ...d, candidate: null }, cut: null };
  if (top === d.current) return { d: { ...d, candidate: null }, cut: null };
  const cand = d.candidate === top ? d : { ...d, candidate: top, since: now };
  const held = now - cand.since >= hold || currentGone || d.current === null;
  if (held && (now - d.lastCut >= gap || currentGone || d.current === null))
    return { d: { current: top, candidate: null, since: now, lastCut: now }, cut: top };
  return { d: cand, cut: null };
}
