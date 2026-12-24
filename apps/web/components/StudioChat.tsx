"use client";
import { Participant, Room, RoomEvent } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { loadHostMemory, saveHostMemory } from "@/lib/hostmemory";
import { addChat, CHAT_TOPIC, ChatMsg, chatTime, cleanChat, MAX_CHAT, MOD_TOPIC, readMod, removeChat, sameSender, showFrom, SLOW_CHOICES, slowOk, slowWait, cleanWords, maskWords, historyOf, mergeHistory, SYNC_REQUEST } from "@/lib/chat";
import Linkified from "@/components/Linkified";

/** Text chat for everyone in the live room. Messages go over the room's data channel; nothing is stored on the server.
 * Someone who joins late gets the last messages from the host's browser (HISTORY_MAX). The host can delete any message, turn a guest's chat off and set
 * slow mode (each browser drops a guest's messages that come too soon; the guest's own Send button counts down). */
/** onMuted reports the current mute list, so other panels (Q&A) can follow the host's decision. */
export default function StudioChat({ room, role = "guest", onMuted }: { room: Room; role?: "host" | "guest"; onMuted?: (s: ReadonlySet<string>) => void }) {
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [draft, setDraft] = useState("");
  const [err, setErr] = useState("");
  const [muted, setMuted] = useState<ReadonlySet<string>>(new Set());
  const mutedRef = useRef<ReadonlySet<string>>(muted);
  const [slow, setSlow] = useState(0);                      // slow mode: seconds between a guest's messages (0 = off)
  const slowRef = useRef(0);
  const [words, setWords] = useState<string[]>([]);         // blocked words, masked with asterisks in every browser
  const wordsRef = useRef<string[]>([]);
  const [wordsOpen, setWordsOpen] = useState(false);
  const [wordsDraft, setWordsDraft] = useState("");
  const lastFrom = useRef(new Map<string, number>());       // when each guest's last shown message arrived here
  const [lastSent, setLastSent] = useState<number | undefined>();
  const [now, setNow] = useState(() => Date.now());
  const listRef = useRef<HTMLOListElement>(null);
  const msgsRef = useRef<ChatMsg[]>([]);                   // what the host passes on to latecomers
  const restored = useRef(false);
  const host = role === "host";
  const me = room.localParticipant.identity;
  const iAmMuted = !host && muted.has(me);
  const wait = host ? 0 : slowWait(now, lastSent, slow);
  useEffect(() => {   // tick the guest's countdown while they wait
    if (!wait) return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [wait]);

  const sendMod = useCallback(async (msg: object, to?: string[]) => {
    try { await room.localParticipant.sendText(JSON.stringify(msg), { topic: MOD_TOPIC, ...(to ? { destinationIdentities: to } : {}) }); }
    catch (x) { setErr(`Not sent: ${(x as Error).message}`); }
  }, [room]);

  const applyMuted = useCallback((s: ReadonlySet<string>) => {
    mutedRef.current = s; setMuted(s); onMuted?.(s);
    setMsgs(l => (l.some(m => !showFrom(m.from, s)) ? l.filter(m => showFrom(m.from, s)) : l));   // hide what they already said
  }, [onMuted]);

  useEffect(() => {
    room.registerTextStreamHandler(CHAT_TOPIC, async (reader, { identity }) => {
      try {
        const text = cleanChat(await reader.readAll());
        if (!showFrom(identity, mutedRef.current)) return;            // the host turned this person's chat off
        const arrived = Date.now();
        if (!slowOk(identity, arrived, lastFrom.current.get(identity), slowRef.current)) return;   // too soon in slow mode
        lastFrom.current.set(identity, arrived);
        const p = room.remoteParticipants.get(identity);
        setMsgs(l => addChat(l, { id: reader.info.id, from: identity, name: p?.name || identity, text, at: reader.info.timestamp || Date.now(), mine: false, host: identity.startsWith("host-") }));
      } catch { /* a message cut off by a dropped connection is skipped */ }
    });
    room.registerTextStreamHandler(MOD_TOPIC, async (reader, { identity }) => {
      let text = "";
      try { text = await reader.readAll(); } catch { return; }
      if (host && text === SYNC_REQUEST) { joined({ identity } as Participant); return; }   // a guest's browser is ready: send them the state
      const m = readMod(text, identity);
      if (!m) return;
      if (m.type === "delete") setMsgs(l => removeChat(l, m.id));
      else if (m.type === "history") setMsgs(l => mergeHistory(l, m.lines, me, mutedRef.current));
      else if (m.type === "slow") { slowRef.current = m.seconds; setSlow(m.seconds); }
      else if (m.type === "words") { wordsRef.current = m.words; setWords(m.words); }
      else applyMuted(new Set(m.identities));
    });
    // someone joining gets the host's mute list, so a muted guest who rejoins is still muted
    const joined = (p: Participant) => {
      if (host && mutedRef.current.size) sendMod({ type: "muted", identities: [...mutedRef.current] }, [p.identity]);
      if (host && slowRef.current) sendMod({ type: "slow", seconds: slowRef.current }, [p.identity]);   // and the slow-mode setting
      if (host && wordsRef.current.length) sendMod({ type: "words", words: wordsRef.current }, [p.identity]);   // and the blocked words
      const lines = historyOf(msgsRef.current, mutedRef.current);
      if (host && lines.length) sendMod({ type: "history", lines }, [p.identity]);   // and what was said before they came
    };
    room.on(RoomEvent.ParticipantConnected, joined);
    // a guest asks the hosts once their chat is listening, so nothing sent before this panel was ready is missed
    const hosts = [...room.remoteParticipants.keys()].filter(id => id.startsWith("host-"));
    if (!host && hosts.length) room.localParticipant.sendText(SYNC_REQUEST, { topic: MOD_TOPIC, destinationIdentities: hosts }).catch(() => {});
    return () => { room.unregisterTextStreamHandler(CHAT_TOPIC); room.unregisterTextStreamHandler(MOD_TOPIC); room.off(RoomEvent.ParticipantConnected, joined); };
  }, [room, host, me, sendMod, applyMuted]);

  // a host who reloads or rejoins gets back their mutes, slow mode and blocked words, and tells the room again
  useEffect(() => {
    if (!host || !room.name) return;
    const m = loadHostMemory(room.name);
    if (m.muted.length) { applyMuted(new Set(m.muted)); sendMod({ type: "muted", identities: m.muted }); }
    if (m.slow) { slowRef.current = m.slow; setSlow(m.slow); sendMod({ type: "slow", seconds: m.slow }); }
    if (m.words.length) { wordsRef.current = m.words; setWords(m.words); sendMod({ type: "words", words: m.words }); }
    if (m.chat.length) setMsgs(l => mergeHistory(l, m.chat, me, new Set(m.muted)));
    restored.current = true;
  }, [room, host, me, applyMuted, sendMod]);

  // the host keeps the recent messages: for latecomers, and in this browser's memory in case of a reload
  useEffect(() => {
    msgsRef.current = msgs;
    if (host && room.name && restored.current) saveHostMemory(room.name, { chat: historyOf(msgs, mutedRef.current) });
  }, [msgs, host, room]);

  useEffect(() => { const el = listRef.current; if (el) el.scrollTop = el.scrollHeight; }, [msgs]);

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const text = cleanChat(draft); if (!text || iAmMuted || wait) return;
    setErr("");
    try {
      const info = await room.localParticipant.sendText(text, { topic: CHAT_TOPIC });
      const lp = room.localParticipant;
      setMsgs(l => addChat(l, { id: info.id, from: lp.identity, name: lp.name || lp.identity, text, at: info.timestamp || Date.now(), mine: true, host: lp.identity.startsWith("host-") }));
      setDraft("");
      if (!host) { const t = Date.now(); setLastSent(t); setNow(t); }
    } catch (x) { setErr(`Not sent: ${(x as Error).message}`); }
  }

  async function saveWords(e: React.FormEvent) {
    e.preventDefault();
    const list = cleanWords(wordsDraft);
    wordsRef.current = list; setWords(list); setWordsDraft(list.join(", ")); setWordsOpen(false); saveHostMemory(room.name, { words: list });
    await sendMod({ type: "words", words: list });
  }

  async function changeSlow(seconds: number) { slowRef.current = seconds; setSlow(seconds); saveHostMemory(room.name, { slow: seconds }); await sendMod({ type: "slow", seconds }); }

  async function del(m: ChatMsg) { setMsgs(l => removeChat(l, m.id)); await sendMod({ type: "delete", id: m.id }); }
  async function toggleMute(identity: string) {
    const next = new Set(mutedRef.current);
    if (next.has(identity)) next.delete(identity); else next.add(identity);
    applyMuted(next); saveHostMemory(room.name, { muted: [...next] }); await sendMod({ type: "muted", identities: [...next] });
  }

  const nameOf = (id: string) => room.remoteParticipants.get(id)?.name || msgs.find(m => m.from === id)?.name || id;

  return (
    <section className="flex flex-col gap-2" data-testid="studio-chat" aria-label="Chat">
      <div className="flex items-center gap-2"><span className="uppercase tracking-wide text-mute">Chat</span>
        {host && <label className="ml-auto flex items-center gap-1 text-mute" title="Guests can send one message every so often. Hosts are not slowed.">Slow mode
          <select aria-label="Slow mode" value={slow} onChange={e => changeSlow(+e.target.value)} className="rounded border border-line bg-raised px-1">
            {SLOW_CHOICES.map(s => <option key={s} value={s}>{s ? `${s} s` : "Off"}</option>)}</select></label>}
        {host && <button type="button" className="text-mute underline hover:text-ink" aria-expanded={wordsOpen} data-testid="words-toggle"
          onClick={() => { setWordsDraft(words.join(", ")); setWordsOpen(o => !o); }}>Blocked words{words.length ? ` (${words.length})` : ""}</button>}
        {!host && slow > 0 && <span className="ml-auto text-mute" data-testid="slow-note">Slow mode: one message every {slow} s</span>}</div>
      {host && wordsOpen && <form onSubmit={saveWords} className="flex flex-col gap-1 rounded border border-line bg-raised p-2">
        <label className="text-mute" htmlFor="chat-words">Words or phrases to hide, separated by commas. Everyone sees them as ***, in messages already sent too.</label>
        <textarea id="chat-words" aria-label="Blocked words" rows={2} value={wordsDraft} onChange={e => setWordsDraft(e.target.value)} className="resize-none rounded border border-line bg-panel p-1.5" />
        <div className="flex gap-2"><button className="rounded bg-accent px-3 font-medium text-black">Save</button>
          <button type="button" className="text-mute underline" onClick={() => setWordsOpen(false)}>Cancel</button></div></form>}
      <ol ref={listRef} className="max-h-72 min-h-16 space-y-1 overflow-y-auto rounded border border-line bg-raised p-2" aria-live="polite" data-testid="chat-list">
        {!msgs.length && <li className="text-mute">No messages yet. Everyone in the room sees what you send here; messages are not saved on the server.</li>}
        {msgs.map((m, i) => (
          <li key={m.id} data-testid="chat-msg" data-mine={m.mine} className="group">
            {!sameSender(msgs[i - 1], m) && <div className="mt-1 flex items-baseline gap-1.5">
              <b className={m.mine ? "text-accent" : ""}>{m.mine ? "You" : m.name}</b>
              {m.host && <span className="rounded bg-panel px-1 text-[10px] uppercase text-mute">host</span>}
              <span className="text-[10px] text-mute">{chatTime(m.at)}</span>
              {host && !m.host && <button className="ml-auto text-[10px] text-mute underline opacity-0 hover:text-accent focus:opacity-100 group-hover:opacity-100" onClick={() => toggleMute(m.from)}
                aria-label={`Turn off chat for ${m.name}`}>Mute</button>}</div>}
            <div className="flex items-start gap-1">
              <p className="min-w-0 flex-1 whitespace-pre-wrap break-words"><Linkified text={maskWords(m.text, words)} /></p>
              {host && <button className="text-[10px] text-mute underline opacity-0 hover:text-accent focus:opacity-100 group-hover:opacity-100" onClick={() => del(m)}
                aria-label={`Delete message: ${m.text.slice(0, 40)}`}>Delete</button>}</div>
          </li>))}
      </ol>
      {host && muted.size > 0 && <p className="text-mute" data-testid="muted-list">Chat off for {[...muted].map(id => (
        <button key={id} className="mr-1 underline hover:text-ink" onClick={() => toggleMute(id)} title="Turn their chat back on">{nameOf(id)} ✕</button>))}</p>}
      {iAmMuted ? <p className="rounded border border-line bg-raised p-2 text-mute" data-testid="chat-muted">The host has turned off your chat. You can still see messages, vote in polls and upvote questions.</p>
        : <form onSubmit={send} className="flex gap-1">
          <textarea aria-label="Chat message" rows={2} maxLength={MAX_CHAT} value={draft} placeholder="Message everyone (Enter to send)"
            onChange={e => setDraft(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
            className="min-w-0 flex-1 resize-none rounded border border-line bg-raised p-1.5" />
          <button className="rounded bg-accent px-3 font-medium text-black disabled:opacity-40" disabled={!cleanChat(draft) || wait > 0}
            data-testid="chat-send">{wait > 0 ? `${wait}s` : "Send"}</button>
        </form>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
