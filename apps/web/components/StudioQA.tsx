"use client";
import { Participant, Room, RoomEvent } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { showFrom } from "@/lib/chat";
import { loadHostMemory, saveHostMemory } from "@/lib/hostmemory";
import { ask, cleanQuestion, emptyQa, MAX_QUESTION_TEXT, QA_TOPIC, QaState, Question, readQa, removeQuestion, setAnswered, sortQuestions, upvote } from "@/lib/qa";

/** Questions from the room. Anyone asks and upvotes; the host's browser keeps the list (and remembers it for 12 hours,
 * lib/hostmemory), marks questions answered and removes them. Nothing goes to the server. */
/** muted: guests the host turned the chat off for; they can still upvote but not ask. */
export default function StudioQA({ room, role, muted = new Set() }: { room: Room; role: "host" | "guest"; muted?: ReadonlySet<string> }) {
  const host = role === "host";
  const [questions, setQuestions] = useState<Question[]>([]);
  const [mineUp, setMineUp] = useState<Set<string>>(new Set());   // what I upvoted (for the button state)
  const [draft, setDraft] = useState("");
  const [err, setErr] = useState("");
  const state = useRef<QaState>(emptyQa());
  const mutedRef = useRef(muted); mutedRef.current = muted;
  const iAmMuted = !host && muted.has(room.localParticipant.identity);

  const broadcast = useCallback(async (to?: string[]) => {
    try { await room.localParticipant.sendText(JSON.stringify({ type: "list", questions: state.current.questions }), { topic: QA_TOPIC, ...(to ? { destinationIdentities: to } : {}) }); }
    catch (x) { setErr(`Not sent: ${(x as Error).message}`); }
  }, [room]);

  /** Host only: change the list, show it, send it to everyone. */
  const apply = useCallback((next: QaState) => {
    if (next === state.current) return;
    state.current = next; setQuestions(next.questions); broadcast();
    saveHostMemory(room.name, { questions: next.questions, voters: [...next.voters].map(([id, who]) => [id, [...who]]) });
  }, [broadcast, room]);

  // a host who reloads or rejoins gets the question list back and sends it to the room again
  useEffect(() => {
    if (!host || !room.name) return;
    const m = loadHostMemory(room.name);
    if (!m.questions.length) return;
    const voters = new Map(m.voters.map(([id, who]) => [id, new Set(who)]));
    state.current = { questions: m.questions, voters }; setQuestions(m.questions);
    const me = room.localParticipant.identity;
    setMineUp(new Set([...voters].filter(([, who]) => who.has(me)).map(([id]) => id)));
    broadcast();
  }, [room, host, broadcast]);

  useEffect(() => {
    room.registerTextStreamHandler(QA_TOPIC, async (reader, { identity }) => {
      let text = "";
      try { text = await reader.readAll(); } catch { return; }
      const m = readQa(text, identity);
      if (!m) return;
      if (m.type === "list" && !host) setQuestions(m.questions);
      else if (host && m.type === "ask") {
        if (!showFrom(identity, mutedRef.current)) return;   // the host turned this person's chat off
        const name = room.remoteParticipants.get(identity)?.name || "Guest";
        apply(ask(state.current, crypto.randomUUID(), m.text, name, Date.now()));
      } else if (host && m.type === "up") apply(upvote(state.current, m.id, identity));
    });
    const joined = (p: Participant) => { if (host && state.current.questions.length) broadcast([p.identity]); };
    room.on(RoomEvent.ParticipantConnected, joined);
    return () => { room.unregisterTextStreamHandler(QA_TOPIC); room.off(RoomEvent.ParticipantConnected, joined); };
  }, [room, host, apply, broadcast]);

  const hosts = () => Array.from(room.remoteParticipants.values()).map(p => p.identity).filter(i => i.startsWith("host-"));

  async function toHost(msg: object): Promise<boolean> {
    const to = hosts();
    if (!to.length) { setErr("The host isn't in the room right now, so questions can't be collected."); return false; }
    try { await room.localParticipant.sendText(JSON.stringify(msg), { topic: QA_TOPIC, destinationIdentities: to }); setErr(""); return true; }
    catch (x) { setErr(`Not sent: ${(x as Error).message}`); return false; }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const text = cleanQuestion(draft); if (!text) return;
    if (host) { const lp = room.localParticipant; apply(ask(state.current, crypto.randomUUID(), text, lp.name || "Host", Date.now())); setDraft(""); return; }
    if (await toHost({ type: "ask", text })) setDraft("");
  }

  async function up(q: Question) {
    const flip = (s: Set<string>) => { const n = new Set(s); if (n.has(q.id)) n.delete(q.id); else n.add(q.id); return n; };
    if (host) { apply(upvote(state.current, q.id, room.localParticipant.identity)); setMineUp(flip); return; }
    if (await toHost({ type: "up", id: q.id })) setMineUp(flip);
  }

  const shown = sortQuestions(questions);
  const open = questions.filter(q => !q.answered).length;

  return (
    <section className="space-y-2 border-t border-line pt-3" data-testid="studio-qa" aria-label="Questions">
      <div className="flex items-baseline gap-2"><span className="uppercase tracking-wide text-mute">Q&amp;A</span>
        {questions.length > 0 && <span className="text-mute" data-testid="qa-count">{open} open</span>}</div>
      {iAmMuted ? <p className="text-mute" data-testid="qa-muted">The host has turned off your chat, so you can't ask questions right now. You can still upvote.</p> :
      <form onSubmit={submit} className="flex gap-1">
        <input aria-label="Your question" maxLength={MAX_QUESTION_TEXT} value={draft} onChange={e => setDraft(e.target.value)}
          placeholder={host ? "Add a question" : "Ask the host a question"} className="min-w-0 flex-1 rounded border border-line bg-raised p-1.5" />
        <button className="rounded bg-accent px-3 font-medium text-black disabled:opacity-40" disabled={!cleanQuestion(draft)}>Ask</button>
      </form>}
      {!questions.length && <p className="text-mute">{host ? "Questions from guests show here, most upvoted first." : "No questions yet. Upvote the ones you want answered."}</p>}
      <ol className="space-y-1" data-testid="qa-list">
        {shown.map(q => (
          <li key={q.id} data-testid="qa-item" data-answered={q.answered} className={`flex items-start gap-2 rounded border border-line p-1.5 ${q.answered ? "opacity-60" : "bg-raised"}`}>
            <button onClick={() => up(q)} disabled={q.answered} aria-pressed={mineUp.has(q.id)} aria-label={`Upvote: ${q.text.slice(0, 40)}`}
              className={`flex w-8 shrink-0 flex-col items-center rounded border px-1 leading-tight ${mineUp.has(q.id) ? "border-accent text-accent" : "border-line"} disabled:cursor-default`}>
              <span aria-hidden>▲</span><span className="tabular-nums" data-testid="qa-votes">{q.votes}</span></button>
            <div className="min-w-0 flex-1">
              <p className="break-words">{q.text}</p>
              <p className="text-[10px] text-mute">{q.name}{q.answered ? " · answered" : ""}</p>
              {host && <div className="mt-0.5 flex gap-2 text-[10px]">
                <button className="underline hover:text-ink" onClick={() => apply(setAnswered(state.current, q.id, !q.answered))}>{q.answered ? "Reopen" : "Mark answered"}</button>
                <button className="underline hover:text-accent" onClick={() => apply(removeQuestion(state.current, q.id))} aria-label={`Remove question: ${q.text.slice(0, 40)}`}>Remove</button></div>}
            </div>
          </li>))}
      </ol>
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
