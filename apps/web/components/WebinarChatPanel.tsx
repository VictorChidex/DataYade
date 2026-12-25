"use client";
// Studio (host side): the audience chat of the webinar on this studio. Read along, reply as yourself, hide messages.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import ChatReactions from "@/components/ChatReactions";
import { ChatLikes, ChatMessage, mergeChat, quoteLine, reactionStrip, setLikes, withLikes } from "@/lib/webinar";
import Linkified from "@/components/Linkified";

type Web = { id: string; title: string; status: "scheduled" | "live" | "ended"; starts_at: string };

export default function WebinarChatPanel({ ws, studio }: { ws: string; studio: string }) {
  const [web, setWeb] = useState<Web | null>(null);
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [text, setText] = useState(""); const [err, setErr] = useState("");
  const [replyTo, setReplyTo] = useState<ChatMessage | null>(null);
  const last = useRef(0);
  const [react, setReact] = useState<ReturnType<typeof reactionStrip>>([]);
  const reactSeq = useRef(-1);

  useEffect(() => {   // the live webinar on this studio (chat is only open while live)
    const pick = () => api<Web[]>(`/workspaces/${ws}/webinars?studio_id=${studio}`).then(list => setWeb(list.find(w => w.status === "live") ?? null)).catch(() => {});
    pick(); const t = setInterval(pick, 30000); return () => clearInterval(t);
  }, [ws, studio]);
  const base = web ? `/workspaces/${ws}/webinars/${web.id}/chat` : "";
  useEffect(() => { last.current = 0; setMsgs([]); }, [base]);
  const load = useCallback(() => { if (base) api<{ messages: ChatMessage[]; reactions?: Record<string, ChatLikes> }>(`${base}?after=${last.current}`).then(r => setMsgs(l => {
    const n = withLikes(mergeChat(l, r.messages), r.reactions); last.current = n.length ? n[n.length - 1].id : last.current; return n; })).catch(e => setErr(e.message)); }, [base]);
  useEffect(() => { load(); const t = setInterval(load, 3000); return () => clearInterval(t); }, [load]);

  useEffect(() => {   // how the audience is reacting: totals, with the last few seconds' taps highlighted
    if (!web) return;
    reactSeq.current = -1; setReact([]);
    const url = `/workspaces/${ws}/webinars/${web.id}/reactions`;
    const poll = () => api<{ counts: Record<string, number>; totals: Record<string, number>; seq: number; choices: string[] }>(`${url}?after=${reactSeq.current}`)
      .then(r => { reactSeq.current = r.seq; setReact(reactionStrip(r.choices, r.totals, r.counts)); }).catch(() => {});
    poll(); const t = setInterval(poll, 3000); return () => clearInterval(t);
  }, [ws, web?.id]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!web) return null;
  async function send(e: React.FormEvent) {
    e.preventDefault();
    try { const m = await api<ChatMessage>(base, { method: "POST", body: JSON.stringify({ text, ...(replyTo ? { reply_to: replyTo.id } : {}) }) }); setText(""); setReplyTo(null); setMsgs(l => mergeChat(l, [m])); setErr(""); }
    catch (x) { setErr((x as Error).message); }
  }
  const hide = (m: ChatMessage, hidden: boolean) => api<ChatMessage>(`${base}/${m.id}`, { method: "PATCH", body: JSON.stringify({ hidden }) })
    .then(n => setMsgs(l => l.map(x => x.id === n.id ? n : x))).catch(e => setErr(e.message));
  const like = (m: ChatMessage, emoji: string) => api<ChatLikes>(`${base}/${m.id}/react`, { method: "POST", body: JSON.stringify({ emoji }) })
    .then(l => setMsgs(x => setLikes(x, m.id, l))).catch(e => setErr(e.message));
  return (
    <section className="space-y-2 border-t border-line pt-3 text-sm" data-testid="webinar-chat">
      <div className="flex items-center gap-2"><h3 className="font-medium">Audience chat</h3><span className="text-xs text-mute">{web.title} · live</span></div>
      <div className="flex flex-wrap gap-2 text-xs" data-testid="host-reactions" title="Audience reactions so far (since the server last started); highlighted ones came in the last few seconds">
        {react.length ? react.map(r => <span key={r.emoji} className={`rounded px-1.5 py-0.5 ${r.recent ? "bg-accent/20 text-accent" : "bg-raised text-mute"}`}>
          {r.emoji} {r.total}{r.recent ? ` +${r.recent}` : ""}</span>) : <span className="text-mute">No reactions yet.</span>}
      </div>
      <ul className="max-h-60 space-y-1 overflow-y-auto">
        {msgs.map(m => <li key={m.id} className={`group flex gap-2 ${m.hidden ? "opacity-50 line-through" : ""}`}>
          <span className="min-w-0 flex-1">{m.reply_to && <span className="block truncate border-l-2 border-line pl-1.5 text-xs text-mute" data-testid="chat-quote">↪ {quoteLine(m.reply_to)}</span>}<span className={`mr-1 font-medium ${m.host ? "text-accent" : ""}`}>{m.name}</span><Linkified text={m.text} />
            <ChatReactions likes={m.reactions} can={!m.hidden} name={m.name} onToggle={e => like(m, e)} /></span>
          {!m.hidden && <button className="text-xs text-mute underline" aria-label={`Reply to ${m.name}`} onClick={() => setReplyTo(m)}>Reply</button>}
          {!m.host && <button className="text-xs text-mute underline" onClick={() => hide(m, !m.hidden)}>{m.hidden ? "Show" : "Hide"}</button>}
        </li>)}
        {!msgs.length && <li className="text-xs text-mute">No messages yet.</li>}
      </ul>
      {replyTo && <p className="flex items-center gap-2 text-xs text-mute"><span className="truncate">Replying to {quoteLine({ id: replyTo.id, name: replyTo.name, host: replyTo.host, text: replyTo.text })}</span>
        <button className="underline" aria-label="Don't reply" onClick={() => setReplyTo(null)}>✕</button></p>}
      <form onSubmit={send} className="flex gap-2">
        <input required maxLength={300} value={text} onChange={e => setText(e.target.value)} placeholder="Reply to everyone" aria-label="Host chat message" className="flex-1 rounded border border-line bg-raised px-2 py-1" />
        <button disabled={!text.trim()} className="rounded bg-accent px-3 text-xs font-medium text-black disabled:opacity-50">Send</button>
      </form>
      {err && <p className="text-xs text-accent">{err}</p>}
    </section>
  );
}
