"use client";
import { canClean, scriptFromClip, waitForJob } from "@/lib/aiaudio";
import AiVoice from "@/components/AiVoice";
import TextTemplates from "@/components/TextTemplates";
import { addFromTemplate, applyTemplate, restyleWithLayers, type TextTemplate } from "@/lib/textTemplates";
import NotificationBell, { openInNewTab } from "@/components/NotificationBell";
import BookendsBox from "@/components/BookendsBox";
import CaptionsPanel from "@/components/CaptionsPanel";
import SilencePanel from "@/components/SilencePanel";
import { uploadFile } from "@/lib/upload";
import { addCaptionTrack, CAPTION_STYLES, CAPTION_STYLE_KEYS, encodeCaptionStyle, HIGHLIGHTS } from "@/lib/captions";
import { cleanArtist, DEFAULT_PREFS, LOUDNESS_TARGETS, savePrefs, setPrefsPusher, SNAP_DISTANCES, syncPrefsFromAccount } from "@/lib/prefs";
import { SHORTCUT_GROUPS } from "@/lib/shortcuts";
import { TagEditor } from "@/components/TagEditor";
import ProxyBadge from "@/components/ProxyBadge";
import FolderChips from "@/components/FolderChips";
import { loadClipboard, saveClipboard } from "@/lib/clipboard";
import { ALL_FOLDERS, defaultExport, inFolder, loadFolder, saveFolder, validFolder } from "@/lib/projects";
import { applyKey, edgeColour } from "@/lib/chromakey";
import { ENHANCE_HIGHPASS_HZ, levelStep, rmsDb } from "@/lib/enhance";
import { noMatchText, captionBadge, captionsPending, proxyWaiting, filterAssets, isMediaFilter, isMediaSort, MEDIA_FILTER_LABELS, MEDIA_SORT_LABELS, MediaFilter, MediaSort, sortAssets, tagQuery , MEDIA_DRAG, pickDropped } from "@/lib/media";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, Asset, BASE, ensureSession, Project } from "@/lib/api";
import * as T from "@/lib/timeline";
import { exportNotice, notify } from "@/lib/native";
import { exportLabel, nextSeen, type Seen } from "@/lib/exportProgress";
import { DEFAULT_FONT_CSS, fontCss, fontGroups, styleNote, type FontList } from "@/lib/fonts";
import { useInk } from "@/lib/useInk";
import { isLibrary, libStyleNote, type LibFont } from "@/lib/fontLibrary";
import { ensureFamily } from "@/lib/fontLoader";
import FontLibrary from "@/components/FontLibrary";

type Job = { id: string; status: string; progress: number; error: string; result_asset_id: string | null; ahead?: number };
type Drag = { mode: "move" | "left" | "right"; id: string; x0: number; sx0: number; start0: number; base: T.Timeline; group?: string[]; moved?: boolean; fresh?: boolean };
const CANVAS: Record<string, [number, number]> = { "16:9 · 1080p": [1920, 1080], "16:9 · 720p": [1280, 720], "9:16 · vertical": [1080, 1920], "1:1 · square": [1080, 1080], "4:5 · portrait": [1080, 1350] };
const LABEL_W = 56;
const RULER_H = 24;   // the time ruler (h-6) stays at the top of the timeline while it scrolls

export default function Editor() {
  const { ws, id } = useParams<{ ws: string; id: string }>();
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [h, setH] = useState<T.History<T.Timeline>>(() => T.hist(T.emptyTimeline()));
  const [draft, setDraft] = useState<T.Timeline | null>(null);
  const [saved, setSaved] = useState<T.Timeline | null>(null);
  const [rev, setRev] = useState(1);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [mtoken, setMtoken] = useState("");
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);                       // shuttle speed (J/K/L): negative = backwards
  const [marks, setMarks] = useState<{ a: number | null; b: number | null }>({ a: null, b: null }); // In / Out marks (not saved with the project)
  const [loop, setLoop] = useState(false);
  const [rampTo, setRampTo] = useState(2);
  const [rampCurve, setRampCurve] = useState<T.RampCurve>("linear");
  const [rampSteps, setRampSteps] = useState(T.RAMP_STEPS);
  const [rampAll, setRampAll] = useState(false);   // later clips on the other unlocked tracks follow the ramp's new length
  const rateRef = useRef(1); rateRef.current = rate;
  const range = T.markRange(marks.a, marks.b);
  const [dipLevel, setDipLevel] = useState(0.3);   // how far "Dip the In–Out part" lowers a clip's sound
  const [volPick, setVolPick] = useState<number[]>([]);   // the volume points ticked in the clip panel
  const [volTo, setVolTo] = useState(0.5);   // the level "Set" gives them
  const rangeRef = useRef(range); rangeRef.current = range;
  const loopRef = useRef(loop); loopRef.current = loop;
  const stopAt = useRef<number | null>(null);               // "Play range" stops here
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => setVolPick([]), [sel]);
  const [more, setMore] = useState<string[]>([]); // extra clips in a multi-selection (Shift/Ctrl+click, Ctrl+A)
  const [pps, setPps] = useState(60);
  const [prefsLoaded, setPrefsLoaded] = useState(false); // state (not a ref) so saving only starts on the render after the saved values were applied
  const [msg, setMsg] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const exportSeen = useRef<Seen | null>(null);   // where the time-left estimate starts
  const [fontList, setFontList] = useState<FontList>({ categories: [], fonts: [] });
  useEffect(() => { api<FontList>(`/workspaces/${ws}/fonts`).then(setFontList).catch(() => {}); }, [ws]);
  const [libFonts, setLibFonts] = useState<Record<string, LibFont | null>>({});   // library families the titles use, loaded for the preview
  const [libPicker, setLibPicker] = useState<string | null>(null);
  const transRef = useRef<HTMLDivElement>(null);   // the clip panel's Transitions section: the timeline's edge markers jump to it
  const showTransitions = (id: string) => { setSel(id); setMore([]); setTimeout(() => transRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50); };                 // the title clip the font library is choosing for
  const clipboard = useRef<T.ClipboardItem | T.GroupClipboard | null>(null);
  const libKeys = [...new Set((h.present?.tracks ?? []).flatMap(t => t.clips.map(c => c.text?.font)).filter(isLibrary))].sort().join(",");
  useEffect(() => {   // load every library family a title uses, so the preview draws it (bold and italic from their real files)
    for (const id of libKeys ? libKeys.split(",") : []) if (!(id in libFonts)) {
      setLibFonts(m => ({ ...m, [id]: null }));
      ensureFamily(id).then(f => setLibFonts(m => ({ ...m, [id]: f })));
    }
  }, [libKeys, libFonts]);
  const [withChapters, setWithChapters] = useState(true);
  const [loudness, setLoudness] = useState("");   // export loudness target, remembered in this browser
  const [album, setAlbum] = useState("");   // MP3/WAV/MP4 tag: album or series (remembered)
  const [artist, setArtist] = useState(""); const [cover, setCover] = useState("");   // MP3 tags: artist (remembered) and cover art (this visit)
  const [exportFmt, setExportFmt] = useState<"mp4" | "mp3" | "wav">("mp4");
  const [thumbOpen, setThumbOpen] = useState(false);
  const [thumbTitle, setThumbTitle] = useState("");
  const [thumbSub, setThumbSub] = useState("");
  const [thumbPos, setThumbPos] = useState<"top" | "center" | "bottom">("bottom");
  const [thumbSide, setThumbSide] = useState<"center" | "left" | "right">("center");
  const [thumbLook, setThumbLook] = useState<"box" | "outline" | "shadow">("box");
  const [thumbEdge, setThumbEdge] = useState("#000000");   // the outline's or shadow's colour
  const [thumbZoom, setThumbZoom] = useState({ z: 1, x: 0.5, y: 0.5 });   // close in on part of the picture (this thumbnail only)
  const [thumbSizeKey, setThumbSizeKey] = useState("");   // "" = the project's own shape
  const [thumbColor, setThumbColor] = useState("#ffffff");
  const [thumbSubColor, setThumbSubColor] = useState("");   // the subtitle's own colour ("" = the title's)
  const [thumbFont, setThumbFont] = useState("");
  const [thumbBold, setThumbBold] = useState(false);
  const [thumbBusy, setThumbBusy] = useState(false);
  const [thumb, setThumb] = useState<{ id: string; at: number; error?: string } | null>(null);
  const [peaks, setPeaks] = useState<Record<string, number[]>>({});
  const drag = useRef<Drag | null>(null);
  const tl = draft ?? h.present;
  const marksKey = `${marks.a ?? ""}|${marks.b ?? ""}`;
  const [savedMarks, setSavedMarks] = useState("|");           // marks as last saved: changing them makes the project "unsaved" too
  const dirty = saved !== h.present || marksKey !== savedMarks;
  const total = T.totalDuration(tl);
  const videoClips = tl.tracks.filter(x => x.kind === "video").flatMap(x => x.clips).filter(c => !c.text);
  const allFill = videoClips.length > 0 && videoClips.every(c => c.fx?.fit === "cover");
  const assetMap = useMemo(() => new Map(assets.map(a => [a.id, a])), [assets]);
  // AI voiceover at the playhead: the time is kept when asked, and the clip lands there when the voice is ready
  const [voiceAt, setVoiceAt] = useState<number | null>(null);   // the playhead when "+ Voiceover" was pressed
  const [voiceWaiting, setVoiceWaiting] = useState(0);
  const voiceQueued = async (jobId: string, at: number) => {
    setVoiceWaiting(n => n + 1); setMsg(`Making the voiceover… it goes on the timeline at ${T.fmt(at)} when it's ready`);
    try {
      const s = await waitForJob(() => api(`/workspaces/${ws}/ai-audio/${jobId}`));
      if (s?.status === "failed") { setMsg(`AI voice failed: ${s.error}`); return; }
      if (!s?.asset_id) return;
      const list = await api<Asset[]>(`/workspaces/${ws}/assets`); setAssets(list);
      const a = list.find(x => x.id === s.asset_id);
      if (!a) { setMsg("The voiceover is ready but couldn't be found in the media list"); return; }
      const r = addAssets([a], at);
      if (r.ids.length) setMsg(`Added the voiceover at ${T.fmt(at)}`);
    } catch (e) { setMsg((e as Error).message); } finally { setVoiceWaiting(n => n - 1); }
  };
  // AI voice clean-up: a new, cleaned copy appears in the media list when it's done (the original stays)
  const [cleaning, setCleaning] = useState<string[]>([]);
  async function cleanVoice(a: { id: string; filename: string }) {
    setCleaning(c => [...c, a.id]);
    try {
      const j = await api<{ id: string }>(`/workspaces/${ws}/ai-audio/clean`, { method: "POST", body: JSON.stringify({ asset_id: a.id }) });
      setMsg(`Cleaning up the voice in “${a.filename}”… a new copy appears in the media list when it's done`);
      const s = await waitForJob(() => api(`/workspaces/${ws}/ai-audio/${j.id}`));   // up to an hour; the bell also says when it's done
      if (s?.status === "ready") { await loadAssets(); setMsg(`The cleaned-up copy of “${a.filename}” is in the media list`); }
      else if (s?.status === "failed") setMsg(`Voice clean-up failed: ${s.error}`);
    } catch (e) { setMsg((e as Error).message); } finally { setCleaning(c => c.filter(x => x !== a.id)); }
  }
  const downloadUrl = useCallback((aid: string) => `${BASE}/workspaces/${ws}/assets/${aid}/content?t=${mtoken}`, [ws, mtoken]);
  // Preview uses the light proxy when one exists; export always uses the original.
  const mediaUrl = useCallback((aid: string) => `${BASE}/workspaces/${ws}/assets/${aid}/${assetMap.get(aid)?.meta?.proxy === "ready" ? "proxy" : "content"}?t=${mtoken}`, [ws, mtoken, assetMap]);
  const commit = (next: T.Timeline) => setH(x => T.commit(x, next));
  const inkOf = useInk(fontList.fonts);   // letters' real height, so title boxes are the export's size
  // A piece of a title (a rising word, a fading letter) painted with its slice of the gradient over the whole block: the
  // gradient is the block's size, shifted by where the piece sits (its place before any motion).
  // A title fading letter by letter is faded by a mask over its box (the export's _letters mask), so the box fades with
  // its letters: each line's letters are measured where they sit in the box.
  const letterMasks = useRef(new Map<string, Record<string, string>>());
  const setMask = (el: HTMLElement | null, m?: Record<string, string>) => {
    if (!el) return;
    for (const k of ["mask-image", "mask-size", "mask-position", "mask-repeat"]) { el.style.removeProperty(k); el.style.removeProperty("-webkit-" + k); }
    if (!m) return;
    el.style.setProperty("mask-image", m.maskImage); el.style.setProperty("-webkit-mask-image", m.maskImage);
    el.style.setProperty("mask-size", m.maskSize); el.style.setProperty("-webkit-mask-size", m.maskSize);
    el.style.setProperty("mask-position", m.maskPosition); el.style.setProperty("-webkit-mask-position", m.maskPosition);
    el.style.setProperty("mask-repeat", m.maskRepeat); el.style.setProperty("-webkit-mask-repeat", m.maskRepeat);
  };
  const fadeByLetters = (el: HTMLElement | null, c: T.Clip, fading: number[] | null) => {
    if (!el) return;
    if (!fading || !c.text) { letterMasks.current.delete(c.id); setMask(el, undefined); return; }
    const spans = [...el.querySelectorAll<HTMLElement>("[data-testid=fading-letter]")];
    let k = 0;
    const lines: T.LineBox[] = c.text.content.split("\n").map(line => {
      const mine = spans.slice(k, k + [...line].length); k += [...line].length;
      if (!mine.length) return null;
      const left = Math.min(...mine.map(s => s.offsetLeft)), right = Math.max(...mine.map(s => s.offsetLeft + s.offsetWidth));
      const mid = mine.reduce((a, s) => a + s.offsetTop + s.offsetHeight / 2, 0) / mine.length;
      return { left, right, mid };
    });
    const m = T.letterMask(c.text.content, fading, lines, el.offsetHeight);
    letterMasks.current.set(c.id, m); setMask(el, m);
  };
  // A boxed title rising word by word: its box is drawn as one tile per word (the export's cut, T.riseTiles), each
  // tile rising and fading with its word. The tiles are made here, inside a holder React leaves empty.
  const riseBox = (el: HTMLElement | null, c: T.Clip, rising: ReturnType<typeof T.riseWords>) => {
    const holder = el?.querySelector<HTMLElement>(":scope > [data-testid=rise-tiles]");
    if (!el || !holder) return;
    if (!rising || !c.text?.box) { holder.replaceChildren(); return; }
    const spans = [...el.querySelectorAll<HTMLElement>("[data-testid=rising-word]")];
    const count = c.text.content.split("\n").length;
    const lines: { words: { left: number; right: number }[]; mid: number }[] = Array.from({ length: count }, () => ({ words: [], mid: NaN }));
    const moves: { dy: number; scale: number; opacity: number; cx: number; cy: number }[] = [];
    let line = 0, k = 0;
    for (const p of rising) {
      if (!p.word) { line += (p.s.match(/\n/g) ?? []).length; continue; }
      const sp = spans[k++];
      if (!sp) continue;
      lines[line].words.push({ left: sp.offsetLeft, right: sp.offsetLeft + sp.offsetWidth });
      const mid = sp.offsetTop + sp.offsetHeight / 2;
      lines[line].mid = Number.isNaN(lines[line].mid) ? mid : lines[line].mid;
      moves.push({ dy: p.dy, scale: p.scale, opacity: p.opacity, cx: sp.offsetLeft + sp.offsetWidth / 2, cy: mid });
    }
    // lines with no words: placed by the spacing of the lines that have some
    const known = lines.map((l, i) => [i, l.mid] as const).filter(([, m]) => !Number.isNaN(m));
    if (!known.length) { holder.replaceChildren(); return; }
    const pitch = known.length > 1 ? (known[known.length - 1][1] - known[0][1]) / (known[known.length - 1][0] - known[0][0]) : el.offsetHeight / count;
    lines.forEach((l, i) => { if (Number.isNaN(l.mid)) l.mid = known[0][1] + (i - known[0][0]) * pitch; });
    const W = el.offsetWidth, H = el.offsetHeight;
    const fill = T.boxBlockCss(c.text, inkOf(c.text), px => `${(px / 1080) * 100}cqh`).background;
    holder.replaceChildren(...T.riseTiles(lines, W, H).map(tile => {
      const box = document.createElement("span"), inner = document.createElement("span");
      const mv = tile.word >= 0 ? moves[tile.word] : { dy: 0, scale: 1, opacity: 1, cx: 0, cy: 0 };
      // a bursting word's tile grows about the word's middle, as the export scales it
      Object.assign(box.style, { position: "absolute", left: `${tile.x}px`, top: `${tile.y}px`, width: `${tile.w}px`, height: `${tile.h}px`, overflow: "hidden",
        transform: `translateY(${mv.dy}em) scale(${mv.scale})`, transformOrigin: `${mv.cx - tile.x}px ${mv.cy - tile.y}px`, opacity: String(mv.opacity) });
      Object.assign(inner.style, { position: "absolute", left: `${-tile.x}px`, top: `${-tile.y}px`, width: `${W}px`, height: `${H}px`, background: fill });
      box.dataset.testid = "rise-tile";
      box.append(inner);
      return box;
    }));
  };
  const gradSlice = (el: HTMLElement | null) => {
    const b = el?.offsetParent as HTMLElement | null;
    if (!el || !b) return;
    el.style.backgroundSize = `${b.offsetWidth}px ${b.offsetHeight}px`;
    el.style.backgroundPosition = `${-el.offsetLeft}px ${-el.offsetTop}px`;
  };

  // ---- load ----
  const loadAssets = useCallback(() => api<Asset[]>(`/workspaces/${ws}/assets`).then(setAssets), [ws]);
  useEffect(() => {
    ensureSession().then(ok => { if (!ok) router.replace("/"); });
    (async () => {
      try {
        const p = await api<Project>(`/workspaces/${ws}/projects/${id}`);
        const doc = T.normalize(p.document as Partial<T.Timeline>);
        setProject(p); setRev(p.revision); setH(T.hist(doc)); setSaved(doc); setExportFmt(defaultExport(p.kind));
        const mk = T.marksFromDoc(p.document); setMarks(mk); setSavedMarks(`${mk.a ?? ""}|${mk.b ?? ""}`);
        await loadAssets();
        api<{ id: string; role: string }[]>("/workspaces").then(l => setCanTag(["owner", "admin", "editor"].includes(l.find(x => x.id === ws)?.role ?? ""))).catch(() => {});
        const refresh = async () => setMtoken((await api<{ access_token: string }>("/auth/media-token")).access_token);
        await refresh();
        const iv = setInterval(refresh, 25 * 60 * 1000);
        return () => clearInterval(iv);
      } catch (e) { setMsg((e as Error).message); }
    })();
  }, [ws, id, router, loadAssets]);

  const proxyPending = assets.some(proxyWaiting);
  const ccBusy = captionsPending(assets);
  useEffect(() => { if (!proxyPending && !ccBusy) return; const iv = setInterval(loadAssets, ccBusy ? 3000 : 4000); return () => clearInterval(iv); }, [proxyPending, ccBusy, loadAssets]);

  // ---- waveforms (fetched lazily for audio-bearing assets in use) ----
  const requested = useRef(new Set<string>());
  useEffect(() => {
    for (const tr of tl.tracks) for (const c of tr.clips) {
      const a = assetMap.get(c.asset_id);
      if (!a || requested.current.has(a.id) || !(a.media_type === "audio" || a.meta?.has_audio)) continue;
      requested.current.add(a.id);
      // The server builds waveforms in the background (202 "pending"): ask again until they are ready (about 3 minutes at most).
      const get = (tries: number) => api<{ peaks?: number[] }>(`/workspaces/${ws}/assets/${a.id}/waveform`)
        .then(r => { if (r.peaks) setPeaks(p => ({ ...p, [a.id]: r.peaks! })); else if (tries > 0) setTimeout(() => get(tries - 1), 1500); })
        .catch(() => {});
      get(120);
    }
  }, [tl, assetMap, ws]);

  // ---- save / render ----
  const save = useCallback(async (): Promise<boolean> => {
    try {
      const doc = h.present;
      const withMarks = { ...doc, mark_in: marks.a, mark_out: marks.b };
      const p = await api<Project>(`/workspaces/${ws}/projects/${id}`, { method: "PATCH", body: JSON.stringify({ document: withMarks, base_revision: rev }) });
      setRev(p.revision); setSaved(doc); setSavedMarks(marksKey); setMsg("Saved"); return true;
    } catch (e) { setMsg(`Save failed: ${(e as Error).message}`); return false; }
  }, [h.present, ws, id, rev, marks, marksKey]);

  const saveRef = useRef(save); saveRef.current = save;
  const makeThumb = async () => { // a still of the composed timeline at the playhead, saved into the media library
    setThumbBusy(true); setThumb(null);
    try {
      if (dirty && !(await save())) throw new Error("Could not save the project first");
      const r = await api<{ id: string }>(`/workspaces/${ws}/projects/${id}/thumbnail`, { method: "POST", body: JSON.stringify({ at: Math.round(t * 100) / 100, title: thumbTitle.trim(), subtitle: thumbSub.trim(), position: thumbPos, side: thumbSide, look: thumbLook, edge_color: thumbEdge, color: thumbColor, subtitle_color: thumbSub.trim() ? thumbSubColor : "", font: thumbFont, bold: thumbBold, ...(thumbSizeKey ? { preset: thumbSizeKey } : {}),
        ...(thumbZoom.z > 1 ? { zoom: thumbZoom.z, zoom_x: thumbZoom.x, zoom_y: thumbZoom.y } : {}) }) });
      setThumb({ id: r.id, at: t }); loadAssets();
    } catch (e) { setThumb({ id: "", at: t, error: (e as Error).message }); }
    finally { setThumbBusy(false); }
  };
  useEffect(() => { // autosave 2 s after the last edit
    if (!dirty || !project) return;
    const to = setTimeout(() => { saveRef.current(); }, 2000);
    return () => clearTimeout(to);
  }, [h.present, dirty, project, marksKey]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function render(range?: [number, number]) {
    setMsg(""); setJob(null); exportSeen.current = null;
    if (dirty && !(await save())) return;
    try {
      const j = await api<Job>(`/workspaces/${ws}/projects/${id}/render`, { method: "POST", body: JSON.stringify({ format: exportFmt, chapters: withChapters, loudness, artist: artist.trim(), album: album.trim(), ...(exportFmt === "mp3" && cover && assets.some(a => a.id === cover) ? { cover_asset_id: cover } : {}), ...(range ? { start: range[0], end: range[1] } : {}) }), headers: { "Idempotency-Key": crypto.randomUUID() } });
      setJob(j);
    } catch (e) { setMsg((e as Error).message); }
  }
  useEffect(() => {
    if (!job || ["done", "failed", "cancelled"].includes(job.status)) return;
    const iv = setInterval(async () => {
      const j = await api<Job>(`/workspaces/${ws}/jobs/${job.id}`).catch(() => null);
      if (j) {
        const n = exportNotice(job.status, j.status, project?.name ?? "", j.error);
        if (n) notify(n.title, n.body);  // desktop app only; nothing happens on the web
        exportSeen.current = nextSeen(exportSeen.current, j, Date.now());
        setJob(j); if (j.status === "done") loadAssets();
      }
    }, 700);
    return () => clearInterval(iv);
  }, [job, ws, loadAssets, project?.name]);

  // ---- playback clock ----
  useEffect(() => {
    if (!playing) return;
    let last = performance.now(), raf = 0;
    const tick = (now: number) => {
      const dt = (now - last) / 1000; last = now;
      const r = rateRef.current;
      setT(prev => {
        const n = prev + dt * r, m = rangeRef.current;
        if (r > 0 && m && loopRef.current && prev < m[1] && n >= m[1]) return m[0];       // loop the marked range
        if (r > 0 && stopAt.current !== null && prev < stopAt.current && n >= stopAt.current) { const e = stopAt.current; stopAt.current = null; setPlaying(false); return e; }
        if (n >= total) { setPlaying(false); return total; }
        if (r < 0 && n <= 0) { setPlaying(false); return 0; }   // only when going backwards: at t=0 the first frame can have a zero time step
        return n;
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, total]);

  // ---- editing actions ----
  const selInfo = sel ? T.findClip(tl, sel) : null;
  const selIds = sel ? [sel, ...more.filter(x => x !== sel && T.findClip(tl, x))] : [];
  const act = {
    split: () => {
      if (selIds.length > 1) { const r = T.splitGroup(h.present, selIds, t); if (r.count) { commit(r.tl); setMsg(`Split ${r.count} clips at the playhead`); } else setMsg("No selected clip spans the playhead"); return; }
      const c = selInfo?.clip ?? T.activeVideoClip(tl, t) ?? T.activeAudioClip(tl, t); if (c) { const n = T.splitAt(h.present, c.id, t); commit(n); } },
    del: () => { if (selIds.length > 1) { commit(T.deleteClips(h.present, selIds)); setSel(null); setMore([]); } else if (sel) { commit(T.deleteClip(h.present, sel)); setSel(null); } },
    dup: () => {
      if (selIds.length > 1) { const r = T.duplicateGroup(h.present, selIds); if (r) { commit(r.tl); setSel(r.ids[0]); setMore(r.ids.slice(1)); setMsg(`Duplicated ${r.ids.length} clips`); } else setMsg("Could not duplicate the group (a track is locked)"); return; }
      if (sel) commit(T.duplicateClip(h.present, sel));
    },
    ripple: () => { if (sel) { commit(T.rippleDelete(h.present, sel)); setSel(null); } },
    group: () => {
      const g = T.groupClips(h.present, selIds);
      if (!g) { setMsg("Select two or more clips to group them"); return; }
      commit(g.tl); setSel(g.ids[0]); setMore(g.ids.slice(1)); setMsg(`Grouped ${g.ids.length} clips: a click on any of them picks them all up (Alt-click: one)`);
    },
    ungroup: () => {
      const u = T.ungroup(h.present, selIds.length ? selIds : sel ? [sel] : []);
      if (!u.count) { setMsg("Nothing selected is in a group"); return; }
      commit(u.tl); setMsg(`Ungrouped ${u.count} clips`);
    },
    undo: () => setH(T.undo), redo: () => setH(T.redo),
  };
  const addTitle = () => { const r = T.addText(h.present, t); commit(r.tl); setSel(r.id); };
  // Text templates: a new title at the playhead, or the selected title (or its whole track) restyled; one undo step.
  const [tplOpen, setTplOpen] = useState(false);
  const pickTemplate = (tpl: TextTemplate, scope: "new" | "one" | "track") => {
    setTplOpen(false);
    if (scope === "new" || !selInfo?.clip.text) {
      const r = addFromTemplate(h.present, t, tpl);
      if (!r.id) { setMsg("The title track is locked: unlock it to add a title"); return; }
      // every layer starts selected, so the template moves, shifts on the timeline and deletes as one
      commit(r.tl); setSel(r.id); setMore(r.ids.filter(x => x !== r.id));
      setMsg(r.ids.length > 1 ? `Added "${tpl.name}" (${r.ids.length} layers, selected together) at the playhead` : `Added "${tpl.name}" at the playhead`); return;
    }
    if (selInfo.track.locked) { setMsg("That title's track is locked"); return; }
    if (scope === "track") {
      commit(applyTemplate(h.present, selInfo.clip.id, tpl, scope));
      setMsg(`"${tpl.name}" applied to ${selInfo.track.clips.filter(c => c.text).length} titles`); return;
    }
    // one title: restyled, with the template's other layers added round it and selected with it
    const r = restyleWithLayers(h.present, selInfo.clip.id, tpl);
    commit(r.tl); setSel(selInfo.clip.id); setMore(r.ids.slice(1));
    setMsg(r.ids.length > 1 ? `"${tpl.name}" applied to this title, with ${r.ids.length - 1} more layer${r.ids.length > 2 ? "s" : ""} to fill in` : `"${tpl.name}" applied to this title`);
  };
  /** Put a media file on the timeline at `at` (the playhead for the + button, the drop point when dragged) and select it.
   * Works on the latest timeline, so it is safe to call after an upload finishes. Returns where the clip ends (or null). */
  const presentRef = useRef(h.present); presentRef.current = h.present;
  const addAssets = (list: Asset[], at = t, overTrack: string | null = null) => {
    const r = T.placeMedia(presentRef.current, list.map(a => ({ id: a.id, media_type: a.media_type, duration: a.meta?.duration, name: a.filename })), at, overTrack);
    if (r.ids.length) { presentRef.current = r.tl; commit(r.tl); setSel(r.ids[0]); setMore(r.ids.slice(1)); }
    if (r.skipped.length) setMsg(`No unlocked track for ${r.skipped.join(", ")}`);
    return r;
  };
  const addAsset = (a: Asset, at = t, overTrack: string | null = null) => { addAssets([a], at, overTrack); };
  /** Upload files dropped from the computer; with `place`, each one is then put on the timeline, one after another from the drop point. */
  const [dropBusy, setDropBusy] = useState(false);
  const uploadDropped = async (list: FileList, place?: { at: number; track: string }) => {
    const { ok, skipped } = pickDropped([...list]);
    if (!ok.length) { setMsg(skipped.length ? `Not a video, sound or image file: ${skipped.join(", ")}` : "Nothing to upload"); return; }
    setDropBusy(true); setPlaying(false);
    const up: Asset[] = [];
    let failed = "";
    for (const [i, f] of ok.entries()) {
      try { up.push(await uploadFile(ws, f, p => setMsg(`Uploading ${i + 1} of ${ok.length}: ${f.name} ${Math.round(p * 100)}%`))); }
      catch (x) { failed = `${f.name}: ${(x as Error).message}`; break; }
    }
    await loadAssets();
    // everything that uploaded goes on in one change, so a single Undo takes the whole drop back
    const placed = place && up.length ? addAssets(up, place.at, place.track) : null;
    setMsg(failed ? `${failed} (${up.length} of ${ok.length} uploaded${placed?.ids.length ? " and placed" : ""})`
      : `Uploaded ${up.length} file${up.length === 1 ? "" : "s"}${placed?.ids.length ? " onto the timeline" : ""}${skipped.length ? ` (skipped ${skipped.join(", ")})` : ""}`);
    setDropBusy(false);
  };
  // a media file dragged from the panel over a track: where it would land (snapped like a clip move), shown as a guide line
  const dropAt = (e: React.DragEvent<HTMLElement>) => {
    const raw = Math.max(0, (e.clientX - e.currentTarget.getBoundingClientRect().left) / pps);
    return snapRef.current ? T.snapPoint(h.present, raw, snapPxRef.current / pps, t).t : raw;
  };
  const onLaneDragOver = (e: React.DragEvent<HTMLElement>) => {
    if (!e.dataTransfer.types.includes(MEDIA_DRAG) && !e.dataTransfer.types.includes("Files")) return;
    e.preventDefault(); e.dataTransfer.dropEffect = "copy"; setGuide(dropAt(e));
  };
  const onLaneDrop = (e: React.DragEvent<HTMLElement>, trackId: string) => {
    setGuide(null);
    if (e.dataTransfer.files.length && !e.dataTransfer.types.includes(MEDIA_DRAG)) { e.preventDefault(); if (!dropBusy) uploadDropped(e.dataTransfer.files, { at: dropAt(e), track: trackId }); return; }
    const a = assetMap.get(e.dataTransfer.getData(MEDIA_DRAG));
    if (!a) return;
    e.preventDefault(); setPlaying(false); addAsset(a, dropAt(e), trackId);
  };
  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]; if (!file) return;
    setMsg("Uploading…");
    try { await uploadFile(ws, file, p => setMsg(`Uploading… ${Math.round(p * 100)}%`)); await loadAssets(); setMsg("Uploaded"); } catch (x) { setMsg((x as Error).message); }
    e.target.value = "";
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName)) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key === "z") { e.preventDefault(); e.shiftKey ? act.redo() : act.undo(); }
      else if (mod && e.key === "y") { e.preventDefault(); act.redo(); }
      else if (mod && e.key === "s") { e.preventDefault(); save(); }
      else if (mod && (e.key === "f" || e.key === "F")) { e.preventDefault(); setFr(f => f ?? { find: "", repl: "", matchCase: false, wholeWord: false }); setTimeout(() => findRef.current?.select(), 0); }
      else if (mod && (e.key === "g" || e.key === "G")) { e.preventDefault(); e.shiftKey ? act.ungroup() : act.group(); }
      else if (mod && (e.key === "a" || e.key === "A")) { const all = T.allClipIds(h.present); if (all.length) { e.preventDefault(); setSel(all[0]); setMore(all.slice(1)); setMsg(`Selected ${all.length} clips`); } }
      else if (e.key === "?") { e.preventDefault(); setKeysOpen(o => !o); }
      else if (!mod && (e.key === "m" || e.key === "M")) { commit(T.toggleMarker(h.present, t)); }
      else if (!mod && (e.key === "," || e.key === ".")) { const to = T.jumpMarker(h.present, t, e.key === "." ? 1 : -1); if (to !== null) { setPlaying(false); setT(to); } else setMsg(e.key === "." ? "No later marker" : "No earlier marker"); }
      else if (e.key === "Escape" && keysOpen) setKeysOpen(false);
      else if (e.key === "Escape" && selIds.length) { setSel(null); setMore([]); }
      else if (mod && (e.key === "c" || e.key === "C")) { const it = selIds.length > 1 ? T.copyGroup(h.present, selIds) : T.copyClip(h.present, sel); if (it) { e.preventDefault(); clipboard.current = it; saveClipboard(localStorage, ws, it); setMsg(selIds.length > 1 ? `Copied ${selIds.length} clips` : "Copied"); } }
      else if (mod && (e.key === "v" || e.key === "V")) {
        // the browser-wide clipboard first (copied in another project or tab), else what this page copied
        const got = loadClipboard(localStorage, ws, aid => assetMap.has(aid));
        if ("error" in got && got.error !== "empty") {
          e.preventDefault();
          setMsg(got.error === "other-workspace" ? "The copied clips are from another workspace, so their media is not here" : "Cannot paste: a copied clip's media has been deleted from the library");
          return;
        }
        const cb = "item" in got ? got.item : clipboard.current;
        if (!cb) return;
        e.preventDefault();
        if ("items" in cb) {
          const g = T.pasteGroup(h.present, cb, t);
          if (g) { commit(g.tl); setSel(g.ids[0]); setMore(g.ids.slice(1)); setMsg(`Pasted ${g.ids.length} clips at the playhead`); }
          else setMsg("Cannot paste the group here: a track is locked, or an audio clip would land on another (move the playhead)");
          return;
        }
        const r = T.pasteClip(h.present, cb, t, selInfo?.track.id);
        if (r) { commit(r.tl); setSel(r.id); setMore([]); setMsg("Pasted at the playhead"); } else setMsg("No unlocked track of that kind to paste onto");
      }
      else if (!mod && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); setPlaying(false); setT(T.stepTime(t, e.key === "ArrowLeft" ? -1 : 1, h.present.fps, e.shiftKey, total)); }
      else if (!mod && e.key === "Home") { e.preventDefault(); setPlaying(false); setT(0); }
      else if (!mod && e.key === "End") { e.preventDefault(); setPlaying(false); setT(total); }
      else if (!mod && (e.key === "[" || e.key === "]")) {
        const c = selInfo?.clip ?? T.activeVideoClip(h.present, t) ?? T.activeAudioClip(h.present, t);
        if (c) { e.preventDefault(); commit(T.trimToPlayhead(h.present, c.id, t, e.key === "[" ? "start" : "end")); }
      }
      else if (!mod && (e.key === "l" || e.key === "L" || e.key === "j" || e.key === "J")) {
        e.preventDefault(); const dir = e.key.toLowerCase() === "l" ? 1 : -1;
        if (dir === -1 && t <= 0) return;
        if (dir === 1 && t >= total) setT(0);
        stopAt.current = null; setRate(T.shuttleRate(rate, playing, dir)); setPlaying(true);
      }
      else if (!mod && (e.key === "k" || e.key === "K")) { e.preventDefault(); setPlaying(false); setRate(1); stopAt.current = null; }
      else if (!mod && (e.key === "i" || e.key === "I")) { e.preventDefault(); setMarks(m => ({ a: t, b: m.b !== null && m.b <= t ? null : m.b })); setMsg(`In mark at ${T.fmt(t)}`); }
      else if (!mod && (e.key === "o" || e.key === "O")) { e.preventDefault(); setMarks(m => ({ a: m.a !== null && m.a >= t ? null : m.a, b: t })); setMsg(`Out mark at ${T.fmt(t)}`); }
      else if (!mod && e.shiftKey && (e.key === "x" || e.key === "X")) { e.preventDefault(); const s = T.sectionAt(h.present, t, total);
        if (s) { setMarks({ a: s[0], b: s[1] }); setMsg(`Range set to the section ${T.fmt(s[0])} – ${T.fmt(s[1])}`); } }
      else if (!mod && (e.key === "x" || e.key === "X")) { e.preventDefault(); setMarks({ a: null, b: null }); }
      else if (e.key === " ") { e.preventDefault(); setRate(1); stopAt.current = null; setPlaying(p => !p); }
      else if (e.key === "n" || e.key === "N") setSnapOn(v => !v);
      else if (e.shiftKey && (e.key === "s" || e.key === "S")) { const r = T.splitGroup(h.present, null, t); if (r.count) { commit(r.tl); setMsg(`Split ${r.count} clips on all tracks`); } else setMsg("Nothing spans the playhead on an unlocked track"); }
      else if (e.key === "s" || e.key === "S") act.split();
      else if (e.key === "Delete" || e.key === "Backspace") (e.shiftKey ? act.ripple : act.del)();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // ---- drag (move / trim) ----
  const tlBox = () => document.querySelector<HTMLElement>("[data-testid=timeline]");
  /** While a drag is held near the timeline's left or right edge (and, for clip moves and box select, its top or bottom edge), keep
   * scrolling it and re-run the drag's move step so what is dragged stays under the pointer. */
  const edgeScroll = (move: (ev: MouseEvent) => void, vertical = false) => {
    let last: MouseEvent | null = null, raf = 0;
    const tick = () => {
      const el = tlBox();
      if (el && last) {
        const [vx, vy] = T.edgeStep(last.clientX, last.clientY, el.getBoundingClientRect(), LABEL_W, RULER_H, vertical);
        const bx = el.scrollLeft, by = el.scrollTop;
        if (vx) el.scrollLeft = bx + vx;
        if (vy) el.scrollTop = by + vy;
        if (el.scrollLeft !== bx || el.scrollTop !== by) move(last);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return { track: (ev: MouseEvent) => { last = ev; }, stop: () => cancelAnimationFrame(raf) };
  };
  const onClipDown = (e: React.MouseEvent, c: T.Clip, mode: Drag["mode"]) => {
    e.stopPropagation(); setPlaying(false);
    if (mode === "move" && (e.shiftKey || e.ctrlKey || e.metaKey)) { const nx = T.toggleSel(selIds, c.id); setSel(nx[0] ?? null); setMore(nx.slice(1)); return; }
    let group = mode === "move" && selIds.length > 1 && selIds.includes(c.id) ? selIds : undefined;
    // a click on a template's title or one of its layers picks up the whole set (Alt: just this one)
    const alone = sel === c.id && !more.length;   // already picked out on its own: stays so
    const set = mode === "move" && !group && !e.altKey && !alone ? T.groupOf(h.present, c.id) : [];
    const fresh = set.length > 1;
    if (fresh) { group = set; setSel(c.id); setMore(set.filter(x => x !== c.id)); }
    if (!group) { setSel(c.id); setMore([]); }
    drag.current = { mode, id: c.id, x0: e.clientX, sx0: tlBox()?.scrollLeft ?? 0, start0: c.start, base: h.present, group, fresh };
    const move = (ev: MouseEvent) => {
      const d = drag.current; if (!d) return;
      const dt = (ev.clientX - d.x0 + ((tlBox()?.scrollLeft ?? 0) - d.sx0)) / pps, tol = snapPxRef.current / pps, f = T.findClip(d.base, d.id)!; // scrolling during the drag counts as movement
      let next: T.Timeline;
      const ign = d.group ?? d.id, want = d.start0 + dt, tolS = snapRef.current ? tol : -1; // a negative tolerance means snapping is off
      const sn = (x: number) => T.snapPoint(d.base, x, tolS, t, ign);
      if (d.mode === "move") {
        const a1 = sn(want), a2 = sn(want + f.clip.duration);
        let s = a1.t, at = a1.at;
        if (a2.at !== null && Math.abs(a2.t - f.clip.duration - want) < Math.abs(s - want)) { s = a2.t - f.clip.duration; at = a2.at; }
        setGuide(at);
        if (d.group) { setDraft(T.moveClips(d.base, d.group, s - d.start0)); d.moved = true; return; }
        const row = (document.elementFromPoint(ev.clientX, ev.clientY) as HTMLElement | null)?.closest("[data-track]") as HTMLElement | null;
        next = T.moveClip(d.base, d.id, s, row?.dataset.track);
      } else if (d.mode === "left") { const p = sn(want); setGuide(p.at); next = T.trimLeft(d.base, d.id, p.t); }
      else {
        const a = assetMap.get(f.clip.asset_id);
        const p = sn(f.clip.start + f.clip.duration + dt); setGuide(p.at); const end = p.t;
        next = T.trimRight(d.base, d.id, end, a?.media_type === "image" ? undefined : a?.meta?.duration);
      }
      setDraft(next);
    };
    const es = edgeScroll(move, mode === "move");
    const mvTrack = (ev: MouseEvent) => { es.track(ev); move(ev); };
    const up = () => {
      es.stop(); window.removeEventListener("mousemove", mvTrack); window.removeEventListener("mouseup", up);
      const d = drag.current; drag.current = null; setGuide(null);
      if (d?.group && !d.moved && !d.fresh) { setSel(c.id); setMore([]); } // a plain click on a group member narrows the selection to it
      setDraft(cur => { if (cur) commit(cur); return null; });
    };
    window.addEventListener("mousemove", mvTrack); window.addEventListener("mouseup", up);
  };

  // Drag a volume point on the timeline: time between its neighbours, level by height; one Undo step for the whole drag.
  const [volTip, setVolTip] = useState<{ id: string; x: number; text: string } | null>(null);
  /** A marker on the ruler: a click jumps to it; dragging moves it (snapped to the frame grid, one undo step). */
  const onMarkerDown = (e: React.MouseEvent, index: number, at: number) => {
    e.stopPropagation(); e.preventDefault(); setPlaying(false);
    const x0 = e.clientX, base = h.present; let moved = false;
    const move = (ev: MouseEvent) => {
      if (!moved && Math.abs(ev.clientX - x0) < 4) return;
      moved = true;
      const to = Math.round((at + (ev.clientX - x0) / pps) * 30) / 30;
      setDraft(T.moveMarker(base, index, to)); setMsg(`Marker at ${T.fmt(Math.max(0, to))}`);
    };
    const up = () => {
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
      if (!moved) { setT(at); return; }
      setDraft(cur => { if (cur && cur !== base) commit(cur); return null; });
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };

  const onVolDown = (e: React.MouseEvent, c: T.Clip, index: number) => {
    e.stopPropagation(); e.preventDefault(); setPlaying(false);
    if (e.shiftKey || e.ctrlKey || e.metaKey) {   // tick or untick it (the clip panel's tick boxes), no drag
      setVolPick(v => v.includes(index) ? v.filter(x => x !== index) : [...v, index].sort((a, b) => a - b));
      return;
    }
    const svg = (e.currentTarget as SVGElement).ownerSVGElement; if (!svg) return;
    const base = h.present;
    const move = (ev: MouseEvent) => {
      const r = svg.getBoundingClientRect();
      const lt = ((ev.clientX - r.left) / r.width) * c.duration, gain = T.heightGain(1 - (ev.clientY - r.top) / r.height);
      const next = T.updateVolKey(base, c.id, index, { t: lt, gain });
      const k = T.findClip(next, c.id)?.clip.vol_keys?.[index];
      if (k) setVolTip({ id: c.id, x: k.t * pps, text: `${T.gainLabel(k.gain)} · ${k.t.toFixed(2)}s` });
      setDraft(next);
    };
    const up = () => {
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
      setVolTip(null); setDraft(cur => { if (cur) commit(cur); return null; });
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };

  // Drag a title up or down on the preview: changes its nudge (one undo step; a click without moving only selects it).
  const onTurnDown = (e: React.MouseEvent, c: T.Clip) => {
    if (!c.text || e.button !== 0) return;
    const f = T.findClip(h.present, c.id); if (!f || f.track.locked) return;
    e.preventDefault(); e.stopPropagation(); setPlaying(false);
    const r = (e.currentTarget as HTMLElement).parentElement!.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const base = h.present, local = t - c.start, extra = T.titleAngle(c, t) - T.spinAt(c.text, local);   // tumbling / swaying isn't set by the handle
    const move = (ev: MouseEvent) => {
      let a = (Math.atan2(ev.clientY - cy, ev.clientX - cx) * 180) / Math.PI + 90 - extra;
      if (ev.shiftKey) a = Math.round(a / 15) * 15;
      a = ((((a + 180) % 360) + 360) % 360) - 180;
      setNudgeTip(`Angle ${Math.round(a)}°`); setDraft(T.setAngleAt(base, c.id, local, a));
    };
    const up = () => {
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); setNudgeTip(null);
      setDraft(cur => { if (cur) commit(cur); return null; });
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };
  // Drag a corner of a selected title's box: the title grows or shrinks about its centre (its font size; one undo step).
  const onResizeDown = (e: React.MouseEvent, c: T.Clip) => {
    if (!c.text || e.button !== 0) return;
    const f = T.findClip(h.present, c.id); if (!f || f.track.locked) return;
    e.preventDefault(); e.stopPropagation(); setPlaying(false);
    const r = (e.currentTarget as HTMLElement).parentElement!.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const base = h.present, start = c.text.size, d0 = Math.hypot(e.clientX - cx, e.clientY - cy);
    let changed = false;
    const move = (ev: MouseEvent) => {
      const size = T.cornerSize(start, d0, Math.hypot(ev.clientX - cx, ev.clientY - cy));
      changed = size !== start;
      setNudgeTip(`Size ${size}`); setDraft(T.setText(base, c.id, { size }));
    };
    const up = () => {
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); setNudgeTip(null);
      setDraft(cur => { if (cur && changed) commit(cur); return null; });
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };
  const onTitleDown = (e: React.MouseEvent, c: T.Clip) => {
    if (!c.text || e.button !== 0) return;
    const f = T.findClip(h.present, c.id); if (!f || f.track.locked) { setSel(c.id); setMore([]); return; }
    if (editing?.id === c.id) return;
    const wasSel = sel === c.id && !more.length;
    // a title that is one of several selected titles drags them all; a click without moving selects just it
    let group = more.length && (sel === c.id || more.includes(c.id))
      ? [sel!, ...more].filter(id => { const g = T.findClip(h.present, id); return !!g?.clip.text && !g.track.locked; }) : [];
    // a click on a template's title or one of its layers picks up the whole set (Alt: just this one); a second click
    // narrows to the one clicked, a third edits its words
    const set = group.length < 2 && !e.altKey && !wasSel ? T.groupOf(h.present, c.id) : [];
    const fresh = set.length > 1;
    if (fresh) group = set;
    e.preventDefault(); e.stopPropagation(); setPlaying(false);
    if (fresh) { setSel(c.id); setMore(set.filter(x => x !== c.id)); }
    else if (group.length < 2) { setSel(c.id); setMore([]); }
    const box = (e.currentTarget as HTMLElement).parentElement!.getBoundingClientRect();
    const base = h.present, x0 = e.clientX, y0 = e.clientY, tx = c.text;
    let moved = false;
    const move = (ev: MouseEvent) => {
      if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 3) return;
      moved = true;
      const dx = (ev.clientX - x0) / box.width, dy = (ev.clientY - y0) / box.height;   // Shift: only along the way it moved most
      const p = T.dragTitle(tx, dx, dy, ev.shiftKey ? (Math.abs(ev.clientX - x0) > Math.abs(ev.clientY - y0) ? "x" : "y") : null);
      const titles = group.filter(id => !!T.findClip(base, id)?.clip.text).length;   // a group's video and pictures stay where they are
      setNudgeTip(T.placeLabel(p) + (titles > 1 ? ` · ${titles} titles` : ""));
      setDraft(group.length > 1 ? T.dragTitles(base, group, c.id, dx, dy, ev.shiftKey ? (Math.abs(ev.clientX - x0) > Math.abs(ev.clientY - y0) ? "x" : "y") : null) : T.setText(base, c.id, p));
    };
    const up = () => {
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); setNudgeTip(null);
      setDraft(cur => { if (cur && moved) commit(cur); return null; });
      if (!moved && group.length > 1 && !fresh) { setSel(c.id); setMore([]); }
      if (!moved && wasSel) editTitle(c);   // a click on the selected title: edit its words
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };
  // A press on the preview inside the selected video or picture (not on a title) drags it across the frame, with the
  // rest of its selection or group: their keyframes shift (one is added at the start of a clip with none).
  const onPlaceDown = (e: React.MouseEvent) => {
    const f = sel ? T.findClip(h.present, sel) : null;
    if (!f || f.track.locked || f.track.kind !== "video" || f.clip.text || t < f.clip.start || t >= f.clip.start + f.clip.duration) return;
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const px = (e.clientX - box.left) / box.width, py = (e.clientY - box.top) / box.height, b = T.placeBox(f.clip, t - f.clip.start);
    if (px < b.left || px > b.right || py < b.top || py > b.bottom) return;
    e.preventDefault(); setPlaying(false);
    const set = selIds.length > 1 ? selIds : T.groupOf(h.present, f.clip.id);
    const base = h.present, x0 = e.clientX, y0 = e.clientY;
    let moved = false;
    const move = (ev: MouseEvent) => {
      if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 3) return;
      moved = true;
      let dx = (ev.clientX - x0) / box.width, dy = (ev.clientY - y0) / box.height;
      if (ev.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }   // Shift: only along the way it moved most
      setNudgeTip(`${dx >= 0 ? "→" : "←"} ${Math.round(Math.abs(dx) * 100)}%  ${dy >= 0 ? "↓" : "↑"} ${Math.round(Math.abs(dy) * 100)}%` + (set.length > 1 ? ` · ${set.length} clips` : ""));
      setDraft(T.moveSet(base, set, dx, dy));
    };
    const up = () => {
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); setNudgeTip(null);
      setDraft(cur => { if (cur && moved) commit(cur); return null; });
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };
  const [nudgeTip, setNudgeTip] = useState<string | null>(null);
  // Editing a title's words right on the preview: a click on the selected title (or a double-click) opens it.
  const [editing, setEditing] = useState<{ id: string; text: string; was: string } | null>(null);
  const editTitle = (c: T.Clip) => { if (c.text && !T.findClip(h.present, c.id)?.track.locked) { setPlaying(false); setSel(c.id); setMore([]); setEditing({ id: c.id, text: c.text.content, was: c.text.content }); } };
  const finishEdit = (keep: boolean) => setEditing(ed => {
    if (ed && keep && ed.text !== ed.was) commit(T.setText(h.present, ed.id, { content: T.cleanTitleText(ed.text) }));
    return null;
  });
  useEffect(() => { if (editing && sel !== editing.id) finishEdit(true); }, [sel]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Keep the playhead in view while it moves (playback, shuttle, step keys); a manual scroll while paused is left alone because t does not change.
  // Follow cycles page (jump a page when the playhead nears the edge) → centre (the timeline glides under a centred playhead) → off.
  const [followOn, setFollowOn] = useState(true), [followCentre, setFollowCentre] = useState(false);
  useEffect(() => {
    const el = document.querySelector<HTMLElement>("[data-testid=timeline]");
    if (!el || !followOn) return;
    const x = LABEL_W + t * pps, max = el.scrollWidth - el.clientWidth;
    const to = followCentre ? T.centreScroll(el.scrollLeft, el.clientWidth, LABEL_W, x, max) : T.followScroll(el.scrollLeft, el.clientWidth, LABEL_W, x, max);
    if (to !== null) el.scrollLeft = to;
  }, [t, pps, followOn, followCentre]);
  const [keysOpen, setKeysOpen] = useState(false);
  const [chapters, setChapters] = useState<string | null>(null);   // the last chapter list made from the markers
  const [pasteOpen, setPasteOpen] = useState(false), [pasted, setPasted] = useState("");
  const findRef = useRef<HTMLInputElement>(null);
  const [fr, setFr] = useState<{ find: string; repl: string; matchCase: boolean; wholeWord: boolean; markers?: boolean } | null>(null);   // find & replace in titles
  const fastSet = useMemo(() => new Set(T.fastTitles(tl)), [tl]);   // too fast to read: underlined on the timeline
  const findHits = useMemo(() => fr?.find ? new Set(T.titleMatches(tl, fr.find, fr).map(m => m.id)) : null, [tl, fr]);   // outlined on the timeline
  const pastePreview = pasteOpen ? T.parseChapters(pasted) : null;
  const importPasted = () => {
    if (!pastePreview?.points.length) return;
    const r = T.importChapters(h.present, pastePreview.points, Math.max(total, 0));
    if (r.added || r.renamed) commit(r.tl);
    setMsg([r.added && `Added ${r.added} marker${r.added === 1 ? "" : "s"}`, r.renamed && `labelled ${r.renamed} existing`,
      r.ignored && `${r.ignored} left out (past the end or over the ${T.MAX_MARKERS}-marker limit)`, pastePreview.skipped && `${pastePreview.skipped} line${pastePreview.skipped === 1 ? "" : "s"} without a time skipped`]
      .filter(Boolean).join(", ") || "Those chapters are already markers");
    if (r.added || r.renamed) { setPasteOpen(false); setPasted(""); }
  };
  const [mf, setMf] = useState(ALL_FOLDERS);
  useEffect(() => { setMf(loadFolder(localStorage, ws, "media")); }, [ws]);
  const chooseMf = (f: string) => { setMf(f); saveFolder(localStorage, ws, f, "media"); };
  const [mq, setMq] = useState(""); const [mk, setMk] = useState<MediaFilter>("all"); const [ms, setMs] = useState<MediaSort>("newest"); const [tagEdit, setTagEdit] = useState<string | null>(null); const [canTag, setCanTag] = useState(false);
  const [snapOn, setSnapOn] = useState(true);
  const [snapPx, setSnapPx] = useState(DEFAULT_PREFS.snapPx);
  const [cutAll, setCutAll] = useState(DEFAULT_PREFS.cutAll);   // transcript/silence cuts also cut the other unlocked tracks   // how close (screen pixels) counts as near a snap point
  // Remember snap and zoom in this browser: read once after the first render (so the server and client markup match), then save on change.
  useEffect(() => { let live = true;
    // the account's preferences first (they follow the person between browsers), then saving resumes; until they arrive
    // nothing is saved, so this browser's older copy can't overwrite the account's
    const put = (prefs: Record<string, unknown>) => api("/auth/me/editor-prefs", { method: "PUT", body: JSON.stringify(prefs) });
    syncPrefsFromAccount(CAPTION_STYLE_KEYS, () => api("/auth/me/editor-prefs"), put).then(p => { if (!live) return; setPrefsPusher(put); setSnapOn(p.snap); setSnapPx(p.snapPx); setCutAll(p.cutAll); setPps(p.pps); setFollowOn(p.follow); setFollowCentre(p.follow && p.followCentre); setWithChapters(p.chapters); setLoudness(p.loudness); setArtist(p.artist); setAlbum(p.album); if (isMediaSort(p.mediaSort)) setMs(p.mediaSort); if (isMediaFilter(p.mediaFilter)) setMk(p.mediaFilter);
      setThumbPos(p.thumbPos as typeof thumbPos); setThumbSide(p.thumbSide as typeof thumbSide); setThumbLook(p.thumbLook as typeof thumbLook);
      setThumbColor(p.thumbColor); setThumbSubColor(p.thumbSubColor); setThumbBold(p.thumbBold); setThumbEdge(p.thumbEdge);
      setRampCurve(p.rampCurve as T.RampCurve); setRampAll(p.rampAll);
      if (!p.thumbFont || !isLibrary(p.thumbFont)) setThumbFont(p.thumbFont); if (T.THUMB_SIZES.some(s => s.key === p.thumbSize)) setThumbSizeKey(p.thumbSize);
      setPrefsLoaded(true); });
    return () => { live = false; setPrefsPusher(null); }; }, []);
  useEffect(() => { if (prefsLoaded) savePrefs({ rampCurve, rampAll, thumbPos, thumbSide, thumbLook, thumbEdge, thumbColor, thumbSubColor, thumbBold, thumbSize: thumbSizeKey, thumbFont: isLibrary(thumbFont) ? "" : thumbFont }, CAPTION_STYLE_KEYS); },
    [prefsLoaded, rampCurve, rampAll, thumbPos, thumbSide, thumbLook, thumbEdge, thumbColor, thumbSubColor, thumbBold, thumbSizeKey, thumbFont]);
  useEffect(() => { if (prefsLoaded) savePrefs({ snap: snapOn, snapPx, cutAll, pps, follow: followOn, followCentre, chapters: withChapters, loudness, artist: artist.trim(), album: album.trim() }, CAPTION_STYLE_KEYS); }, [prefsLoaded, snapOn, snapPx, cutAll, pps, followOn, followCentre, withChapters, loudness, artist, album]);
  const snapRef = useRef(true); snapRef.current = snapOn;
  const snapPxRef = useRef(snapPx); snapPxRef.current = snapPx;
  const [guide, setGuide] = useState<number | null>(null);
  const [box, setBox] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  /** Shift+drag on an empty part of the timeline: draw a box and select every clip it touches. */
  const marquee = (e: React.MouseEvent<HTMLDivElement>) => {
    const inner = (e.currentTarget.closest("[data-testid=timeline]") as HTMLElement | null)?.firstElementChild as HTMLElement | null;
    if (!inner) return;
    e.preventDefault();
    const o0 = inner.getBoundingClientRect(), y0 = e.clientY, base = e.ctrlKey || e.metaKey ? selIds : [];
    const cx0 = e.clientX - o0.left, cy0 = y0 - o0.top; // the box's anchor in timeline coordinates, so it stays put while the timeline scrolls
    const pick = (cx1: number, y1: number) => {
      const o = inner.getBoundingClientRect(), cy1 = y1 - o.top;   // compare in timeline coordinates: the box's anchor stays put while it scrolls
      const lanes = [...inner.querySelectorAll<HTMLElement>("[data-track]")].filter(l => { const r = l.getBoundingClientRect(); return r.bottom - o.top > Math.min(cy0, cy1) && r.top - o.top < Math.max(cy0, cy1); }).map(l => l.dataset.track!);
      const ids = T.boxSelect(h.present, (Math.min(cx0, cx1) - LABEL_W) / pps, (Math.max(cx0, cx1) - LABEL_W) / pps, lanes);
      const all = [...new Set([...base, ...ids])];
      setSel(all[0] ?? null); setMore(all.slice(1));
    };
    setPlaying(false); setBox({ x0: cx0, y0: cy0, x1: cx0, y1: cy0 }); pick(cx0, y0);
    const mv = (ev: MouseEvent) => { const o = inner.getBoundingClientRect(), cx1 = ev.clientX - o.left; setBox({ x0: cx0, y0: cy0, x1: cx1, y1: ev.clientY - o.top }); pick(cx1, ev.clientY); };
    const es = edgeScroll(mv, true);
    const mvTrack = (ev: MouseEvent) => { es.track(ev); mv(ev); };
    const up = () => { es.stop(); window.removeEventListener("mousemove", mvTrack); window.removeEventListener("mouseup", up); setBox(null); };
    window.addEventListener("mousemove", mvTrack); window.addEventListener("mouseup", up);
  };
  const scrub = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.shiftKey && (e.currentTarget as HTMLElement).dataset.track) return marquee(e);
    const el = e.currentTarget;
    const seek = (cx: number) => setT(Math.max(0, (cx - el.getBoundingClientRect().left) / pps));
    seek(e.clientX); setPlaying(false); setSel(null); setMore([]);
    const mv = (ev: MouseEvent) => seek(ev.clientX);
    const es = edgeScroll(mv);
    const mvTrack = (ev: MouseEvent) => { es.track(ev); mv(ev); };
    const up = () => { es.stop(); window.removeEventListener("mousemove", mvTrack); window.removeEventListener("mouseup", up); };
    window.addEventListener("mousemove", mvTrack); window.addEventListener("mouseup", up);
  };

  const width = Math.max(total + 15, 30) * pps;
  const step = pps >= 100 ? 1 : pps >= 40 ? 5 : 10;
  const btn = "rounded px-2.5 py-1 text-xs border border-line bg-raised hover:border-accent disabled:opacity-40";
  const [cw, ch] = [tl.width, tl.height];

  return (
    <div className="h-screen flex flex-col select-none">
      <header className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-line bg-panel px-3 py-2 text-sm [&_button]:whitespace-nowrap">
        <Link href="/dashboard" className="text-mute hover:text-ink">←</Link>
        <NotificationBell onOpen={openInNewTab} />
        <b className="mr-2">{project?.name ?? "…"}</b>
        {project?.is_template && <span className="mr-2 rounded border border-dashed border-accent px-1.5 text-xs text-accent" data-testid="template-badge"
          title="Changes here change the template; projects already made from it stay as they are">Template</span>}
        <button className={btn} onClick={act.undo} disabled={!h.past.length} title="Ctrl+Z">Undo</button>
        <button className={btn} onClick={act.redo} disabled={!h.future.length} title="Ctrl+Shift+Z">Redo</button>
        <button className={btn} onClick={addTitle} title="Add a title at the playhead">+ Text</button>
        <button className={btn} aria-expanded={!!fr} data-testid="find-replace-open" onClick={() => setFr(f => f ? null : { find: "", repl: "", matchCase: false, wholeWord: false })}
          title="Find a word or phrase in every title and subtitle, and replace it (Ctrl+F)">Find & replace</button>
        <button className={btn} onClick={() => { setPlaying(false); setTplOpen(true); }} data-testid="open-text-templates"
          title="Ready-made text looks with motion: subtitles, titles, lower thirds, social, neon. Adds a title, or restyles the selected one (or all subtitles)">Templates</button>
        {tplOpen && <TextTemplates fonts={fontList.fonts} onClose={() => setTplOpen(false)} onPick={pickTemplate}
          target={selInfo?.clip.text ? { trackTitles: selInfo.track.clips.filter(c => c.text).length } : null} />}
        {canTag && <button className={btn} onClick={() => { setPlaying(false); setVoiceAt(t); }} data-testid="voice-at-playhead"
          title="Write a script and an AI voice reads it; the voiceover goes on an audio track at the playhead. With a title selected, its words are the starting script.">+ Voiceover{voiceWaiting ? ` (${voiceWaiting}…)` : ""}</button>}
        {voiceAt !== null && <AiVoice ws={ws} placeAt={T.fmt(voiceAt)} initialText={scriptFromClip(selInfo?.clip)}
          onQueued={id => voiceQueued(id, voiceAt)} onClose={() => setVoiceAt(null)} />}
        <button className={btn} onClick={act.split} title="S">Split</button>
        <button className={btn} onClick={act.dup} disabled={!sel}>Duplicate</button>
        <button className={btn} onClick={act.del} disabled={!sel} title="Delete">Delete</button>
        <button className={btn} onClick={act.ripple} disabled={!sel} title="Shift+Delete: delete and close the gap">Ripple</button>
        <select className={btn} value={Object.keys(CANVAS).find(k => CANVAS[k][0] === cw && CANVAS[k][1] === ch) ?? ""} onChange={e => { const [w, hh] = CANVAS[e.target.value]; commit({ ...h.present, width: w, height: hh }); }}>
          {!Object.values(CANVAS).some(([w, hh]) => w === cw && hh === ch) && <option value="">{cw}×{ch}</option>}
          {Object.keys(CANVAS).map(k => <option key={k}>{k}</option>)}
        </select>
        <button className={btn} onClick={() => commit(T.setFitAll(h.present, allFill ? "contain" : "cover"))} disabled={total <= 0} title="Fill the whole frame with every video clip (cropping the overflow), or go back to fitting the whole picture. Good after switching to a vertical or square canvas.">{allFill ? "Fit all" : "Fill all"}</button>
        <div className="relative">
          <button className={btn} onClick={() => setThumbOpen(o => !o)} disabled={total <= 0} title="Make a thumbnail from the frame at the playhead">Thumbnail</button>
          {thumbOpen && (
            <div className="absolute left-0 top-full z-20 mt-1 w-72 rounded border border-line bg-panel p-3 text-xs shadow-lg" role="dialog" aria-label="Thumbnail">
              <div className="mb-2 text-mute">Frame at {T.fmt(t)}, exactly as the video will look (all tracks, effects, titles).</div>
              <select aria-label="Thumbnail size" className="mb-2 w-full rounded border border-line bg-raised px-1 py-1" value={thumbSizeKey} onChange={e => setThumbSizeKey(e.target.value)}
                title="Picture size. A different shape from the project fits the frame in with each clip's Fit setting.">
                {T.THUMB_SIZES.map(s => { const z = T.thumbSize(s.key, cw, ch); return <option key={s.key} value={s.key}>{s.key ? s.label : `${s.label} (${z.w}×${z.h})`}</option>; })}</select>
              <div className="mb-2 space-y-1" title="Close in on part of the picture, for a face or a detail. The title is drawn after, so it stays sharp.">
                <label className="flex items-center gap-2 text-mute">Zoom {thumbZoom.z.toFixed(1)}×<input aria-label="Thumbnail zoom" type="range" min={1} max={4} step={0.1} value={thumbZoom.z} className="min-w-0 flex-1"
                  onChange={e => setThumbZoom(z => ({ ...z, z: +e.target.value }))} /></label>
                {thumbZoom.z > 1 && <div className="flex gap-2">
                  <label className="flex min-w-0 flex-1 items-center gap-1 text-mute">↔<input aria-label="Thumbnail zoom left to right" type="range" min={0} max={1} step={0.01} value={thumbZoom.x} className="min-w-0 flex-1" onChange={e => setThumbZoom(z => ({ ...z, x: +e.target.value }))} /></label>
                  <label className="flex min-w-0 flex-1 items-center gap-1 text-mute">↕<input aria-label="Thumbnail zoom top to bottom" type="range" min={0} max={1} step={0.01} value={thumbZoom.y} className="min-w-0 flex-1" onChange={e => setThumbZoom(z => ({ ...z, y: +e.target.value }))} /></label>
                </div>}</div>
              <input aria-label="Thumbnail title" className="mb-2 w-full rounded border border-line bg-raised px-2 py-1" placeholder="Optional title on the image" maxLength={120} value={thumbTitle} onChange={e => setThumbTitle(e.target.value)} />
              <input aria-label="Thumbnail subtitle" className="mb-2 w-full rounded border border-line bg-raised px-2 py-1" placeholder="Optional smaller line below it" maxLength={160} value={thumbSub} onChange={e => setThumbSub(e.target.value)} />
              {(thumbTitle.trim() || thumbSub.trim()) && <div className="mb-2 flex items-center gap-2">
                <select aria-label="Text position" className="rounded border border-line bg-raised px-1 py-0.5" value={thumbPos} onChange={e => setThumbPos(e.target.value as typeof thumbPos)}>
                  <option value="top">Text at top</option><option value="center">Text in middle</option><option value="bottom">Text at bottom</option></select>
                <select aria-label="Text side" className="rounded border border-line bg-raised px-1 py-0.5" value={thumbSide} onChange={e => setThumbSide(e.target.value as typeof thumbSide)}>
                  <option value="left">Left</option><option value="center">Centred</option><option value="right">Right</option></select>
                <select aria-label="Text look" className="rounded border border-line bg-raised px-1 py-0.5" value={thumbLook} onChange={e => setThumbLook(e.target.value as typeof thumbLook)}>
                  <option value="box">On a dark box</option><option value="outline">Outline</option><option value="shadow">Soft shadow</option></select>
                {thumbLook !== "box" && <input aria-label={thumbLook === "outline" ? "Outline colour" : "Shadow colour"} title={thumbLook === "outline" ? "Outline colour" : "Shadow colour"} type="color" className="h-6 w-8 cursor-pointer rounded border border-line bg-raised" value={thumbEdge} onChange={e => setThumbEdge(e.target.value)} />}
                <label className="flex items-center gap-1 text-mute">Colour <input aria-label="Text colour" type="color" className="h-6 w-8 cursor-pointer rounded border border-line bg-raised" value={thumbColor} onChange={e => setThumbColor(e.target.value)} /></label>
                {thumbSub.trim() && <label className="flex items-center gap-1 text-mute" title="The subtitle's own colour">Subtitle <input aria-label="Subtitle colour" type="color" className="h-6 w-8 cursor-pointer rounded border border-line bg-raised" value={thumbSubColor || thumbColor} onChange={e => setThumbSubColor(e.target.value)} />
                  {thumbSubColor && <button type="button" className="text-xs underline" onClick={() => setThumbSubColor("")} title="Use the title's colour for the subtitle">same as title</button>}</label>}
              </div>}
              {(thumbTitle.trim() || thumbSub.trim()) && <div className="mb-2 flex items-center gap-1">
                {(() => { // the installed families, and any library or uploaded font this project's titles use
                  const used = [...new Set(tl.tracks.flatMap(tr => tr.clips.map(c => c.text?.font ?? "")).filter(isLibrary))];
                  return <select aria-label="Thumbnail font" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={thumbFont}
                    style={{ fontFamily: fontCss(fontList.fonts, thumbFont) }} onChange={e => setThumbFont(e.target.value)} title="The title's font (the same fonts as titles in the video)">
                    <option value="" style={{ fontFamily: DEFAULT_FONT_CSS }}>Default (Arial)</option>
                    {!!used.length && <optgroup label="In this project">{used.map(k => <option key={k} value={k} style={{ fontFamily: fontCss(fontList.fonts, k) }}>{libFonts[k]?.name ?? (k.startsWith("up-") ? "Your font" : "Library font")}</option>)}</optgroup>}
                    {fontGroups(fontList).map(g => <optgroup key={g.category} label={g.category}>
                      {g.fonts.map(f => <option key={f.key} value={f.key} style={{ fontFamily: f.css }}>{f.name}</option>)}</optgroup>)}
                  </select>; })()}
                <button aria-label="Thumbnail bold" aria-pressed={thumbBold} title="Bold" className={`w-7 rounded border border-line py-1 font-bold ${thumbBold ? "bg-accent text-black" : "bg-raised"}`} onClick={() => setThumbBold(b => !b)}>B</button>
              </div>}
              <button className="rounded bg-accent px-3 py-1 font-medium text-black disabled:opacity-40" onClick={makeThumb} disabled={thumbBusy}>{thumbBusy ? "Creating…" : "Create thumbnail"}</button>
              {thumb?.error && <div className="mt-2 text-accent" role="alert">{thumb.error}</div>}
              {thumb?.id && (
                <div className="mt-2">
                  <img src={downloadUrl(thumb.id)} alt={`Thumbnail at ${T.fmt(thumb.at)}`} className="mx-auto max-h-64 max-w-full rounded border border-line object-contain" />
                  <div className="mt-1 flex items-center gap-3"><span className="text-ok">Saved to Media</span><a className="underline" href={downloadUrl(thumb.id)} download target="_blank">Download JPG</a></div>
                </div>
              )}
            </div>
          )}
        </div>
        <span className="ml-auto text-xs text-mute">{msg}{dirty ? " · unsaved (autosaves)" : ""}</span>
        <button className={btn} onClick={save} disabled={!dirty} title="Ctrl+S">{dirty ? "Save ●" : "Saved"}</button>
        <select aria-label="Export format" className={btn} value={exportFmt} onChange={e => setExportFmt(e.target.value as "mp4" | "mp3" | "wav")} title="MP3 and WAV export only the sound">
          <option value="mp4">MP4 video</option><option value="mp3">MP3 audio</option><option value="wav">WAV audio</option>
        </select>
        {exportFmt !== "wav" && (tl.markers?.length ?? 0) > 0 && <label className="flex items-center gap-1 text-xs text-mute" title={exportFmt === "mp3" ? "Write your markers into the MP3 as chapters (podcast apps show them)" : "Write your markers into the MP4 as chapters"}><input aria-label="Include chapters" type="checkbox" checked={withChapters} onChange={e => setWithChapters(e.target.checked)} />Chapters</label>}
        {exportFmt === "mp3" && <>
          <select aria-label="Cover art" className={`${btn} max-w-36`} value={cover} onChange={e => setCover(e.target.value)} title="An image from the media library as the MP3's cover art (podcast apps and music players show it; made square images look best)">
            <option value="">No cover art</option>
            {assets.filter(a => a.media_type === "image").map(a => <option key={a.id} value={a.id}>Cover: {a.filename}</option>)}
          </select>
          <input aria-label="Artist or show name" className={`${btn} w-32`} placeholder="Artist / show" maxLength={120} value={artist} onChange={e => setArtist(cleanArtist(e.target.value))}
            title="Written into the file as the artist (players show it under the title, which is the project name)" />
          <input aria-label="Album or series name" className={`${btn} w-28`} placeholder="Album / series" maxLength={120} value={album} onChange={e => setAlbum(cleanArtist(e.target.value))}
            title="Written into the file as the album: the podcast or series this episode belongs to. Remembered for your next exports." />
        </>}
        <select aria-label="Export loudness" className={btn} value={loudness} onChange={e => setLoudness(e.target.value)}
          title="Level the whole export to a loudness standard, so it plays as loud as other shows on that platform. As mixed: leave the levels as they are.">
          {LOUDNESS_TARGETS.map(o => <option key={o.key} value={o.key}>{o.label}</option>)}
        </select>
        <select aria-label="Fade at audio cuts" className={btn} value={String(tl.join_fade ?? 0.012)} onChange={e => commit(T.setJoinFade(h.present, +e.target.value))}
          title="How softly the sound changes where one clip cuts straight to another (export only). 12 ms just stops the click; longer smooths the jump between two takes. Saved with the project.">
          {T.JOIN_FADES.map(f => <option key={f.s} value={String(f.s)}>{f.label}</option>)}
        </select>
        <button className="rounded bg-accent px-3 py-1 text-xs font-medium text-black disabled:opacity-40" onClick={() => render()} disabled={total <= 0 || (!!job && ["queued", "running"].includes(job.status))}>Export {exportFmt.toUpperCase()}</button>
      </header>

      {job && (
        <div className="flex items-center gap-3 border-b border-line bg-raised px-3 py-1.5 text-xs" role="status">
          <span className="tabular-nums" data-testid="export-progress">{exportLabel(job, exportSeen.current, Date.now())}</span>
          <div className="h-1.5 w-48 rounded bg-bg" role="progressbar" aria-label="Export progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(job.progress * 100)}>
            <div className="h-full rounded bg-ok transition-[width] duration-500" style={{ width: `${job.progress * 100}%` }} /></div>
          {["queued", "running"].includes(job.status) && <button className="underline" onClick={() => api(`/workspaces/${ws}/jobs/${job.id}/cancel`, { method: "POST" })}>Cancel</button>}
          {job.status === "failed" && <span className="text-accent">{job.error.slice(0, 160)}</span>}
          {job.status === "done" && job.result_asset_id && <a className="text-ok underline" href={downloadUrl(job.result_asset_id)} download target="_blank">Download render</a>}
        </div>
      )}

      {libPicker && (
        <div role="dialog" aria-label="Font library" className="fixed inset-0 z-50 flex bg-black/70 p-6" onKeyDown={e => { if (e.key === "Escape") setLibPicker(null); e.stopPropagation(); }}>
          <div className="flex min-h-0 w-full flex-col rounded-lg border border-line bg-bg p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-base font-semibold">Choose a font for this title</h2>
              <button className="rounded border border-line px-2 py-1 text-sm" onClick={() => setLibPicker(null)}>Close</button>
            </div>
            <FontLibrary workspace={ws} current={T.findClip(h.present, libPicker)?.clip.text?.font} onPick={f => {
              setLibFonts(m => ({ ...m, [f.id]: m[f.id] ?? null }));
              ensureFamily(f.id).then(x => setLibFonts(m => ({ ...m, [f.id]: x })));
              commit(T.setText(h.present, libPicker, { font: f.id }));
              setLibPicker(null);
            }} />
          </div>
        </div>
      )}

      {keysOpen && (
        <div role="dialog" aria-label="Keyboard shortcuts" data-testid="keys-help" className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={() => setKeysOpen(false)}>
          <div className="max-h-full w-full max-w-xl overflow-y-auto rounded-lg border border-line bg-panel p-5 text-sm" onClick={e => e.stopPropagation()}>
            <div className="mb-3 flex items-center justify-between"><h2 className="text-base font-semibold">Keyboard shortcuts</h2>
              <button className={btn} onClick={() => setKeysOpen(false)}>Close (Esc)</button></div>
            {SHORTCUT_GROUPS.map(g => (<section key={g.title} className="mb-3">
              <h3 className="mb-1 text-xs uppercase tracking-wide text-mute">{g.title}</h3>
              <dl className="grid grid-cols-[11rem_1fr] gap-x-3 gap-y-1">
                {g.items.map(s => (<div key={s.keys} className="contents"><dt className="font-mono text-xs text-accent">{s.keys}</dt><dd>{s.does}</dd></div>))}
              </dl></section>))}
          </div>
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        <aside className="w-60 shrink-0 overflow-y-auto border-r border-line bg-panel p-3 text-sm" data-testid="media-panel"
          onDragOver={e => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } }}
          onDrop={e => { if (!e.dataTransfer.files.length || e.dataTransfer.types.includes(MEDIA_DRAG)) return; e.preventDefault(); if (!dropBusy) uploadDropped(e.dataTransfer.files); }}>
          <div className="mb-2 text-xs uppercase tracking-wide text-mute">Media</div>
          <input type="file" accept="video/*,audio/*,image/*" onChange={upload} className="mb-3 w-full text-xs" />
          <FolderChips small label="Media folders" items={assets} value={validFolder(assets, mf)} onChange={chooseMf} dragType={MEDIA_DRAG}
            onDropItem={canTag ? async (id, folder) => { const a = assetMap.get(id); if (!a || (a.folder || "") === folder) return;
              try { await api(`/workspaces/${ws}/assets/${id}/folder`, { method: "PUT", body: JSON.stringify({ folder }) }); setMsg(`Moved ${a.filename} to ${folder || "No folder"}`); loadAssets(); } catch (x) { setMsg((x as Error).message); } } : undefined} />
          {(assets.length > 1 || mk !== "all" || !!mq) && (<div className="mb-2 flex gap-1">
            <input aria-label="Search media" type="search" value={mq} onChange={e => setMq(e.target.value)} placeholder="Search media" className="min-w-0 flex-1 rounded border border-line bg-raised px-2 py-1 text-xs" />
            <select aria-label="Filter media" value={mk} onChange={e => { if (isMediaFilter(e.target.value)) { setMk(e.target.value); savePrefs({ mediaFilter: e.target.value }, CAPTION_STYLE_KEYS); } }} className="rounded border border-line bg-raised px-1 py-1 text-xs">
              {(Object.keys(MEDIA_FILTER_LABELS) as MediaFilter[]).map(k => <option key={k} value={k}>{MEDIA_FILTER_LABELS[k]}</option>)}</select>
          </div>)}
          {assets.length > 1 && <select aria-label="Sort media" value={ms} onChange={e => { if (isMediaSort(e.target.value)) { setMs(e.target.value); savePrefs({ mediaSort: e.target.value }, CAPTION_STYLE_KEYS); } }} className="mb-2 w-full rounded border border-line bg-raised px-1 py-1 text-xs">
            {(Object.keys(MEDIA_SORT_LABELS) as MediaSort[]).map(k => <option key={k} value={k}>{MEDIA_SORT_LABELS[k]}</option>)}</select>}
          <ul className="space-y-1">
            {sortAssets(filterAssets(inFolder(assets, validFolder(assets, mf)), mq, mk), ms).map(a => (
              <li key={a.id} className="flex cursor-grab items-center gap-2 rounded border border-line bg-raised px-2 py-1.5" draggable
                title="Drag onto the timeline (or a folder), or press + to add at the playhead"
                onDragStart={e => { e.dataTransfer.setData(MEDIA_DRAG, a.id); e.dataTransfer.effectAllowed = "copyMove"; }} onDragEnd={() => setGuide(null)}>
                {a.media_type !== "audio" && mtoken && /* eslint-disable-next-line @next/next/no-img-element */ <img src={`${BASE}/workspaces/${ws}/assets/${a.id}/thumb?t=${mtoken}`} alt="" className="h-8 w-12 shrink-0 rounded object-cover" />}
                <div className="min-w-0 flex-1"><div className="flex items-center gap-1"><span className="truncate text-xs">{a.filename}</span>{(() => { const b = captionBadge(a.captions); return b && <span data-testid="cc-badge" title={b.title} className={`rounded px-1 text-[10px] font-semibold ${b.tone === "ok" ? "bg-emerald-500/20 text-emerald-300" : b.tone === "bad" ? "bg-red-500/20 text-red-300" : "bg-amber-500/20 text-amber-300"}`}>{b.label}</span>; })()}<ProxyBadge ws={ws} asset={a} canRetry={canTag} onChanged={loadAssets} /></div>
                  <div className="text-[10px] text-mute">{a.media_type}{a.media_type !== "image" && a.meta?.duration ? ` · ${a.meta.duration.toFixed(1)}s` : ""}{a.source === "render" ? " · render" : ""}</div>
                  {tagEdit === a.id && <TagEditor small ws={ws} asset={a} onDone={saved => { setTagEdit(null); if (saved) loadAssets(); }} />}
                  {!!a.tags?.length && tagEdit !== a.id && <div className="mt-0.5 flex flex-wrap gap-1">{a.tags.map(t => <button key={t} className="rounded-full bg-panel px-1.5 text-[10px] text-mute hover:text-fg" title="Show files with this tag" onClick={() => setMq(tagQuery(t))}>{t}</button>)}</div>}</div>
                {canTag && canClean(a) && <button className="rounded px-1 text-[11px] text-mute hover:text-fg disabled:opacity-40" aria-label={`Clean up the voice in ${a.filename}`}
                  title="Clean up voice (AI): removes background noise and room echo from speech, into a new copy" disabled={cleaning.includes(a.id)} onClick={() => cleanVoice(a)}>{cleaning.includes(a.id) ? "…" : "✦"}</button>}
                {canTag && <button className="rounded px-1 text-[11px] text-mute hover:text-fg" aria-label={`Edit tags of ${a.filename}`} title="Edit tags" onClick={() => setTagEdit(tagEdit === a.id ? null : a.id)}>#</button>}
                <button className="rounded bg-accent/20 px-1.5 text-accent hover:bg-accent hover:text-black" title="Add at playhead" onClick={() => addAsset(a)}>+</button>
              </li>))}
            {!assets.length && <li className="text-xs text-mute">Upload media to begin.</li>}
            {!!assets.length && !filterAssets(inFolder(assets, validFolder(assets, mf)), mq, mk).length && <li className="text-xs text-mute" data-testid="no-media-match">{validFolder(assets, mf) === ALL_FOLDERS ? noMatchText(mq, mk) : "Nothing here in this folder."} <button className="text-accent hover:underline" onClick={() => { setMq(""); setMk("all"); savePrefs({ mediaFilter: "all" }, CAPTION_STYLE_KEYS); chooseMf(ALL_FOLDERS); }}>Show all media ({assets.length})</button></li>}
          </ul>
          <BookendsBox ws={ws} assets={assets} canEdit={canTag} onAdd={(intro, outro) => {
            const r = T.addBookends(presentRef.current, intro, outro);
            if ("error" in r) { setMsg(r.error); return; }
            presentRef.current = r.tl; commit(r.tl); setMsg(`Added the ${r.added.join(" and ")}`);
          }} />
        </aside>

        <section className="flex min-w-0 flex-1 flex-col items-center justify-center bg-black p-3">
          <div data-testid="preview-frame" onMouseDown={onPlaceDown} className="relative max-h-full max-w-full overflow-hidden bg-black ring-1 ring-line" style={{ aspectRatio: `${cw}/${ch}`, width: `min(100%, calc(46vh * ${cw / ch}))`, containerType: "size" }}>
            <Player tl={tl} t={t} playing={playing && rate > 0} rate={Math.max(1, rate)} url={mediaUrl} assets={assetMap} ready={!!mtoken} />
            <div className="pointer-events-none absolute inset-0">
              {T.activeTexts(tl, t).map(c => c.text && (() => {
                // spoken-word captions come in and go out (fade, slide, pop, stomp, bounce, flicker, blur) and turn, but
                // don't wipe or reveal their words, as in the export
                const moving = !T.isSpokenCaption(c), cap = moving ? c : T.asCaption(c);
                const m = T.clipMotion(cap, t);
                const w = moving ? T.clipWipe(c, t) : null;
                const typed = moving ? T.typedChars(c, t - c.start) : c.text.content.length;
                const rising = moving ? T.riseWords(c, t - c.start) : null;
                const blur = T.blurAt(cap, t);
                const fading = moving && !rising ? T.letterFades(c, t - c.start) : null;
                return (
                <div key={c.id} data-testid="preview-title" data-clip-id={c.id} title={editing?.id === c.id ? undefined : "Drag to move this title (Shift: straight across or straight up and down). Click it again, or double-click, to change the words."}
                  onMouseDown={e => onTitleDown(e, c)} onDoubleClick={e => { e.stopPropagation(); editTitle(c); }}
                  className={`pointer-events-auto absolute left-1/2 w-max max-w-full cursor-move select-none whitespace-pre-wrap text-center leading-tight ${sel === c.id ? "outline outline-1 outline-dashed outline-white/60" : ""}`} style={{ top: `${T.textCentre(c.text) * 100}%`, transform: `translate(${T.alignShift(c.text)}, -50%) translate(${(m.dx + T.textShiftX(c.text)) * 100}cqw, ${m.dy * 100}cqh) scale(${m.scale}) rotate(${m.angle}deg)`, opacity: editing?.id === c.id ? 1 : m.opacity, ...(blur > 0.001 && editing?.id !== c.id ? { filter: `blur(${blur.toFixed(3)}em)` } : {}), fontSize: `${(c.text.size / 1080) * 100}cqh`, color: c.text.color, fontFamily: fontCss(fontList.fonts, c.text.font), fontWeight: c.text.bold ? 700 : 400, fontStyle: c.text.italic ? "italic" : "normal", textShadow: T.textShadowCss(c.text, px => `${(px / 1080) * 100}cqh`),
                    ...(c.text.letter_spacing ? { letterSpacing: `${(c.text.letter_spacing / 1080) * 100}cqh` } : {}), ...(c.text.align && c.text.align !== "center" && !(c.text.highlight && c.text.words?.length) ? { textAlign: c.text.align } : {}), ...(c.text.line_spacing ? { lineHeight: `calc(1.15em + ${(c.text.line_spacing / 1080) * 100}cqh)` } : {}) }}>
                  {sel === c.id && ([["-left-1.5 -top-1.5", "nwse"], ["-right-1.5 -top-1.5", "nesw"], ["-left-1.5 -bottom-1.5", "nesw"], ["-right-1.5 -bottom-1.5", "nwse"]] as const).map(([at, cur]) =>
                    <span key={at} data-testid="resize-handle" title="Drag to make the title bigger or smaller" onMouseDown={e => onResizeDown(e, c)}
                      className={`pointer-events-auto absolute ${at} h-2.5 w-2.5 border border-accent bg-white`} style={{ cursor: `${cur}-resize` }} />)}
                  {sel === c.id && <span data-testid="turn-handle" title="Drag to turn the title (Shift: 15° steps)" onMouseDown={e => onTurnDown(e, c)}
                    className="pointer-events-auto absolute left-1/2 top-0 h-3 w-3 -translate-x-1/2 -translate-y-[170%] cursor-grab rounded-full border border-white bg-accent" />}
                  {editing?.id === c.id ? <textarea data-testid="title-editor" aria-label="Edit the title's words" autoFocus maxLength={500} value={editing.text}
                    onFocus={e => e.currentTarget.select()} onMouseDown={e => e.stopPropagation()} onDoubleClick={e => e.stopPropagation()}
                    onChange={e => { const text = e.target.value; setEditing(ed => (ed ? { ...ed, text } : ed)); }}
                    onBlur={() => finishEdit(true)}
                    onKeyDown={e => { e.stopPropagation(); if (e.key === "Escape") { e.preventDefault(); finishEdit(false); } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); finishEdit(true); } }}
                    rows={editing.text.split("\n").length} className="block select-text resize-none rounded-sm border-0 bg-black/60 text-center outline outline-2 outline-accent"
                    style={{ font: "inherit", color: "inherit", lineHeight: "inherit", padding: "0.05em 0.25em", minWidth: "3ch", fieldSizing: "content" } as React.CSSProperties} />
                  : <>
                  <span data-testid={w ? "wiping" : undefined} className={w ? "relative inline-block" : undefined}>
                  <span ref={el => { fadeByLetters(el, c, fading); riseBox(el, c, rising); }} style={{ ...T.boxBlockCss(c.text, inkOf(c.text), px => `${(px / 1080) * 100}cqh`), ...(w ? { display: "inline-block", ...T.maskCss(w.show) } : {}), ...(fading ? { display: "inline-block", position: "relative" } : {}), ...(rising && c.text.box ? { position: "relative", background: "none" } : {}) }}>
                  {rising && c.text.box && <span aria-hidden data-testid="rise-tiles" className="pointer-events-none absolute inset-0" style={{ zIndex: -1 }} />}{fading
                    ? [...c.text.content].map((ch, k) => ch === "\n" ? ch : <span key={k} data-testid="fading-letter" data-fade={fading[k].toFixed(3)} style={T.gradientCss(c.text!) ? { color: "transparent" } : undefined}>{ch}</span>)
                    : rising
                    ? rising.map((p, k) => p.word ? <span key={k} data-testid="rising-word" style={{ display: "inline-block", transform: `translateY(${p.dy}em) scale(${p.scale})`, opacity: p.opacity, ...(T.gradientCss(c.text!) ? { color: "transparent" } : {}) }}>{p.s}</span> : p.s)
                    : typed < c.text.content.length
                    ? <>{c.text.content.slice(0, typed)}<span data-testid="untyped" style={{ visibility: "hidden" }}>{c.text.content.slice(typed)}</span></>
                    : T.highlightPieces(c, t).map(([s, hi], k) => hi
                    ? <span key={k} data-testid="spoken-word" style={{ color: c.text!.highlight }}>{s}</span> : s)}</span>
                  {w?.band && <span aria-hidden data-testid="wipe-band" className="absolute inset-0" style={{ background: w.color, ...T.maskCss(w.band) }} />}</span></>}
                  {/* one block (not one strip per line), so a gradient spreads over every line as the export spreads it, padded as
                      the title's box pads its letters, and cut by a wipe as the title is */}
                  {T.gradientCss(c.text) && editing?.id !== c.id && <div aria-hidden data-testid="gradient-letters" className="pointer-events-none absolute inset-0" style={{ textShadow: "none" }}>
                    <span ref={el => setMask(el, fading ? letterMasks.current.get(c.id) : undefined)} style={{ ...(rising ? { position: "relative", color: "transparent" } : T.gradientCss(c.text)), display: "inline-block", ...(c.text.box ? { padding: T.boxBlockCss(c.text, inkOf(c.text), px => `${(px / 1080) * 100}cqh`).padding } : {}), ...(w ? T.maskCss(w.show) : {}) }}>{fading
                    // fading letters: the title's own letter mask fades the whole gradient; rising words carry their own
                    // slice of the one gradient, as in the export (it moves pieces of the finished title)
                    ? c.text.content
                    : rising
                    ? rising.map((p, k) => p.word ? <span key={k} ref={gradSlice} style={{ ...T.gradientCss(c.text!), display: "inline-block", transform: `translateY(${p.dy}em) scale(${p.scale})`, opacity: p.opacity }}>{p.s}</span> : p.s)
                    : <>{c.text.content.slice(0, typed)}<span style={{ visibility: "hidden" }}>{c.text.content.slice(typed)}</span></>}</span></div>}</div>); })())}
              {nudgeTip && <div data-testid="nudge-tip" className="absolute right-2 top-2 rounded bg-black/80 px-1.5 py-0.5 text-[11px] text-white">{nudgeTip}</div>}
            </div>
          </div>
          <div className="mt-2 flex items-center gap-3 text-xs">
            <button className={btn} onClick={() => setT(0)}>⏮</button>
            <button className={btn + " w-16"} onClick={() => { if (t >= total) setT(0); setRate(1); stopAt.current = null; setPlaying(p => !p); }}>{playing ? "Pause" : "Play"}</button>
            <span className="font-mono">{T.fmt(t)} / {T.fmt(total)}</span>
            {playing && rate !== 1 && <span className="rounded bg-raised px-1 font-mono" data-testid="shuttle">{rate}×</span>}
            <span className="text-mute">Preview mixes every audio track (ducking is approximate) and shows up to 4 video layers; export uses everything.</span>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs" data-testid="range-bar">
            <span className="text-mute">Range (I / O / X):</span>
            {range ? <>
              <span className="font-mono" data-testid="range-label">{T.fmt(range[0])} → {T.fmt(range[1])} ({(range[1] - range[0]).toFixed(1)}s)</span>
              <button className={btn + " whitespace-nowrap"} onClick={() => { setT(range[0]); setRate(1); stopAt.current = loop ? null : range[1]; setPlaying(true); }}>Play range</button>
              <label className="flex items-center gap-1"><input type="checkbox" checked={loop} onChange={e => setLoop(e.target.checked)} />Loop</label>
              <button className={btn + " whitespace-nowrap"} title="Exports only this part of the timeline" onClick={() => render(range)} disabled={!!job && job.status !== "done" && job.status !== "failed" && job.status !== "cancelled"}>Export range</button>
              <button className={btn + " whitespace-nowrap"} title="Deletes this part from every unlocked track and closes the gap. Undo brings it back." onClick={() => { commit(T.cutRange(h.present, range[0], range[1])); setMarks({ a: null, b: null }); setT(range[0]); setMsg(`Cut ${(range[1] - range[0]).toFixed(1)}s from the timeline`); }}>Cut range</button>
              <button className={btn + " whitespace-nowrap"} onClick={() => setMarks({ a: null, b: null })}>Clear</button>
            </> : <span className="text-mute">{marks.a !== null ? `In at ${T.fmt(marks.a)}: press O at the end` : marks.b !== null ? `Out at ${T.fmt(marks.b)}: press I at the start` : "press I at the start and O at the end of the part you want"}</span>}
          </div>
        </section>

        <aside className="w-64 shrink-0 overflow-y-auto border-l border-line bg-panel p-3 text-xs">
          {fr && (() => { const n = T.countInTitles(tl, fr.find, fr), nm = fr.markers ? T.countInMarkers(tl, fr.find, fr) : 0; return <div className="mb-4 space-y-1 border-b border-line pb-3 text-xs" data-testid="find-replace">
            <div className="uppercase tracking-wide text-mute">Find & replace in titles</div>
            <input ref={findRef} aria-label="Find in titles" value={fr.find} autoFocus placeholder="Find"
              onKeyDown={e => { if (e.key === "Escape") setFr(null); else if (e.key === "Enter") { e.preventDefault(); const list = T.titleMatches(h.present, fr.find, fr), i = T.stepMatch(list, sel, e.shiftKey ? -1 : 1); if (i !== null) { setPlaying(false); setSel(list[i].id); setT(list[i].start + 0.01); } else setMsg("No matching titles"); } }} className="w-full rounded border border-line bg-raised px-1 py-0.5" onChange={e => setFr({ ...fr, find: e.target.value })} />
            <input aria-label="Replace with" value={fr.repl} placeholder="Replace with" className="w-full rounded border border-line bg-raised px-1 py-0.5" onChange={e => setFr({ ...fr, repl: e.target.value })} />
            <div className="flex flex-wrap gap-3">
              <label className="flex items-center gap-1"><input type="checkbox" checked={fr.matchCase} onChange={e => setFr({ ...fr, matchCase: e.target.checked })} />Match case</label>
              <label className="flex items-center gap-1"><input type="checkbox" checked={fr.wholeWord} onChange={e => setFr({ ...fr, wholeWord: e.target.checked })} />Whole words</label>
              <label className="flex items-center gap-1" title="Also rename chapter markers whose label contains the word"><input type="checkbox" data-testid="find-markers" checked={!!fr.markers} onChange={e => setFr({ ...fr, markers: e.target.checked })} />Chapter markers too</label></div>
            <div className="text-mute" data-testid="find-count">{!fr.find ? "Titles on locked tracks are left alone." : n.hits || nm ? [n.hits ? `${n.hits} match${n.hits === 1 ? "" : "es"} in ${n.titles} title${n.titles === 1 ? "" : "s"}` : "", nm ? `${nm} marker${nm === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · ") : "No matches"}</div>
            <div className="flex gap-1">
              <button className={btn} disabled={!n.hits && !nm} onClick={() => { const r = T.replaceInTitles(h.present, fr.find, fr.repl, fr), rm = fr.markers ? T.replaceInMarkers(r.tl, fr.find, fr.repl, fr) : { tl: r.tl, markers: 0 };
                if (r.titles || rm.markers) commit(rm.tl);
                const done = [r.titles ? `${r.titles} title${r.titles === 1 ? "" : "s"}` : "", rm.markers ? `${rm.markers} marker${rm.markers === 1 ? "" : "s"}` : ""].filter(Boolean).join(" and ");
                setMsg(done ? `Replaced in ${done} · Ctrl+Z undoes it` : "Nothing replaced (a title or marker can't be left empty)"); }}>Replace all</button>
              <button className={btn} onClick={() => setFr(null)}>Close</button></div>
            {n.hits > 0 && (() => { const list = T.titleMatches(tl, fr.find, fr), at = list.findIndex(m => m.id === sel);
              const go = (dir: 1 | -1) => { const i = T.stepMatch(list, sel, dir); if (i === null) return; setPlaying(false); setSel(list[i].id); setT(list[i].start + 0.01); };
              return <div className="flex items-center gap-1" data-testid="find-step">
                <button className={btn} aria-label="Previous matching title" onClick={() => go(-1)}>◀</button>
                <button className={btn} aria-label="Next matching title" onClick={() => go(1)}>▶</button>
                {list.length > 1 && <button className={btn} data-testid="select-matches" title="Select every matching title together, to move, nudge, copy or delete them as one"
                  onClick={() => { setPlaying(false); setSel(list[0].id); setMore(list.slice(1).map(m => m.id)); setT(list[0].start + 0.01); setMsg(`Selected ${list.length} matching titles`); }}>Select all {list.length}</button>}
                {at >= 0 && <button className={btn} data-testid="replace-one" title="Replace the matches in this title, then go to the next matching title"
                  onClick={() => { const r = T.replaceInTitles(h.present, fr.find, fr.repl, { ...fr, only: list[at].id }); if (!r.titles) { setMsg("Not replaced: it would leave the title empty"); return; }
                    commit(r.tl); const rest = T.titleMatches(r.tl, fr.find, fr), nx = rest.find(m => m.start > list[at].start || (m.start === list[at].start && list.findIndex(x => x.id === m.id) > at)) ?? rest[0];
                    if (nx) { setSel(nx.id); setT(nx.start + 0.01); } setMsg(`Replaced in this title${rest.length ? ` · ${rest.length} more to go` : " · that was the last one"}`); }}>Replace this one</button>}
                <span className="text-mute">{at >= 0 ? `Title ${at + 1} of ${list.length}: selected, edit it in the clip panel` : `${list.length} title${list.length === 1 ? "" : "s"}: step through them one by one`}</span></div>; })()}
          </div>; })()}
          <div className="mb-2 uppercase tracking-wide text-mute">Clip</div>
          {selIds.length > 1 ? (
            <div className="space-y-3" data-testid="group-panel">
              <div className="text-sm">{selIds.length} clips selected</div>
              <p className="text-mute">Drag any selected clip to move them all together (each stays on its own track). Del deletes them all; Ctrl+C / Ctrl+V and Duplicate copy the whole group. Click one clip, or the ruler, to select less; Esc clears.</p>
              {(() => {
                const media = selIds.filter(i => { const f = T.findClip(tl, i); return f && !f.clip.text; });
                const vids = selIds.filter(i => T.findClip(tl, i)?.track.kind === "video");
                const main = selInfo?.clip;
                if (!main || !media.length) return null;
                return (<div className="space-y-2 border-t border-line pt-2" data-testid="group-settings">
                  <div className="text-mute">Applies to all {media.length} media clips (titles are skipped)</div>
                  <label className="block">Volume {Math.round((main.volume ?? 1) * 100)}%
                    <input aria-label="Group volume" type="range" min={0} max={2} step={0.05} value={main.volume} className="w-full" onChange={e => commit(T.setClips(h.present, selIds, { volume: +e.target.value }))} /></label>
                  <div className="flex items-center gap-1" title="Lowers the sound of every selected media clip between the In and Out marks, with 0.3 s ramps either side. Set In and Out with I and O.">
                    <button className={btn + " min-w-0 flex-1"} disabled={!range} onClick={() => { if (!range) return; const r = T.dipVolumeMany(h.present, selIds, range[0], range[1], dipLevel);
                      if (r.count) { commit(r.tl); setMsg(`Lowered the sound of ${r.count} clip${r.count === 1 ? "" : "s"} to ${Math.round(dipLevel * 100)}% from ${T.fmt(range[0])} to ${T.fmt(range[1])}`); } else setMsg("None of the selected clips play between In and Out"); }}>
                      {range ? "Dip the In–Out part" : "Dip (set In and Out first)"}</button>
                    <select aria-label="Group dip level" className="rounded border border-line bg-raised px-1 py-0.5" value={dipLevel} onChange={e => setDipLevel(+e.target.value)}>
                      {[0, 0.1, 0.2, 0.3, 0.5, 0.7].map(v => <option key={v} value={v}>{v ? `to ${Math.round(v * 100)}%` : "silent"}</option>)}</select></div>
                  <label className="flex items-center gap-2"><input aria-label="Group mute" type="checkbox" checked={!!main.muted} onChange={e => commit(T.setClips(h.present, selIds, { muted: e.target.checked }))} />Mute</label>
                  <label className="block">Fade in {(main.fade_in ?? 0).toFixed(1)}s<input aria-label="Group fade in" type="range" min={0} max={Math.min(5, main.duration)} step={0.1} value={main.fade_in ?? 0} className="w-full" onChange={e => commit(T.setClips(h.present, selIds, { fade_in: +e.target.value }))} /></label>
                  <label className="block">Fade out {(main.fade_out ?? 0).toFixed(1)}s<input aria-label="Group fade out" type="range" min={0} max={Math.min(5, main.duration)} step={0.1} value={main.fade_out ?? 0} className="w-full" onChange={e => commit(T.setClips(h.present, selIds, { fade_out: +e.target.value }))} /></label>
                  {(() => { const au = T.audioClipIds(tl, selIds); if (!au.length) return null; const on = au.every(i => T.findClip(tl, i)?.clip.duck);
                    return <label className="flex items-center gap-2" title="For music: dips by about 12 dB while any other audio (the voice) is playing. Applied when you export. Only clips on audio tracks are changed."><input aria-label="Group duck under voice" type="checkbox" checked={on} onChange={e => commit(T.setClips(h.present, au, { duck: e.target.checked }))} />Duck under voice <span className="text-mute">({au.length} audio clip{au.length === 1 ? "" : "s"}, on export)</span></label>; })()}
                  <label className="flex items-center gap-2" title="Removes rumble, reduces steady background noise, evens out loudness. The preview applies the rumble filter and levelling; noise reduction is heard only in the export."><input aria-label="Group enhance audio" type="checkbox" checked={!!main.enhance} onChange={e => commit(T.setClips(h.present, selIds, { enhance: e.target.checked }))} />Enhance audio <span className="text-mute">(noise reduction on export)</span></label>
                  <label className="block">Speed
                    <select aria-label="Group speed" className="mt-1 w-full rounded border border-line bg-raised p-1" value={main.speed} onChange={e => commit(T.setClips(h.present, selIds, { speed: +e.target.value }))}>
                      {[0.25, 0.5, 1, 1.5, 2, 4].map(x => <option key={x} value={x}>{x}×</option>)}</select></label>
                  {!!vids.length && <>
                    <label className="block">Picture fit
                      <select aria-label="Group picture fit" className="mt-1 w-full rounded border border-line bg-raised p-1" value={{ ...T.DEFAULT_FX, ...main.fx }.fit} onChange={e => commit(T.setFxClips(h.present, selIds, { fit: e.target.value as T.Fx["fit"] }))}>
                        <option value="contain">Fit whole picture</option><option value="cover">Fill frame</option><option value="blur">Whole picture over a blurred copy</option></select></label>
                    {vids.length > 1 && <button className={btn + " w-full"} title="Gives every other selected video clip the same effects as the main clip (brightness, fit, crop, green screen...)" onClick={() => { commit(T.copyFxToClips(h.present, main.id, selIds)); setMsg("Copied the main clip's effects to the group"); }}>Copy main clip's effects to the group</button>}
                  </>}
                </div>);
              })()}
              {(() => {
                const open = selIds.filter(i => { const f = T.findClip(tl, i); return !!f && !f.track.locked; });
                const grouped = selIds.some(i => T.groupOf(tl, i).length > 1);
                const whole = grouped && T.groupOf(tl, selIds[0]).length === selIds.length && selIds.every(i => T.groupOf(tl, selIds[0]).includes(i));
                return <div className="flex gap-2" data-testid="group-buttons">
                  {open.length > 1 && !whole && <button className={btn + " flex-1"} title="Ctrl+G. A click on any of them will then pick them all up (Alt-click: just one)" onClick={act.group}>Group {open.length} clips</button>}
                  {grouped && <button className={btn + " flex-1"} title="Ctrl+Shift+G. Each becomes a clip of its own (a template's layers too)" onClick={act.ungroup}>Ungroup</button>}
                </div>;
              })()}
              <button className={btn + " w-full"} onClick={act.dup}>Duplicate {selIds.length} clips</button>
              <button className={btn + " w-full"} onClick={act.del}>Delete {selIds.length} clips</button>
            </div>
          ) : selInfo ? (
            <div className="space-y-3">
              <div className="truncate text-sm">{selInfo.clip.text ? "Title" : assetMap.get(selInfo.clip.asset_id)?.filename}</div>
              <div className="text-mute">start {T.fmt(selInfo.clip.start)} · len {T.fmt(selInfo.clip.duration)}<br />source in {T.fmt(selInfo.clip.in_point)}</div>
              {selInfo.track.kind !== "audio" && <Transitions clip={selInfo.clip} title={!!selInfo.clip.text} boxRef={transRef}
                set={patch => commit(T.setClip(h.present, selInfo.clip.id, patch))}
                crossfade={selInfo.track.kind === "video" ? () => commit(T.crossfadeWithPrevious(h.present, selInfo.clip.id, 1)) : undefined}
                turn={selInfo.clip.text ? { local: t - selInfo.clip.start, setAngle: a => commit(T.setAngleAt(h.present, selInfo.clip.id, t - selInfo.clip.start, a)),
                  addKey: () => commit(T.addSpinKey(h.present, selInfo.clip.id, t - selInfo.clip.start)), setText: p => commit(T.setText(h.present, selInfo.clip.id, p)) } : undefined} />}
              {selInfo.clip.text && (() => { const tx = selInfo.clip.text, id = selInfo.clip.id; const up = (p: Partial<T.TextSpec>) => commit(T.setText(h.present, id, p)); return (
                <div className="space-y-2">
                  <textarea aria-label="Title text" className="w-full rounded border border-line bg-raised p-1" rows={3} maxLength={500} value={tx.content} onChange={e => up({ content: e.target.value || " " })} />
                  {(() => { const cps = T.readingSpeed(tx.content, selInfo.clip.duration), fast = cps > T.READ_CPS;
                    return <div className={`flex items-center gap-2 text-xs ${fast ? "text-amber-400" : "text-mute"}`} data-testid="reading-speed"
                      title={`About ${T.READ_CPS} characters a second is comfortable to read; this title needs ${T.readableDuration(tx.content)} s`}>
                      <span>{tx.content.replace(/\s+/g, " ").trim().length} chars · {cps.toFixed(1)}/s{fast ? " · too fast to read" : ""}</span>
                      {fast && <button className={btn} data-testid="make-readable" onClick={() => { const r = T.makeReadable(h.present, id); if (r.changed) commit(r.tl);
                        setMsg(!r.changed ? "No room: the next clip on this track starts straight after" : r.short ? `Lengthened to ${r.duration.toFixed(1)} s, as far as the next clip; still a bit fast` : `Lengthened to ${r.duration.toFixed(1)} s · Ctrl+Z undoes it`); }}>Make readable</button>}
                      {(() => { const all = T.fastTitles(h.present).length; return all > (fast ? 1 : 0) && <button className={btn} data-testid="make-all-readable" title="Lengthen every title that is too fast to read, each as far as the next clip on its track"
                        onClick={() => { const r = T.makeAllReadable(h.present); if (r.fixed) commit(r.tl);
                          setMsg(r.fixed ? `Lengthened ${r.fixed} title${r.fixed === 1 ? "" : "s"}${r.left ? ` · ${r.left} still too fast (no room before the next clip)` : ""} · Ctrl+Z undoes it` : `No room to lengthen the ${r.left} fast title${r.left === 1 ? "" : "s"}`); }}>All {all} fast</button>; })()}
                    </div>; })()}
                  <div className="flex items-center gap-1 text-xs" data-testid="text-case"><span className="text-mute">Case{selIds.length > 1 ? ` (${selIds.length} selected)` : ""}:</span>
                    {([["upper", "ABC", "UPPERCASE"], ["lower", "abc", "lowercase"], ["sentence", "Abc.", "Sentence case: the first letter of each sentence or line"], ["title", "Abc Def", "Title Case: each word, except short joining words"]] as const).map(([mode, label, tip]) =>
                      <button key={mode} className={btn} title={tip} onClick={() => { const r = T.caseTitles(h.present, selIds.length > 1 ? selIds : [id], mode); if (r.titles) commit(r.tl);
                        setMsg(r.titles ? `${tip.split(":")[0]}: ${r.titles} title${r.titles === 1 ? "" : "s"} changed` : "Already in that case"); }}>{label}</button>)}
                    <button className={btn} data-testid="split-title" title="Split this title in two at a natural break near the middle (sentence end, comma or space), sharing its time by length"
                      onClick={() => { const r = T.splitTitle(h.present, id); if (!r) { setMsg("Nothing to split at: the title is one word"); return; } commit(r.tl); setSel(r.ids[0]); setMore([]); setMsg("Split into two titles · Ctrl+Z undoes it"); }}>Split in two</button>
                    {T.nextTitle(h.present, id) && <button className={btn} data-testid="join-title" title="Join with the next title on this track: one title with both texts, spanning both"
                      onClick={() => { const r = T.joinTitles(h.present, id); if (!r) { setMsg("Nothing to join: no later title on this track"); return; } commit(r.tl); setMore([]); setMsg("Joined with the next title · Ctrl+Z undoes it"); }}>Join next</button>}
                    <button className={btn} data-testid="tidy-text" title="Tidy: extra spaces, space before punctuation, ... to …, straight quotes to curly ones"
                      onClick={() => { const r = T.tidyTitles(h.present, selIds.length > 1 ? selIds : [id]); if (r.titles) commit(r.tl);
                        setMsg(r.titles ? `Tidied ${r.titles} title${r.titles === 1 ? "" : "s"} · Ctrl+Z undoes it` : "Already tidy"); }}>Tidy</button></div>
                  <div className="flex items-center gap-1" data-testid="title-font">
                    <select aria-label="Font" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={isLibrary(tx.font) || fontList.fonts.some(f => f.key === tx.font) ? tx.font : ""}
                      style={{ fontFamily: fontCss(fontList.fonts, tx.font) }} onChange={e => e.target.value === "__library" ? setLibPicker(id) : up({ font: e.target.value })}>
                      <option value="" style={{ fontFamily: DEFAULT_FONT_CSS }}>Default (Arial)</option>
                      {isLibrary(tx.font) && <option value={tx.font} style={{ fontFamily: fontCss(fontList.fonts, tx.font) }}>{libFonts[tx.font]?.name ?? (tx.font.startsWith("up-") ? "Your font" : "Library font")}</option>}
                      <option value="__library">Browse the font library…</option>
                      {fontGroups(fontList).map(g => <optgroup key={g.category} label={g.category}>
                        {g.fonts.map(f => <option key={f.key} value={f.key} style={{ fontFamily: f.css }}>{f.name}</option>)}</optgroup>)}
                    </select>
                    <button aria-label="Bold" aria-pressed={!!tx.bold} title="Bold" className={`w-7 rounded border border-line py-1 font-bold ${tx.bold ? "bg-accent text-black" : "bg-raised"}`} onClick={() => up({ bold: !tx.bold })}>B</button>
                    <button aria-label="Italic" aria-pressed={!!tx.italic} title="Italic" className={`w-7 rounded border border-line py-1 italic ${tx.italic ? "bg-accent text-black" : "bg-raised"}`} onClick={() => up({ italic: !tx.italic })}>I</button>
                  </div>
                  {!!styleNote(fontList.fonts.find(f => f.key === tx.font), !!tx.bold, !!tx.italic) && <p className="text-[11px] text-mute">{styleNote(fontList.fonts.find(f => f.key === tx.font), !!tx.bold, !!tx.italic)}</p>}
                  {isLibrary(tx.font) && !!libStyleNote(libFonts[tx.font], !!tx.bold, !!tx.italic) && <p className="text-[11px] text-mute">{libStyleNote(libFonts[tx.font], !!tx.bold, !!tx.italic)}</p>}
                  <button className="text-[11px] text-mute underline hover:text-ink" onClick={() => setLibPicker(id)}>Browse 2,000+ fonts in the font library</button>
                  <label className="block">Size {tx.size}<input aria-label="Size" type="range" min={20} max={400} value={tx.size} className="w-full" onChange={e => up({ size: +e.target.value })} /></label>
                  <label className="flex items-center gap-2">Color <input type="color" value={tx.color} onChange={e => up({ color: e.target.value })} /></label>
                  <select aria-label="Position" className="w-full rounded border border-line bg-raised p-1" value={tx.position} onChange={e => up({ position: e.target.value as T.TextSpec["position"] })}>
                    <option value="top">Top</option><option value="center">Center</option><option value="bottom">Bottom</option></select>
                  <label className="block">Nudge {T.nudgeLabel(tx.offset_y)}
                    <span className="flex items-center gap-1"><input aria-label="Nudge up or down" type="range" min={-40} max={40} value={Math.round((tx.offset_y ?? 0) * 100)} className="w-full" onChange={e => up({ offset_y: T.clampNudge(+e.target.value / 100) })} />
                    {!!tx.offset_y && <button className="text-[10px] text-mute hover:text-fg" title="Back on the position line" onClick={() => up({ offset_y: 0 })}>Reset</button>}</span></label>
                  <label className="block">Sideways {T.sideLabel(tx.offset_x) || "Middle"}
                    <span className="flex items-center gap-1"><input aria-label="Move left or right" type="range" min={-47} max={47} value={Math.round((tx.offset_x ?? 0) * 100)} className="w-full" onChange={e => up({ offset_x: T.clampNudge(+e.target.value / 100) })} />
                    {!!tx.offset_x && <button className="text-[10px] text-mute hover:text-fg" title="Back to the middle" onClick={() => up({ offset_x: 0 })}>Reset</button>}</span></label>
                  {!(tx.highlight && tx.words?.length) && <div className="flex items-center gap-1" role="radiogroup" aria-label="Line up">
                    <span className="mr-auto">Line up</span>
                    {(["left", "center", "right"] as const).map(a => <button key={a} role="radio" aria-checked={(tx.align ?? "center") === a} title={a === "center" ? "Centred on its place" : `Its ${a} edge on its place, lines lined up ${a}`}
                      className={`rounded border px-1.5 py-0.5 text-[11px] ${(tx.align ?? "center") === a ? "border-accent text-accent" : "border-line"}`} onClick={() => up({ align: a })}>{a === "center" ? "Centre" : a[0].toUpperCase() + a.slice(1)}</button>)}</div>}
                  <label className="block">Letter spacing {tx.letter_spacing ?? 0}<input aria-label="Letter spacing" type="range" min={0} max={100} value={tx.letter_spacing ?? 0} className="w-full" onChange={e => up({ letter_spacing: +e.target.value })} /></label>
                  {T.tooManySpaced(tx) && <p role="status" className="text-[11px] text-amber-300">Spaced-out letters work on up to {T.MAX_SPACED_LETTERS} letters: the export will refuse this. Shorten the text or set the spacing to 0.</p>}
                  <label className="flex items-center gap-2"><input type="checkbox" checked={tx.box} onChange={e => up({ box: e.target.checked })} />Background box</label>
                  {tx.box && <div className="space-y-1 pl-5" data-testid="box-style">
                    <label className="flex items-center gap-2">Colour <input aria-label="Box colour" type="color" value={tx.box_color ?? "#000000"} onChange={e => up({ box_color: e.target.value })} />
                      <span className="ml-auto">Solid {Math.round((tx.box_opacity ?? 0.55) * 100)}%</span></label>
                    <input aria-label="Box solidness" type="range" min={0} max={100} value={Math.round((tx.box_opacity ?? 0.55) * 100)} className="w-full" onChange={e => up({ box_opacity: +e.target.value / 100 })} />
                    <label className="block">Space round the text {tx.box_pad ?? "auto"}
                      <span className="flex items-center gap-1"><input aria-label="Box padding" type="range" min={0} max={200} value={tx.box_pad ?? Math.round(tx.size * 0.25)} className="w-full" onChange={e => up({ box_pad: +e.target.value })} />
                      {tx.box_pad !== undefined && tx.box_pad !== null && <button className="text-[10px] text-mute hover:text-fg" onClick={() => up({ box_pad: null })}>Auto</button>}</span></label></div>}
                  <label className="block">Outline {tx.outline ?? 0}<input aria-label="Outline thickness" type="range" min={0} max={12} value={tx.outline ?? 0} className="w-full" onChange={e => up({ outline: +e.target.value })} /></label>
                  {!!tx.outline && <label className="flex items-center gap-2">Outline colour <input aria-label="Outline colour" type="color" value={tx.outline_color ?? "#000000"} onChange={e => up({ outline_color: e.target.value })} /></label>}
                  {!!tx.words?.length && <div className="space-y-1" data-testid="title-highlight">
                    <label className="flex items-center gap-2">Highlight spoken word
                      <select aria-label="Highlight spoken word" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={HIGHLIGHTS[tx.highlight ?? ""] ? (tx.highlight ?? "") : "custom"}
                        onChange={e => up({ highlight: e.target.value === "custom" ? (tx.highlight || "#ffe600") : e.target.value })}>
                        {Object.entries(HIGHLIGHTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}<option value="custom">Other…</option></select>
                      {!!tx.highlight && <input aria-label="Highlight colour" type="color" value={tx.highlight} onChange={e => up({ highlight: e.target.value })} />}</label>
                    {!!T.highlightProblem(tx) && <p role="status" className="text-[11px] text-amber-300">{T.highlightProblem(tx)}</p>}</div>}
                  <label className="block">Shadow {tx.shadow ?? 0}<input aria-label="Shadow offset" type="range" min={0} max={12} value={tx.shadow ?? 0} className="w-full" onChange={e => up({ shadow: +e.target.value })} /></label>
                  {!!tx.shadow && <div className="space-y-1 pl-5" data-testid="shadow-style">
                    <label className="flex items-center gap-2">Shadow colour <input aria-label="Shadow colour" type="color" value={tx.shadow_color ?? "#000000"} onChange={e => up({ shadow_color: e.target.value })} /></label>
                    <label className="block">Softness {tx.shadow_blur ?? 0}<input aria-label="Shadow softness" type="range" min={0} max={30} value={tx.shadow_blur ?? 0} className="w-full" onChange={e => up({ shadow_blur: +e.target.value })} /></label>
                    <label className="flex items-center gap-2">Falls <select aria-label="Shadow direction" className="rounded border border-line bg-raised px-1 py-0.5" value={tx.shadow_angle != null ? "angle" : tx.shadow_dir ?? "down-right"}
                      onChange={e => e.target.value === "angle" ? up({ shadow_angle: tx.shadow_angle ?? 45 }) : up({ shadow_dir: e.target.value as T.ExtrudeDir, shadow_angle: null })}>
                      {(Object.keys(T.EXTRUDE_DIRS) as T.ExtrudeDir[]).map(d => <option key={d} value={d}>{d.replace("-", " and ")}</option>)}<option value="angle">at any angle</option></select></label>
                    {tx.shadow_angle != null && <label className="block" title="0° falls to the right, 90° down, 180° left, 270° up">Shadow angle {tx.shadow_angle}°
                      <input aria-label="Shadow angle" type="range" min={0} max={359} value={tx.shadow_angle} className="w-full" onChange={e => up({ shadow_angle: +e.target.value })} /></label>}
                    <label className="block">Strength {Math.round((tx.shadow_opacity ?? 0.75) * 100)}%<input aria-label="Shadow strength" type="range" min={10} max={100} step={5} value={Math.round((tx.shadow_opacity ?? 0.75) * 100)} className="w-full" onChange={e => up({ shadow_opacity: +e.target.value / 100 })} /></label></div>}
                  <div className="space-y-1.5 rounded border border-line p-2" data-testid="title-effects">
                    <div className="text-[11px] font-semibold uppercase tracking-wide text-mute">Effects</div>
                    <div className="flex flex-wrap gap-1">{Object.entries(T.TEXT_LOOKS).map(([k, l]) =>
                      <button key={k} className="rounded border border-line px-1.5 py-0.5 text-[11px] hover:border-accent" onClick={() => up(l.spec)}>{l.label}</button>)}</div>
                    <label className="block">3D depth {tx.extrude ?? 0}<input aria-label="3D depth" type="range" min={0} max={60} value={tx.extrude ?? 0} className="w-full" onChange={e => up({ extrude: +e.target.value })} /></label>
                    {!!tx.extrude && <div className="flex items-center gap-2">
                      <input aria-label="3D side colour" type="color" value={tx.extrude_color ?? "#7a1f0f"} onChange={e => up({ extrude_color: e.target.value })} />
                      <select aria-label="3D direction" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={tx.extrude_dir ?? "down-right"} onChange={e => up({ extrude_dir: e.target.value as T.ExtrudeDir })}>
                        {(Object.keys(T.EXTRUDE_DIRS) as T.ExtrudeDir[]).map(d => <option key={d} value={d}>{d.replace("-", " and ")}</option>)}</select></div>}
                    {!!tx.extrude && <label className="block" title="Darken the sides towards the back, for depth">3D shade {Math.round((tx.extrude_shade ?? 0) * 100)}%
                      <input aria-label="3D shade" type="range" min={0} max={100} step={5} value={Math.round((tx.extrude_shade ?? 0) * 100)} className="w-full" onChange={e => up({ extrude_shade: +e.target.value / 100 })} /></label>}
                    <div className="flex items-center gap-1.5"><span className="mr-auto">Gradient</span>
                      {(tx.gradient ?? []).map((g, i) => <input key={i} aria-label={`Gradient colour ${i + 1}`} type="color" value={g} onChange={e => up({ gradient: (tx.gradient ?? []).map((x, j) => (j === i ? e.target.value : x)) })} />)}
                      {(tx.gradient?.length ?? 0) < 4 && <button className="rounded border border-line px-1.5 text-[11px] hover:border-accent" title="Add a colour to the gradient"
                        onClick={() => up({ gradient: tx.gradient?.length ? [...tx.gradient, "#ffffff"] : [tx.color, "#ff5e62"] })}>+</button>}
                      {!!tx.gradient?.length && <button className="text-[10px] text-mute hover:text-fg" onClick={() => up({ gradient: [] })}>None</button>}</div>
                    {(tx.gradient?.length ?? 0) > 1 && <div role="radiogroup" aria-label="Gradient direction" className="flex items-center gap-1 text-[11px]"><span className="mr-auto">Runs</span>
                      {([["down", "↓", "Top to bottom"], ["across", "→", "Left to right"], ["diagonal", "↘", "Top left to bottom right"], ["radial", "◎", "Out from the middle"]] as const).map(([v, icon, label]) =>
                        <button key={v} role="radio" aria-checked={(tx.gradient_dir ?? "down") === v && (v === "radial" || tx.gradient_angle == null)} aria-label={label} title={label} onClick={() => up({ gradient_dir: v, gradient_angle: null })}
                          className={`rounded border px-1.5 ${(tx.gradient_dir ?? "down") === v && (v === "radial" || tx.gradient_angle == null) ? "border-accent text-fg" : "border-line text-mute hover:border-accent"}`}>{icon}</button>)}
                      <button role="radio" aria-checked={tx.gradient_angle != null && tx.gradient_dir !== "radial"} aria-label="Any angle" title="Any angle"
                        onClick={() => up({ gradient_dir: tx.gradient_dir === "radial" ? "down" : tx.gradient_dir, gradient_angle: tx.gradient_angle ?? 135 })}
                        className={`rounded border px-1.5 ${tx.gradient_angle != null && tx.gradient_dir !== "radial" ? "border-accent text-fg" : "border-line text-mute hover:border-accent"}`}>∠</button></div>}
                    {(tx.gradient?.length ?? 0) > 1 && tx.gradient_angle != null && tx.gradient_dir !== "radial" &&
                      <label className="block">Gradient angle {tx.gradient_angle}°<input aria-label="Gradient angle" type="range" min={0} max={359} value={tx.gradient_angle} className="w-full" onChange={e => up({ gradient_angle: +e.target.value })} /></label>}
                    <label className="block">Glow {tx.glow ?? 0}<input aria-label="Glow" type="range" min={0} max={60} value={tx.glow ?? 0} className="w-full" onChange={e => up({ glow: +e.target.value })} /></label>
                    {!!tx.glow && <div className="flex items-center gap-2"><label className="flex items-center gap-2">Glow colour <input aria-label="Glow colour" type="color" value={tx.glow_color ?? "#00e5ff"} onChange={e => up({ glow_color: e.target.value })} /></label>
                      {tx.glow_outer ? <><label className="flex items-center gap-1" title="A wider halo in a second colour, under the glow">Outer <input aria-label="Outer glow colour" type="color" value={tx.glow_outer} onChange={e => up({ glow_outer: e.target.value })} /></label>
                        <button className="text-[10px] text-mute hover:text-fg" onClick={() => up({ glow_outer: "" })}>None</button></>
                        : <button className="rounded border border-line px-1.5 text-[11px] hover:border-accent" title="Add a wider halo in a second colour, under the glow" onClick={() => up({ glow_outer: "#c026d3" })}>+ Outer colour</button>}</div>}
                    {tx.content.includes("\n") && <label className="block">Line spacing {tx.line_spacing ?? 0}<input aria-label="Line spacing" type="range" min={-60} max={200} value={tx.line_spacing ?? 0} className="w-full" onChange={e => up({ line_spacing: +e.target.value })} /></label>}
                    {!!tx.box && !!tx.highlight && !!tx.words?.length && !T.highlightProblem(tx) && (() => {
                      const lost = [tx.line_spacing && tx.content.includes("\n") ? "line spacing" : ""].filter(Boolean);   // glow, 3D and soft shadows stay (v1.247.0)
                      return lost.length > 0 && <p className="text-[11px] text-mute">On a caption with a highlighted spoken word and a box, the export leaves out the {lost.join(" and ")}: turn the box off to keep {lost.length > 1 ? "them" : "it"}.</p>;
                    })()}
                  </div>
                  {selInfo.track.clips.length > 1 && <button className={btn + " w-full"} title="Gives every title on this track the same font, size, colour, position, box and word highlight as this one. The words stay as they are." onClick={() => { commit(T.restyleTrack(h.present, id)); setMsg(`Applied this look to ${selInfo.track.clips.length} titles`); }}>Apply this look to all {selInfo.track.clips.length} titles on the track</button>}
                  <button className={btn + " w-full"} title="Saves this title's size, colours, position, box, outline, shadow (with its softness, direction and strength) and font to your account as a caption style of your own: 'My style' in the captions panel"
                    onClick={() => { savePrefs({ captionMine: encodeCaptionStyle(tx), captionStyle: "mine" }, CAPTION_STYLE_KEYS); setMsg("Saved as your caption style: choose “My style” when adding captions"); }}>Save as my caption style</button>
                </div>); })()}
              {!selInfo.clip.text && <>
              <label className="block">Speed
                <select className="mt-1 w-full rounded border border-line bg-raised p-1" value={selInfo.clip.speed} onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { speed: +e.target.value }))}>
                  {[0.25, 0.5, 1, 1.5, 2, 4].map(s => <option key={s} value={s}>{s}×</option>)}
                </select></label>
              {assetMap.get(selInfo.clip.asset_id)?.media_type !== "image" && !selInfo.clip.reverse && !selInfo.clip.freeze && (
                <><div className="flex items-center gap-1" data-testid="ramp">
                  <span className="whitespace-nowrap">Ramp to</span>
                  <select aria-label="Ramp speed to" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={rampTo} onChange={e => setRampTo(+e.target.value)}>
                    {[0.25, 0.5, 1, 1.5, 2, 4].map(s => <option key={s} value={s}>{s}×</option>)}</select>
                  <button className={btn + " whitespace-nowrap"} title={`Changes the speed from ${selInfo.clip.speed}× to ${rampTo}× across this clip in ${rampSteps} steps (the clip is cut into ${rampSteps} pieces). Later clips on this track move to follow${rampAll ? ", and so do later clips on the other unlocked tracks" : ""}. Undo reverses it.`}
                    onClick={() => { const n = T.rampSpeed(h.present, selInfo.clip.id, rampTo, rampSteps, rampCurve, rampAll); if (n === h.present) setMsg(rampAll && T.rampSpeed(h.present, selInfo.clip.id, rampTo, rampSteps, rampCurve) !== h.present ? "Can't move the other tracks: a clip on one runs across the end of this clip, so later clips would overlap it. Untick \"All tracks follow\" or move that clip." : "Pick a different speed than the current one, on a clip that is long enough and not locked"); else { commit(n); setSel(null); setMore([]); setMsg(`Speed ramped to ${rampTo}× in ${rampSteps} steps`); } }}>Ramp</button>
                </div>
                <div className="flex items-center gap-1">
                  <select aria-label="Ramp curve" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={rampCurve} onChange={e => setRampCurve(e.target.value as T.RampCurve)}>
                    <option value="linear">Even change</option><option value="smooth">Ease in and out</option>
                    <option value="in">Change late (hold, then go)</option><option value="out">Change early (go, then hold)</option></select>
                  <select aria-label="Ramp steps" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={rampSteps} onChange={e => setRampSteps(+e.target.value)}>
                    <option value={10}>10 steps</option><option value={20}>20 steps (smoother)</option><option value={40}>40 steps (smoothest, clips of 8 s or more)</option></select>
                </div>
                <label className="flex items-center gap-1" title="Later clips on the other unlocked tracks move by as much as this clip grows or shrinks, so they stay in step with it">
                  <input type="checkbox" aria-label="All tracks follow the ramp" checked={rampAll} onChange={e => setRampAll(e.target.checked)} /> All tracks follow</label></>)}
              <label className="block">Volume {Math.round(selInfo.clip.volume * 100)}%
                <input type="range" min={0} max={2} step={0.05} value={selInfo.clip.volume} className="w-full" onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { volume: +e.target.value }))} /></label>
              <div className="space-y-1" data-testid="volume-points">
                <div className="flex items-center justify-between"><span>Volume points</span>
                  <button className={btn} onClick={() => commit(T.addVolKey(h.present, selInfo.clip.id, t - selInfo.clip.start))} disabled={t < selInfo.clip.start || t > selInfo.clip.start + selInfo.clip.duration} title="Adds a point at the playhead holding the current level; then change its level to raise or lower the volume from there">+ At playhead</button></div>
                <div className="flex items-center gap-1" title="Lowers this clip's sound between the In and Out marks, with 0.3 s ramps either side (for talking over music, say). Set In and Out with I and O.">
                  <button className={btn + " min-w-0 flex-1"} disabled={!range || range[1] <= selInfo.clip.start || range[0] >= selInfo.clip.start + selInfo.clip.duration}
                    onClick={() => { if (range) { commit(T.dipVolume(h.present, selInfo.clip.id, range[0], range[1], dipLevel)); setMsg(`Lowered the sound to ${Math.round(dipLevel * 100)}% from ${T.fmt(range[0])} to ${T.fmt(range[1])}`); } }}>
                    {range ? "Dip the In–Out part" : "Dip (set In and Out first)"}</button>
                  <select aria-label="Dip level" className="rounded border border-line bg-raised px-1 py-0.5" value={dipLevel} onChange={e => setDipLevel(+e.target.value)}>
                    {[0, 0.1, 0.2, 0.3, 0.5, 0.7].map(v => <option key={v} value={v}>{v ? `to ${Math.round(v * 100)}%` : "silent"}</option>)}</select></div>
                {(selInfo.clip.vol_keys?.length ?? 0) > 1 && (() => {
                  const ks = selInfo.clip.vol_keys!, picked = volPick.filter(i => i < ks.length), id = selInfo.clip.id;
                  return <div className="space-y-1 rounded border border-line p-1" data-testid="vol-pick">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-mute">{picked.length ? `${picked.length} of ${ks.length} points ticked` : "Tick points to change several at once (or Shift+click them on the timeline)"}</span>
                      <button className="underline" onClick={() => setVolPick(picked.length === ks.length ? [] : ks.map((_, i) => i))}>{picked.length === ks.length ? "Untick all" : "Tick all"}</button></div>
                    {picked.length > 0 && <div className="flex flex-wrap items-center gap-1">
                      <select aria-label="Level for the ticked points" className="rounded border border-line bg-raised px-1 py-0.5" value={volTo} onChange={e => setVolTo(+e.target.value)}>
                        {[0, 0.1, 0.2, 0.3, 0.5, 0.7, 1, 1.5, 2].map(v => <option key={v} value={v}>{v ? `${Math.round(v * 100)}%` : "silent"}</option>)}</select>
                      <button className={btn} onClick={() => commit(T.setVolKeysGain(h.present, id, picked, { gain: volTo }))}>Set</button>
                      <button className={btn} title="Each ticked point 10 points quieter" onClick={() => commit(T.setVolKeysGain(h.present, id, picked, { by: -0.1 }))}>−10%</button>
                      <button className={btn} title="Each ticked point 10 points louder" onClick={() => commit(T.setVolKeysGain(h.present, id, picked, { by: 0.1 }))}>+10%</button>
                      <button className={btn + " text-accent"} onClick={() => { commit(T.deleteVolKeys(h.present, id, picked)); setVolPick([]); }}>Delete {picked.length}</button></div>}
                    {picked.length > 0 && <div className="flex flex-wrap items-center gap-1" title="Moves the ticked points together; they stop at the clip's edges and at the points you didn't tick">
                      <span className="text-mute">Move</span>
                      {[-0.5, -0.1, 0.1, 0.5].map(by => <button key={by} className={btn} aria-label={`Move the ticked points ${Math.abs(by)} s ${by < 0 ? "earlier" : "later"}`}
                        onClick={() => { const r = T.shiftVolKeys(h.present, id, picked, by); if (r.moved) commit(r.tl); setMsg(r.moved ? `Moved ${picked.length} point${picked.length === 1 ? "" : "s"} ${Math.abs(r.moved).toFixed(2)} s ${r.moved < 0 ? "earlier" : "later"}` : "They can't move further that way"); }}>
                        {by < 0 ? "◀" : ""} {Math.abs(by)} s {by > 0 ? "▶" : ""}</button>)}</div>}
                  </div>; })()}
                {selInfo.clip.vol_keys?.map((k, i) => (
                  <div key={i} className={`flex items-center gap-1 rounded border bg-raised p-1 ${volPick.includes(i) ? "border-accent" : "border-line"}`}>
                    <input type="checkbox" aria-label={`Tick volume point ${i + 1}`} checked={volPick.includes(i)} onChange={e => setVolPick(v => e.target.checked ? [...v, i].sort((a, b) => a - b) : v.filter(x => x !== i))} />
                    <span className="w-14">◆ {k.t.toFixed(2)}s</span>
                    <input aria-label={`Volume point ${i + 1} level`} type="range" min={0} max={2} step={0.05} value={Math.min(2, k.gain)} className="min-w-0 flex-1" onChange={e => commit(T.updateVolKey(h.present, selInfo.clip.id, i, { gain: +e.target.value }))} />
                    <span className="w-9 text-right text-mute">{Math.round(k.gain * 100)}%</span>
                    <button aria-label={`Delete volume point ${i + 1}`} className="text-accent" onClick={() => { commit(T.deleteVolKey(h.present, selInfo.clip.id, i)); setVolPick([]); }}>✕</button>
                  </div>))}
                {!!selInfo.clip.vol_keys?.length && <div className="text-mute">Levels multiply the Volume slider; the playhead preview follows them (preview caps at 100%).</div>}
              </div>
              {selInfo.track.kind === "audio" && <><label className="block">Fade in {(selInfo.clip.fade_in ?? 0).toFixed(1)}s
                <input type="range" min={0} max={selInfo.clip.duration} step={0.1} value={selInfo.clip.fade_in ?? 0} className="w-full" onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { fade_in: +e.target.value }))} /></label>
              <label className="block">Fade out {(selInfo.clip.fade_out ?? 0).toFixed(1)}s
                <input type="range" min={0} max={selInfo.clip.duration} step={0.1} value={selInfo.clip.fade_out ?? 0} className="w-full" onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { fade_out: +e.target.value }))} /></label></>}
              <label className="flex items-center gap-2"><input type="checkbox" checked={selInfo.clip.muted} onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { muted: e.target.checked }))} />Mute</label>
              <label className="flex items-start gap-2" title="Removes rumble, reduces steady background noise and evens out loudness to about -16 LUFS. The preview applies the rumble filter and levelling; noise reduction is heard only in the export."><input type="checkbox" aria-label="Enhance audio" className="mt-0.5" checked={!!selInfo.clip.enhance} onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { enhance: e.target.checked }))} /><span>Enhance audio <span className="text-mute">(noise reduction on export)</span></span></label>
              {selInfo.track.kind === "audio" && <label className="flex items-start gap-2" title="For music: it dips (about 12 dB under ordinary speech; choose how far below) while any other audio (the voice) is playing, then comes back. Applied when you export."><input type="checkbox" aria-label="Lower under speech" className="mt-0.5" checked={!!selInfo.clip.duck} onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { duck: e.target.checked }))} /><span>Lower under speech <span className="text-mute">(on export)</span></span></label>}
              {selInfo.track.kind === "audio" && selInfo.clip.duck && <label className="flex items-center gap-2" title="How far the music dips while the voice plays. Usual: about 12 dB under ordinary speech (more under a loud voice). Light: about half as far, never more than 9.5 dB. Deep: twice as far. The preview's dip is a rough stand-in.">
                <span className="whitespace-nowrap">How far</span>
                <select aria-label="Ducking depth" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={selInfo.clip.duck_depth ?? "full"} onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { duck_depth: e.target.value as T.DuckDepth }))}>
                  <option value="light">Light (about half)</option><option value="full">Usual</option><option value="deep">Deep (twice as far)</option></select></label>}
              {selInfo.track.kind === "audio" && selInfo.clip.duck && <label className="flex items-center gap-2" title="How quiet the voice can be and still make the music dip. More sensitive suits a soft-spoken voice; less sensitive ignores quiet background sounds. Heard in the export only (the preview dips whenever anything else plays).">
                <span className="whitespace-nowrap">When</span>
                <select aria-label="Ducking sensitivity" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={selInfo.clip.duck_sense ?? "usual"} onChange={e => commit(T.setClip(h.present, selInfo.clip.id, { duck_sense: e.target.value as T.DuckSense }))}>
                  <option value="high">Even a soft voice</option><option value="usual">A normal voice</option><option value="low">Only a loud voice</option></select></label>}</>}
              {!selInfo.clip.text && selInfo.track.kind !== "text" && (() => { const a = assetMap.get(selInfo.clip.asset_id); return a && a.media_type !== "image" && a.meta?.has_audio !== false
                && h.present.tracks.some(tr => tr.id !== selInfo.track.id && !tr.locked && tr.clips.length > 0)
                ? <label className="flex items-start gap-2 rounded border border-line p-2" title="When you cut silences, fillers or transcript text from this clip, the same moments are cut from every other unlocked track too, so the picture, music and titles stay in sync. Lock a track to leave it alone.">
                  <input type="checkbox" aria-label="Cut all tracks" className="mt-0.5" checked={cutAll} onChange={e => setCutAll(e.target.checked)} />
                  <span>Cuts below also cut the other unlocked tracks <span className="text-mute">(keeps them in sync)</span></span></label> : null; })()}
              {!selInfo.clip.text && selInfo.track.kind !== "text" && (() => { const a = assetMap.get(selInfo.clip.asset_id); return a && a.media_type !== "image" && a.meta?.has_audio !== false
                ? <SilencePanel ws={ws} asset={a} clip={selInfo.clip} btn={btn} onCut={r => commit((cutAll ? T.cutRangesEverywhere : T.cutRanges)(h.present, selInfo.clip.id, r))} onSeek={x => { setPlaying(false); setT(x); }} /> : null; })()}
              {!selInfo.clip.text && selInfo.track.kind !== "text" && (() => { const a = assetMap.get(selInfo.clip.asset_id); return a && a.media_type !== "image" && a.meta?.has_audio !== false
                ? <CaptionsPanel onStatus={loadAssets} ws={ws} asset={a} clip={selInfo.clip} pieces={selInfo.track.clips.filter(c => c.asset_id === a.id && !c.text)} btn={btn} onCut={r => commit((cutAll ? T.cutRangesEverywhere : T.cutRanges)(h.present, selInfo.clip.id, r))}
                  playhead={t} onSeek={x => { setPlaying(false); setT(x); }}
                  onCutMany={cuts => commit([...cuts].sort((x, y) => (T.findClip(h.present, y[0])?.clip.start ?? 0) - (T.findClip(h.present, x[0])?.clip.start ?? 0))
                    .reduce((tl, [id, r]) => (cutAll ? T.cutRangesEverywhere : T.cutRanges)(tl, id, r), h.present))} onAdd={(caps, style) => { const r = addCaptionTrack(h.present, caps, style); commit(r.tl); return r.added; }} /> : null; })()}
              {selInfo.track.kind !== "text" && <ReverseToggle clip={selInfo.clip} onToggle={() => commit(T.toggleReverse(h.present, selInfo.clip.id))} />}
              {selInfo.track.kind === "video" && !selInfo.clip.text && <FxPanel clip={selInfo.clip} playheadLocal={t - selInfo.clip.start} btn={btn}
                onDetect={() => detectKeyColour(selInfo.clip, assetMap.get(selInfo.clip.asset_id), mediaUrl(selInfo.clip.asset_id), srcTime(selInfo.clip, Math.min(Math.max(t, selInfo.clip.start), selInfo.clip.start + selInfo.clip.duration - 0.05)))}
                onFx={p => commit(T.setFx(h.present, selInfo.clip.id, p))} onCrop={i => commit(T.setCrop(h.present, selInfo.clip.id, i))}
                onKey={() => commit(T.addKeyframe(h.present, selInfo.clip.id, t - selInfo.clip.start))}
                onKeyEdit={(i, p) => commit(T.updateKeyframe(h.present, selInfo.clip.id, i, p))} onKeyDel={i => commit(T.deleteKeyframe(h.present, selInfo.clip.id, i))}
                onPreset={p => commit(T.applyPreset(h.present, selInfo.clip.id, p))}
                onFreeze={() => commit(T.freezeAt(h.present, selInfo.clip.id, t))} />}
            </div>) : <p className="text-mute">Select a clip to change it: its <b>transitions</b> (how it comes in and goes out), effects and title animation are at the top of this panel. Selected clips also show <b>+</b> at both ends on the timeline for adding a transition.<br /><br />Press <b>?</b> (or the Keys button) for every keyboard shortcut.</p>}
            {pasteOpen && <div className="mt-4 space-y-1 text-xs" data-testid="paste-chapters">
              <div className="uppercase tracking-wide text-mute">Paste chapters</div>
              <textarea aria-label="Chapter list to paste" rows={6} value={pasted} onChange={e => setPasted(e.target.value)} autoFocus
                placeholder={"0:00 Intro\n1:05 Setup\n4:30 Q&A"} className="w-full rounded border border-line bg-raised p-1 font-mono" />
              <div className="text-mute">{pastePreview?.points.length ? `${pastePreview.points.length} chapter${pastePreview.points.length === 1 ? "" : "s"} found${pastePreview.skipped ? `, ${pastePreview.skipped} line${pastePreview.skipped === 1 ? "" : "s"} without a time` : ""}` : "One chapter per line, each with a time (m:ss or h:mm:ss)."}</div>
              <div className="flex gap-1">
                <button className={btn} disabled={!pastePreview?.points.length} onClick={importPasted}>Add as markers</button>
                <button className={btn} onClick={() => { setPasteOpen(false); setPasted(""); }}>Cancel</button></div>
            </div>}
            {T.sortedMarkers(tl).length > 0 && (<div className="mt-4 space-y-1" data-testid="marker-list">
              <div className="flex items-center justify-between text-xs uppercase tracking-wide text-mute">Markers
                <button className="normal-case tracking-normal text-mute hover:text-accent" data-testid="clear-markers"
                  title="Removes every marker, or with an In/Out range set only the markers inside it (one undo step)"
                  onClick={() => { const rng: [number, number] | undefined = marks.a !== null && marks.b !== null ? [marks.a, marks.b] : undefined;
                    const r = T.clearMarkers(h.present, rng); if (!r.removed) { setMsg("No markers in the In–Out range"); return; }
                    commit(r.tl); setMsg(`Removed ${r.removed} marker${r.removed === 1 ? "" : "s"}${rng ? " in the In–Out range" : ""} · Ctrl+Z brings them back`); }}>
                  {marks.a !== null && marks.b !== null ? "Clear in range" : "Clear all"}</button>
                <button className="normal-case tracking-normal text-accent hover:underline" data-testid="copy-chapters"
                  title="Copies the markers as a chapter list (0:00 Start, 1:05 Intro…) to paste into a YouTube description. With an In/Out range set: only that part, timed from its start, as a range export"
                  onClick={async () => {
                    const c = T.chapterText(tl, range);
                    if (!c.text) { setMsg(c.problems[0]); setChapters(null); return; }
                    setChapters(c.text);
                    const n = c.text.split("\n").length, note = c.problems.length ? `. Note: ${c.problems.join("; ")}` : "";
                    let ok = false;
                    try { await navigator.clipboard.writeText(c.text); ok = true; }
                    catch { // clipboard blocked: copy from the box below instead (the old copy command works on a selection)
                      const box = document.querySelector<HTMLTextAreaElement>("[data-testid=chapter-text]");
                      if (box) { box.value = c.text; box.select(); try { ok = document.execCommand("copy"); } catch { ok = false; } }
                    }
                    const part = range ? " for the In/Out range" : "";
                    setMsg(ok ? `Copied ${n} chapters${part}${note}` : `${n} chapters${part} are in the box below the markers: copy them from there (the browser blocked the clipboard)${note}`);
                  }}>Copy as chapters</button></div>
              {T.sortedMarkers(tl).map((m, i) => (<div key={`${i}-${m.t}`} className="flex items-center gap-1 text-xs">
                <button className="font-mono text-accent hover:underline" onClick={() => { setPlaying(false); setT(m.t); }} title="Jump here">{T.fmt(m.t).slice(0, -3)}</button>
                <input key={`${m.t}|${m.label}`} aria-label={`Marker ${i + 1} label`} maxLength={60} defaultValue={m.label} placeholder="Label" className="min-w-0 flex-1 rounded border border-line bg-raised px-1 py-0.5" onBlur={e => { if (e.target.value !== m.label) commit(T.labelMarker(h.present, i, e.target.value)); }} onKeyDown={e => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                <select aria-label={`Marker ${i + 1} colour`} value={T.markerColor(m)} className="w-16 rounded border border-line bg-raised px-0.5 py-0.5" style={{ color: T.markerColor(m) }} onChange={e => commit(T.colorMarker(h.present, i, e.target.value))}>
                  {T.MARKER_COLORS.map(c => <option key={c.hex} value={c.hex} style={{ color: c.hex }}>{c.name}</option>)}
                  {T.markerColorName(T.markerColor(m)) === "Custom" && <option value={T.markerColor(m)} style={{ color: T.markerColor(m) }}>Custom</option>}</select>
                <input type="color" aria-label={`Marker ${i + 1} custom colour`} title="Any colour" value={T.markerColor(m)} className="h-5 w-5 cursor-pointer rounded border border-line bg-raised p-0" onChange={e => commit(T.colorMarker(h.present, i, e.target.value))} />
                <button aria-label={`Range to marker ${i + 1}'s section`} title="Set In and Out to this marker's section, up to the next marker (Shift+X at the playhead)" className="text-mute hover:text-accent"
                  onClick={() => { const s = T.sectionAt(h.present, m.t, total); if (s) { setMarks({ a: s[0], b: s[1] }); setMsg(`Range set to the section ${T.fmt(s[0])} – ${T.fmt(s[1])}`); } }}>⇥</button>
                <button aria-label={`Move marker ${i + 1} to the playhead`} title="Move this marker to the playhead" className="text-mute hover:text-accent"
                  onClick={() => { const n = T.moveMarker(h.present, i, t); if (n === h.present) setMsg(Math.abs(m.t - t) < 0.001 ? "It's already at the playhead" : "Another marker is already at the playhead"); else { commit(n); setMsg(`Marker moved to ${T.fmt(t)}`); } }}>⤓</button>
                <button aria-label={`Remove marker ${i + 1}`} className="text-mute hover:text-accent" onClick={() => commit(T.removeMarker(h.present, i))}>✕</button>
              </div>))}
              <div className="flex flex-wrap items-center gap-1 pt-1 text-xs" data-testid="shift-markers" title="Moves every marker at or after the playhead, e.g. after inserting or cutting footage (one undo step)">
                <span className="text-mute">From the playhead:</span>
                {[-1, -0.1, 0.1, 1].map(by => <button key={by} className={btn} aria-label={`Shift markers from the playhead ${Math.abs(by)} s ${by < 0 ? "earlier" : "later"}`}
                  onClick={() => { const r = T.shiftMarkersFrom(h.present, t, by); if (!r.count) { setMsg(T.sortedMarkers(h.present).some(m => m.t >= t - 0.05) ? "They can't move further that way" : "No markers at or after the playhead"); return; }
                    commit(r.tl); setMsg(`Shifted ${r.count} marker${r.count === 1 ? "" : "s"} ${Math.abs(r.moved).toFixed(2)} s ${r.moved < 0 ? "earlier" : "later"}`); }}>
                  {by < 0 ? "◀ " : ""}{Math.abs(by)} s{by > 0 ? " ▶" : ""}</button>)}</div>
              {chapters !== null && <div className="space-y-1 pt-1">
                <textarea readOnly data-testid="chapter-text" aria-label="Chapter list" rows={Math.min(8, chapters.split("\n").length)} value={chapters}
                  onFocus={e => e.currentTarget.select()} className="w-full resize-none rounded border border-line bg-raised p-1 font-mono text-xs" />
                <button className="text-xs text-mute hover:text-accent" onClick={() => setChapters(null)}>Hide chapter list</button></div>}
            </div>)}
        </aside>
      </div>

      <div className="h-[34vh] shrink-0 border-t border-line bg-panel">
        <div className="flex items-center gap-2 border-b border-line px-3 py-1 text-xs">
          <button className={btn} onClick={() => commit(T.addTrack(h.present, "video"))}>+ Video track</button>
          <button className={btn} onClick={() => commit(T.addTrack(h.present, "audio"))}>+ Audio track</button>
          <button className={btn} onClick={() => commit(T.addTrack(h.present, "text"))}>+ Text track</button>
          <button className={btn} onClick={() => commit(T.toggleMarker(h.present, t))} title="Add a marker at the playhead, or remove the one there (M)">Marker</button>
          <select className={btn} aria-label="Add a marker at the start of every clip on a track" value="" data-testid="markers-from-clips"
            title="Adds a marker at the start of every clip on the track you pick, named after the clip (its file, or a title's words). Spots that already have a marker are skipped."
            onChange={e => { const tr = h.present.tracks.find(x => x.id === e.target.value); if (!tr) return;
              const r = T.markersFromClips(h.present, tr.id, c => c.text ? c.text.content.split("\n")[0] : (assetMap.get(c.asset_id)?.filename ?? "").replace(/\.[a-z0-9]{2,4}$/i, ""));
              if (r.added) commit(r.tl);
              setMsg(r.added ? `Added ${r.added} marker${r.added === 1 ? "" : "s"} at the clip starts on ${tr.id}` : tr.clips.length ? `Every clip start on ${tr.id} already has a marker` : `${tr.id} has no clips`); }}>
            <option value="">Markers at clips…</option>
            {tl.tracks.filter(x => x.clips.length).map(x => <option key={x.id} value={x.id}>{x.id} · {x.clips.length} clip{x.clips.length === 1 ? "" : "s"}</option>)}
          </select>
          <button className={btn} onClick={() => setPasteOpen(o => !o)} title="Paste a chapter list (0:00 Intro, 1:05 Setup…) to add its chapters as markers">Paste chapters</button>
          <button className={btn} onClick={() => setKeysOpen(true)} title="Keyboard shortcuts (?)">Keys</button>
          <button className={`${btn} ${followOn ? "" : "opacity-60"}`} aria-pressed={followOn} data-testid="follow-mode"
            title="Keep the playhead in view while it moves. Page: jump a page at a time. Centre: the playhead stays in the middle and the timeline glides. Click to switch."
            onClick={() => { if (!followOn) { setFollowOn(true); setFollowCentre(false); } else if (!followCentre) setFollowCentre(true); else { setFollowOn(false); setFollowCentre(false); } }}>
            Follow: {!followOn ? "off" : followCentre ? "centre" : "page"}</button>
          <button className={`${btn} ${snapOn ? "" : "opacity-60"}`} aria-pressed={snapOn} title="Snap clips to the playhead, other clips and the start (N)" onClick={() => setSnapOn(v => !v)}>Snap: {snapOn ? "on" : "off"}</button>
          <select aria-label="Snap distance" title="How close a dragged clip must come to snap" disabled={!snapOn} value={snapPx} onChange={e => setSnapPx(+e.target.value)}
            className="rounded border border-line bg-raised px-1 disabled:opacity-50">
            {SNAP_DISTANCES.map(px => <option key={px} value={px}>{({ 4: "Tight", 8: "Normal", 16: "Loose", 24: "Very loose" } as Record<number, string>)[px] ?? `${px} px`} ({px} px)</option>)}</select>
          <span className="ml-auto text-mute">Zoom</span>
          <input type="range" min={10} max={240} value={pps} onChange={e => setPps(+e.target.value)} />
        </div>
        <div className="h-[calc(100%-29px)] overflow-auto" data-testid="timeline">
          <div className="relative" style={{ width: width + LABEL_W, minHeight: "100%" }}>
            <div className="sticky top-0 z-20 flex h-6 bg-panel">
              <div style={{ width: LABEL_W }} className="shrink-0 border-r border-b border-line" />
              <div className="relative flex-1 cursor-col-resize border-b border-line" onMouseDown={scrub}>
                {T.sortedMarkers(tl).map((m, i) => (
                  <button key={i} data-testid="marker" title={`${T.fmt(m.t)}${m.label ? ` · ${m.label}` : ""} (click to jump, drag to move)`} className="absolute top-0 z-10 flex -translate-x-1/2 cursor-pointer items-start text-[10px] leading-none"
                    style={{ left: m.t * pps, color: T.markerColor(m) }} onMouseDown={e => onMarkerDown(e, i, m.t)}>
                    <span className="mt-0.5">▼</span>{m.label && <span className="ml-0.5 mt-0.5 max-w-24 truncate rounded bg-black/60 px-0.5">{m.label}</span>}</button>))}
                {Array.from({ length: Math.ceil(width / pps / step) + 1 }, (_, i) => i * step).map(s => (
                  <div key={s} className="absolute top-0 h-full border-l border-line pl-1 text-[10px] text-mute" style={{ left: s * pps }}>{T.fmt(s).slice(0, -3)}</div>))}
              </div>
            </div>
            {guide !== null && <div className="pointer-events-none absolute bottom-0 top-6 z-[25] border-l border-yellow-300" data-testid="snap-guide" style={{ left: LABEL_W + guide * pps }} />}
            {box && <div className="pointer-events-none absolute z-30 border border-accent bg-accent/20" data-testid="marquee" style={{ left: Math.min(box.x0, box.x1), top: Math.min(box.y0, box.y1), width: Math.abs(box.x1 - box.x0), height: Math.abs(box.y1 - box.y0) }} />}
            {range && <div className="pointer-events-none absolute bottom-0 top-6 z-[5] border-x border-accent bg-accent/15" data-testid="range-overlay" style={{ left: LABEL_W + range[0] * pps, width: (range[1] - range[0]) * pps }} />}
            {!range && marks.a !== null && <div className="pointer-events-none absolute bottom-0 top-6 z-[5] border-l-2 border-accent" style={{ left: LABEL_W + marks.a * pps }} />}
            {!range && marks.b !== null && <div className="pointer-events-none absolute bottom-0 top-6 z-[5] border-r-2 border-accent" style={{ left: LABEL_W + marks.b * pps }} />}
            {tl.tracks.map(tr => (
              <div key={tr.id} className="flex h-14 border-b border-line">
                <div style={{ width: LABEL_W }} className="sticky left-0 z-10 shrink-0 border-r border-line bg-panel px-2 py-1 text-[11px] text-mute">
                  {tr.id}
                  <div className="mt-1 flex gap-1">
                    <button aria-label={`${tr.hidden ? "Show" : "Hide"} track ${tr.id}`} title={tr.hidden ? "Hidden: excluded from preview and export" : "Hide track"} className={`rounded px-1 ${tr.hidden ? "bg-accent text-black" : "bg-raised"}`} onClick={() => commit(T.toggleTrack(h.present, tr.id, "hidden"))}>{tr.hidden ? "◌" : "◉"}</button>
                    <button aria-label={`${tr.locked ? "Unlock" : "Lock"} track ${tr.id}`} title={tr.locked ? "Locked" : "Lock track"} className={`rounded px-1 ${tr.locked ? "bg-accent text-black" : "bg-raised"}`} onClick={() => commit(T.toggleTrack(h.present, tr.id, "locked"))}>{tr.locked ? "🔒" : "🔓"}</button>
                  </div>
                </div>
                <div data-track={tr.id} className={`relative flex-1 ${tr.hidden ? "opacity-35" : ""} ${tr.kind === "audio" ? "bg-ok/5" : "bg-accent/5"}`} onMouseDown={scrub}
                  onDragOver={onLaneDragOver} onDragLeave={() => setGuide(null)} onDrop={e => onLaneDrop(e, tr.id)}>
                  {tr.clips.map(c => {
                    const a = assetMap.get(c.asset_id);
                    return (
                      <div key={c.id} onMouseDown={e => (tr.locked ? (e.stopPropagation(), setSel(c.id)) : onClipDown(e, c, "move"))} data-clip={c.id} data-find-hit={findHits?.has(c.id) ? "" : undefined} data-fast={fastSet.has(c.id) ? "" : undefined}
                        onDoubleClick={e => { if (sel !== c.id || tr.locked || c.text) return; const r = e.currentTarget.getBoundingClientRect();
                          const lt = ((e.clientX - r.left) / r.width) * c.duration, hgt = 1 - (e.clientY - r.top - 4) / Math.max(1, r.height - 8);
                          commit(T.addVolKey(h.present, c.id, lt, T.heightGain(hgt))); }}
                        className={`absolute top-1 bottom-1 cursor-grab overflow-hidden rounded border text-[11px] ${findHits?.has(c.id) ? "outline outline-2 outline-offset-1 outline-yellow-300" : ""} ${fastSet.has(c.id) ? "shadow-[inset_0_-3px_0_0_#f59e0b]" : ""} ${selIds.includes(c.id) ? (sel === c.id ? "border-white" : "border-white/70 border-dashed") : "border-transparent"} ${tr.kind === "audio" ? "bg-ok/60 text-black" : tr.kind === "text" ? "bg-violet-500/70 text-white" : "bg-accent/70 text-black"}`}
                        style={{ left: c.start * pps, width: Math.max(4, c.duration * pps),
                          ...(tr.kind === "video" && a && a.media_type !== "audio" && mtoken ? { backgroundImage: `linear-gradient(#0006,#0006),url(${BASE}/workspaces/${ws}/assets/${a.id}/thumb?t=${mtoken})`, backgroundSize: "auto, auto 100%", backgroundRepeat: "no-repeat, repeat-x" } : {}) }}>
                        {a && peaks[a.id] && (tr.kind === "audio" || a.media_type === "video") && <Wave peaks={peaks[a.id]} c={c} pps={pps} />}
                        {!!c.fade_in && <div className="pointer-events-none absolute left-0 top-0 h-full bg-gradient-to-r from-black/70 to-transparent" style={{ width: c.fade_in * pps }} />}
                        {!!c.fade_out && <div className="pointer-events-none absolute right-0 top-0 h-full bg-gradient-to-l from-black/70 to-transparent" style={{ width: c.fade_out * pps }} />}
                        {tr.kind !== "audio" && (["in", "out"] as const).map(edge => { const d = edge === "in" ? c.fade_in ?? 0 : c.fade_out ?? 0; if (!d && sel !== c.id) return null;
                          const st = edge === "in" ? c.in_style ?? "fade" : c.out_style ?? "fade", name = T.STYLE_NAMES[st];
                          return <button key={edge} data-testid={`transition-${edge}`} aria-label={d ? `Transition ${edge}: ${name}, ${d.toFixed(1)} s` : `Add a transition ${edge}`}
                            title={d ? `${edge === "in" ? "Comes in" : "Goes out"}: ${name} (${d.toFixed(1)} s). Click to change.` : `Add a transition ${edge === "in" ? "at the start" : "at the end"}`}
                            className={`absolute bottom-0.5 z-10 rounded px-1 text-[10px] leading-4 ${d ? "bg-black/70 text-white" : "border border-dashed border-white/70 bg-black/40 text-white"} hover:bg-accent hover:text-black ${edge === "in" ? "left-2" : "right-2"}`}
                            onMouseDown={e => e.stopPropagation()} onClick={() => showTransitions(c.id)}>{d ? TRANSITION_ICONS[st] : "+"}</button>; })}
                        {c.text?.spin?.map((k, i) => <div key={"s" + i} data-testid="spin-key" title={`Angle ${k.angle}° at ${k.t.toFixed(2)} s`} className="pointer-events-none absolute top-0 z-10 text-[9px] leading-3 text-amber-300" style={{ left: k.t * pps - 3 }}>◆</div>)}
                        <div className="absolute left-0 top-0 h-full w-1.5 cursor-ew-resize bg-black/40" onMouseDown={e => !tr.locked && onClipDown(e, c, "left")} />
                        <div className="relative truncate px-2 py-0.5 font-medium drop-shadow">{c.text ? `T  ${c.text.content}` : a?.filename ?? c.asset_id}{c.speed !== 1 ? ` · ${c.speed}×` : ""}{c.fx ? " · FX" : ""}{c.reverse ? " · ⇄" : ""}{c.freeze ? " · ❄" : ""}</div>
                        {!c.text && (() => { const w = Math.max(4, c.duration * pps), pts = T.volEnvelopePoints(c.vol_keys, c.duration, w, 40); if (!pts) return null;
                          const live = sel === c.id && !tr.locked;
                          return <svg data-testid="vol-envelope" className="pointer-events-none absolute left-0 top-1 h-[calc(100%-8px)] w-full" viewBox={`0 0 ${w} 40`} preserveAspectRatio="none" aria-hidden>
                            <polyline points={pts} fill="none" stroke="#fde047" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
                            {(c.vol_keys ?? []).map((k, ki) => { const cx = (Math.min(k.t, c.duration) / c.duration) * w, cy = (1 - T.gainHeight(k.gain)) * 40;
                              return <g key={ki}>
                                {live && volPick.includes(ki) && <circle data-volpicked={ki} cx={cx} cy={cy} r={5} fill="none" stroke="#fb923c" strokeWidth={2} vectorEffect="non-scaling-stroke" />}
                                <circle cx={cx} cy={cy} r={2.5} fill={live && volPick.includes(ki) ? "#fb923c" : "#fde047"} stroke="#000" strokeWidth={0.75} vectorEffect="non-scaling-stroke" />
                                {live && <circle data-volpt={ki} cx={cx} cy={cy} r={7} fill="transparent" className="pointer-events-auto cursor-move" onMouseDown={e => onVolDown(e, c, ki)} onDoubleClick={e => { e.stopPropagation(); commit(T.deleteVolKey(h.present, c.id, ki)); }}><title>{`${T.gainLabel(k.gain)} at ${k.t.toFixed(2)}s · drag to move, Shift+click to tick, double-click to remove`}</title></circle>}
                              </g>; })}
                          </svg>; })()}
                        {volTip?.id === c.id && <div className="pointer-events-none absolute z-10 rounded bg-black/85 px-1 text-[10px] text-yellow-200" data-testid="vol-tip" style={{ left: Math.min(volTip.x + 6, c.duration * pps - 70), top: 2 }}>{volTip.text}</div>}
                        {c.keys?.map((k, ki) => <div key={ki} title={`Keyframe @ ${k.t.toFixed(2)}s`} className="pointer-events-none absolute bottom-0.5 h-2 w-2 rotate-45 bg-yellow-300 ring-1 ring-black" style={{ left: Math.max(0, k.t * pps - 4) }} />)}
                        <div className="absolute right-0 top-0 h-full w-1.5 cursor-ew-resize bg-black/40" onMouseDown={e => !tr.locked && onClipDown(e, c, "right")} />
                      </div>);
                  })}
                </div>
              </div>))}
            <div className="pointer-events-none absolute top-0 z-30 h-full w-px bg-white" style={{ left: LABEL_W + t * pps }}><div className="-ml-1 h-2 w-2 bg-white" /></div>
          </div>
        </div>
      </div>
    </div>
  );
}

function Player({ tl, t, playing, rate, url, assets, ready }: { tl: T.Timeline; t: number; playing: boolean; rate: number; url: (id: string) => string; assets: Map<string, Asset>; ready: boolean }) {
  // Every audio track plays at once, as in the export; a ducked clip dips while anything else is audible.
  const hasAudio = (id: string) => { const a = assets.get(id); return a?.media_type === "video" && a.meta?.has_audio !== false; };
  const mix = T.previewAudio(tl, t, hasAudio);
  // Draw the layers that can be seen: from the top down to the first clip that covers the frame (up to 4), as in the export.
  const stack = T.previewLayers(tl, t);
  return (
    <div className="h-full w-full">
      {stack.map(c => <Layer key={c.id} clip={c} asset={assets.get(c.asset_id)} tl={tl} t={t} playing={playing} rate={rate} url={url} ready={ready} />)}
      {mix.map(m => <AudioTrack key={m.trackId} trackId={m.trackId} clip={m.clip} gain={m.ducked ? T.previewDuckGain(m.clip.duck_depth) : 1} t={t} playing={playing} rate={rate} src={ready ? url(m.clip.asset_id) : ""} />)}
    </div>
  );
}

/** One audio track in the preview mix: its own element, kept while the track plays, so tracks don't cut each other off. */
function AudioTrack({ trackId, clip, gain, t, playing, rate, src }: { trackId: string; clip: T.Clip; gain: number; t: number; playing: boolean; rate: number; src: string }) {
  const ref = useRef<HTMLAudioElement>(null);
  useSync(ref, clip, t, playing, src, rate, gain);
  useAudioGraph(ref, !!clip.enhance && !clip.muted, !clip.muted && T.peakVolume(clip) * gain > 1, playing);
  return <audio ref={ref} crossOrigin="anonymous" data-testid="preview-audio" data-track={trackId} data-clip={clip.id} data-gain={gain} />;
}

function Layer({ clip, asset, tl, t, playing, rate, url, ready }: { clip: T.Clip; asset?: Asset; tl: T.Timeline; t: number; playing: boolean; rate: number; url: (id: string) => string; ready: boolean }) {
  const vRef = useRef<HTMLVideoElement>(null);
  const isVideo = asset?.media_type === "video";
  const fx = { ...T.DEFAULT_FX, ...clip.fx };
  const blurBg = fx.fit === "blur";                           // whole picture over a blurred, enlarged copy of itself
  const keyed = !!fx.key_color;                               // green screen: drawn through a keyed canvas (KeyCanvas)
  const imgRef = useRef<HTMLImageElement>(null);
  const bgRef = useRef<HTMLVideoElement>(null);
  useSync(vRef, isVideo ? clip : null, t, playing, ready ? url(clip.asset_id) : "", rate);
  useAudioGraph(vRef, isVideo && !!clip.enhance && !clip.muted, isVideo && !clip.muted && T.peakVolume(clip) > 1, playing);
  useSync(bgRef, isVideo && blurBg ? clip : null, t, playing, ready ? url(clip.asset_id) : "", rate);
  useEffect(() => { const m = bgRef.current; if (m) { m.muted = true; m.volume = 0; } }); // the backdrop copy must never add sound (runs after useSync's own setup, every render)
  const ps = T.previewStyle(clip, t - clip.start, tl.height), wipe = T.clipWipe(clip, t);
  // the export blurs by about bg_blur px of the canvas; the preview shows it at roughly its own scale (40 → the old 28px)
  const bgStyle = { objectFit: "cover", filter: `blur(${(fx.bg_blur ?? 40) * 0.7}px)${fx.bg_dim ? ` brightness(${1 - fx.bg_dim})` : ""}`, transform: "scale(1.15)" } as const;
  const focus = T.coverFocus(fx, t - clip.start, clip.duration);   // a panning fill moves across the clip
  const fit = { objectFit: fx.fit === "cover" ? "cover" : "contain", objectPosition: `${focus.x * 100}% ${focus.y * 100}%` } as const;
  return (
    <div className="absolute inset-0" style={(m => ({ opacity: m.opacity * ps.opacity, transform: m.dx || m.dy || m.scale !== 1 ? `translate(${m.dx * 100}%, ${m.dy * 100}%) scale(${m.scale})` : undefined }))(T.clipMotion(clip, t))}>
      <div className="absolute inset-0" style={T.maskCss(wipe?.show)}><div className="h-full w-full" style={{ transform: ps.transform, filter: ps.filter, clipPath: ps.clipPath }}>
        {blurBg && asset?.media_type === "image" && ready && /* eslint-disable-next-line @next/next/no-img-element */ <img src={url(clip.asset_id)} alt="" className="absolute inset-0 h-full w-full" style={bgStyle} data-testid="blur-bg" />}
        {blurBg && isVideo && <video ref={bgRef} muted playsInline className="absolute inset-0 h-full w-full" style={bgStyle} data-testid="blur-bg" />}
        {blurBg && fx.bg_tint && (fx.bg_tint_amount ?? 0.3) > 0 && <div aria-hidden className="absolute inset-0" style={{ background: fx.bg_tint, opacity: fx.bg_tint_amount ?? 0.3 }} data-testid="blur-tint" />}
        {asset?.media_type === "image" && ready && /* eslint-disable-next-line @next/next/no-img-element */ <img ref={imgRef} src={url(clip.asset_id)} alt="" crossOrigin={keyed ? "anonymous" : undefined} className={`relative h-full w-full ${keyed ? "opacity-0" : ""}`} style={fit} />}
        <video ref={vRef} playsInline crossOrigin="anonymous" className={`relative h-full w-full ${isVideo ? "" : "hidden"} ${keyed ? "opacity-0" : ""}`} style={fit} />
        {keyed && (isVideo || asset?.media_type === "image") && <KeyCanvas source={isVideo ? vRef : imgRef} color={fx.key_color} similarity={fx.key_similarity} blend={fx.key_blend} despill={fx.key_despill ?? 0} playing={playing} t={t} style={fit} />}
      </div></div>
      {wipe?.band && <div aria-hidden data-testid="wipe-band" className="absolute inset-0" style={{ background: wipe.color, ...T.maskCss(wipe.band) }} />}
    </div>
  );
}

/** Draws a video or image with its key colour removed (the same maths as the export's chromakey filter), each frame
 * while playing and whenever the playhead or the key settings change. Works at up to 640 px wide to stay fast; the
 * picture is scaled to fit like the clip itself. */
function KeyCanvas({ source, color, similarity, blend, despill, playing, t, style }: { source: React.RefObject<HTMLVideoElement | HTMLImageElement | null>; color: string; similarity: number; blend: number; despill: number; playing: boolean; t: number; style: React.CSSProperties }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  const draw = useCallback(() => {
    const cv = ref.current, src = source.current;
    if (!cv || !src) return;
    const w0 = src instanceof HTMLVideoElement ? src.videoWidth : src.naturalWidth, h0 = src instanceof HTMLVideoElement ? src.videoHeight : src.naturalHeight;
    if (!w0 || !h0) return;
    const k = Math.min(1, 640 / w0), w = Math.max(1, Math.round(w0 * k)), h = Math.max(1, Math.round(h0 * k));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    const ctx = cv.getContext("2d", { willReadFrequently: true }); if (!ctx) return;
    ctx.clearRect(0, 0, w, h); ctx.drawImage(src, 0, 0, w, h);
    try { const img = ctx.getImageData(0, 0, w, h); applyKey(img.data, color, similarity, blend, despill); ctx.putImageData(img, 0, 0); setFailed(false); }
    catch { setFailed(true); }   // the media server didn't allow reading the pixels: show the clip unkeyed
  }, [source, color, similarity, blend, despill]);
  useEffect(() => {   // every frame while playing; otherwise when the picture changes
    const src = source.current;
    if (playing) { let id = 0; const loop = () => { draw(); id = requestAnimationFrame(loop); }; id = requestAnimationFrame(loop); return () => cancelAnimationFrame(id); }
    draw();
    const ev = src instanceof HTMLVideoElement ? ["seeked", "loadeddata"] : ["load"];
    ev.forEach(e => src?.addEventListener(e, draw)); return () => ev.forEach(e => src?.removeEventListener(e, draw));
  }, [playing, t, draw, source]);
  useEffect(() => { const s = source.current; if (s) s.style.opacity = failed ? "1" : ""; }, [failed, source]);
  return <canvas ref={ref} data-testid="key-canvas" data-failed={failed} className={`absolute inset-0 h-full w-full ${failed ? "hidden" : ""}`} style={style} />;
}

/** Enhance audio in the preview: element → highpass 80 Hz → gentle compressor → slow levelling gain (towards -16 dB) →
 * the clip's own volume (setPreviewVolume) → speakers. An element can be connected to Web Audio only once, so it stays connected; with enhance off its sound goes
 * straight through. Noise reduction is export-only. The element must be loaded with crossOrigin="anonymous", or the
 * browser would pass silence. The current levelling gain is shown on the element as data-enhance-gain. */
let previewAudioCtx: AudioContext | null = null;
const previewChains = new WeakMap<HTMLMediaElement, { src: MediaElementAudioSourceNode; hp: BiquadFilterNode; comp: DynamicsCompressorNode; level: GainNode; post: GainNode; meter: AnalyserNode; routed: boolean }>();
/** The clip's own volume (volume, fades, volume points, ducking). When the element goes through Web Audio it is applied by
 * a gain at the end of the chain: after the levelling (as the export applies `volume` after loudnorm), and able to go
 * above 100%. Otherwise it is the element's volume, which stops at 100%. */
function setPreviewVolume(m: HTMLMediaElement, v: number) {
  m.dataset.wantVolume = String(v);   // remembered, so routing that starts later picks up the full level
  const ch = previewChains.get(m);
  if (ch?.routed) { m.volume = 1; ch.post.gain.setTargetAtTime(Math.min(4, v), ch.post.context.currentTime, 0.02); m.dataset.postGain = v.toFixed(2); }
  else m.volume = Math.min(1, v);
}
/** Routes an element through Web Audio when its clip needs it: Enhance (highpass 80 Hz → gentle compressor → slow
 * levelling towards -16 dB → clip volume) or a volume above 100% (→ clip volume). An element can be connected to Web
 * Audio only once, so it stays connected afterwards; when no longer needed its sound goes straight through. Noise
 * reduction is export-only. The element must be loaded with crossOrigin="anonymous", or the browser would pass silence.
 * The levelling gain is shown on the element as data-enhance-gain. */
function useAudioGraph(ref: React.RefObject<HTMLMediaElement | null>, enhance: boolean, boost: boolean, playing: boolean) {
  useEffect(() => {
    const m = ref.current, routed = enhance || boost;
    if (!m || (!routed && !previewChains.has(m))) return;         // never needed: leave the element alone
    const ctx = previewAudioCtx ??= new AudioContext();
    let ch = previewChains.get(m);
    if (!ch) {
      const src = ctx.createMediaElementSource(m), hp = ctx.createBiquadFilter(), comp = ctx.createDynamicsCompressor(), level = ctx.createGain(), post = ctx.createGain(), meter = ctx.createAnalyser();
      hp.type = "highpass"; hp.frequency.value = ENHANCE_HIGHPASS_HZ;
      comp.threshold.value = -24; comp.knee.value = 12; comp.ratio.value = 3; comp.attack.value = 0.01; comp.release.value = 0.25;
      meter.fftSize = 2048;
      ch = { src, hp, comp, level, post, meter, routed: false }; previewChains.set(m, ch);
    }
    const { src, hp, comp, level, post, meter } = ch;
    if (routed !== ch.routed) {   // move the clip volume between the element and the end-of-chain gain
      const want = Number(m.dataset.wantVolume ?? m.volume);
      if (routed) { post.gain.value = Math.min(4, want); m.volume = 1; } else { m.volume = Math.min(1, want); post.gain.value = 1; }
      ch.routed = routed;
    }
    if (playing && ctx.state === "suspended") ctx.resume().catch(() => {});   // also when off: the element is still routed through the context
    src.disconnect(); hp.disconnect(); comp.disconnect(); level.disconnect(); post.disconnect();
    m.dataset.enhance = enhance ? "on" : "off"; m.dataset.boost = boost ? "on" : "off";
    if (!routed) { src.connect(ctx.destination); return; }
    post.connect(ctx.destination);
    if (!enhance) { src.connect(post); return; }
    src.connect(hp); hp.connect(comp); comp.connect(meter); comp.connect(level); level.connect(post);
    if (!playing) return;
    const buf = new Float32Array(meter.fftSize);
    const id = setInterval(() => {   // ten times a second: measure, then nudge the levelling gain
      meter.getFloatTimeDomainData(buf);
      const g = levelStep(level.gain.value, rmsDb(buf));
      level.gain.setTargetAtTime(g, ctx.currentTime, 0.05);
      m.dataset.enhanceGain = g.toFixed(2);
    }, 100);
    return () => clearInterval(id);
  }, [ref, enhance, boost, playing]);
}

function useSync(ref: React.RefObject<HTMLMediaElement | null>, clip: T.Clip | null, t: number, playing: boolean, src: string, rate = 1, gain = 1) {
  const clipId = clip?.id;
  useEffect(() => { // clip or source changed
    const m = ref.current; if (!m) return;
    if (!clip || !src) { m.pause(); return; }
    if (!m.src.endsWith(src.split("/workspaces/")[1] ?? "§")) m.src = src;
    const seek = () => { m.currentTime = srcTime(clip, t); if (playing && !clip.freeze && !clip.reverse) m.play().catch(() => {}); };
    if (m.readyState >= 1) seek(); else m.addEventListener("loadedmetadata", seek, { once: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clipId, src]);
  useEffect(() => { // play/pause + rate + volume
    const m = ref.current; if (!m || !clip) return;
    m.playbackRate = Math.min(16, Math.max(0.0625, clip.speed * rate)); setPreviewVolume(m, gain * clip.volume * T.fadeFactor(clip, t) * T.evalVol(clip.vol_keys, t - clip.start)); m.muted = clip.muted;
    if (playing && !clip.freeze && !clip.reverse) m.play().catch(() => {}); else m.pause();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, clip, ref, rate]);
  useEffect(() => { // fade and ducking gain follow the playhead
    const m = ref.current; if (m && clip) setPreviewVolume(m, gain * clip.volume * T.fadeFactor(clip, t) * T.evalVol(clip.vol_keys, t - clip.start));
  }, [t, clip, ref, gain]);
  useEffect(() => { // scrub while paused / drift correction while playing
    const m = ref.current; if (!m || !clip || m.readyState < 1) return;
    const want = srcTime(clip, t), stepped = clip.freeze || clip.reverse;  // these can't play natively: seek instead
    if (!playing || stepped ? Math.abs(m.currentTime - want) > 0.03 : Math.abs(m.currentTime - want) > 0.35) m.currentTime = want;
  }, [t, playing, clip, ref]);
}

function Wave({ peaks, c, pps }: { peaks: number[]; c: T.Clip; pps: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const w = Math.max(4, Math.min(4000, Math.round(c.duration * pps)));
  useEffect(() => {
    const cv = ref.current; if (!cv) return;
    const g = cv.getContext("2d")!; g.clearRect(0, 0, cv.width, cv.height);
    const per = 50, a = c.in_point * per, span = c.duration * c.speed * per;
    g.fillStyle = "rgba(0,0,0,0.55)";
    for (let x = 0; x < w; x++) {
      const i0 = Math.floor(a + (x / w) * span), i1 = Math.max(i0 + 1, Math.floor(a + ((x + 1) / w) * span));
      let m = 0; for (let i = i0; i < i1 && i < peaks.length; i++) m = Math.max(m, peaks[i]);
      const hgt = Math.max(1, (m / 255) * cv.height * Math.min(4, c.volume));
      g.fillRect(x, (cv.height - Math.min(hgt, cv.height)) / 2, 1, Math.min(hgt, cv.height));
    }
  }, [peaks, c.in_point, c.duration, c.speed, c.volume, w]);
  return <canvas ref={ref} width={w} height={40} data-testid="waveform" className="pointer-events-none absolute inset-x-0 bottom-0 h-3/5 w-full" />;
}

/** Source-media time shown at timeline time t (the preview mirror of the exporter's trim/reverse/freeze). */
/** Reads one frame of a clip (video at source time `at`, or the image) and returns its backdrop colour (edgeColour). */
async function detectKeyColour(clip: T.Clip, asset: Asset | undefined, src: string, at: number): Promise<string | null> {
  if (!asset) throw new Error("media not loaded");
  const done = (el: HTMLElement, ev: string) => new Promise<void>((ok, bad) => {
    const t = setTimeout(() => bad(new Error("timed out")), 15000);
    el.addEventListener(ev, () => { clearTimeout(t); ok(); }, { once: true }); el.addEventListener("error", () => { clearTimeout(t); bad(new Error("the media did not load")); }, { once: true });
  });
  let source: HTMLVideoElement | HTMLImageElement, w0: number, h0: number;
  if (asset.media_type === "image") {
    const img = new Image(); img.crossOrigin = "anonymous"; const ready = done(img, "load"); img.src = src; await ready;
    source = img; w0 = img.naturalWidth; h0 = img.naturalHeight;
  } else {
    const v = document.createElement("video"); v.crossOrigin = "anonymous"; v.muted = true; v.preload = "auto";
    const loaded = done(v, "loadeddata"); v.src = src; await loaded;
    const seeked = done(v, "seeked"); v.currentTime = Math.max(0, at); await seeked;
    source = v; w0 = v.videoWidth; h0 = v.videoHeight;
  }
  const k = Math.min(1, 320 / Math.max(1, w0)), w = Math.max(1, Math.round(w0 * k)), h = Math.max(1, Math.round(h0 * k));
  const cv = document.createElement("canvas"); cv.width = w; cv.height = h;
  const ctx = cv.getContext("2d", { willReadFrequently: true }); if (!ctx) throw new Error("no canvas");
  ctx.drawImage(source, 0, 0, w, h);
  if (source instanceof HTMLVideoElement) source.removeAttribute("src");
  return edgeColour(ctx.getImageData(0, 0, w, h).data, w, h);
}

function srcTime(c: T.Clip, t: number) {
  if (c.freeze) return c.in_point;
  const local = t - c.start;
  return c.reverse ? c.in_point + Math.max(0, c.duration - local) * c.speed : c.in_point + local * c.speed;
}

function ReverseToggle({ clip, onToggle }: { clip: T.Clip; onToggle: () => void }) {
  const tooLong = !clip.reverse && clip.duration * clip.speed > T.MAX_REVERSE_SECONDS;
  return (
    <label className={`flex items-center gap-2 ${tooLong ? "opacity-50" : ""}`} title={tooLong ? `Reverse is limited to ${T.MAX_REVERSE_SECONDS / 60} minutes of source: split the clip first` : "Play backwards (preview steps frame by frame)"}>
      <input type="checkbox" checked={!!clip.reverse} disabled={tooLong} onChange={onToggle} />Reverse{tooLong ? ` (max ${T.MAX_REVERSE_SECONDS / 60} min)` : ""}
    </label>
  );
}

function FxPanel(p: { clip: T.Clip; playheadLocal: number; btn: string; onFx: (x: Partial<T.Fx>) => void; onCrop: (i: { left: number; top: number; right: number; bottom: number }) => void;
  onKey: () => void; onKeyEdit: (i: number, k: Partial<T.Keyframe>) => void; onKeyDel: (i: number) => void; onPreset: (x: T.Preset) => void; onFreeze: () => void;
  onDetect: () => Promise<string | null> }) {
  const fx = { ...T.DEFAULT_FX, ...p.clip.fx }, ins = T.cropInsets(p.clip.fx);
  const [detect, setDetect] = useState<{ busy: boolean; msg: string }>({ busy: false, msg: "" });
  async function runDetect() {
    setDetect({ busy: true, msg: "" });
    try { const c = await p.onDetect(); if (c) { p.onFx({ key_color: c }); setDetect({ busy: false, msg: `Found ${c} around the edges of the frame at the playhead.` }); } else setDetect({ busy: false, msg: "No single backdrop colour around the edges of this frame. Pick the colour by hand." }); }
    catch (e) { setDetect({ busy: false, msg: `Couldn't read the frame: ${(e as Error).message}` }); }
  }
  const slider = (label: string, v: number, min: number, max: number, step: number, on: (n: number) => void, fmtv = (n: number) => n.toFixed(2)) => (
    <label className="block">{label} <span className="text-mute">{fmtv(v)}</span>
      <input aria-label={label} type="range" min={min} max={max} step={step} value={v} className="w-full" onChange={e => on(+e.target.value)} /></label>);
  const num = "w-14 rounded border border-line bg-raised p-0.5";
  const inside = p.playheadLocal >= 0 && p.playheadLocal <= p.clip.duration;
  return (
    <div className="space-y-2 border-t border-line pt-3">
      <div className="uppercase tracking-wide text-mute">Effects</div>
      {slider("Brightness", fx.brightness, -1, 1, 0.05, n => p.onFx({ brightness: n }))}
      {slider("Contrast", fx.contrast, 0, 3, 0.05, n => p.onFx({ contrast: n }))}
      {slider("Saturation", fx.saturation, 0, 3, 0.05, n => p.onFx({ saturation: n }))}
      {slider("Blur", fx.blur, 0, 30, 0.5, n => p.onFx({ blur: n }), n => n.toFixed(1))}
      <div className="flex items-center gap-2">
        <select aria-label="Rotate" className="rounded border border-line bg-raised p-1" value={fx.rotate} onChange={e => p.onFx({ rotate: +e.target.value as T.Fx["rotate"] })}>
          {[0, 90, 180, 270].map(r => <option key={r} value={r}>{r}°</option>)}</select>
        <label className="flex items-center gap-1"><input type="checkbox" checked={fx.flip_h} onChange={e => p.onFx({ flip_h: e.target.checked })} />Flip H</label>
        <label className="flex items-center gap-1"><input type="checkbox" checked={fx.flip_v} onChange={e => p.onFx({ flip_v: e.target.checked })} />Flip V</label>
      </div>
      <div className="text-mute">Crop (inset from each edge)</div>
      <div className="grid grid-cols-2 gap-x-2">
        {(["left", "top", "right", "bottom"] as const).map(side => (
          <label key={side} className="block capitalize">{side}
            <input aria-label={`Crop ${side}`} type="range" min={0} max={0.8} step={0.01} value={ins[side]} className="w-full" onChange={e => p.onCrop({ ...ins, [side]: +e.target.value })} /></label>))}
      </div>
      <div className="text-mute">Picture fit</div>
      <div className="flex items-center gap-2">
        <select aria-label="Picture fit" className="rounded border border-line bg-raised p-1" value={fx.fit} onChange={e => p.onFx({ fit: e.target.value as T.Fx["fit"] })}>
          <option value="contain">Fit whole picture (bars if the shape differs)</option><option value="cover">Fill frame (crop the overflow)</option><option value="blur">Whole picture over a blurred copy</option></select>
      </div>
      {fx.fit === "cover" && <>
        {slider("Focus left ↔ right", fx.focus_x, 0, 1, 0.01, n => p.onFx({ focus_x: n }))}
        {slider("Focus top ↔ bottom", fx.focus_y, 0, 1, 0.01, n => p.onFx({ focus_y: n }))}
        <label className="flex items-center gap-2"><input type="checkbox" aria-label="Pan to another focus by the end" checked={fx.focus_x_end != null || fx.focus_y_end != null}
          onChange={e => p.onFx(e.target.checked ? { focus_x_end: fx.focus_x, focus_y_end: fx.focus_y } : { focus_x_end: null, focus_y_end: null })} /> Pan to another focus by the end</label>
        {(fx.focus_x_end != null || fx.focus_y_end != null) && <>
          {slider("End focus left ↔ right", fx.focus_x_end ?? fx.focus_x, 0, 1, 0.01, n => p.onFx({ focus_x_end: n }))}
          {slider("End focus top ↔ bottom", fx.focus_y_end ?? fx.focus_y, 0, 1, 0.01, n => p.onFx({ focus_y_end: n }))}
          <label className="flex items-center gap-2"><input type="checkbox" aria-label="Smooth start and stop of the pan" checked={!!fx.focus_ease} onChange={e => p.onFx({ focus_ease: e.target.checked })} /> Smooth start and stop</label>
        </>}
        <div className="text-mute">Choose which part of the picture stays in view, and if you like a second part to move to at a steady speed by the clip's end. Only has an effect when the clip's shape differs from the canvas.</div>
      </>}
      {fx.fit === "blur" && <>
        {slider("Backdrop blur", fx.bg_blur ?? 40, 0, 100, 1, n => p.onFx({ bg_blur: n }), n => String(Math.round(n)))}
        {slider("Backdrop darkness", fx.bg_dim ?? 0, 0, 0.9, 0.05, n => p.onFx({ bg_dim: n }), n => `${Math.round(n * 100)}%`)}
        <label className="flex items-center gap-2">Backdrop tint <input aria-label="Backdrop tint colour" type="color" className="h-6 w-8 cursor-pointer rounded border border-line bg-raised" value={fx.bg_tint || "#000000"} onChange={e => p.onFx({ bg_tint: e.target.value })} />
          {fx.bg_tint ? <button type="button" className="text-xs underline" onClick={() => p.onFx({ bg_tint: "" })}>no tint</button> : <span className="text-mute">none</span>}</label>
        {fx.bg_tint && slider("Tint strength", fx.bg_tint_amount ?? 0.3, 0.05, 1, 0.05, n => p.onFx({ bg_tint_amount: n }), n => `${Math.round(n * 100)}%`)}
        <div className="text-mute">How blurred the copy behind the picture is (0 sharp, 40 the usual look), how much darker, and an optional colour over it, so the picture stands out. The preview shows it approximately; use Thumbnail to see the exact result.</div>
      </>}
      <div className="text-mute">Green screen (chroma key)</div>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-1"><input type="checkbox" aria-label="Remove a colour" checked={!!fx.key_color} onChange={e => p.onFx({ key_color: e.target.checked ? "#00ff00" : "" })} />Remove colour</label>
        {fx.key_color && <input type="color" aria-label="Key colour" value={fx.key_color} onChange={e => p.onFx({ key_color: e.target.value })} className="h-6 w-8 cursor-pointer border border-line bg-raised" />}
        {fx.key_color && <button className={p.btn} onClick={() => p.onFx({ key_color: "#00ff00" })}>Green</button>}
        {fx.key_color && <button className={p.btn} onClick={() => p.onFx({ key_color: "#0000ff" })}>Blue</button>}
        {fx.key_color && <button className={p.btn} onClick={runDetect} disabled={detect.busy} title="Find the backdrop colour around the edges of this clip's frame at the playhead">{detect.busy ? "Detecting…" : "Detect"}</button>}
      </div>
      {fx.key_color && detect.msg && <div className="text-mute" role="status" data-testid="detect-msg">{detect.msg}</div>}
      {fx.key_color && <>
        {slider("Key strength", fx.key_similarity, 0.01, 0.6, 0.01, n => p.onFx({ key_similarity: n }))}
        {slider("Edge softness", fx.key_blend, 0, 0.5, 0.01, n => p.onFx({ key_blend: n }))}
        {slider("Remove colour cast", fx.key_despill ?? 0, 0, 1, 0.05, n => p.onFx({ key_despill: n }))}
        <div className="text-mute">Colour cast: the screen reflects onto hair, skin and edges; this pulls that tint back out of what is kept.</div>
        <div className="text-mute">The preview shows the key closely; edges can differ slightly in export (use Thumbnail for the exact result). Put this clip on a track above the background.</div>
      </>}
      <button className={p.btn + " w-full"} onClick={p.onFreeze} disabled={!inside} title="Splits here and holds this frame for 2 seconds">Freeze frame at playhead</button>
      <div className="uppercase tracking-wide text-mute pt-2">Animation</div>
      <div className="flex flex-wrap gap-1">
        {([["zoom-in", "Zoom in"], ["zoom-out", "Zoom out"], ["slide-in-left", "Slide in"], ["clear", "Clear"]] as const).map(([k, l]) => <button key={k} className={p.btn} onClick={() => p.onPreset(k)}>{l}</button>)}
      </div>
      <button className={p.btn + " w-full"} onClick={p.onKey} disabled={!inside} title="Records the current look at the playhead">+ Keyframe at playhead</button>
      {p.clip.keys?.map((k, i) => (
        <div key={i} className="rounded border border-line bg-raised p-1.5" data-testid="keyframe">
          <div className="mb-1 flex items-center justify-between"><span>◆ {k.t.toFixed(2)}s</span>
            {i < (p.clip.keys?.length ?? 0) - 1 && <label className="flex items-center gap-1 text-mute" title="How it moves on to the next keyframe">Move
              <select aria-label={`How keyframe ${i + 1} moves to the next`} className="rounded border border-line bg-raised p-0.5 text-[11px]" value={T.shapeOf(k)} onChange={e => p.onKeyEdit(i, T.curveFields(e.target.value))}>
                {T.CURVE_CHOICES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>}
            <button aria-label={`Delete keyframe ${i + 1}`} className="text-accent" onClick={() => p.onKeyDel(i)}>✕</button></div>
          <div className="grid grid-cols-2 gap-1">
            {(["opacity", "scale", "x", "y"] as const).map(f => (
              <label key={f} className="flex items-center justify-between gap-1">{f}
                <input aria-label={`Keyframe ${i + 1} ${f}`} type="number" step={0.05} className={num} value={Number(k[f].toFixed(3))} onChange={e => p.onKeyEdit(i, { [f]: +e.target.value })} /></label>))}
          </div>
        </div>))}
    </div>
  );
}

const TRANSITION_ICONS: Record<T.InStyle, string> = { fade: "◐", "slide-left": "←", "slide-right": "→", "slide-up": "↑", "slide-down": "↓", zoom: "⤢",
  "wipe-left": "⇤", "wipe-right": "⇥", "wipe-up": "⤒", "wipe-down": "⤓", circle: "◯", "color-left": "▌", "color-right": "▐", "color-up": "▀", "color-down": "▄",
  typewriter: "⌨", words: "¶", lines: "☰", rise: "⇡", burst: "✺", letters: "ᵃ", stomp: "⬇", bounce: "⤵", tumble: "↻", flicker: "✷", blur: "◌" };
const LONG_IN = ["typewriter", "words", "lines", "rise", "burst", "letters"], ONE_SECOND = ["bounce", "flicker", "tumble", "blur"];

type Turn = { local: number; setAngle: (a: number) => void; addKey: () => void; setText: (p: Partial<T.TextSpec>) => void };

/** The clip panel's Transitions section, for video clips and titles: how it comes in and goes out, and for how long;
 * for titles also motion while it shows and turning (angle and angle keyframes). */
function Transitions({ clip, title, set, crossfade, boxRef, turn }: { clip: T.Clip; title: boolean; set: (p: Partial<T.Clip>) => void; crossfade?: () => void; boxRef: React.RefObject<HTMLDivElement | null>; turn?: Turn }) {
  const spoken = T.isSpokenCaption(clip), only = (all: Partial<Record<T.InStyle, string>>, ok: T.InStyle[]) =>
    spoken ? Object.fromEntries(Object.entries(all).filter(([k]) => ok.includes(k as T.InStyle))) as Partial<Record<T.InStyle, string>> : all;
  const sides = [["in", "fade_in", "in_style", title ? only(T.TITLE_IN_STYLES, T.CAPTION_IN) : T.OUT_STYLES, "Comes in"],
    ["out", "fade_out", "out_style", title ? only(T.TITLE_OUT_STYLES, T.CAPTION_OUT) : T.OUT_STYLES, "Goes out"]] as const;
  const banded = [clip.fade_in ? clip.in_style : "", clip.fade_out ? clip.out_style : ""].some(s => s?.startsWith("color-"));
  return (
    <div ref={boxRef} className="scroll-mt-2 space-y-2 rounded border border-accent/50 bg-accent/5 p-2" data-testid="transitions">
      <div className="text-[11px] font-semibold uppercase tracking-wide text-accent">Transitions{title ? " and animation" : ""}</div>
      {sides.map(([k, durKey, styleKey, styles, label]) => {
        const dur = clip[durKey] ?? 0;
        return <div key={k} className="space-y-1">
          <label className="flex items-center gap-2"><span className="w-16 shrink-0">{label}</span>
            <select aria-label={`${title ? "Title" : "Clip"} ${label.toLowerCase()}`} className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={dur > 0 ? ((spoken ? T.asCaption(clip) : clip)[styleKey] ?? "fade") : "none"}
              onChange={e => set(e.target.value === "none" ? { [durKey]: 0 } :
                { [styleKey]: e.target.value, [durKey]: dur > 0 ? dur : Math.min(k === "in" && LONG_IN.includes(e.target.value) ? 1.5 : !title || ONE_SECOND.includes(e.target.value) ? 1 : 0.6, clip.duration / 2) })}>
              <option value="none">None (cut)</option>{Object.entries(styles).map(([v, l]) => <option key={v} value={v}>{TRANSITION_ICONS[v as T.InStyle]} {l}</option>)}</select></label>
          {dur > 0 && <label className="flex items-center gap-2 text-[11px] text-mute"><span className="w-16 shrink-0 text-right">{dur.toFixed(1)} s</span>
            <input aria-label={`${title ? "Title" : "Clip"} ${label.toLowerCase()} time`} type="range" min={0.1} max={Math.max(0.1, clip.duration)} step={0.1} value={dur} className="min-w-0 flex-1" onChange={e => set({ [durKey]: +e.target.value })} /></label>}
        </div>; })}
      {banded && <label className="flex items-center gap-2"><span className="w-16 shrink-0">Wipe colour</span>
        <input type="color" aria-label="Wipe colour" value={clip.wipe_color ?? "#ffffff"} onChange={e => set({ wipe_color: e.target.value })} /></label>}
      {crossfade && <button className="w-full rounded border border-line px-2 py-1 text-xs hover:border-accent" title="Overlap the previous clip by 1 s and fade this one in" onClick={crossfade}>Crossfade with previous clip</button>}
      {title && turn && clip.text && <TitleTurn tx={clip.text} dur={clip.duration} turn={turn} />}
      {title && spoken && <p className="text-[11px] text-mute">Captions that highlight the spoken word come in and go out with the styles above (any other fades). They turn, but don't sway or tumble.</p>}
    </div>
  );
}

/** A title's motion while it shows, and its angle: a slider (or the round handle on the preview), and angle keyframes. */
function TitleTurn({ tx, dur, turn }: { tx: T.TextSpec; dur: number; turn: Turn }) {
  const local = Math.max(0, Math.min(dur, turn.local)), angle = T.spinAt(tx, local), keyed = !!tx.spin?.length;
  const lim = keyed ? 3600 : 180, btn = "rounded border border-line px-2 py-0.5 text-xs hover:border-accent";
  return (
    <div className="space-y-1.5 border-t border-line pt-2" data-testid="title-turn">
      <label className="flex items-center gap-2"><span className="w-16 shrink-0">While showing</span>
        <select aria-label="Title while showing" className="min-w-0 flex-1 rounded border border-line bg-raised p-1" value={tx.loop ?? "none"} onChange={e => turn.setText({ loop: e.target.value as T.TextSpec["loop"] })}>
          {Object.entries(T.LOOPS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      <label className="flex items-center gap-2"><span className="w-16 shrink-0">Angle</span>
        <input aria-label="Title angle" type="range" min={-180} max={180} step={1} value={Math.max(-180, Math.min(180, angle))} className="min-w-0 flex-1" onChange={e => turn.setAngle(+e.target.value)} />
        <input aria-label="Title angle in degrees" type="number" min={-lim} max={lim} step={1} value={Math.round(angle * 10) / 10} className="w-16 rounded border border-line bg-raised p-0.5" onChange={e => Number.isFinite(+e.target.value) && turn.setAngle(Math.max(-lim, Math.min(lim, +e.target.value)))} />°</label>
      <div className="flex gap-1">
        <button className={btn} title="Add an angle keyframe at the playhead: the title turns between keyframes" onClick={turn.addKey}>◆ Angle keyframe here</button>
        <button className={btn} onClick={() => turn.setText({ rotate: 0, spin: [] })}>Reset</button></div>
      {keyed && <ul className="space-y-0.5" data-testid="spin-keys">{tx.spin!.map((k, i) =>
        <li key={i} className="flex items-center gap-1 text-[11px]"><span className="w-14 text-mute">◆ {k.t.toFixed(2)} s</span>
          <input aria-label={`Angle at ${k.t.toFixed(2)} s`} type="number" min={-3600} max={3600} value={k.angle} className="w-16 rounded border border-line bg-raised p-0.5"
            onChange={e => Number.isFinite(+e.target.value) && turn.setText({ spin: tx.spin!.map((x, j) => j === i ? { ...x, angle: Math.max(-3600, Math.min(3600, +e.target.value)) } : x) })} />°
          <select aria-label={`How the turn from ${k.t.toFixed(2)} s moves on`} title="How it turns on to the next keyframe" className="rounded border border-line bg-raised p-0.5" value={T.shapeOf(k)}
            onChange={e => turn.setText({ spin: tx.spin!.map((x, j) => j === i ? { ...x, ...T.curveFields(e.target.value) } : x) })}>
            {T.CURVE_CHOICES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <button aria-label={`Remove the angle keyframe at ${k.t.toFixed(2)} s`} className="ml-auto px-1 hover:text-accent" onClick={() => turn.setText({ spin: tx.spin!.filter((_, j) => j !== i) })}>×</button></li>)}</ul>}
      <p className="text-[11px] text-mute">Or drag the round handle above the title in the preview (Shift: 15° steps). With keyframes, the angle you set is the one at the playhead. Over 360° spins round more than once.</p>
    </div>
  );
}
