"use client";
// Turn a script into a voiceover in one of many English accents (Kokoro and Piper, on this server). Results go into the media library as audio files.
import { useCallback, useEffect, useState } from "react";
import { api, BASE } from "@/lib/api";
import { aboutText, accentGroups, audioBusy, estimateSeconds, voiceAllowance, voiceBlocked, voicesFor, VOICE_USES, type AiAudioStatus } from "@/lib/aiaudio";

/** In the editor, `placeAt` (seconds) and `onQueued` put the finished voiceover on the timeline: the window closes
 * once the job is sent and the editor waits for it. */
export default function AiVoice({ ws, onClose, initialText = "", placeAt, onQueued }:
  { ws: string; onClose: () => void; initialText?: string; placeAt?: string; onQueued?: (jobId: string) => void }) {
  const [s, setS] = useState<AiAudioStatus | null>(null); const [err, setErr] = useState("");
  const [text, setText] = useState(initialText); const [voice, setVoice] = useState("af_heart"); const [speed, setSpeed] = useState(1);
  const [use, setUse] = useState("");
  const [sending, setSending] = useState(false); const [token, setToken] = useState("");
  const load = useCallback(() => api<AiAudioStatus>(`/workspaces/${ws}/ai-audio`).then(setS, e => setErr((e as Error).message)), [ws]);
  useEffect(() => { load(); api<{ access_token: string }>("/auth/media-token").then(t => setToken(t.access_token), () => {}); }, [load]);
  useEffect(() => { if (!s || !audioBusy(s.jobs)) return; const t = setInterval(load, 2000); return () => clearInterval(t); }, [s, load]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const why = voiceBlocked(s, text, speed);
  async function make(e: React.FormEvent) {
    e.preventDefault(); if (why || sending) return;
    setSending(true); setErr("");
    try {
      const j = await api<{ id: string }>(`/workspaces/${ws}/ai-audio/voice`, { method: "POST", body: JSON.stringify({ text, voice, speed }) });
      if (onQueued) { onQueued(j.id); onClose(); return; }
      await load();
    }
    catch (e) { setErr((e as Error).message); } finally { setSending(false); }
  }
  const all = s?.voice.voices ?? [], voices = voicesFor(all, use).length ? voicesFor(all, use) : all, groups = accentGroups(voices);
  const cur = voices.find(v => v.id === voice) ?? voices[0];
  useEffect(() => { if (voices.length && !voices.some(v => v.id === voice)) setVoice(voices[0].id); }, [voices, voice]);
  const jobs = (s?.jobs ?? []).filter(j => j.kind === "voice");
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="AI voice" data-testid="ai-voice" className="max-h-[85vh] w-[680px] max-w-[95vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">AI voice</h2>
          <button aria-label="Close" className="text-mute hover:text-ink" onClick={onClose}>✕</button></div>
        {s && !s.voice.ready && <p className="mb-3 rounded border border-line bg-raised p-2" data-testid="voice-not-ready">
          <b>Not set up on this computer.</b> {s.voice.reason}. See <code>docs/GPU_PC_SETUP.md</code> in the DataYade folder.</p>}
        <form onSubmit={make} className="space-y-2">
          <textarea aria-label="What should be said" className="w-full rounded border border-line bg-raised px-2 py-1" rows={5} maxLength={s?.voice.max_text ?? 3000}
            placeholder="e.g. Welcome back to the show! Today we're talking about…" value={text} onChange={e => setText(e.target.value)} />
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select aria-label="Good for" className="rounded border border-line bg-raised px-1.5 py-1" value={use}
              onChange={e => { const u = VOICE_USES.find(x => x.key === e.target.value); setUse(e.target.value); if (u) setSpeed(u.speed);
                const vs = voicesFor(all, e.target.value); if (vs.length && !vs.some(v => v.id === voice)) setVoice(vs[0].id); }}>
              <option value="">Any use</option>
              {VOICE_USES.filter(u => voicesFor(all, u.key).length).map(u => <option key={u.key} value={u.key}>{u.label}</option>)}</select>
            <select aria-label="Accent" className="rounded border border-line bg-raised px-1.5 py-1" value={cur?.accent ?? ""}
              onChange={e => { const g = groups.find(x => x.accent === e.target.value); if (g) setVoice(g.voices[0].id); }}>
              {groups.map(g => <option key={g.accent} value={g.accent}>{g.accent} ({g.voices.length})</option>)}</select>
            <select aria-label="Voice" className="rounded border border-line bg-raised px-1.5 py-1" value={cur?.id ?? ""} onChange={e => setVoice(e.target.value)}>
              {(groups.find(g => g.accent === cur?.accent)?.voices ?? voices).map(v => <option key={v.id} value={v.id}>{v.label}</option>)}</select>
            <label className="flex items-center gap-1">Speed
              <input aria-label="Speed" type="range" min={0.5} max={2} step={0.05} value={speed} onChange={e => setSpeed(Number(e.target.value))} />
              <span className="w-9 tabular-nums">{speed.toFixed(2)}×</span></label>
            <span className="text-mute">{text.trim() ? aboutText(estimateSeconds(text, speed)) : ""}</span>
            <button className="ml-auto rounded border border-accent px-3 py-1 text-accent disabled:opacity-40" disabled={!!why || sending} title={why || undefined}>{sending ? "Sending…" : placeAt ? `Make and add at ${placeAt}` : "Make voiceover"}</button>
          </div>
          {cur?.about && <p className="text-xs" data-testid="voice-about"><b>{cur.label}:</b> {cur.about}</p>}
          <p className="text-xs text-mute">{s ? voiceAllowance(s.voice.used_seconds, s.voice.limit_minutes) + ". " : ""}Made on this server; nothing is sent anywhere.
            {cur?.licence ? <> Voice: {cur.licence}.</> : null}{cur?.noncommercial ? <b className="text-accent"> Non-commercial use only.</b> : null}</p>
        </form>
        {err && <p role="alert" className="mt-2 text-accent">{err}</p>}
        {jobs.length > 0 && <ul className="mt-3 space-y-2" data-testid="voice-jobs">{jobs.map(j => <li key={j.id} className="rounded border border-line p-2 text-xs" data-testid="voice-job" data-status={j.status}>
          <div className="line-clamp-2" title={j.text}>{j.text}</div>
          <div className="mt-1 flex items-center gap-2 text-mute">
            <span>{all.find(v => v.id === j.voice)?.label ?? j.voice}</span>
            {j.status === "ready" && j.asset_id && token
              ? <audio controls preload="none" className="h-7 flex-1" src={`${BASE}/workspaces/${ws}/assets/${j.asset_id}/content?t=${token}`} />
              : <span className={j.status === "failed" ? "text-accent" : ""}>{j.status === "queued" ? "Waiting…" : j.status === "running" ? "Making…" : j.error || "Failed"}</span>}
            <button type="button" className="ml-auto underline hover:text-ink" onClick={() => { setText(j.text); setVoice(j.voice); setSpeed(j.speed); }}>Reuse</button></div>
        </li>)}</ul>}
        <p className="mt-3 text-xs text-mute">{placeAt ? `When it's ready it goes on an audio track at ${placeAt}, and into the media library tagged “ai-voice”. You can keep editing meanwhile.`
          : "Finished voiceovers are in the media library, tagged “ai-voice”, ready to add to a project."}</p>
      </div>
    </div>
  );
}
