"use client";
import { Participant, Room, RoomEvent } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { loadHostMemory, saveHostMemory } from "@/lib/hostmemory";
import { isHost, makePoll, MAX_OPTIONS, MAX_OPTION, MAX_QUESTION, percents, Poll, POLL_TOPIC, readMsg, vote } from "@/lib/polls";

/** A live poll for the studio. The host writes it and counts the votes in their browser; everyone sees the totals
 * update. Votes are anonymous; nothing goes to the server (the host's browser remembers the poll for a while). */
export default function StudioPoll({ room, role }: { room: Room; role: "host" | "guest" }) {
  const [poll, setPoll] = useState<Poll | null>(null);
  const [mine, setMine] = useState<number | null>(null);
  const [draft, setDraft] = useState<{ question: string; options: string[] } | null>(null);
  const [err, setErr] = useState("");
  const votes = useRef(new Map<string, number>());
  const pollRef = useRef<Poll | null>(null);
  const host = role === "host";

  const send = useCallback(async (p: Poll, to?: string[]) => {
    try { await room.localParticipant.sendText(JSON.stringify({ type: "poll", poll: p }), { topic: POLL_TOPIC, ...(to ? { destinationIdentities: to } : {}) }); }
    catch (x) { setErr(`Poll not sent: ${(x as Error).message}`); }
  }, [room]);

  const show = useCallback((p: Poll) => {
    pollRef.current = p; setPoll(p);
    if (host) saveHostMemory(room.name, { poll: p, pollVotes: [...votes.current] });   // remembered across a host reload
  }, [host, room]);

  // a host who reloads or rejoins gets the poll and its votes back, and shows it to the room again
  useEffect(() => {
    if (!host || !room.name) return;
    const m = loadHostMemory(room.name);
    if (!m.poll) return;
    votes.current = new Map(m.pollVotes);
    const own = votes.current.get(room.localParticipant.identity);
    setMine(own ?? null); show(m.poll); send(m.poll);
  }, [room, host, show, send]);

  useEffect(() => {
    room.registerTextStreamHandler(POLL_TOPIC, async (reader, { identity }) => {
      let text = "";
      try { text = await reader.readAll(); } catch { return; }
      const m = readMsg(text, identity);
      if (!m) return;
      if (m.type === "poll" && !host) {
        if (pollRef.current?.id !== m.poll.id) setMine(null);   // a new poll: the old vote doesn't carry over
        show(m.poll);
      } else if (m.type === "vote" && host && pollRef.current) {
        const next = vote(pollRef.current, votes.current, identity, m.option, m.pollId);
        if (next !== pollRef.current) { show(next); send(next); }
      }
    });
    // someone joining while a poll is up sees it straight away
    const joined = (p: Participant) => { if (host && pollRef.current) send(pollRef.current, [p.identity]); };
    room.on(RoomEvent.ParticipantConnected, joined);
    return () => { room.unregisterTextStreamHandler(POLL_TOPIC); room.off(RoomEvent.ParticipantConnected, joined); };
  }, [room, host, send, show]);

  async function start(e: React.FormEvent) {
    e.preventDefault(); if (!draft) return;
    const { poll: p, error } = makePoll(crypto.randomUUID(), draft.question, draft.options);
    if (!p) { setErr(error); return; }
    setErr(""); votes.current = new Map(); setMine(null); setDraft(null); show(p); await send(p);
  }

  async function choose(i: number) {
    const p = pollRef.current; if (!p || p.closed) return;
    setMine(i);
    if (host) { const next = vote(p, votes.current, room.localParticipant.identity, i, p.id); show(next); await send(next); return; }
    const hosts = Array.from(room.remoteParticipants.values()).map(x => x.identity).filter(isHost);
    if (!hosts.length) { setErr("The host isn't in the room, so votes can't be counted right now."); return; }
    try { await room.localParticipant.sendText(JSON.stringify({ type: "vote", pollId: p.id, option: i }), { topic: POLL_TOPIC, destinationIdentities: hosts }); setErr(""); }
    catch (x) { setErr(`Vote not sent: ${(x as Error).message}`); }
  }

  async function end() { const p = pollRef.current; if (!p) return; const closed = { ...p, closed: true }; show(closed); await send(closed); }

  const pct = poll ? percents(poll.counts) : [];
  const total = poll ? poll.counts.reduce((a, b) => a + b, 0) : 0;
  const btn = "rounded border border-line bg-raised px-2 py-1 hover:border-accent";

  return (
    <section className="space-y-2 border-t border-line pt-3" data-testid="studio-poll" aria-label="Poll">
      <div className="flex items-center gap-2"><span className="uppercase tracking-wide text-mute">Poll</span>
        {host && !draft && <button className="ml-auto underline hover:text-ink" onClick={() => { setErr(""); setDraft({ question: "", options: ["", ""] }); }}>{poll ? "New poll" : "Ask a question"}</button>}</div>

      {host && draft && <form onSubmit={start} className="space-y-1.5" data-testid="poll-form">
        <input aria-label="Poll question" autoFocus maxLength={MAX_QUESTION} placeholder="Question" value={draft.question}
          onChange={e => setDraft({ ...draft, question: e.target.value })} className="w-full rounded border border-line bg-raised p-1.5" />
        {draft.options.map((o, i) => <input key={i} aria-label={`Answer ${i + 1}`} maxLength={MAX_OPTION} placeholder={`Answer ${i + 1}`} value={o}
          onChange={e => setDraft({ ...draft, options: draft.options.map((x, j) => (j === i ? e.target.value : x)) })} className="w-full rounded border border-line bg-raised p-1.5" />)}
        <div className="flex items-center gap-2">
          {draft.options.length < MAX_OPTIONS && <button type="button" className="underline" onClick={() => setDraft({ ...draft, options: [...draft.options, ""] })}>+ Answer</button>}
          <button type="button" className="ml-auto underline" onClick={() => setDraft(null)}>Cancel</button>
          <button className="rounded bg-accent px-3 py-1 font-medium text-black">Start poll</button></div>
        <p className="text-mute">Everyone in the room can vote once (they can change their vote). Votes are anonymous; only totals are shown.</p>
      </form>}

      {poll && <div className="space-y-1.5" data-testid="poll-view">
        <p className="font-medium">{poll.question}</p>
        {poll.options.map((o, i) => (
          <button key={i} disabled={poll.closed} onClick={() => choose(i)} aria-pressed={mine === i} data-testid="poll-option"
            className={`relative block w-full overflow-hidden rounded border px-2 py-1 text-left ${mine === i ? "border-accent" : "border-line"} ${poll.closed ? "cursor-default" : "hover:border-accent"}`}>
            <span className="absolute inset-y-0 left-0 bg-accent/25" style={{ width: `${pct[i]}%` }} aria-hidden />
            <span className="relative flex justify-between gap-2"><span>{o}{mine === i ? " ✓" : ""}</span><span className="tabular-nums text-mute">{pct[i]}% · {poll.counts[i]}</span></span>
          </button>))}
        <div className="flex items-center gap-2 text-mute"><span data-testid="poll-total">{total} vote{total === 1 ? "" : "s"}{poll.closed ? " · poll ended" : ""}</span>
          {host && !poll.closed && <button className={`${btn} ml-auto`} onClick={end}>End poll</button>}</div>
      </div>}
      {!poll && !draft && <p className="text-mute">{host ? "Ask the room a question; guests vote from their side panel." : "No poll right now."}</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
