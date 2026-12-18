"use client";
import { useCallback, useEffect, useState } from "react";
import { api, Asset, download } from "@/lib/api";
import { captionsForClip, CAPTION_STYLES, CaptionClip, Seg, Word, wordCaptions } from "@/lib/captions";
import { loadPrefs, savePrefs } from "@/lib/prefs";
import type { Clip, TextSpec } from "@/lib/timeline";

type Tr = { status: "queued" | "running" | "ready" | "failed"; progress: number; segments: (Seg & { id: number })[]; error: string; edited: boolean; language: string };

export default function CaptionsPanel({ ws, asset, clip, pieces, btn, onAdd, onCut, onStatus }: { onStatus?: () => void; ws: string; asset: Asset; clip: Clip; pieces: Clip[]; btn: string; onAdd: (caps: CaptionClip[], style: Partial<TextSpec>) => number; onCut: (ranges: [number, number][]) => void }) {
  const url = `/workspaces/${ws}/assets/${asset.id}/transcript`;
  const [tr, setTr] = useState<Tr | null>(null);
  const [draft, setDraft] = useState<Seg[] | null>(null);
  const [pick, setPick] = useState<Set<number>>(new Set());
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const [open, setOpen] = useState(false);
  const [styleKey, setStyleKey] = useState("classic");
  const [per, setPer] = useState(0);   // words per caption: 0 = full lines (as transcribed), 1-3 = word by word
  useEffect(() => { const p = loadPrefs(Object.keys(CAPTION_STYLES)); setStyleKey(p.captionStyle); setPer(p.captionWords); }, []);

  const listed = asset.captions === undefined ? "unknown" : asset.captions?.status ?? "none";
  const load = useCallback(async (skipIfNone = false) => {
    if (skipIfNone && listed === "none") { setTr(null); setDraft(null); return; }  // the media list says there is none: no request, no 404
    try { const t = await api<Tr>(url); setTr(t); setDraft(d => (d && t.status === "ready" ? d : t.status === "ready" ? t.segments : null)); }
    catch { setTr(null); setDraft(null); }
  }, [url, listed]);
  useEffect(() => { setTr(null); setDraft(null); setPick(new Set()); setMsg(""); setErr(""); }, [url]);
  useEffect(() => { load(true); }, [load]);
  const running = tr?.status === "queued" || tr?.status === "running";
  // tell the editor when this file's caption state changes so the media list badge follows
  const st = tr?.status ?? "none";
  useEffect(() => { if (st !== listed && !(st === "none" && listed === "unknown")) onStatus?.(); }, [st]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!running) return; const t = setInterval(() => load(), 1500); return () => clearInterval(t); }, [running, load]);

  const run = async (fn: () => Promise<void>) => { setBusy(true); setErr(""); setMsg(""); try { await fn(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  const dirty = !!(tr && draft && JSON.stringify(draft.map(s => [s.start, s.end, s.text])) !== JSON.stringify(tr.segments.map(s => [s.start, s.end, s.text])));
  const save = async () => { const t = await api<Tr>(url, { method: "PUT", body: JSON.stringify({ segments: draft }) }); setTr(t); setDraft(t.segments); return t; };

  return (
    <section aria-label="Captions" className="space-y-2 border-t border-line pt-3" data-testid="captions" data-status={tr?.status ?? "none"}>
      <div className="uppercase tracking-wide text-mute">Captions</div>
      {!tr || tr.status === "failed" ? <>
        {tr?.status === "failed" && <p role="alert" className="text-accent">Transcription failed: {tr.error}</p>}
        <button className={btn + " w-full"} disabled={busy} onClick={() => run(async () => { await api(url, { method: "POST" }); await load(); })}>Transcribe speech</button>
        <p className="text-mute">Runs on this computer; the audio never leaves it.</p>
      </> : running ? <>
        <div className="h-2 overflow-hidden rounded bg-raised"><div className="h-full bg-accent" style={{ width: `${Math.round((tr.progress || 0) * 100)}%` }} /></div>
        <p className="text-mute">{tr.status === "queued" ? "Waiting its turn…" : `Transcribing… ${Math.round((tr.progress || 0) * 100)}%`}</p>
      </> : <>
        <p className="text-mute">{tr.segments.length} captions{tr.edited ? " · edited" : ""}. Check names and spelling before using them.</p>
        <select aria-label="Caption style" className="w-full rounded border border-line bg-raised p-1" value={styleKey} onChange={e => { setStyleKey(e.target.value); savePrefs({ captionStyle: e.target.value }, Object.keys(CAPTION_STYLES)); }}>
          {Object.entries(CAPTION_STYLES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select>
        <select aria-label="Words per caption" title="Full lines follow the transcript; word by word shows 1-3 words at a time, each timed to the speech (Shorts style)"
          className="w-full rounded border border-line bg-raised p-1" value={per} onChange={e => { setPer(+e.target.value); savePrefs({ captionWords: +e.target.value }, Object.keys(CAPTION_STYLES)); }}>
          <option value={0}>Full lines</option><option value={1}>Word by word (1 word)</option><option value={2}>2 words at a time</option><option value={3}>3 words at a time</option></select>
        <button className={btn + " w-full !bg-accent !text-black"} disabled={busy} onClick={() => run(async () => {
          if (dirty) await save();
          let caps: CaptionClip[], note = "";
          if (per > 0) {   // word by word: timed from the word list, which keeps the words as they were heard
            const r = await api<{ words: Word[]; edited: boolean }>(`${url}/words`);
            if (!r.words.length) { setMsg("This transcript has no word timings. Use Redo to transcribe again, or choose Full lines."); return; }
            caps = (pieces.length ? pieces : [clip]).flatMap(p => wordCaptions(r.words, p, per)).sort((a, b) => a.start - b.start);
            if (r.edited || dirty) note = " Word by word uses the words as transcribed, not your corrections; check them on the timeline.";
          } else {
            const segs = draft ?? tr.segments; caps = (pieces.length ? pieces : [clip]).flatMap(p => captionsForClip(segs, p)).sort((a, b) => a.start - b.start);
          }
          if (!caps.length) { setMsg(clip.reverse || clip.freeze ? "Reversed or frozen clips have no matching speech." : "No speech in the part of the clip you kept."); return; }
          setMsg(`Added ${onAdd(caps, CAPTION_STYLES[styleKey].style)} captions on a new text track.${note}`);
        })}>Add captions to timeline</button>
        <button className={btn + " w-full"} disabled={busy} title="Finds um / uh / hmm in the speech and cuts them out of this clip. Undo brings them back." onClick={() => run(async () => {
          const r = await api<{ fillers: { start: number; end: number; word: string }[]; has_word_timings: boolean }>(`${url}/fillers`);
          if (!r.has_word_timings) { setMsg("This transcript has no word timings. Use Redo to transcribe again, then try again."); return; }
          const sp = clip.speed || 1, w0 = clip.in_point, w1 = clip.in_point + clip.duration * sp;
          const ranges = r.fillers.map(f => [Math.max(f.start, w0), Math.min(f.end, w1)] as [number, number]).filter(([x, y]) => y - x > 0.02);
          if (clip.reverse || clip.freeze) { setMsg("Not available on reversed or frozen clips."); return; }
          if (!ranges.length) { setMsg(r.fillers.length ? "No filler words in the part of the clip you kept." : "No filler words (um, uh, hmm) found."); return; }
          onCut(ranges); setMsg(`Removed ${ranges.length} filler word${ranges.length > 1 ? "s" : ""} (${ranges.reduce((n, [x, y]) => n + (y - x) / sp, 0).toFixed(1)}s). Undo brings them back.`);
        })}>Remove filler words (um, uh)</button>
        <div className="flex gap-2">
          <button className={btn + " flex-1"} onClick={() => run(() => download(`${url}/srt`, `${asset.filename.replace(/\.[^.]+$/, "")}.srt`))}>SRT</button>
          <button className={btn + " flex-1"} onClick={() => run(() => download(`${url}/vtt`, `${asset.filename.replace(/\.[^.]+$/, "")}.vtt`))}>VTT</button>
          <button className={btn + " flex-1"} disabled={busy} onClick={() => confirm(tr.edited ? "Transcribe again? Your edits will be replaced." : "Transcribe again?") && run(async () => { await api(url, { method: "POST" }); await load(); })}>Redo</button>
        </div>
        <button className="text-mute underline" onClick={() => setOpen(o => !o)}>{open ? "Hide" : "Show / edit / cut"} text</button>
        {open && draft && <div className="max-h-64 space-y-1 overflow-y-auto">
          {draft.map((s, i) => (
            <div key={i} className="rounded border border-line p-1">
              <label className="flex items-center gap-1 font-mono text-[10px] text-mute">
                <input type="checkbox" aria-label={`Select caption ${i + 1} to cut`} checked={pick.has(i)} onChange={e => setPick(p => { const n = new Set(p); e.target.checked ? n.add(i) : n.delete(i); return n; })} />
                {s.start.toFixed(1)}s – {s.end.toFixed(1)}s</label>
              <textarea aria-label={`Caption ${i + 1}`} className="w-full rounded border border-line bg-raised p-1" rows={2} maxLength={500} value={s.text}
                onChange={e => setDraft(draft.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
            </div>))}
          {dirty && <button className={btn + " w-full"} disabled={busy} onClick={() => run(async () => { await save(); setMsg("Saved."); })}>Save edits</button>}
          {pick.size > 0 && <button className={btn + " w-full !bg-accent !text-black"} disabled={busy} title="Removes these moments from the clip and closes the gaps. Undo brings them back."
            onClick={() => { onCut([...pick].sort((a, b) => a - b).map(i => [draft[i].start, draft[i].end] as [number, number])); setMsg(`Cut ${pick.size} caption${pick.size > 1 ? "s" : ""} from the clip. Undo brings them back.`); setPick(new Set()); }}>Cut {pick.size} selected from clip</button>}
        </div>}
      </>}
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
