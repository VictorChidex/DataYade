"use client";
// Studio (host side): polls for the webinar on this studio. Write one ahead (a draft), open it, watch the votes come in,
// close it to show everyone the results, or put the results in the stream's banner.
import { Room } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { parseStage } from "@/lib/stage";
import { bannerStillMine, boardPlaces, Poll, pollBanner, pollPercents, QuizBoard, quizIndexes, toggleCorrect } from "@/lib/webinar";

type Web = { id: string; title: string; status: "scheduled" | "live" | "ended"; starts_at: string };

export default function WebinarPolls({ ws, studio, room }: { ws: string; studio: string; room: Room | null }) {
  const [web, setWeb] = useState<Web | null>(null);
  const [polls, setPolls] = useState<Poll[]>([]);
  const [q, setQ] = useState(""); const [opts, setOpts] = useState(["", ""]); const [multi, setMulti] = useState(false);
  const [correct, setCorrect] = useState<number[]>([]);   // quiz: the answer boxes marked right
  const [err, setErr] = useState("");
  const [onScreen, setOnScreen] = useState("");
  const before = useRef<{ visible: boolean; text: string } | null>(null);
  const written = useRef<string | null>(null);   // the banner text this panel last put up

  useEffect(() => {   // the live webinar on this studio, else the next scheduled one
    const pick = () => api<Web[]>(`/workspaces/${ws}/webinars?studio_id=${studio}`).then(list =>
      setWeb(list.find(w => w.status === "live") ?? [...list].filter(w => w.status === "scheduled").sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0] ?? null)).catch(() => {});
    pick(); const t = setInterval(pick, 30000); return () => clearInterval(t);
  }, [ws, studio]);

  const base = web ? `/workspaces/${ws}/webinars/${web.id}/polls` : "";
  const [board, setBoard] = useState<QuizBoard | null>(null);
  const load = useCallback(() => {
    if (!base) return;
    api<{ polls: Poll[] }>(base).then(r => {
      setPolls(r.polls); setErr("");
      if (r.polls.some(p => p.quiz && p.status === "closed")) api<QuizBoard>(base.replace(/\/polls$/, "/quiz-scores")).then(setBoard).catch(() => {});
      else setBoard(null);
    }).catch(e => setErr(e.message));
  }, [base]);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);

  // the banner follows the poll's numbers while it's on screen, unless something else has taken the banner since
  useEffect(() => {
    const p = polls.find(x => x.id === onScreen);
    if (!p) return;
    if (!bannerStillMine(parseStage(room?.metadata).banner, written.current)) {
      setOnScreen(""); before.current = null; written.current = null;
      return;
    }
    banner(p, true);
  }, [polls]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!web) return null;
  const run = (f: () => Promise<unknown>) => f().then(load).catch(e => setErr((e as Error).message));
  async function create(e: React.FormEvent) {
    e.preventDefault();
    await run(() => api(base, { method: "POST", body: JSON.stringify({ question: q, options: opts.filter(o => o.trim()), multi, correct: quizIndexes(opts, correct) }) }));
    setQ(""); setOpts(["", ""]); setMulti(false); setCorrect([]);
  }
  async function banner(p: Poll | null, refresh = false) {
    try {
      const st = parseStage(room?.metadata);
      if (p && !onScreen) before.current = { visible: st.banner.visible, text: st.banner.text };
      const prev = before.current ?? { visible: false, text: "" };
      const text = p ? pollBanner(p) : "";
      if (refresh && st.banner.text === text) return;
      // taking it off screen only puts the old banner back if this poll still holds it
      if (!p && !bannerStillMine(st.banner, written.current)) { before.current = null; written.current = null; setOnScreen(""); return; }
      const b = p ? { ...st.banner, visible: true, text } : { ...st.banner, ...prev };
      await api(`/workspaces/${ws}/studios/${studio}/stage`, { method: "PUT", body: JSON.stringify({ ...st, banner: b }) });
      written.current = p ? text : null;
      if (!p) before.current = null;
      setOnScreen(p ? p.id : "");
    } catch (x) { setErr((x as Error).message); }
  }
  const setStatus = (p: Poll, status: Poll["status"]) => run(() => api(`${base}/${p.id}`, { method: "PATCH", body: JSON.stringify({ status }) }));

  return (
    <section className="space-y-2 border-t border-line pt-3 text-sm" data-testid="webinar-polls">
      <div className="flex items-center gap-2"><h3 className="font-medium">Polls</h3><span className="text-xs text-mute">{web.title}</span></div>
      <ul className="max-h-72 space-y-2 overflow-y-auto">
        {polls.map(p => {
          const pc = pollPercents(p);
          return <li key={p.id} className={`rounded border border-line p-2 ${p.status === "closed" ? "opacity-70" : ""}`} data-testid="host-poll">
            <div className="text-xs text-mute">{p.status}{p.quiz ? " · quiz" : ""}{p.multi ? " · pick any" : ""} · {p.total} {p.multi ? "voter" : "vote"}{p.total === 1 ? "" : "s"}</div>
            <p className="my-1 font-medium">{p.question}</p>
            <ul className="text-xs">{p.options.map((o, i) => <li key={i} className="flex justify-between"><span>{o}{p.correct?.includes(i) ? <span className="ml-1 text-ok" aria-label="right answer">✓</span> : null}</span><span>{p.counts?.[i] ?? 0} · {pc[i] ?? 0}%</span></li>)}</ul>
            {p.quiz && <div className="text-xs text-mute" data-testid="quiz-right">{p.right ?? 0} of {p.total} got it right{p.status !== "closed" ? " (viewers see the answer once it's closed)" : ""}</div>}
            <div className="mt-1 flex flex-wrap gap-3 text-xs">
              {p.status !== "open" && <button className="underline" onClick={() => setStatus(p, "open")}>{p.status === "draft" ? "Open to viewers" : "Reopen"}</button>}
              {p.status === "open" && <button className="underline" onClick={() => setStatus(p, "closed")}>Close and show results</button>}
              {onScreen === p.id ? <button className="text-accent underline" onClick={() => banner(null)}>Off screen</button>
                : p.status !== "draft" && <button className="underline" title="Puts the question and percentages in the stream's banner" onClick={() => banner(p)}>Show on screen</button>}
              <button className="text-mute underline" onClick={() => { if (onScreen === p.id) banner(null); run(() => api(`${base}/${p.id}`, { method: "DELETE" })); }}>Delete</button>
            </div>
          </li>;
        })}
      </ul>
      {board && board.quizzes > 0 && <div className="rounded border border-line p-2 text-xs" data-testid="quiz-board">
        <div className="mb-1 font-medium">Quiz leaders <span className="font-normal text-mute">· {board.quizzes} closed quiz{board.quizzes === 1 ? "" : "zes"} · {board.players} scored</span></div>
        {board.top.length ? <ol className="space-y-0.5">{boardPlaces(board.top).map((r, i) => <li key={i} className="flex justify-between gap-2">
          <span><span className="mr-1 text-mute">{r.place}.</span>{r.name}</span><span>{r.right} of {board.quizzes}</span></li>)}</ol>
          : <p className="text-mute">Nobody has a right answer yet.</p>}
      </div>}
      <form onSubmit={create} className="space-y-1">
        <input required maxLength={200} value={q} onChange={e => setQ(e.target.value)} placeholder="New poll question" aria-label="Poll question" className="w-full rounded border border-line bg-raised px-2 py-1" />
        {opts.map((o, i) => <div key={i} className="flex items-center gap-1"><input maxLength={80} value={o} onChange={e => setOpts(x => x.map((y, j) => j === i ? e.target.value : y))}
          placeholder={`Answer ${i + 1}`} aria-label={`Answer ${i + 1}`} className="w-full rounded border border-line bg-raised px-2 py-1" />
          <button type="button" aria-pressed={correct.includes(i)} aria-label={`Answer ${i + 1} is right`} title="Quiz: mark the right answer (viewers see it once the poll is closed)"
            onClick={() => setCorrect(c => toggleCorrect(c, i, multi))} className={`rounded border px-1.5 py-1 text-xs ${correct.includes(i) ? "border-ok text-ok" : "border-line text-mute"}`}>✓</button></div>)}
        <label className="flex items-center gap-1 text-xs" title="Viewers can pick as many answers as apply; percentages are then of the people who voted, so they can add up to more than 100">
          <input type="checkbox" checked={multi} onChange={e => { setMulti(e.target.checked); if (!e.target.checked) setCorrect(c => c.slice(0, 1)); }} /> Viewers can pick more than one answer</label>
        {correct.length > 0 && <p className="text-xs text-mute">A quiz: viewers see the right answer{correct.length > 1 ? "s" : ""} and whether they got it once you close the poll.</p>}
        <div className="flex gap-3 text-xs">
          {opts.length < 6 && <button type="button" className="underline" onClick={() => setOpts(x => [...x, ""])}>Add an answer</button>}
          <button disabled={!q.trim() || opts.filter(o => o.trim()).length < 2} className="rounded bg-accent px-3 py-1 font-medium text-black disabled:opacity-50">Save as draft</button>
        </div>
      </form>
      {err && <p className="text-xs text-accent">{err}</p>}
    </section>
  );
}
