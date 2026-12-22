"use client";
// Studio (host side): questions from a webinar's audience. Mark answered, hide, or put one on screen in the banner.
import { Room } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { parseStage } from "@/lib/stage";
import { AudienceQuestion, bannerStillMine, questionBanner } from "@/lib/webinar";

type Web = { id: string; title: string; status: "scheduled" | "live" | "ended"; starts_at: string };

export default function AudienceQuestions({ ws, studio, room }: { ws: string; studio: string; room: Room | null }) {
  const [web, setWeb] = useState<Web | null>(null);
  const [qs, setQs] = useState<AudienceQuestion[]>([]);
  const [showHidden, setShowHidden] = useState(false);
  const [err, setErr] = useState("");
  const [onScreen, setOnScreen] = useState("");
  const before = useRef<{ visible: boolean; text: string } | null>(null);   // the banner as it was before a question took it
  const written = useRef<string | null>(null);   // the banner text this panel put up

  // the live webinar on this studio, else the next scheduled one
  useEffect(() => {
    const pick = () => api<Web[]>(`/workspaces/${ws}/webinars?studio_id=${studio}`).then(list =>
      setWeb(list.find(w => w.status === "live") ?? [...list].filter(w => w.status === "scheduled").sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0] ?? null)).catch(() => {});
    pick(); const t = setInterval(pick, 30000); return () => clearInterval(t);
  }, [ws, studio]);

  const base = web ? `/workspaces/${ws}/webinars/${web.id}/questions` : "";
  const load = useCallback(() => { if (base) api<{ questions: AudienceQuestion[] }>(base).then(r => { setQs(r.questions); setErr(""); }).catch(e => setErr(e.message)); }, [base]);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);
  useEffect(() => {   // a poll or the banner box took the banner: this question is no longer on screen
    if (onScreen && !bannerStillMine(parseStage(room?.metadata).banner, written.current)) { setOnScreen(""); before.current = null; written.current = null; }
  }, [qs]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!web) return null;
  const setStatus = (q: AudienceQuestion, status: AudienceQuestion["status"]) =>
    api(`${base}/${q.id}`, { method: "PATCH", body: JSON.stringify({ status }) }).then(load).catch(e => setErr(e.message));
  async function banner(q: AudienceQuestion | null) {   // the current stage from the room, with only the banner changed
    try {
      const st = parseStage(room?.metadata);
      if (q && !onScreen) before.current = { visible: st.banner.visible, text: st.banner.text };
      const prev = before.current ?? { visible: false, text: "" };
      if (!q && !bannerStillMine(st.banner, written.current)) { before.current = null; written.current = null; setOnScreen(""); return; }
      const b = q ? { ...st.banner, visible: true, text: questionBanner(q) } : { ...st.banner, ...prev };
      await api(`/workspaces/${ws}/studios/${studio}/stage`, { method: "PUT", body: JSON.stringify({ ...st, banner: b }) });
      written.current = q ? b.text : null;
      if (!q) before.current = null;
      setOnScreen(q ? q.id : "");
    } catch (e) { setErr((e as Error).message); }
  }
  const shown = qs.filter(q => showHidden || q.status !== "hidden");
  const open = qs.filter(q => q.status === "open").length;

  return (
    <section className="space-y-2 border-t border-line pt-3 text-sm" data-testid="audience-questions">
      <div className="flex items-center gap-2">
        <h3 className="font-medium">Audience questions</h3>
        <span className="text-xs text-mute">{web.title}{web.status === "live" ? " · live" : " · not live yet"} · {open} open</span>
      </div>
      {onScreen && <button className="text-xs text-accent underline" onClick={() => banner(null)}>Take the question off screen</button>}
      <ul className="max-h-72 space-y-2 overflow-y-auto">
        {shown.map(q => <li key={q.id} className={`rounded border border-line p-2 ${q.status !== "open" ? "opacity-60" : ""}`} data-testid="audience-question">
          <div className="text-xs text-mute">{q.name} · ▲ {q.votes}{q.status !== "open" ? ` · ${q.status}` : ""}</div>
          <p className="my-1 whitespace-pre-wrap">{q.text}</p>
          <div className="flex flex-wrap gap-3 text-xs">
            {onScreen === q.id ? <button className="text-accent underline" onClick={() => banner(null)}>Off screen</button>
              : q.status !== "hidden" && <button className="underline" title="Puts “Name asks: …” in the stream's banner" onClick={() => banner(q)}>Show on screen</button>}
            {q.status === "open" && <button className="underline" onClick={() => setStatus(q, "answered")}>Answered</button>}
            {q.status !== "open" && <button className="underline" onClick={() => setStatus(q, "open")}>Reopen</button>}
            {q.status !== "hidden" && <button className="text-mute underline" title="Viewers stop seeing it" onClick={() => { if (onScreen === q.id) banner(null); setStatus(q, "hidden"); }}>Hide</button>}
          </div>
        </li>)}
        {!shown.length && <li className="text-xs text-mute">No questions yet. Registered viewers can ask from the event page.</li>}
      </ul>
      {qs.some(q => q.status === "hidden") && <label className="flex items-center gap-1 text-xs text-mute"><input type="checkbox" checked={showHidden} onChange={e => setShowHidden(e.target.checked)} /> Show hidden</label>}
      {err && <p className="text-xs text-accent">{err}</p>}
    </section>
  );
}
