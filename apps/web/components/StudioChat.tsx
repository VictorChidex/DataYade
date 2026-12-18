"use client";
import { Room } from "livekit-client";
import { useEffect, useRef, useState } from "react";
import { addChat, CHAT_TOPIC, ChatMsg, chatTime, cleanChat, MAX_CHAT, sameSender } from "@/lib/chat";

/** Text chat for everyone in the live room. Messages go over the room's data channel; nothing is stored, so people
 * see only what is sent while they are in the room. */
export default function StudioChat({ room }: { room: Room }) {
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [draft, setDraft] = useState("");
  const [err, setErr] = useState("");
  const listRef = useRef<HTMLOListElement>(null);

  useEffect(() => {
    room.registerTextStreamHandler(CHAT_TOPIC, async (reader, { identity }) => {
      try {
        const text = cleanChat(await reader.readAll());
        const p = room.remoteParticipants.get(identity);
        setMsgs(l => addChat(l, { id: reader.info.id, from: identity, name: p?.name || identity, text, at: reader.info.timestamp || Date.now(), mine: false, host: identity.startsWith("host-") }));
      } catch { /* a message cut off by a dropped connection is skipped */ }
    });
    return () => room.unregisterTextStreamHandler(CHAT_TOPIC);
  }, [room]);

  useEffect(() => { const el = listRef.current; if (el) el.scrollTop = el.scrollHeight; }, [msgs]);

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const text = cleanChat(draft); if (!text) return;
    setErr("");
    try {
      const info = await room.localParticipant.sendText(text, { topic: CHAT_TOPIC });
      const me = room.localParticipant;
      setMsgs(l => addChat(l, { id: info.id, from: me.identity, name: me.name || me.identity, text, at: info.timestamp || Date.now(), mine: true, host: me.identity.startsWith("host-") }));
      setDraft("");
    } catch (x) { setErr(`Not sent: ${(x as Error).message}`); }
  }

  return (
    <section className="flex flex-col gap-2" data-testid="studio-chat" aria-label="Chat">
      <div className="uppercase tracking-wide text-mute">Chat</div>
      <ol ref={listRef} className="max-h-72 min-h-16 space-y-1 overflow-y-auto rounded border border-line bg-raised p-2" aria-live="polite" data-testid="chat-list">
        {!msgs.length && <li className="text-mute">No messages yet. Everyone in the room sees what you send here; messages are not saved.</li>}
        {msgs.map((m, i) => (
          <li key={m.id} data-testid="chat-msg" data-mine={m.mine}>
            {!sameSender(msgs[i - 1], m) && <div className="mt-1 flex items-baseline gap-1.5">
              <b className={m.mine ? "text-accent" : ""}>{m.mine ? "You" : m.name}</b>
              {m.host && <span className="rounded bg-panel px-1 text-[10px] uppercase text-mute">host</span>}
              <span className="text-[10px] text-mute">{chatTime(m.at)}</span></div>}
            <p className="whitespace-pre-wrap break-words">{m.text}</p>
          </li>))}
      </ol>
      <form onSubmit={send} className="flex gap-1">
        <textarea aria-label="Chat message" rows={2} maxLength={MAX_CHAT} value={draft} placeholder="Message everyone (Enter to send)"
          onChange={e => setDraft(e.target.value)}
          onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
          className="min-w-0 flex-1 resize-none rounded border border-line bg-raised p-1.5" />
        <button className="rounded bg-accent px-3 font-medium text-black disabled:opacity-40" disabled={!cleanChat(draft)}>Send</button>
      </form>
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
