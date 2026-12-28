"use client";
// Dashboard: schedule webinars on a studio, open/close them, pick a replay, see who registered.
import QrCode from "@/components/QrCode";
import { copyText } from "@/lib/copyText";
import { useCallback, useEffect, useState } from "react";
import { api, Asset, download } from "@/lib/api";
import { boardPlaces, QuizBoard, reactionsText, toLocalInput } from "@/lib/webinar";
import { cleanWords, MAX_WORDS } from "@/lib/chat";

type Web = { id: string; studio_id: string; slug: string; title: string; description: string; starts_at: string; duration_minutes: number;
  status: "scheduled" | "live" | "ended"; registration_open: boolean; reminders: boolean; replay_email: boolean; max_attendees: number; replay_asset_id: string | null; chat_words?: string[]; registrations: number; waitlisted: number; cancelled?: number; /** closed quizzes */ quizzes?: number; polls?: number; questions?: number; chats?: number; path: string;
  stats: { attended_live: number; avg_live_minutes: number; watched_replay: number; avg_replay_minutes: number; watching_now: number; reactions?: Record<string, number> } };
type Reg = { name: string; email: string; registered_at: string; waitlisted: boolean; watched_live: boolean; watched_replay: boolean; live_minutes: number; replay_minutes: number };
const mins = (m: number) => m < 1 ? "<1 min" : `${Math.round(m)} min`;
/** "12 watching now · 30 came live (avg 24 min) · 8 watched the replay" */
function attendance(w: Web): string {
  const s = w.stats;
  if (!s) return "";
  return [w.status === "live" && `${s.watching_now} watching now`,
    s.attended_live > 0 && `${s.attended_live} came live (avg ${mins(s.avg_live_minutes)})`,
    s.watched_replay > 0 && `${s.watched_replay} watched the replay (avg ${mins(s.avg_replay_minutes)})`,
    reactionsText(s.reactions)].filter(Boolean).join(" · ");
}

const field = "rounded-md bg-raised border border-line px-3 py-2 text-sm";

export default function WebinarsPanel({ ws, studios, assets }: { ws: string; studios: { id: string; name: string }[]; assets: Asset[] }) {
  const [list, setList] = useState<Web[]>([]);
  const [err, setErr] = useState("");
  const [title, setTitle] = useState(""); const [studio, setStudio] = useState(""); const [desc, setDesc] = useState("");
  const [when, setWhen] = useState(() => toLocalInput(new Date(Date.now() + 86400000).toISOString().slice(0, 14) + "00:00.000Z"));
  const [dur, setDur] = useState(60);
  const [regs, setRegs] = useState<Record<string, Reg[]>>({});
  const [copied, setCopied] = useState("");
  const [qrFor, setQrFor] = useState("");
  const [board, setBoard] = useState<{ id: string; b: QuizBoard } | null>(null);   // the quiz leaders being shown
  const showBoard = (w: Web) => board?.id === w.id ? setBoard(null)
    : api<QuizBoard>(`/workspaces/${ws}/webinars/${w.id}/quiz-scores`).then(b => setBoard({ id: w.id, b })).catch(e => setErr((e as Error).message));
  const [wordsFor, setWordsFor] = useState(""); const [wordsText, setWordsText] = useState("");   // the chat word filter being edited
  const base = `/workspaces/${ws}/webinars`;
  const load = useCallback(() => api<Web[]>(base).then(setList).catch(e => setErr(e.message)), [base]);
  useEffect(() => { load(); }, [load]);
  const anyLive = list.some(w => w.status === "live");
  useEffect(() => { if (!anyLive) return; const t = setInterval(load, 30000); return () => clearInterval(t); }, [anyLive, load]);   // keep "watching now" fresh
  const media = assets.filter(a => a.media_type === "video" || a.media_type === "audio");

  const run = async (f: () => Promise<unknown>) => { setErr(""); try { await f(); await load(); } catch (e) { setErr((e as Error).message); } };
  const patch = (w: Web, body: object) => run(() => api(`${base}/${w.id}`, { method: "PATCH", body: JSON.stringify(body) }));
  async function create(e: React.FormEvent) {
    e.preventDefault();
    await run(async () => {
      await api(base, { method: "POST", body: JSON.stringify({ studio_id: studio || studios[0]?.id, title, description: desc, starts_at: new Date(when).toISOString(), duration_minutes: dur }) });
      setTitle(""); setDesc("");
    });
  }
  const csv = (w: Web) => run(() => download(`${base}/${w.id}/registrations?format=csv`, `registrations-${w.slug}.csv`));
  const chatCsv = (w: Web) => run(() => download(`${base}/${w.id}/chat-transcript`, `chat-${w.slug}.csv`));
  const questionsCsv = (w: Web) => run(() => download(`${base}/${w.id}/questions?format=csv`, `questions-${w.slug}.csv`));
  const pollCsv = (w: Web) => run(() => download(`${base}/${w.id}/poll-results`, `poll-results-${w.slug}.csv`));

  return (
    <section data-testid="webinars">
      <h2 className="mb-3 text-sm font-medium uppercase tracking-wide text-mute">Webinars</h2>
      {!studios.length ? <p className="text-sm text-mute">Create a studio first: a webinar is broadcast from one.</p> :
        <form onSubmit={create} className="mb-4 flex flex-wrap items-end gap-2">
          <input required maxLength={140} value={title} onChange={e => setTitle(e.target.value)} placeholder="Webinar title" aria-label="Webinar title" className={field} />
          <select value={studio || studios[0].id} onChange={e => setStudio(e.target.value)} aria-label="Studio" className={field}>{studios.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          <input required type="datetime-local" value={when} onChange={e => setWhen(e.target.value)} aria-label="Starts" className={field} />
          <label className="text-xs text-mute">Minutes <input type="number" min={5} max={600} value={dur} onChange={e => setDur(+e.target.value)} className={field + " w-20"} /></label>
          <input maxLength={2000} value={desc} onChange={e => setDesc(e.target.value)} placeholder="Description (optional)" aria-label="Description" className={field + " min-w-64 flex-1"} />
          <button className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-black">Schedule webinar</button>
        </form>}
      {err && <p className="mb-2 text-sm text-accent" role="alert">{err}</p>}
      <ul className="space-y-3">
        {list.map(w => {
          const link = `${location.origin}${w.path}`;
          return <li key={w.id} className="space-y-2 rounded-lg border border-line bg-panel p-4 text-sm" data-testid="webinar">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{w.title}</span>
              <span className={`rounded px-1.5 py-0.5 text-xs ${w.status === "live" ? "bg-accent font-semibold text-black" : "border border-line"}`}>{w.status === "live" ? "LIVE" : w.status === "ended" ? "Ended" : "Scheduled"}</span>
              <span className="text-xs text-mute">{new Date(w.starts_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })} · {studios.find(s => s.id === w.studio_id)?.name} · {w.registrations} registered{w.waitlisted ? ` · ${w.waitlisted} waiting` : ""}{w.cancelled ? ` · ${w.cancelled} cancelled` : ""}</span>
              {attendance(w) && <span className="text-xs text-mute" data-testid="attendance">{attendance(w)}</span>}
            </div>
            {qrFor === w.id && <QrCode link={link} name={w.title} />}
            {board?.id === w.id && <div className="rounded border border-line p-2 text-xs" data-testid="quiz-board">
              <div className="mb-1 font-medium">Quiz leaders <span className="font-normal text-mute">· {board.b.quizzes} closed quiz{board.b.quizzes === 1 ? "" : "zes"} · {board.b.players} scored</span></div>
              {board.b.top.length ? <ol className="space-y-0.5">{boardPlaces(board.b.top).map((r, i) => <li key={i} className="flex max-w-sm justify-between gap-2">
                <span><span className="mr-1 text-mute">{r.place}.</span>{r.name}</span><span>{r.right} of {board.b.quizzes}</span></li>)}</ol>
                : <p className="text-mute">Nobody got a quiz right.</p>}</div>}
            {wordsFor === w.id && <form className="space-y-1 text-xs" data-testid="chat-words" onSubmit={async e => { e.preventDefault(); await patch(w, { chat_words: cleanWords(wordsText) }); setWordsFor(""); }}>
              <textarea aria-label="Blocked words" rows={2} value={wordsText} onChange={e => setWordsText(e.target.value)} placeholder="Words or phrases, separated by commas"
                className="w-full rounded border border-line bg-raised p-1" />
              <div className="flex items-center gap-2"><button className="rounded bg-accent px-2 py-0.5 font-medium text-black">Save</button>
                <button type="button" className="underline" onClick={() => setWordsFor("")}>Cancel</button>
                <span className="text-mute">Shown as asterisks in the chat and audience questions for everyone (the host too), whole words in any letter case, in earlier ones too. Up to {MAX_WORDS}.</span></div></form>}
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <a href={w.path} target="_blank" rel="noreferrer" className="text-accent underline">Event page</a>
              <button className="underline" onClick={() => copyText(link).then(ok => { if (ok) { setCopied(w.id); setTimeout(() => setCopied(""), 1500); } })}>{copied === w.id ? "Copied" : "Copy link"}</button>
              <button className="underline" aria-expanded={qrFor === w.id} onClick={() => setQrFor(qrFor === w.id ? "" : w.id)}>QR code</button>
              {!!w.chats && <button className="underline" title="The whole chat in order, removed messages too (marked), with viewers' full names, replies and reaction counts (word filter applied), as a CSV for a spreadsheet" onClick={() => chatCsv(w)}>Chat (CSV)</button>}
              {!!w.questions && <button className="underline" title="Every audience question, hidden ones too, with who asked, its status and upvotes (word filter applied), as a CSV for a spreadsheet" onClick={() => questionsCsv(w)}>Questions (CSV)</button>}
              {!!w.polls && <button className="underline" title="Every poll and quiz put to the audience, with the votes for each answer (counts only, no names), as a CSV for a spreadsheet" onClick={() => pollCsv(w)}>Poll results (CSV)</button>}
              {!!w.quizzes && <button className="underline" aria-expanded={board?.id === w.id} title="Who got the most quiz answers right (top 10)" onClick={() => showBoard(w)}>Quiz leaders</button>}
              <button className="underline" aria-expanded={wordsFor === w.id} title="Words and phrases shown as asterisks in this webinar's chat and audience questions"
                onClick={() => { if (wordsFor === w.id) setWordsFor(""); else { setWordsFor(w.id); setWordsText((w.chat_words ?? []).join(", ")); } }}>
                Word filter{w.chat_words?.length ? ` (${w.chat_words.length})` : ""}</button>
              {w.status === "scheduled" && <button className="underline" title="Registered people can now watch the studio's stage" onClick={() => patch(w, { status: "live" })}>Open doors (go live)</button>}
              {w.status === "live" && <button className="underline" onClick={() => confirm("End the webinar? Viewers stop getting the live picture.") && patch(w, { status: "ended" })}>End webinar</button>}
              {w.status === "ended" && <button className="underline" onClick={() => patch(w, { status: "scheduled" })}>Reopen</button>}
              {w.status !== "ended" && <label className="flex items-center gap-1"><input type="checkbox" checked={w.registration_open} onChange={e => patch(w, { registration_open: e.target.checked })} /> Registration open</label>}
              {w.status !== "ended" && <label className="flex items-center gap-1" title="Emails everyone registered a day before and about 15 minutes before the start, with their personal link"><input type="checkbox" checked={w.reminders} onChange={e => patch(w, { reminders: e.target.checked })} /> Reminder emails</label>}
              <label className="flex items-center gap-1" title="Once it has ended and has a replay, emails everyone registered their link to it: thanks to those who came, “sorry we missed you” to the rest. Sent once, within a week of the end"><input type="checkbox" checked={w.replay_email} onChange={e => patch(w, { replay_email: e.target.checked })} /> Replay email</label>
              <label className="flex items-center gap-1">Replay
                <select value={w.replay_asset_id ?? ""} onChange={e => patch(w, { replay_asset_id: e.target.value })} aria-label="Replay" className="max-w-52 rounded border border-line bg-raised px-1 py-0.5">
                  <option value="">None</option>{media.map(a => <option key={a.id} value={a.id}>{a.filename}</option>)}</select></label>
              <button className="underline" onClick={() => regs[w.id] ? setRegs(r => { const n = { ...r }; delete n[w.id]; return n; })
                : run(async () => { const r = await api<{ registrations: Reg[] }>(`${base}/${w.id}/registrations`); setRegs(x => ({ ...x, [w.id]: r.registrations })); })}>{regs[w.id] ? "Hide" : "Show"} registrations</button>
              {w.registrations > 0 && <button className="underline" onClick={() => csv(w)}>Download CSV</button>}
              <button className="text-mute underline hover:text-accent" onClick={() => confirm(`Delete "${w.title}" and its ${w.registrations} registrations?`) && run(() => api(`${base}/${w.id}`, { method: "DELETE" }))}>Delete</button>
            </div>
            {regs[w.id] && <table className="w-full text-xs" data-testid="registrations"><tbody>
              {regs[w.id].map(r => <tr key={r.email} className="border-t border-line"><td className="py-1">{r.name}</td><td>{r.email}</td><td className="text-mute">{new Date(r.registered_at).toLocaleString()}</td>
                <td className="text-mute">{[r.waitlisted && "waiting list", r.watched_live && `live ${mins(r.live_minutes)}`, r.watched_replay && `replay ${mins(r.replay_minutes)}`].filter(Boolean).join(", ")}</td></tr>)}
              {!regs[w.id].length && <tr><td className="text-mute">No one yet.</td></tr>}</tbody></table>}
          </li>;
        })}
        {!list.length && <li className="text-sm text-mute">No webinars yet.</li>}
      </ul>
    </section>
  );
}
