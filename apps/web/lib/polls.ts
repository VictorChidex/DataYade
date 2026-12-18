/** Studio polls: the host asks, everyone in the room votes once (and may change their vote), results update live.
 * Messages go over the room's data channel (topic POLL_TOPIC). Only the host's browser counts votes, and only
 * messages from a host identity ("host-…", set by the server in the room token) can show a poll. Votes are anonymous
 * to everyone: only totals are sent. Nothing is stored. */
export const POLL_TOPIC = "dy.poll";
export const MAX_OPTIONS = 6;
export const MAX_QUESTION = 140;
export const MAX_OPTION = 60;

export type Poll = { id: string; question: string; options: string[]; counts: number[]; closed: boolean };
export type PollMsg = { type: "poll"; poll: Poll } | { type: "vote"; pollId: string; option: number };

export const isHost = (identity: string) => identity.startsWith("host-");

/** A new poll from the host's form, or what is wrong with it. Blank options are dropped; duplicates are refused. */
export function makePoll(id: string, question: string, options: string[]): { poll?: Poll; error: string } {
  const q = question.trim().slice(0, MAX_QUESTION);
  const opts = options.map(o => o.trim().slice(0, MAX_OPTION)).filter(Boolean);
  if (!q) return { error: "Write a question" };
  if (opts.length < 2) return { error: "Give at least 2 answers" };
  if (opts.length > MAX_OPTIONS) return { error: `At most ${MAX_OPTIONS} answers` };
  if (new Set(opts.map(o => o.toLowerCase())).size !== opts.length) return { error: "Two answers are the same" };
  return { poll: { id, question: q, options: opts, counts: opts.map(() => 0), closed: false }, error: "" };
}

/** The host's tally: one vote per person, the latest one counts. Votes for another poll, a closed poll or a
 * missing answer are ignored. Returns the poll with fresh counts. */
export function vote(poll: Poll, votes: Map<string, number>, voter: string, option: number, pollId: string): Poll {
  if (pollId !== poll.id || poll.closed || !Number.isInteger(option) || option < 0 || option >= poll.options.length) return poll;
  votes.set(voter, option);
  return { ...poll, counts: tally(poll.options.length, votes) };
}

export function tally(n: number, votes: Map<string, number>): number[] {
  const c = Array.from({ length: n }, () => 0);
  for (const v of votes.values()) if (v >= 0 && v < n) c[v]++;
  return c;
}

/** Share of the votes, rounded so the shown percentages add up to 100 (largest remainders). */
export function percents(counts: number[]): number[] {
  const total = counts.reduce((a, b) => a + b, 0);
  if (!total) return counts.map(() => 0);
  const raw = counts.map(c => (c * 100) / total), out = raw.map(Math.floor);
  let left = 100 - out.reduce((a, b) => a + b, 0);
  const order = raw.map((r, i) => [r - Math.floor(r), i] as const).sort((a, b) => b[0] - a[0]);
  for (const [, i] of order) { if (left <= 0) break; out[i]++; left--; }
  return out;
}

/** Reads a message from the room; anything malformed (or a poll not sent by a host) is dropped. */
export function readMsg(text: string, from: string): PollMsg | null {
  let m: unknown;
  try { m = JSON.parse(text); } catch { return null; }
  if (!m || typeof m !== "object") return null;
  const o = m as Record<string, unknown>;
  if (o.type === "vote") {
    return typeof o.pollId === "string" && Number.isInteger(o.option) ? { type: "vote", pollId: o.pollId.slice(0, 64), option: o.option as number } : null;
  }
  if (o.type === "poll" && isHost(from)) {
    const p = o.poll as Record<string, unknown> | undefined;
    if (!p || typeof p.id !== "string" || typeof p.question !== "string" || !Array.isArray(p.options) || !Array.isArray(p.counts)) return null;
    const options = p.options.filter((x): x is string => typeof x === "string").slice(0, MAX_OPTIONS).map(x => x.slice(0, MAX_OPTION));
    const counts = p.counts.slice(0, options.length).map(x => (Number.isInteger(x) && (x as number) >= 0 ? (x as number) : 0));
    if (options.length < 2 || counts.length !== options.length) return null;
    return { type: "poll", poll: { id: p.id.slice(0, 64), question: p.question.slice(0, MAX_QUESTION), options, counts, closed: p.closed === true } };
  }
  return null;
}
