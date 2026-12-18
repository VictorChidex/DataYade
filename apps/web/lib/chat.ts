/** Studio chat: text messages sent over the live room's data channel (LiveKit text streams). Nothing is stored on the
 * server: people see the messages sent while they are in the room. */
export const CHAT_TOPIC = "lk.chat";
export const MAX_CHAT = 500;   // characters in one message
export const KEEP_CHAT = 200;  // messages kept on screen

export type ChatMsg = { id: string; from: string; name: string; text: string; at: number; mine: boolean; host: boolean };

/** The message as it will be sent: trimmed, at most 3 lines in a row blank-free, cut to MAX_CHAT; "" = nothing to send. */
export function cleanChat(text: string): string {
  return text.replace(/\r\n?/g, "\n").replace(/\n{3,}/g, "\n\n").trim().slice(0, MAX_CHAT).trim();
}

/** Adds a message in time order, ignoring one already shown (same id) and keeping only the newest KEEP_CHAT. */
export function addChat(list: ChatMsg[], m: ChatMsg): ChatMsg[] {
  if (!m.text || list.some(x => x.id === m.id)) return list;
  const out = [...list, m];
  if (out.length > 1 && out[out.length - 2].at > m.at) out.sort((a, b) => a.at - b.at);
  return out.length > KEEP_CHAT ? out.slice(out.length - KEEP_CHAT) : out;
}

/** "14:05" in the viewer's own time. */
export function chatTime(at: number): string {
  const d = new Date(at);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// ---------------- moderation (host only) ----------------
/** The host can delete a message for everyone and turn a guest's chat off. Moderation messages count only when they
 * come from a host identity ("host-…", set by the server in the room token); every browser in the room drops chat
 * from people the host has muted, and a muted guest's own send box is turned off. */
export const MOD_TOPIC = "dy.chatmod";
export type ModMsg = { type: "delete"; id: string } | { type: "muted"; identities: string[] } | { type: "slow"; seconds: number } | { type: "words"; words: string[] }
  | { type: "history"; lines: ChatLine[] };

/** Slow mode: guests may send one message every this many seconds (0 = off). Hosts are never slowed. */
export const SLOW_CHOICES = [0, 5, 10, 30, 60] as const;
export const SLOW_MAX = 300;
/** Network delay can bring two messages sent N seconds apart a little closer; this much is forgiven. */
export const SLOW_GRACE_MS = 1000;

export function readMod(text: string, from: string): ModMsg | null {
  if (!from.startsWith("host-")) return null;
  let m: unknown;
  try { m = JSON.parse(text); } catch { return null; }
  if (!m || typeof m !== "object") return null;
  const o = m as Record<string, unknown>;
  if (o.type === "delete" && typeof o.id === "string" && o.id) return { type: "delete", id: o.id.slice(0, 128) };
  if (o.type === "muted" && Array.isArray(o.identities))
    return { type: "muted", identities: o.identities.filter((x): x is string => typeof x === "string" && !x.startsWith("host-")).slice(0, 500).map(x => x.slice(0, 128)) };
  if (o.type === "slow" && typeof o.seconds === "number" && Number.isFinite(o.seconds))
    return { type: "slow", seconds: Math.round(Math.min(SLOW_MAX, Math.max(0, o.seconds))) };
  if (o.type === "history") return { type: "history", lines: readLines(o.lines) };
  if (o.type === "words" && Array.isArray(o.words))
    return { type: "words", words: cleanWords(o.words.filter((x): x is string => typeof x === "string").join(",")) };
  return null;
}

/** The chat list after a host deletes a message. */
export const removeChat = (list: ChatMsg[], id: string): ChatMsg[] => (list.some(m => m.id === id) ? list.filter(m => m.id !== id) : list);

/** Whether a received chat message should be shown: not from someone the host has muted (hosts can't be muted). */
export const showFrom = (identity: string, muted: ReadonlySet<string>) => identity.startsWith("host-") || !muted.has(identity);

/** Messages in a row from the same person within 2 minutes share one name line. */
export function sameSender(prev: ChatMsg | undefined, m: ChatMsg): boolean {
  return !!prev && prev.from === m.from && m.at - prev.at < 120_000;
}

/** Slow mode, checked by every browser: whether a message from `identity` received at `now` is shown, given when that
 * person's last shown message arrived. Hosts and slow mode off always pass. */
export function slowOk(identity: string, now: number, last: number | undefined, seconds: number): boolean {
  if (!seconds || identity.startsWith("host-") || last === undefined) return true;
  return now - last >= seconds * 1000 - SLOW_GRACE_MS;
}

/** Whole seconds a guest still has to wait before their next message (0 = can send now). */
export function slowWait(now: number, lastSent: number | undefined, seconds: number): number {
  if (!seconds || lastSent === undefined) return 0;
  return Math.max(0, Math.ceil((lastSent + seconds * 1000 - now) / 1000));
}

// ---------------- word filter (host sets, every browser masks) ----------------
export const MAX_WORDS = 100;
/** The host's blocked-word list from what they typed: split on commas and new lines, trimmed, lower-cased, no duplicates,
 * each at most 40 characters, at most MAX_WORDS. Phrases ("two words") are allowed. */
export function cleanWords(text: string): string[] {
  const out: string[] = [];
  for (const w of text.split(/[,\n]/)) {
    const x = w.trim().replace(/\s+/g, " ").toLowerCase().slice(0, 40);
    if (x && !out.includes(x)) out.push(x);
    if (out.length >= MAX_WORDS) break;
  }
  return out;
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** Replaces each blocked word or phrase, as a whole word in any letter case, with asterisks of the same length.
 * "class" does not mask "classic"; host messages are masked too, so everyone sees the same chat. */
export function maskWords(text: string, words: readonly string[]): string {
  if (!words.length) return text;
  const re = new RegExp(`(?<![\\p{L}\\p{N}])(?:${[...words].sort((a, b) => b.length - a.length).map(w => escapeRe(w).replace(/ /g, "\\s+")).join("|")})(?![\\p{L}\\p{N}])`, "giu");
  return text.replace(re, m => "*".repeat(m.length));
}

// ---------------- recent chat for people who join late ----------------
/** The host's browser sends someone who joins (or asks, with SYNC_REQUEST) the last HISTORY_MAX messages it has, so a
 * latecomer sees what was just said. Only the host's copy counts; nothing is stored on the server. */
export const HISTORY_MAX = 50;
export const SYNC_REQUEST = "sync";   // a guest's browser asks the host for the chat settings and recent messages
export type ChatLine = { id: string; from: string; name: string; text: string; at: number };

/** A received list of lines, dropping anything malformed or empty, oldest first, at most HISTORY_MAX. */
export function readLines(x: unknown): ChatLine[] {
  if (!Array.isArray(x)) return [];
  return x.filter((l): l is ChatLine => !!l && typeof l === "object" && typeof l.id === "string" && !!l.id && typeof l.from === "string"
      && typeof l.name === "string" && typeof l.text === "string" && typeof l.at === "number" && Number.isFinite(l.at))
    .map(l => ({ id: l.id.slice(0, 128), from: l.from.slice(0, 128), name: l.name.slice(0, 80), text: cleanChat(l.text), at: l.at }))
    .filter(l => l.text).sort((a, b) => a.at - b.at).slice(-HISTORY_MAX);
}

/** The lines to send: the newest HISTORY_MAX messages on screen, leaving out anyone muted. */
export const historyOf = (list: readonly ChatMsg[], muted: ReadonlySet<string>): ChatLine[] =>
  list.filter(m => showFrom(m.from, muted)).slice(-HISTORY_MAX).map(({ id, from, name, text, at }) => ({ id, from, name, text, at }));

/** Adds received history to what is already shown (messages already there are not repeated); mine = sent by `me`. */
export function mergeHistory(list: ChatMsg[], lines: readonly ChatLine[], me: string, muted: ReadonlySet<string>): ChatMsg[] {
  return lines.filter(l => showFrom(l.from, muted))
    .reduce((acc, l) => addChat(acc, { ...l, mine: l.from === me, host: l.from.startsWith("host-") }), list);
}

