"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, Asset, download } from "@/lib/api";
import { captionsForClip, CAPTION_STYLES, CAPTION_STYLE_KEYS, decodeCaptionStyle, HIGHLIGHTS, CaptionClip, Seg, Word, wordCaptions, lineCaptions, alignWords, wordCutRanges, wordsInClip, wordOnTimeline, wordAt, findWords } from "@/lib/captions";
import { loadPrefs, savePrefs } from "@/lib/prefs";
import type { Clip, TextSpec } from "@/lib/timeline";
import type { CopyIdeas } from "@/lib/copyideas";
import CopyIdeasBox from "@/components/CopyIdeasBox";

type Hl = { start: number; end: number; score: number; reasons: string[]; text: string; copy?: CopyIdeas };
const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
type Tr = { status: "queued" | "running" | "ready" | "failed"; progress: number; segments: (Seg & { id: number })[]; error: string; edited: boolean; language: string };

export default function CaptionsPanel({ ws, asset, clip, pieces, btn, onAdd, onCut, onCutMany: cutMany, onStatus, playhead, onSeek }: { onStatus?: () => void; ws: string; asset: Asset; clip: Clip; pieces: Clip[]; btn: string; onAdd: (caps: CaptionClip[], style: Partial<TextSpec>) => number; onCut: (ranges: [number, number][]) => void; onCutMany?: (cuts: [string, [number, number][]][]) => void;
  playhead?: number; onSeek?: (t: number) => void }) {
  const url = `/workspaces/${ws}/assets/${asset.id}/transcript`;
  // cuts in several pieces of the clip at once (one undo step); without the editor's handler, only this clip is cut
  const onCutMany = (cuts: [string, [number, number][]][]) => cutMany ? cutMany(cuts) : cuts.filter(([id]) => id === clip.id).forEach(([, r]) => onCut(r));
  const [tr, setTr] = useState<Tr | null>(null);
  const router = useRouter();
  const [hls, setHls] = useState<Hl[] | null>(null);   // highlight suggestions (loaded on demand)
  const [ideasFor, setIdeasFor] = useState<number | null>(null);   // which highlight shows its title ideas
  const [whole, setWhole] = useState<CopyIdeas | null>(null);   // title ideas for the whole recording
  const [draft, setDraft] = useState<Seg[] | null>(null);
  const [pick, setPick] = useState<Set<number>>(new Set());
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false); const [open, setOpen] = useState(false);
  const [styleKey, setStyleKey] = useState("classic");
  const [heard, setHeard] = useState<Word[] | null>(null);   // spoken words, for cutting single words (loaded on demand)
  const [wpick, setWpick] = useState<Set<number>>(new Set());
  const anchor = useRef<number | null>(null);
  const [find, setFind] = useState("");                     // search the word list
  const [hit, setHit] = useState(-1);                       // which match the playhead was last sent to
  const wordBox = useRef<HTMLParagraphElement>(null);
  const lastNow = useRef(-1);
  const [per, setPer] = useState(0);
  const [hi, setHi] = useState("");   // words per caption: 0 = full lines (as transcribed), 1-3 = word by word
  const [mine, setMine] = useState<ReturnType<typeof decodeCaptionStyle>>(null);   // the account's own caption style, if saved
  useEffect(() => { const p = loadPrefs(CAPTION_STYLE_KEYS); const m = decodeCaptionStyle(p.captionMine); setMine(m); setStyleKey(p.captionStyle === "mine" && !m ? "classic" : p.captionStyle); setPer(p.captionWords); setHi(p.captionHighlight); }, []);

  const listed = asset.captions === undefined ? "unknown" : asset.captions?.status ?? "none";
  const load = useCallback(async (skipIfNone = false) => {
    if (skipIfNone && listed === "none") { setTr(null); setDraft(null); return; }  // the media list says there is none: no request, no 404
    try { const t = await api<Tr>(url); setTr(t); setDraft(d => (d && t.status === "ready" ? d : t.status === "ready" ? t.segments : null)); }
    catch { setTr(null); setDraft(null); }
  }, [url, listed]);
  useEffect(() => { setTr(null); setDraft(null); setPick(new Set()); setMsg(""); setErr(""); setHeard(null); setWpick(new Set()); }, [url]);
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
        <select aria-label="Caption style" className="w-full rounded border border-line bg-raised p-1" value={styleKey} onChange={e => { setStyleKey(e.target.value); savePrefs({ captionStyle: e.target.value }, CAPTION_STYLE_KEYS); }}>
          {mine && <option value="mine">My style (saved from a title)</option>}
          {Object.entries(CAPTION_STYLES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select>
        <select aria-label="Words per caption" title="Full lines follow the transcript; word by word shows 1-5 words at a time, each timed to the speech (Shorts style)"
          className="w-full rounded border border-line bg-raised p-1" value={per} onChange={e => { setPer(+e.target.value); savePrefs({ captionWords: +e.target.value }, CAPTION_STYLE_KEYS); }}>
          <option value={0}>Full lines</option><option value={1}>Word by word (1 word)</option><option value={2}>2 words at a time</option><option value={3}>3 words at a time</option><option value={5}>5 words at a time</option></select>
        <label className="flex items-center gap-2" title="Colours each word while it is spoken (in the preview and the export). Uses the transcript's word timings: transcripts made before word timings existed need a Redo.">
          <span className="shrink-0 text-mute">Highlight spoken word</span>
          <select aria-label="Highlight spoken word" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={hi}
            onChange={e => { setHi(e.target.value); savePrefs({ captionHighlight: e.target.value }, CAPTION_STYLE_KEYS); }}>
            {Object.entries(HIGHLIGHTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <button className={btn + " w-full !bg-accent !text-black"} disabled={busy} onClick={() => run(async () => {
          if (dirty) await save();
          let caps: CaptionClip[];
          const segs = draft ?? tr.segments;
          if (per > 0 || hi) {   // word by word, or highlighted: the caption text as corrected, timed by the transcriber's word timings
            const r = await api<{ words: Word[]; edited: boolean }>(`${url}/words`);
            if (!r.words.length) { setMsg(`This transcript has no word timings. Use Redo to transcribe again, or choose ${per > 0 ? "Full lines" : "no highlight"}.`); return; }
            const timed = alignWords(segs, r.words);
            caps = (pieces.length ? pieces : [clip]).flatMap(p => per > 0 ? wordCaptions(timed, p, per) : lineCaptions(segs, timed, p)).sort((a, b) => a.start - b.start);
          } else {
            caps = (pieces.length ? pieces : [clip]).flatMap(p => captionsForClip(segs, p)).sort((a, b) => a.start - b.start);
          }
          if (!caps.length) { setMsg(clip.reverse || clip.freeze ? "Reversed or frozen clips have no matching speech." : "No speech in the part of the clip you kept."); return; }
          setMsg(`Added ${onAdd(caps, { ...(styleKey === "mine" && mine ? mine : (CAPTION_STYLES[styleKey] ?? CAPTION_STYLES.classic).style), ...(hi ? { highlight: hi } : {}) })} captions on a new text track.`);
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
        <button className={btn + " w-full"} disabled={busy} title="Suggests 15-60 s stretches that could stand alone as short clips: a clean start and end, a hook, energy, few um/uh. Rules, not an AI service; nothing leaves this computer."
          onClick={() => run(async () => { const r = await api<{ highlights: Hl[] }>(`${url}/highlights`); setHls(r.highlights); if (!r.highlights.length) setMsg("No stretch stood out (15-60 s with a clean start and end). Try a longer recording."); })}>Find highlights</button>
        {hls && hls.length > 0 && <ol className="space-y-2" data-testid="highlights">
          {hls.map((h, i) => { const sp = clip.speed || 1, tl = clip.start + (h.start - clip.in_point) / sp;
            const inClip = h.start >= clip.in_point && h.start < clip.in_point + clip.duration * sp;
            const make = (shape: "vertical" | "original") => run(async () => {
              const p = await api<{ id: string }>(`${url}/highlights/project`, { method: "POST", body: JSON.stringify({ start: h.start, end: h.end, shape }) });
              router.push(`/editor/${ws}/${p.id}`); });
            return <li key={h.start} className="rounded border border-line p-2">
              <div className="flex items-center gap-2"><b>{i + 1}.</b><span>{mmss(h.start)}–{mmss(h.end)} · {Math.round(h.end - h.start)} s</span>
                {inClip && onSeek && <button className="ml-auto text-mute underline" onClick={() => onSeek(tl)}>Play here</button>}</div>
              <p className="mt-1 line-clamp-3 text-mute">“{h.text}”</p>
              <p className="mt-1 text-[11px] text-mute">{h.reasons.join(" · ")}</p>
              <div className="mt-1 flex gap-2">
                <button className={btn + " flex-1"} disabled={busy} title="New 1080×1920 project with this part, picture cropped to fill, captions added" onClick={() => make("vertical")}>Make a vertical short</button>
                <button className={btn + " flex-1"} disabled={busy} title="New project with this part in the original shape, captions added" onClick={() => make("original")}>Make a clip</button></div>
              {h.copy && <button className="mt-1 text-mute underline" onClick={() => setIdeasFor(ideasFor === i ? null : i)}>{ideasFor === i ? "Hide title ideas" : "Title & description ideas"}</button>}
              {h.copy && ideasFor === i && <div className="mt-1"><CopyIdeasBox ideas={h.copy} vertical /></div>}
            </li>; })}
        </ol>}
        <button className={btn + " w-full"} disabled={busy} title="Title, description and hashtag ideas for the whole recording, written from what was said. Rules, not an AI service: drafts to edit."
          onClick={() => whole ? setWhole(null) : run(async () => setWhole(await api<CopyIdeas>(`${url}/copy`)))}>{whole ? "Hide title ideas" : "Write a title & description"}</button>
        {whole && <CopyIdeasBox ideas={whole} />}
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
          {!heard ? <button className={btn + " w-full"} disabled={busy} title="Lists every spoken word in this clip, so you can cut single words instead of whole captions"
            onClick={() => run(async () => {
              const r = await api<{ words: Word[] }>(`${url}/words`);
              if (!r.words.length) { setMsg("This transcript has no word timings. Use Redo to transcribe again, then try again."); return; }
              setHeard(r.words); setWpick(new Set()); anchor.current = null;
            })}>Cut single words…</button>
          : (() => {
            // every piece of this file on the track (a clip cut in two still lists all its words), in timeline order
            const parts = (pieces.length ? [...pieces] : [clip]).filter(p => !p.reverse && !p.freeze).sort((a, b) => a.start - b.start);
            const ws: Word[] = [], owner: number[] = [];
            parts.forEach((p, k) => wordsInClip(heard, p).forEach(w => { ws.push(w); owner.push(k); }));
            const spans = ws.map((w, i) => wordOnTimeline(w, parts[owner[i]]));
            const now = playhead === undefined ? -1 : wordAt(spans, playhead);   // the word being heard at the playhead
            const hits = findWords(ws, find), inHit = new Set(hits.flatMap(([i, n]) => Array.from({ length: n }, (_, k) => i + k)));
            const jump = (dir: 1 | -1) => {
              if (!hits.length) return;
              const k = ((hit < 0 ? (dir > 0 ? -1 : 0) : hit) + dir + hits.length) % hits.length;
              setHit(k); onSeek?.(spans[hits[k][0]][0]);
            };
            if (now !== lastNow.current) {   // keep the word being heard in view (after this render)
              lastNow.current = now;
              if (now >= 0) requestAnimationFrame(() => {
                const box = wordBox.current, el = box?.querySelector<HTMLElement>(`[data-word="${now}"]`), list = box?.closest<HTMLElement>(".overflow-y-auto");
                if (el && list) { const r = el.getBoundingClientRect(), l = list.getBoundingClientRect();
                  if (r.top < l.top || r.bottom > l.bottom) list.scrollTop += r.top - l.top - l.height / 3; }
              });
            }
            const cuts = parts.map((p, k) => {
              const idx = ws.map((_, i) => i).filter(i => owner[i] === k), first = idx[0] ?? 0;
              const local = [...wpick].filter(i => owner[i] === k).map(i => i - first);
              return [p, wordCutRanges(idx.map(i => ws[i]), local, p.in_point, p.in_point + p.duration * (p.speed || 1))] as const;
            }).filter(([, r]) => r.length);
            const ranges = cuts.flatMap(([, r]) => r);
            const secs = cuts.reduce((t, [p, r]) => t + r.reduce((n, [x, y]) => n + (y - x) / (p.speed || 1), 0), 0);
            const toggle = (i: number, shift: boolean) => setWpick(p => {
              const n = new Set(p);
              if (shift && anchor.current !== null) { const [a, b] = [Math.min(anchor.current, i), Math.max(anchor.current, i)]; for (let k = a; k <= b; k++) n.add(k); }
              else if (n.has(i)) n.delete(i); else n.add(i);
              anchor.current = i; return n;
            });
            return <div className="space-y-1 rounded border border-line p-1" data-testid="word-picker">
              <p className="text-mute">Click words to cut (Shift+click for a run of words). Double-click a word to move the playhead to it; the word being heard is underlined. Reversed or frozen pieces are not listed.</p>
              <div className="flex items-center gap-1">
                <input type="search" aria-label="Find in words" placeholder="Find a word or phrase" value={find} className="min-w-0 flex-1 rounded border border-line bg-raised p-1"
                  onChange={e => { setFind(e.target.value); setHit(-1); }} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); jump(e.shiftKey ? -1 : 1); } }} />
                {find.trim() && <span className="whitespace-nowrap text-mute" data-testid="find-count">{hits.length ? `${hit >= 0 ? hit + 1 : 0}/${hits.length}` : "none"}</span>}
                {hits.length > 0 && <>
                  <button type="button" className="text-mute underline" title="Previous match (Shift+Enter)" onClick={() => jump(-1)}>‹</button>
                  <button type="button" className="text-mute underline" title="Next match (Enter): moves the playhead there" onClick={() => jump(1)}>›</button>
                  <button type="button" className="text-mute underline" title="Mark every match for cutting" onClick={() => setWpick(p => new Set([...p, ...inHit]))}>Mark all</button></>}
              </div>
              <p ref={wordBox} className="flex flex-wrap gap-0.5 leading-6">{ws.map(([a, , w], i) => (
                <button key={`${a}-${i}`} type="button" data-word={i} data-found={inHit.has(i) || undefined} aria-pressed={wpick.has(i)} aria-current={i === now ? "true" : undefined} title={`${spans[i][0].toFixed(2)}s on the timeline`}
                  onClick={e => { if (e.detail < 2) toggle(i, e.shiftKey); }} onDoubleClick={() => { toggle(i, false); onSeek?.(spans[i][0]); }}
                  className={"rounded px-0.5 " + (wpick.has(i) ? "bg-accent text-black line-through" : inHit.has(i) ? "bg-yellow-300/30" : "hover:bg-raised") + (i === now ? " underline decoration-2 underline-offset-4 outline outline-1 outline-accent" : "")}>{w}</button>))}
                {!ws.length && <span className="text-mute">No words in the part of the clip you kept.</span>}</p>
              <div className="flex gap-2">
                {wpick.size > 0 && <button className={btn + " flex-1 !bg-accent !text-black"} disabled={busy || !ranges.length}
                  title="Removes these words from the clip and closes the gaps. Undo brings them back."
                  onClick={() => { const n = wpick.size; onCutMany(cuts.map(([p, r]) => [p.id, r])); setWpick(new Set()); anchor.current = null;
                    setMsg(`Cut ${n} word${n > 1 ? "s" : ""} (${secs.toFixed(1)}s). Undo brings them back.`); }}>
                  Cut {wpick.size} word{wpick.size > 1 ? "s" : ""}</button>}
                <button type="button" className="text-mute underline" onClick={() => { setHeard(null); setWpick(new Set()); }}>Done</button></div>
            </div>; })()}
          {pick.size > 0 && <button className={btn + " w-full !bg-accent !text-black"} disabled={busy} title="Removes these moments from the clip and closes the gaps. Undo brings them back."
            onClick={() => { onCut([...pick].sort((a, b) => a - b).map(i => [draft[i].start, draft[i].end] as [number, number])); setMsg(`Cut ${pick.size} caption${pick.size > 1 ? "s" : ""} from the clip. Undo brings them back.`); setPick(new Set()); }}>Cut {pick.size} selected from clip</button>}
        </div>}
      </>}
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
