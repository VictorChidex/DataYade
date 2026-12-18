/** What the studio host's browser remembers for a room, so a host who reloads the page or drops out and rejoins finds
 * the chat settings (mutes, slow mode, blocked words) and the Q&A list as they left them. Kept in this browser's
 * localStorage for HOST_MEMORY_HOURS after the last change, then forgotten. Nothing goes to the server. */
import type { Question } from "./qa.ts";
import { MAX_QUESTIONS } from "./qa.ts";
import { cleanWords, SLOW_MAX } from "./chat.ts";

export const HOST_MEMORY_HOURS = 12;
export type HostMemory = { muted: string[]; slow: number; words: string[]; questions: Question[]; voters: [string, string[]][]; at: number };
export const emptyHostMemory = (): HostMemory => ({ muted: [], slow: 0, words: [], questions: [], voters: [], at: 0 });
export const hostMemoryKey = (room: string) => `dy_host_${room}`;

const strs = (x: unknown, max: number) => (Array.isArray(x) ? x.filter((s): s is string => typeof s === "string").slice(0, max).map(s => s.slice(0, 128)) : []);

/** Reads saved memory, dropping anything malformed, and all of it once it is older than HOST_MEMORY_HOURS. */
export function parseHostMemory(raw: string | null, now: number): HostMemory {
  let o: Record<string, unknown>;
  try { o = JSON.parse(raw ?? ""); } catch { return emptyHostMemory(); }
  if (!o || typeof o !== "object" || typeof o.at !== "number" || now - o.at > HOST_MEMORY_HOURS * 3_600_000) return emptyHostMemory();
  const questions = (Array.isArray(o.questions) ? o.questions : []).filter((q): q is Question => !!q && typeof q === "object"
    && typeof q.id === "string" && typeof q.text === "string" && typeof q.name === "string"
    && typeof q.votes === "number" && typeof q.answered === "boolean" && typeof q.at === "number").slice(0, MAX_QUESTIONS);
  const ids = new Set(questions.map(q => q.id));
  const voters = (Array.isArray(o.voters) ? o.voters : [])
    .filter((v): v is [string, unknown] => Array.isArray(v) && typeof v[0] === "string" && ids.has(v[0]))
    .map(([id, who]): [string, string[]] => [id, strs(who, 1000)]);
  return {
    muted: strs(o.muted, 500).filter(x => !x.startsWith("host-")),
    slow: typeof o.slow === "number" && Number.isFinite(o.slow) ? Math.round(Math.min(SLOW_MAX, Math.max(0, o.slow))) : 0,
    words: cleanWords(strs(o.words, 100).join(",")),
    questions, voters, at: o.at,
  };
}

export function loadHostMemory(room: string, now = Date.now()): HostMemory {
  try { return parseHostMemory(typeof localStorage !== "undefined" ? localStorage.getItem(hostMemoryKey(room)) : null, now); }
  catch { return emptyHostMemory(); }
}

/** Saves part of the memory (the rest is kept) and restarts the HOST_MEMORY_HOURS clock. */
export function saveHostMemory(room: string, patch: Partial<Omit<HostMemory, "at">>, now = Date.now()) {
  try { if (typeof localStorage !== "undefined") localStorage.setItem(hostMemoryKey(room), JSON.stringify({ ...loadHostMemory(room, now), ...patch, at: now })); }
  catch { /* not remembered */ }
}
