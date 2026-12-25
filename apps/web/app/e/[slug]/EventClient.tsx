"use client";
// Public event page: no account needed. Register, then watch live (a hidden, watch-only seat in the studio's room,
// showing the same composed picture as the stream) or the replay afterwards.
import { Room, RoomEvent } from "livekit-client";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import SceneStage, { partsFromRoom } from "@/components/SceneStage";
import { BASE } from "@/lib/api";
import { serverNow, syncServerTime } from "@/lib/servertime";
import { DEFAULT_STAGE, parseStage } from "@/lib/stage";
import ChatReactions from "@/components/ChatReactions";
import { AudienceQuestion, calendarLinks, ChatLikes, ChatMessage, scoreLine, setLikes, withLikes, EventInfo, quoteLine, ics, mergeChat, myPicks, toFloat, pickToken, Poll, pollPercents, startsIn, togglePick, zoneAt } from "@/lib/webinar";
import Linkified from "@/components/Linkified";

type Watch = { mode: "live"; url: string; token: string; name: string } | { mode: "replay"; src: string; name: string } | { mode: "wait"; status: string; name: string } | { mode: "waitlist"; status: string; name: string; position: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, { ...init, headers: init?.body ? { "Content-Type": "application/json" } : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? "Check your name and email." : `Request failed (${r.status})`);
  return j as T;
}

/** Questions for the host: ask, see what others asked (first names only), upvote. Refreshes every 5 s. */
function Questions({ slug, token }: { slug: string; token: string }) {
  const [qs, setQs] = useState<AudienceQuestion[]>([]);
  const [canAsk, setCanAsk] = useState(false);
  const [text, setText] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const load = useCallback(() => call<{ questions: AudienceQuestion[]; can_ask: boolean }>(`/events/${slug}/questions?t=${encodeURIComponent(token)}`)
    .then(r => { setQs(r.questions); setCanAsk(r.can_ask); }).catch(() => {}), [slug, token]);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);
  async function ask(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try { await call(`/events/${slug}/questions`, { method: "POST", body: JSON.stringify({ token, text }) }); setText(""); await load(); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  const vote = (q: AudienceQuestion) => call(`/events/${slug}/questions/${q.id}/vote`, { method: "POST", body: JSON.stringify({ token }) }).then(load).catch(x => setErr((x as Error).message));
  if (!canAsk && !qs.length) return null;
  return (
    <section className="space-y-3 rounded-lg border border-line bg-panel p-4 text-sm" data-testid="questions">
      <h2 className="font-medium">Questions</h2>
      {canAsk && <form onSubmit={ask} className="flex gap-2">
        <input required maxLength={500} value={text} onChange={e => setText(e.target.value)} placeholder="Ask the host a question" aria-label="Your question" className="flex-1 rounded-md border border-line bg-raised px-3 py-2" />
        <button disabled={busy || !text.trim()} className="rounded-md bg-accent px-4 font-medium text-black disabled:opacity-50">Ask</button>
      </form>}
      {canAsk && <p className="text-xs text-mute">Everyone watching sees your question with your first name.</p>}
      {err && <p className="text-xs text-accent" role="alert">{err}</p>}
      <ul className="space-y-2">
        {qs.map(q => <li key={q.id} className="flex items-start gap-3" data-testid="question">
          <button onClick={() => vote(q)} aria-pressed={!!q.voted} title={q.voted ? "Take your upvote back" : "Upvote: you'd like this answered too"}
            className={`min-w-10 rounded border px-2 py-1 text-xs ${q.voted ? "border-accent text-accent" : "border-line"}`}>▲ {q.votes}</button>
          <div><div className="text-xs text-mute">{q.mine ? "You" : q.name}{q.status === "answered" ? " · answered" : ""}</div><p className="whitespace-pre-wrap">{q.text}</p></div>
        </li>)}
        {!qs.length && <li className="text-xs text-mute">No questions yet.</li>}
      </ul>
    </section>
  );
}

/** Emoji reactions over the live picture: tap to send, everyone's float up from the bottom (checked every 2 s). */
function Reactions({ slug, token }: { slug: string; token: string }) {
  const [choices, setChoices] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const seq = useRef(-1);
  const mine = useRef<Record<string, number>>({});
  const layer = useRef<HTMLDivElement>(null);
  const float = useCallback((emoji: string) => {
    const host = layer.current;
    if (!host) return;
    const el = document.createElement("span");
    el.textContent = emoji;
    el.setAttribute("data-testid", "floating-reaction");
    el.style.cssText = `position:absolute;bottom:8px;left:${10 + Math.random() * 80}%;font-size:28px;pointer-events:none`;
    host.appendChild(el);
    const a = el.animate([{ transform: "translateY(0)", opacity: 1 }, { transform: `translateY(-${160 + Math.random() * 80}px)`, opacity: 0 }],
      { duration: 2200 + Math.random() * 800, delay: Math.random() * 600, easing: "ease-out", fill: "forwards" });
    a.onfinish = () => el.remove();
  }, []);
  useEffect(() => {
    const load = () => call<{ counts: Record<string, number>; seq: number; choices: string[] }>(`/events/${slug}/reactions?t=${encodeURIComponent(token)}&after=${seq.current}`)
      .then(r => { setChoices(r.choices); seq.current = r.seq; for (const [e, n] of toFloat(r.counts, mine.current)) for (let i = 0; i < n; i++) float(e); }).catch(() => {});
    load(); const t = setInterval(load, 2000); return () => clearInterval(t);
  }, [slug, token, float]);
  const send = (e: string) => call(`/events/${slug}/react`, { method: "POST", body: JSON.stringify({ token, emoji: e }) })
    .then(() => { setErr(""); mine.current[e] = (mine.current[e] ?? 0) + 1; float(e); }).catch(x => setErr((x as Error).message));
  return <>
    <div ref={layer} aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden" />
    <div className="flex flex-wrap items-center gap-1" data-testid="reaction-bar">
      {choices.map(e => <button key={e} onClick={() => send(e)} aria-label={`React ${e}`} className="rounded-full border border-line px-2 py-1 text-lg hover:bg-raised">{e}</button>)}
      {err && <span className="text-xs text-accent">{err}</span>}
    </div>
  </>;
}

/** Live chat among registered viewers and the host: first names only, refreshed every 3 s while it's open. */
function Chat({ slug, token }: { slug: string; token: string }) {
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [replyTo, setReplyTo] = useState<ChatMessage | null>(null);
  const last = useRef(0);
  const box = useRef<HTMLUListElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const load = useCallback(() => call<{ messages: ChatMessage[]; removed: number[]; open: boolean; reactions?: Record<string, ChatLikes> }>(`/events/${slug}/chat?t=${encodeURIComponent(token)}&after=${last.current}`)
    .then(r => { setOpen(r.open); setMsgs(l => { const n = withLikes(mergeChat(l, r.messages, r.removed), r.reactions); last.current = n.length ? n[n.length - 1].id : last.current; return n; }); })
    .catch(() => {}), [slug, token]);
  useEffect(() => { load(); const t = setInterval(load, 3000); return () => clearInterval(t); }, [load]);
  useEffect(() => {   // stay at the bottom unless they scrolled up to read
    const el = box.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 80) el.scrollTop = el.scrollHeight;
  }, [msgs]);
  async function send(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try { const m = await call<ChatMessage>(`/events/${slug}/chat`, { method: "POST", body: JSON.stringify({ token, text, ...(replyTo ? { reply_to: replyTo.id } : {}) }) }); setText(""); setReplyTo(null); setMsgs(l => mergeChat(l, [m])); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  const like = (m: ChatMessage, emoji: string) => call<ChatLikes>(`/events/${slug}/chat/${m.id}/react`, { method: "POST", body: JSON.stringify({ token, emoji }) })
    .then(l => setMsgs(x => setLikes(x, m.id, l))).catch(x => setErr((x as Error).message));
  if (!open && !msgs.length) return null;
  return (
    <section className="space-y-2 rounded-lg border border-line bg-panel p-4 text-sm" data-testid="chat">
      <h2 className="font-medium">Chat</h2>
      <ul ref={box} className="max-h-64 space-y-1 overflow-y-auto">
        {msgs.map(m => <li key={m.id} data-testid="chat-message" className="group">{m.reply_to && <span className="block truncate border-l-2 border-line pl-1.5 text-xs text-mute" data-testid="chat-quote">↪ {quoteLine(m.reply_to)}</span>}
          <span className={`mr-1 font-medium ${m.host ? "text-accent" : ""}`}>{m.mine ? "You" : m.name}{m.host ? " (host)" : ""}</span><Linkified text={m.text} />
          {open && !m.mine && <button className="ml-2 text-xs text-mute underline opacity-60 hover:opacity-100 group-hover:opacity-100" aria-label={`Reply to ${m.name}`}
            onClick={() => { setReplyTo(m); input.current?.focus(); }}>Reply</button>}
          <ChatReactions likes={m.reactions} can={open} name={m.mine ? "your message" : m.name} onToggle={e => like(m, e)} /></li>)}
        {!msgs.length && <li className="text-xs text-mute">Say hello.</li>}
      </ul>
      {open && replyTo && <p className="flex items-center gap-2 text-xs text-mute" data-testid="replying-to">
        <span className="truncate">Replying to {quoteLine({ id: replyTo.id, name: replyTo.name, host: replyTo.host, text: replyTo.text })}</span>
        <button className="underline" aria-label="Don't reply" onClick={() => setReplyTo(null)}>✕</button></p>}
      {open ? <form onSubmit={send} className="flex gap-2">
        <input ref={input} required maxLength={300} value={text} onChange={e => setText(e.target.value)} placeholder="Message everyone" aria-label="Chat message" className="flex-1 rounded-md border border-line bg-raised px-3 py-2" />
        <button disabled={busy || !text.trim()} className="rounded-md bg-accent px-4 font-medium text-black disabled:opacity-50">Send</button>
      </form> : <p className="text-xs text-mute">The chat is closed.</p>}
      {open && <p className="text-xs text-mute">Everyone watching sees your messages with your first name.</p>}
      {err && <p className="text-xs text-accent" role="alert">{err}</p>}
    </section>
  );
}

/** The host's polls: vote while open (changeable), see the results after voting or once it's closed. Refreshes every 5 s. */
function Polls({ slug, token }: { slug: string; token: string }) {
  const [polls, setPolls] = useState<Poll[]>([]);
  const [score, setScore] = useState<{ right: number; of: number } | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => call<{ polls: Poll[]; score?: { right: number; of: number } }>(`/events/${slug}/polls?t=${encodeURIComponent(token)}`)
    .then(r => { setPolls(r.polls); setScore(r.score ?? null); }).catch(() => {}), [slug, token]);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);
  const vote = (p: Poll, i: number) => call<Poll>(`/events/${slug}/polls/${p.id}/vote`, { method: "POST", body: JSON.stringify(p.multi ? { token, options: togglePick(p, i) } : { token, option: i }) })
    .then(n => { setErr(""); setPolls(ps => ps.map(x => x.id === n.id ? n : x)); }).catch(x => setErr((x as Error).message));
  if (!polls.length) return null;
  return (
    <section className="space-y-4 rounded-lg border border-line bg-panel p-4 text-sm" data-testid="polls">
      <div className="flex items-baseline gap-2"><h2 className="font-medium">Polls</h2>
        {scoreLine(score) && <span className="text-xs text-ok" data-testid="quiz-score">{scoreLine(score)}</span>}</div>
      {err && <p className="text-xs text-accent" role="alert">{err}</p>}
      {polls.map(p => {
        const pc = p.counts ? pollPercents(p) : null, mine = myPicks(p), right = new Set(p.correct ?? []);
        return <div key={p.id} className="space-y-2" data-testid="poll">
          <div className="flex items-baseline gap-2"><p className="font-medium">{p.question}</p>
            <span className="text-xs text-mute">{p.status === "closed" ? "Closed" : "Open"}{p.quiz ? " · quiz" : ""}{p.multi ? " · pick any" : ""}{pc ? ` · ${p.total} ${p.multi ? "voter" : "vote"}${p.total === 1 ? "" : "s"}` : ""}</span></div>
          <ul className="space-y-1">
            {p.options.map((o, i) => <li key={i}>
              <button disabled={p.status !== "open"} onClick={() => vote(p, i)} aria-pressed={mine.includes(i)}
                className={`relative w-full overflow-hidden rounded border px-3 py-2 text-left disabled:cursor-default ${right.has(i) ? "border-ok" : mine.includes(i) ? "border-accent" : "border-line"}`}>
                {pc && <span aria-hidden className="absolute inset-y-0 left-0 bg-accent/20" style={{ width: `${pc[i]}%` }} />}
                <span className="relative flex justify-between gap-3"><span>{o}{mine.includes(i) ? " ✓" : ""}{right.has(i) ? <span className="ml-2 text-xs font-medium text-ok">right answer</span> : null}</span>{pc && <span className="text-mute">{pc[i]}%</span>}</span>
              </button>
            </li>)}
          </ul>
          {p.quiz && p.status === "closed" && <p className="text-xs" data-testid="quiz-result">{p.got_it == null ? "You didn't answer this one." : p.got_it ? "🎉 You got it right!" : `Not this time: the answer was ${p.options.filter((_, i) => right.has(i)).join(", ")}.`}</p>}
          {p.quiz && p.status === "open" && <p className="text-xs text-mute">A quiz: the right answer shows when the host closes it.</p>}
          {p.status === "open" && !mine.length && <p className="text-xs text-mute">{p.multi ? "Pick all that apply to see the results. " : "Vote to see the results. "}You can change your answer while the poll is open.</p>}
          {p.status === "open" && p.multi && mine.length > 0 && <p className="text-xs text-mute">Tap an answer again to take it off; percentages are of the people who voted.</p>}
        </div>;
      })}
    </section>
  );
}

export default function EventPage() {
  const { slug } = useParams<{ slug: string }>();
  const key = `dy.event.${slug}`;
  const [ev, setEv] = useState<EventInfo | null>(null);
  const [err, setErr] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [watch, setWatch] = useState<Watch | null>(null);
  const [name, setName] = useState(""); const [email, setEmail] = useState(""); const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => serverNow());
  const [joined, setJoined] = useState(false);
  const roomRef = useRef<Room | null>(null);
  const [, bump] = useState(0);
  const [stage, setStage] = useState(DEFAULT_STAGE);

  const load = useCallback(async () => {
    try { setEv(await call<EventInfo>(`/events/${slug}`)); } catch (e) { setErr((e as Error).message); }
  }, [slug]);

  useEffect(() => {   // the link's secret moves into this browser and out of the address bar
    const t = pickToken(location.search, localStorage.getItem(key));
    if (t) { localStorage.setItem(key, t); setToken(t); }
    if (location.search) history.replaceState(null, "", location.pathname);
    load();
  }, [key, load]);

  const check = useCallback(async () => {
    if (!token) return;
    try { setWatch(await call<Watch>(`/events/${slug}/watch`, { method: "POST", body: JSON.stringify({ token }) })); }
    catch (e) { setErr((e as Error).message); localStorage.removeItem(key); setToken(null); }
  }, [token, slug, key]);
  useEffect(() => { check(); }, [check]);

  // until it is live (or over), look again every 10 s; the countdown ticks every second
  useEffect(() => {
    syncServerTime(BASE);   // the countdown to the start follows the server's clock, not the viewer's
    const t = setInterval(() => setNow(serverNow()), 1000);
    const p = setInterval(() => { if (!joined) { load(); check(); } }, 10000);
    return () => { clearInterval(t); clearInterval(p); };
  }, [load, check, joined]);

  useEffect(() => () => { roomRef.current?.disconnect(); }, []);

  // attendance: "still watching" every 30 s while the live view is open, or while the replay plays
  const [replayPlaying, setReplayPlaying] = useState(false);
  const beatMode = joined ? "live" : watch?.mode === "replay" && replayPlaying ? "replay" : null;
  useEffect(() => {
    if (!beatMode || !token) return;
    const beat = (left = false) => { call(`/events/${slug}/heartbeat`, { method: "POST", body: JSON.stringify({ token, mode: beatMode, left }) }).catch(() => {}); };
    beat();
    const t = setInterval(beat, 30000);
    return () => { clearInterval(t); beat(true); };
  }, [beatMode, token, slug]);

  async function register(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await call<{ token: string }>(`/events/${slug}/register`, { method: "POST", body: JSON.stringify({ name, email, ...(ev ? zoneAt(ev.starts_at) : {}) }) });
      localStorage.setItem(key, r.token); setToken(r.token);
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }

  async function join() {   // a click first, so the browser lets the sound play
    if (watch?.mode !== "live") return;
    const room = new Room({ adaptiveStream: false, dynacast: false });   // always the best layer: the stage is drawn scaled, which fools size-based picking
    roomRef.current = room;
    const refresh = () => bump(x => x + 1);
    for (const e of [RoomEvent.ParticipantConnected, RoomEvent.ParticipantDisconnected, RoomEvent.TrackSubscribed, RoomEvent.TrackUnsubscribed,
      RoomEvent.TrackMuted, RoomEvent.TrackUnmuted, RoomEvent.TrackPublished, RoomEvent.ParticipantNameChanged]) room.on(e, refresh);
    room.on(RoomEvent.RoomMetadataChanged, md => setStage(parseStage(md)));
    room.on(RoomEvent.Disconnected, () => { setJoined(false); roomRef.current = null; check(); load(); });
    try { await room.connect(watch.url, watch.token); setStage(parseStage(room.metadata)); setJoined(true); refresh(); }
    catch { setErr("Couldn't reach the live stream. Try again in a moment."); }
  }

  const leave = () => { roomRef.current?.disconnect(); };
  async function cancel() {   // deletes their sign-up (name, email, questions, votes) and forgets the link here
    if (!token || !confirm("Cancel your registration? Your name, email, questions and votes are deleted and your link stops working. You can sign up again while registration is open.")) return;
    try {
      await call(`/events/${slug}/cancel`, { method: "POST", body: JSON.stringify({ token }) });
      localStorage.removeItem(key); setToken(null); setWatch(null); setErr(""); load();
    } catch (x) { setErr((x as Error).message); }
  }
  const when = ev ? new Date(ev.starts_at) : null;
  const pageUrl = typeof location !== "undefined" ? location.origin + location.pathname : "";
  const countdown = ev && ev.status === "scheduled" ? startsIn(ev.starts_at, now) : "";
  const addToCalendar = () => {
    if (!ev) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([ics(ev, pageUrl)], { type: "text/calendar" })); a.download = "event.ics"; a.click();
  };

  if (!ev) return <main className="mx-auto max-w-xl p-8 text-sm">{err ? <p className="text-accent">{err}</p> : "Loading…"}</main>;
  return (
    <main className="mx-auto max-w-4xl space-y-5 p-6" data-testid="event-page">
      <header className="space-y-1">
        {ev.host && <div className="text-xs uppercase tracking-wide text-mute">{ev.host} presents</div>}
        <h1 className="text-2xl font-semibold">{ev.title}</h1>
        <div className="text-sm text-mute">{when!.toLocaleString(undefined, { dateStyle: "full", timeStyle: "short" })} · {ev.duration_minutes} min
          {ev.status === "live" && <span className="ml-2 rounded bg-accent px-1.5 py-0.5 text-xs font-semibold text-black">LIVE NOW</span>}
          {ev.status === "ended" && <span className="ml-2 rounded border border-line px-1.5 py-0.5 text-xs">Ended</span>}
          {countdown && <span className="ml-2" data-testid="countdown">Starts {countdown}</span>}</div>
        {ev.status !== "ended" && (() => { const cal = calendarLinks(ev, pageUrl); return <div className="flex flex-wrap gap-3 text-xs text-mute" data-testid="calendar-links">
          <span>Add to calendar:</span>
          <a className="underline" href={cal.google} target="_blank" rel="noopener noreferrer">Google</a>
          <a className="underline" href={cal.outlook} target="_blank" rel="noopener noreferrer">Outlook.com</a>
          <a className="underline" href={cal.office} target="_blank" rel="noopener noreferrer">Microsoft 365</a>
          <button className="underline" onClick={addToCalendar} title="An .ics file for Apple Calendar, Outlook on the desktop and others">Other (.ics)</button>
        </div>; })()}
      </header>
      {ev.description && <p className="whitespace-pre-wrap text-sm">{ev.description}</p>}

      {joined ? <section className="space-y-2" data-testid="live-view">
        <div className="relative space-y-2">
          <div className="overflow-hidden rounded-lg border border-line bg-black"><SceneStage state={stage} parts={partsFromRoom(roomRef.current, false)} apiBase={BASE} playAudio /></div>
          {token && <Reactions slug={slug} token={token} />}
        </div>
        <button className="text-xs text-mute underline" onClick={leave}>Leave</button>
      </section>
        : watch?.mode === "replay" ? <section className="space-y-2" data-testid="replay">
          <h2 className="text-sm font-medium">Replay</h2>
          <video controls className="w-full rounded-lg bg-black" src={BASE.replace(/\/api\/v1$/, "") + watch.src}
            onPlay={() => setReplayPlaying(true)} onPause={() => setReplayPlaying(false)} onEnded={() => setReplayPlaying(false)} />
        </section>
        : token ? <section className="rounded-lg border border-line bg-panel p-4 text-sm" data-testid="registered">
          {watch?.mode === "waitlist" ? <p data-testid="waitlisted">You&apos;re on the waiting list{watch.name ? `, ${watch.name}` : ""}: number {watch.position} in line. If a seat opens up you&apos;ll move up automatically and get an email; this page updates too.</p>
            : <p>You&apos;re registered{watch?.name ? `, ${watch.name}` : ""}. Your personal link was emailed to you; this browser remembers it too.</p>}
          {watch?.mode === "waitlist" ? null : watch?.mode === "live" ? <button className="mt-3 rounded-md bg-accent px-4 py-2 font-medium text-black" onClick={join}>Watch live now</button>
            : <p className="mt-2 text-mute">{ev.status === "ended" ? "This event has ended. If the host shares a replay, it will appear here." : "Come back at the start time: a Watch live button appears here when the host opens the doors."}</p>}
          {ev.status !== "ended" && <button className="mt-3 block text-xs text-mute underline" onClick={cancel}>Cancel my registration</button>}
        </section>
        : ev.can_register ? <form onSubmit={register} className="space-y-3 rounded-lg border border-line bg-panel p-4" data-testid="register">
          <h2 className="text-sm font-medium">{ev.waitlist ? "Join the waiting list" : "Register to watch"}</h2>
          {ev.waitlist && <p className="text-xs text-mute">This event is full. If a seat opens up you&apos;ll move up automatically and get an email.</p>}
          <input required maxLength={80} value={name} onChange={e => setName(e.target.value)} placeholder="Your name" aria-label="Your name" className="w-full rounded-md border border-line bg-raised px-3 py-2 text-sm" />
          <input required type="email" maxLength={254} value={email} onChange={e => setEmail(e.target.value)} placeholder="Email" aria-label="Email" className="w-full rounded-md border border-line bg-raised px-3 py-2 text-sm" />
          <p className="text-xs text-mute">Used to send your personal link. The host sees your name and email.</p>
          <button disabled={busy} className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-black">{ev.waitlist ? "Join the waiting list" : "Register"}</button>
        </form>
        : <p className="text-sm text-mute">{ev.registration_note || "Registration is closed."}</p>}
      {token && <Chat slug={slug} token={token} />}
      {token && <Polls slug={slug} token={token} />}
      {token && <Questions slug={slug} token={token} />}
      {err && <p className="text-sm text-accent" role="alert">{err}</p>}
    </main>
  );
}
