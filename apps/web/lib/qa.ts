/** Studio Q&A: anyone in the room asks a question, everyone can upvote (once each), the host marks questions answered
 * or removes them. The host's browser keeps the list and sends it to the room (topic QA_TOPIC); only a list from a host
 * identity ("host-…", set by the server in the room token) is shown. Who upvoted is not sent, only the count. Nothing goes
 * to the server; the host's browser remembers the list for a while (lib/hostmemory). */
export const QA_TOPIC = "dy.qa";
export const MAX_QUESTION_TEXT = 280;
export const MAX_QUESTIONS = 100;

export type Question = { id: string; text: string; name: string; votes: number; answered: boolean; at: number };
export type QaMsg =
  | { type: "ask"; text: string }
  | { type: "up"; id: string }
  | { type: "list"; questions: Question[] };

export const cleanQuestion = (t: string) => t.replace(/\s+/g, " ").trim().slice(0, MAX_QUESTION_TEXT).trim();

/** The host's state: questions plus who has upvoted what (kept only in the host's browser). */
export type QaState = { questions: Question[]; voters: Map<string, Set<string>> };
export const emptyQa = (): QaState => ({ questions: [], voters: new Map() });

/** Adds a question with no votes yet (the asker upvotes it like anyone else). Empty text is ignored; when full, the oldest answered question
 * (or else the oldest) makes room. */
export function ask(s: QaState, id: string, text: string, name: string, at: number): QaState {
  const t = cleanQuestion(text);
  if (!t || s.questions.some(q => q.id === id)) return s;
  let qs = s.questions;
  if (qs.length >= MAX_QUESTIONS) {
    const drop = qs.find(q => q.answered) ?? qs[0];
    qs = qs.filter(q => q !== drop); s.voters.delete(drop.id);
  }
  s.voters.set(id, new Set());
  return { questions: [...qs, { id, text: t, name: name.slice(0, 60) || "Guest", votes: 0, answered: false, at }], voters: s.voters };
}

/** One upvote per person per question; pressing again takes it back. Answered questions can't be upvoted. */
export function upvote(s: QaState, id: string, voter: string): QaState {
  const q = s.questions.find(x => x.id === id);
  if (!q || q.answered) return s;
  const set = s.voters.get(id) ?? new Set<string>();
  if (set.has(voter)) set.delete(voter); else set.add(voter);
  s.voters.set(id, set);
  return { questions: s.questions.map(x => (x.id === id ? { ...x, votes: set.size } : x)), voters: s.voters };
}

export function setAnswered(s: QaState, id: string, answered: boolean): QaState {
  return { questions: s.questions.map(q => (q.id === id ? { ...q, answered } : q)), voters: s.voters };
}

export function removeQuestion(s: QaState, id: string): QaState {
  s.voters.delete(id);
  return { questions: s.questions.filter(q => q.id !== id), voters: s.voters };
}

/** Open questions first, most upvoted first (older first on a tie); answered ones after, most recent first. */
export function sortQuestions(qs: Question[]): Question[] {
  return [...qs].sort((a, b) =>
    a.answered !== b.answered ? (a.answered ? 1 : -1)
      : a.answered ? b.at - a.at
        : b.votes - a.votes || a.at - b.at);
}

/** Reads a message from the room; anything malformed, or a list not sent by a host, is dropped. */
export function readQa(text: string, from: string): QaMsg | null {
  let m: unknown;
  try { m = JSON.parse(text); } catch { return null; }
  if (!m || typeof m !== "object") return null;
  const o = m as Record<string, unknown>;
  if (o.type === "ask") { const t = typeof o.text === "string" ? cleanQuestion(o.text) : ""; return t ? { type: "ask", text: t } : null; }
  if (o.type === "up") return typeof o.id === "string" && o.id ? { type: "up", id: o.id.slice(0, 64) } : null;
  if (o.type === "list" && from.startsWith("host-") && Array.isArray(o.questions)) {
    const questions: Question[] = [];
    for (const x of o.questions.slice(0, MAX_QUESTIONS)) {
      const q = x as Record<string, unknown>;
      if (!q || typeof q.id !== "string" || typeof q.text !== "string") continue;
      const text = cleanQuestion(q.text); if (!text) continue;
      questions.push({ id: q.id.slice(0, 64), text, name: typeof q.name === "string" ? q.name.slice(0, 60) : "Guest",
        votes: Number.isInteger(q.votes) && (q.votes as number) >= 0 ? (q.votes as number) : 0, answered: q.answered === true,
        at: typeof q.at === "number" && Number.isFinite(q.at) ? q.at : 0 });
    }
    return { type: "list", questions };
  }
  return null;
}
