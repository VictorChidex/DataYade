"use client";
import { qrOk } from "@/lib/qr";
import LayoutDesigner from "./LayoutDesigner";
import { autoMoveIn, clockText, rundownClock } from "@/lib/rundown";
import { serverNow, syncServerTime } from "@/lib/servertime";
import { checkSteps, EXAMPLES, runCommands } from "@/lib/commands";
import { Room, RoomEvent } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import SceneStage, { partsFromRoom } from "@/components/SceneStage";
import { api, Asset, BASE } from "@/lib/api";
import { START, step, type Director } from "@/lib/director";
import { clipAt, DEFAULT_STAGE, H, Layout, moved, onStage, parseStage, sceneForKey, sceneThumb, StageState, W } from "@/lib/stage";

type Scene = { id: string; name: string; state: StageState };
const LAYOUTS: [Layout, string][] = [["grid", "Grid"], ["speaker", "Speaker"], ["side", "Side by side"], ["solo", "Solo"], ["screen", "Screen"]];
const LOGO_MIMES = ["image/png", "image/jpeg", "image/webp"];

/** A small drawing of a saved scene: its background, the people as the layout places them (the people on stage now,
 * or three stand-ins when there are fewer than two), and its logo, lower third and banner. */
function SceneThumb({ state, people }: { state: StageState; people: { identity: string; hasScreen: boolean }[] }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width={64} height={36} className="shrink-0 rounded-sm border border-line" aria-hidden data-testid="scene-thumb" data-layout={state.layout}>
      <rect width={W} height={H} fill={state.background} />
      {sceneThumb(state, people).map((r, i) => <rect key={i} x={r.x} y={r.y} width={r.w} height={r.h} fill={r.fill} rx={r.kind === "camera" || r.kind === "screen" ? 12 : 0}
        opacity={r.kind === "lower_third" ? 0.9 : 1} data-kind={r.kind} />)}
    </svg>);
}

const count = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export default function ScenesPanel({ ws, studio, room, tick, call = api }: { ws: string; studio: string; room: Room | null; tick: number; call?: <T>(path: string, init?: RequestInit) => Promise<T> }) {
  const [state, setState] = useState<StageState>(DEFAULT_STAGE);
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [images, setImages] = useState<Asset[]>([]);
  const [clips, setClips] = useState<Asset[]>([]);           // video/audio that can play on the stream
  const [bookends, setBookends] = useState<{ intro: { id: string; filename: string } | null; outro: { id: string; filename: string } | null }>({ intro: null, outro: null });
  const [clipPick, setClipPick] = useState("");
  const [name, setName] = useState("");
  const [kits, setKits] = useState<{ id: string; name: string }[]>([]);
  type Tpl = { id: string; name: string; scenes: string[]; steps: number; custom_boxes: number };
  const [tpls, setTpls] = useState<Tpl[]>([]);
  const [tplName, setTplName] = useState("");
  const [kitName, setKitName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);   // scene being renamed
  const [err, setErr] = useState(""); const [saving, setSaving] = useState(false);
  const base = `/workspaces/${ws}/studios/${studio}`;
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const queue = useRef<{ next: StageState | null; busy: boolean }>({ next: null, busy: false });

  useEffect(() => {
    (async () => {
      try {
        const r = await call<{ state: StageState; scenes: Scene[] }>(`${base}/stage/sync`, { method: "POST" }); // also pushes the saved look into the room
        setState(r.state); setScenes(r.scenes);
        call<{ id: string; name: string }[]>(`${base}/brand-kits`).then(setKits).catch(() => {});
        if (call === api) call<Tpl[]>(`${base}/templates`).then(setTpls).catch(() => {});
        if (call === api) {
          const all = await call<Asset[]>(`/workspaces/${ws}/assets`);
          setImages(all.filter(a => a.media_type === "image" && LOGO_MIMES.includes((a as Asset & { mime?: string }).mime ?? "image/png")));
          setClips(all.filter(a => (a.media_type === "video" || a.media_type === "audio") && (a.meta?.duration ?? 0) > 0 && (a.meta?.duration ?? 0) <= 600));
          call<typeof bookends>(`/workspaces/${ws}/bookends`).then(setBookends).catch(() => {});
        }
      } catch (e) { setErr((e as Error).message); }
    })();
    return () => { if (timer.current) clearTimeout(timer.current); if (hideTimer.current) clearTimeout(hideTimer.current); };
  }, [base, ws, call]);

  // Latest-wins sender: rapid edits collapse into one request, and requests never overlap/reorder.
  const flush = useCallback(async () => {
    const q = queue.current; if (q.busy) return; q.busy = true; setSaving(true);
    try {
      while (q.next) {
        const body = q.next; q.next = null;
        try { const r = await call<{ state: StageState }>(`${base}/stage`, { method: "PUT", body: JSON.stringify(body) }); if (!q.next) setState(r.state); setErr(""); }
        catch (e) { setErr((e as Error).message); }
      }
    } finally { q.busy = false; setSaving(false); }
  }, [base, call]);
  const change = useCallback((patch: Partial<StageState> | ((s: StageState) => StageState), immediate = false) => {
    setState(prev => {
      const next = typeof patch === "function" ? patch(prev) : { ...prev, ...patch };
      queue.current.next = next;
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(flush, immediate ? 0 : 250);
      return next;
    });
  }, [flush]);

  // follow stage changes made elsewhere (a co-host, the audience questions panel) unless an edit of ours is on its way
  useEffect(() => {
    if (!room) return;
    const on = (md: string | undefined) => { const q = queue.current; if (!q.next && !q.busy && md) setState(parseStage(md)); };
    room.on(RoomEvent.RoomMetadataChanged, on);
    return () => { room.off(RoomEvent.RoomMetadataChanged, on); };
  }, [room]);

  const parts = partsFromRoom(room).filter(p => !p.identity.startsWith("EG_"));
  const live = onStage(state, parts);

  // Auto-director: follow whoever is speaking (this browser decides; remembered per studio on this computer)
  const dirKey = `dy.director.${studio}`;
  const [auto, setAuto] = useState(false);
  useEffect(() => { setAuto(localStorage.getItem(dirKey) === "1"); }, [dirKey]);
  const dir = useRef<Director>(START);
  const liveIds = live.map(p => p.identity).join(",");
  useEffect(() => {
    if (!auto || !room) return;
    dir.current = { ...START, current: state.focus };
    const eligible = liveIds ? liveIds.split(",") : [];
    const t = setInterval(() => {
      const r = step(dir.current, room.activeSpeakers.map(p => p.identity), eligible, Date.now());
      dir.current = r.d;
      if (r.cut) change({ focus: r.cut }, true);
    }, 300);
    return () => clearInterval(t);
  // state.focus is read once on start; the director owns it while on
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto, room, liveIds, change]);
  function setDirector(on: boolean) {
    setAuto(on); localStorage.setItem(dirKey, on ? "1" : "0");
    if (on && state.layout !== "speaker" && state.layout !== "solo") change({ layout: "speaker" }, true);
  }
  const inp = "w-full rounded border border-line bg-raised p-1.5";
  const sec = "space-y-1.5 rounded border border-line p-2";
  const lbl = "text-[10px] uppercase tracking-wide text-mute";

  async function sceneCall(fn: () => Promise<{ state?: StageState; scenes: Scene[] }>) {
    try { const r = await fn(); if (r.state) setState(r.state); setScenes(r.scenes); setErr(""); } catch (e) { setErr((e as Error).message); }
  }
  const applyScene = (sc: Scene) => sceneCall(() => call(`${base}/scenes/${sc.id}/apply`, { method: "POST" }));
  // keys 1-9 switch to the first nine saved scenes (not while typing, not with Ctrl/Alt/Cmd)
  const applyRef = useRef(applyScene); applyRef.current = applyScene;
  const scenesRef = useRef(scenes); scenesRef.current = scenes;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const i = sceneForKey(e, scenesRef.current.length);
      if (i === null) return;
      e.preventDefault();
      applyRef.current(scenesRef.current[i]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Typed commands ("focus on Alice; lower third Alice Smith, Host"): rules, applied through the same save as the buttons
  const [designing, setDesigning] = useState(false);
  const [cmd, setCmd] = useState("");
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const [undo, setUndo] = useState<StageState[]>([]);
  const people = parts.map(p => ({ identity: p.identity, name: p.name }));
  const media = { intro: bookends.intro && { id: bookends.intro.id, name: bookends.intro.filename }, outro: bookends.outro && { id: bookends.outro.id, name: bookends.outro.filename } };
  /** Run one line of commands on the stage; false (and the reason shown) when nothing changed. */
  function runLine(line: string, prefix = ""): boolean {
    const r = runCommands(line, state, people, scenes, serverNow(), media);
    if (!r.ok) { setSaid({ ok: false, text: prefix + r.error }); return false; }
    setUndo(u => [...u.slice(-19), state]);
    if ("scene" in r) { const sc = scenes.find(x => x.id === r.scene.id); if (sc) applyScene(sc); }
    else { if (auto && r.state.focus !== state.focus) setDirector(false); change(() => r.state, true); }
    setSaid({ ok: true, text: prefix + r.said.join(" · ") }); return true;
  }
  function runCmd(e: React.FormEvent) { e.preventDefault(); if (runLine(cmd)) setCmd(""); }

  // Rundown: the show's steps, written ahead, run in order with Next (shared with co-hosts)
  type Step = { id: string; label: string; command: string; minutes?: number | null; notes?: string; auto?: boolean };
  type Rd = { steps: Step[]; at: number; show_started?: string | null; step_started?: string | null; now?: string };
  const [rd, setRdRaw] = useState<Rd>({ steps: [], at: -1 });
  const setRd = setRdRaw;   // the show clock is read on the server's clock (serverNow), like the countdown and clips
  const [rdTick, setRdTick] = useState(() => serverNow());
  useEffect(() => { if (rd.at < 0) return; const t = setInterval(() => setRdTick(serverNow()), 1000); return () => clearInterval(t); }, [rd.at]);
  const showClock = rundownClock(rd.steps, rd.at, rd.show_started ?? null, rd.step_started ?? null, rdTick);
  const [rdEdit, setRdEdit] = useState<Step[] | null>(null);
  const [rdErr, setRdErr] = useState("");
  const loadRd = useCallback(() => call<Rd>(`${base}/rundown`).then(setRd).catch(() => {}), [base, call, setRd]);
  useEffect(() => { loadRd(); }, [loadRd]);
  useEffect(() => { if (!rd.steps.length || rdEdit) return; const t = setInterval(loadRd, 5000); return () => clearInterval(t); }, [rd.steps.length, rdEdit, loadRd]);
  async function runStep(i: number) {
    const st = rd.steps[i]; if (!st) return;
    if (!runLine(st.command, `${i + 1}. ${st.label ? st.label + ": " : ""}`)) return;
    try { setRd(await call(`${base}/rundown/at`, { method: "POST", body: JSON.stringify({ at: i }) })); } catch { /* the stage changed; the marker catches up on the next poll */ }
  }
  // A step set to move on by itself: when its time is up, this screen claims the move on the server first (only one of
  // the host's and co-hosts' screens wins), then runs the next step's commands.
  const moveIn = autoMoveIn(rd.steps, rd.at, rd.step_started ?? null, rdTick);
  const autoTried = useRef("");
  useEffect(() => {
    if (moveIn !== 0 || rdEdit) return;
    const key = `${rd.at}@${rd.step_started}`;
    if (autoTried.current === key) return;
    autoTried.current = key;
    const i = rd.at + 1, st = rd.steps[i];
    (async () => {
      try { setRd(await call(`${base}/rundown/at`, { method: "POST", body: JSON.stringify({ at: i, expect: rd.at }) })); }
      catch { loadRd(); return; }   // another screen moved it on first (it runs the commands)
      runLine(st.command, `${i + 1}. ${st.label ? st.label + ": " : ""}(on time) `);
    })();
  }, [moveIn, rdEdit, rd.at, rd.step_started, rd.steps, base, call, setRd, loadRd, runLine]);
  const checks = rdEdit ? checkSteps(rdEdit.filter(s => s.command.trim()), state, people, scenes, media) : [];
  async function saveRd() {
    // moving on by itself needs a length and a step to move on to (a reorder or a cleared length can leave it set)
    const steps = rdEdit!.filter(s => s.command.trim()).map((s, i, all) => ({ ...s, auto: !!s.auto && !!s.minutes && i < all.length - 1 }));
    if (checkSteps(steps, state, people, scenes, media).some(c => c.level === "blocking")) { setRdErr("Fix the steps marked in red first."); return; }
    try { setRd(await call(`${base}/rundown`, { method: "PUT", body: JSON.stringify({ steps }) })); setRdEdit(null); setRdErr(""); }
    catch (e) { setRdErr((e as Error).message); }
  }
  const [clock, setClock] = useState(() => serverNow());
  useEffect(() => { if (!state.clip.visible) return; const t = setInterval(() => setClock(serverNow()), 500); return () => clearInterval(t); }, [state.clip.visible]);
  const clipNow = clipAt(state.clip, clock);
  function playClip(id: string) {
    setUndo(u => [...u.slice(-19), state]);
    change(s => ({ ...s, clip: { ...s.clip, asset_id: id, visible: true, started_at: new Date(serverNow()).toISOString() } }), true);
  }
  function undoLast() {
    const prev = undo[undo.length - 1]; if (!prev) return;
    setUndo(u => u.slice(0, -1)); change(() => prev, true); setSaid({ ok: true, text: "Undone" });
  }

  function showLowerThird(seconds?: number) {
    if (hideTimer.current) clearTimeout(hideTimer.current);
    change(s => ({ ...s, lower_third: { ...s.lower_third, visible: true } }), true);
    if (seconds) hideTimer.current = setTimeout(() => change(s => ({ ...s, lower_third: { ...s.lower_third, visible: false } }), true), seconds * 1000);
  }

  return (
    <section aria-label="Scenes" className="space-y-2" data-testid="scenes" data-layout={state.layout}>
      <div className="flex items-center"><div className="uppercase tracking-wide text-mute">Stream preview</div><span className="ml-auto text-mute">{saving ? "saving…" : ""}</span></div>
      <div className="overflow-hidden rounded border border-line"><SceneStage state={state} parts={parts} apiBase={BASE} /></div>

      <form className={sec} onSubmit={runCmd} data-testid="director">
        <div className={lbl}>Tell the director</div>
        <div className="flex gap-1">
          <input aria-label="Director command" className={inp} maxLength={400} placeholder="e.g. focus on Alice; lower third Alice Smith, Host" value={cmd} onChange={e => setCmd(e.target.value)} />
          <button className="rounded border border-line px-2 hover:border-accent" disabled={!cmd.trim()}>Go</button>
          <button type="button" className="rounded border border-line px-2 hover:border-accent disabled:opacity-40" disabled={!undo.length} onClick={undoLast} title="Put the stage back as it was before the last command">Undo</button></div>
        {said && <p role={said.ok ? "status" : "alert"} data-testid="director-said" className={said.ok ? "text-ink" : "text-accent"}>{said.text}</p>}
        <details><summary className="cursor-pointer text-mute">What can I say?</summary>
          <ul className="mt-1 space-y-0.5 text-mute">{EXAMPLES.map(x => <li key={x}><button type="button" className="underline" onClick={() => setCmd(x)}>{x}</button></li>)}</ul>
          <p className="mt-1 text-mute">Join several with “;” or “then”. Fixed rules, no AI: it does exactly what it says, and nothing if any part isn't understood.</p></details>
      </form>

      <div className={sec} data-testid="rundown">
        <div className="flex items-center"><div className={lbl}>Rundown</div>
          {!rdEdit && <button className="ml-auto text-mute underline hover:text-fg" onClick={() => { setRdEdit(rd.steps.length ? rd.steps.map(s => ({ ...s })) : [{ id: "", label: "", command: "" }]); setRdErr(""); }}>{rd.steps.length ? "Edit" : "Write one"}</button>}</div>
        {rdEdit ? <>
          {rdEdit.map((st, i) => { const ck = st.command.trim() ? checks[rdEdit.slice(0, i).filter(s => s.command.trim()).length] : undefined; return (
            <div key={i} className="space-y-0.5 rounded border border-line p-1" data-testid="rundown-step-edit">
              <div className="flex gap-1"><span className="w-5 pt-1 text-mute">{i + 1}.</span>
                <input aria-label={`Step ${i + 1} name`} className={inp} maxLength={60} placeholder="Name (e.g. Opening)" value={st.label} onChange={e => setRdEdit(rdEdit.map((x, k) => k === i ? { ...x, label: e.target.value } : x))} />
                <button className="px-1 text-mute disabled:opacity-30" disabled={i === 0} aria-label={`Move step ${i + 1} up`} onClick={() => setRdEdit(moved(rdEdit, i, -1))}>↑</button>
                <button className="px-1 text-mute disabled:opacity-30" disabled={i === rdEdit.length - 1} aria-label={`Move step ${i + 1} down`} onClick={() => setRdEdit(moved(rdEdit, i, 1))}>↓</button>
                <button className="px-1 text-mute" aria-label={`Delete step ${i + 1}`} onClick={() => setRdEdit(rdEdit.filter((_, k) => k !== i))}>✕</button></div>
              <input aria-label={`Step ${i + 1} commands`} className={inp} maxLength={400} placeholder="e.g. roll the intro; banner Welcome!" value={st.command} onChange={e => setRdEdit(rdEdit.map((x, k) => k === i ? { ...x, command: e.target.value } : x))} />
              <div className="flex gap-1">
                <input aria-label={`Step ${i + 1} minutes`} type="number" min={0.25} max={240} step={0.25} className={`${inp} w-20 flex-none`} placeholder="min" title="Planned length in minutes (for the show clock)"
                  value={st.minutes ?? ""} onChange={e => setRdEdit(rdEdit.map((x, k) => k === i ? { ...x, minutes: e.target.value === "" ? null : Number(e.target.value) } : x))} />
                <input aria-label={`Step ${i + 1} notes`} className={inp} maxLength={500} placeholder="Notes for you (not on the stream)" value={st.notes ?? ""}
                  onChange={e => setRdEdit(rdEdit.map((x, k) => k === i ? { ...x, notes: e.target.value } : x))} /></div>
              {i < rdEdit.length - 1 && <label className="flex items-center gap-1 text-mute" title="When this step's minutes are up, the next step runs without pressing Next">
                <input type="checkbox" aria-label={`Step ${i + 1} moves on by itself`} checked={!!st.auto} disabled={!st.minutes}
                  onChange={e => setRdEdit(rdEdit.map((x, k) => k === i ? { ...x, auto: e.target.checked } : x))} />
                Move on by itself when the time is up{!st.minutes ? " (set the minutes first)" : ""}</label>}
              {ck && ck.level !== "ok" && <p className={ck.level === "blocking" ? "text-accent" : "text-mute"} data-testid="rundown-check">{ck.level === "warning" ? "Check at show time: " : ""}{ck.text}</p>}
            </div>); })}
          <div className="flex gap-1">
            <button className="rounded border border-line px-2 py-1 hover:border-accent disabled:opacity-40" disabled={rdEdit.length >= 40} onClick={() => setRdEdit([...rdEdit, { id: "", label: "", command: "" }])}>+ Step</button>
            <button className="ml-auto rounded border border-accent px-2 py-1 text-accent" onClick={saveRd}>Save</button>
            <button className="rounded border border-line px-2 py-1" onClick={() => { setRdEdit(null); setRdErr(""); }}>Cancel</button></div>
          {rdErr && <p role="alert" className="text-accent">{rdErr}</p>}
          <p className="text-mute">Each step is a line of director commands (see “What can I say?”). Red: not understood. Grey: depends on who is in the studio at show time.</p>
        </> : rd.steps.length ? <>
          {showClock && <div data-testid="rundown-clock" className="flex flex-wrap gap-x-3 rounded bg-raised px-1.5 py-1 font-mono">
            <span className={showClock.step.over ? "text-accent" : ""} data-over={showClock.step.over}>Step {clockText(showClock.step.elapsed)}{showClock.step.planned != null ? ` / ${clockText(showClock.step.planned)}` : ""}</span>
            <span>Show {clockText(showClock.show.elapsed)}{showClock.show.planned != null ? ` / ${clockText(showClock.show.planned)}` : ""}</span>
            {showClock.behind != null && Math.abs(showClock.behind) >= 5 && <span className={showClock.behind > 0 ? "text-accent" : "text-mute"} data-testid="rundown-behind">
              {showClock.behind > 0 ? `${clockText(showClock.behind)} behind` : `${clockText(-showClock.behind)} ahead`}</span>}
            {moveIn != null && <span className="text-accent" data-testid="rundown-auto">Next in {clockText(Math.ceil(moveIn))}</span>}</div>}
          {rd.at >= 0 && rd.steps[rd.at]?.notes && <p className="rounded border border-line px-1.5 py-1" data-testid="rundown-notes"><span className="text-mute">Now: </span>{rd.steps[rd.at].notes}</p>}
          {rd.steps[rd.at + 1]?.notes && <p className="px-1.5 text-mute" data-testid="rundown-next-notes">Next: {rd.steps[rd.at + 1].notes}</p>}
          <ol className="space-y-0.5">{rd.steps.map((st, i) => (
            <li key={st.id} data-testid="rundown-step" data-state={i <= rd.at ? "done" : i === rd.at + 1 ? "next" : "later"}
              className={`flex items-center gap-1 rounded px-1 ${i === rd.at + 1 ? "bg-raised" : ""} ${i <= rd.at ? "text-mute" : ""}`}>
              <span className="w-4">{i <= rd.at ? "✓" : i === rd.at + 1 ? "▶" : ""}</span>
              <span className="min-w-0 flex-1 truncate" title={st.command}>{i + 1}. {st.label || st.command}</span>
              {st.minutes ? <span className="font-mono text-mute" title={st.auto ? "Moves on by itself when the time is up" : undefined}>{clockText(st.minutes * 60)}{st.auto ? " ⏵" : ""}</span> : null}
              <button className="text-mute underline hover:text-fg" aria-label={`Run step ${i + 1}`} onClick={() => runStep(i)}>run</button></li>))}</ol>
          <div className="flex gap-1">
            <button className="flex-1 rounded border border-accent py-1 text-accent disabled:opacity-40" disabled={rd.at + 1 >= rd.steps.length} onClick={() => runStep(rd.at + 1)}>
              {rd.at + 1 < rd.steps.length ? `Next ▶ ${rd.steps[rd.at + 1].label || rd.steps[rd.at + 1].command}`.slice(0, 48) : "End of the rundown"}</button>
            <button className="rounded border border-line px-2 disabled:opacity-40" disabled={rd.at < 0} title="Back to the first step (changes nothing on the stage)"
              onClick={async () => { try { setRd(await call(`${base}/rundown/at`, { method: "POST", body: JSON.stringify({ at: -1 }) })); } catch (e) { setErr((e as Error).message); } }}>Top</button></div>
        </> : <p className="text-mute">Write the show's steps ahead (intro, welcome, each guest, outro), then press Next during the show.</p>}
      </div>

      {call === api && <div className={sec} data-testid="clip-controls">
        <div className={lbl}>Play on the stream</div>
        {clipNow.playing
          ? <div className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate" data-testid="clip-playing">▶ {state.clip.name} · {Math.ceil(clipNow.left)} s left</span>
              <button className="rounded border border-accent px-2 py-1 text-accent" onClick={() => change(s => ({ ...s, clip: { ...s.clip, visible: false } }), true)}>Stop</button></div>
          : <>
            {(bookends.intro || bookends.outro) && <div className="flex gap-1">
              {(["intro", "outro"] as const).map(k => bookends[k] && <button key={k} className="flex-1 rounded border border-line py-1 hover:border-accent" title={bookends[k]!.filename}
                onClick={() => playClip(bookends[k]!.id)}>Play {k}</button>)}</div>}
            <div className="flex gap-1">
              <select aria-label="Clip to play" className={inp} value={clipPick} onChange={e => setClipPick(e.target.value)}>
                <option value="">Choose a video or audio file…</option>{clips.map(a => <option key={a.id} value={a.id}>{a.filename} ({(a.meta?.duration ?? 0).toFixed(0)} s)</option>)}</select>
              <button className="rounded border border-line px-2 hover:border-accent disabled:opacity-40" disabled={!clipPick} onClick={() => playClip(clipPick)}>Play</button></div>
          </>}
        <p className="text-mute">Plays on the stream and the recording with its sound, then the stage comes back. Up to 10 minutes. Your preview here is silent.</p>
      </div>}

      <div className={sec}>
        <div className={lbl}>Layout</div>
        <div className="flex flex-wrap gap-1">{LAYOUTS.map(([k, label]) => <button key={k} aria-pressed={state.layout === k} onClick={() => change({ layout: k }, true)}
          className={`rounded border px-2 py-1 ${state.layout === k ? "border-accent text-accent" : "border-line hover:border-accent"}`}>{label}</button>)}
          {state.custom.length > 0 && <button aria-pressed={state.layout === "custom"} onClick={() => change({ layout: "custom" }, true)}
            className={`rounded border px-2 py-1 ${state.layout === "custom" ? "border-accent text-accent" : "border-line hover:border-accent"}`}>Custom</button>}
          {!designing && <button className="rounded border border-dashed border-line px-2 py-1 text-mute hover:border-accent hover:text-fg" onClick={() => setDesigning(true)}>
            {state.custom.length ? "Edit custom…" : "Design a layout…"}</button>}</div>
        {designing && <LayoutDesigner initial={state.custom} onCancel={() => setDesigning(false)}
          onUse={custom => { setUndo(u => [...u.slice(-19), state]); change({ layout: "custom", custom }, true); setDesigning(false); }} />}
        <label className="block">Featured person
          <select aria-label="Featured person" className={inp} value={state.focus ?? ""} onChange={e => { if (auto) setDirector(false); change({ focus: e.target.value || null }, true); }}>
            <option value="">Automatic (first)</option>{live.map(p => <option key={p.identity} value={p.identity}>{p.name}</option>)}</select></label>
        <label className="flex items-center gap-2" title="Cuts to whoever is talking once they've spoken for 1.5 s, at most every 4 s. Silence keeps the shot. Picking a featured person yourself turns it off.">
          <input type="checkbox" aria-label="Follow the speaker" checked={auto} onChange={e => setDirector(e.target.checked)} />
          Follow the speaker (auto-director){auto && <span className="ml-auto rounded bg-accent px-1.5 text-black">on</span>}</label>
      </div>

      <div className={sec}>
        <div className={lbl}>Who is on the stream</div>
        {parts.length === 0 && <p className="text-mute">Nobody here yet.</p>}
        {parts.map(p => { const on = !state.offstage.includes(p.identity); return (
          <label key={p.identity} className="flex items-center gap-2"><input type="checkbox" checked={on} aria-label={`${p.name} on stream`}
            onChange={e => change(s => ({ ...s, offstage: e.target.checked ? s.offstage.filter(x => x !== p.identity) : [...s.offstage, p.identity] }), true)} />
            <span className="truncate">{p.name}</span>{!on && <span className="ml-auto rounded bg-raised px-1.5 text-mute">backstage</span>}</label>); })}
        <p className="text-mute">Backstage people can talk with you but are not seen or heard on the stream.</p>
      </div>

      <div className={sec}>
        <div className={lbl}>Look</div>
        <div className="flex items-center gap-3"><label className="flex items-center gap-1">Background <input type="color" aria-label="Background colour" value={state.background} onChange={e => change({ background: e.target.value })} /></label>
          <label className="flex items-center gap-1"><input type="checkbox" checked={state.names} onChange={e => change({ names: e.target.checked }, true)} /> Name tags</label></div>
        <label className="block">Logo
          <select aria-label="Logo image" className={inp} value={state.logo.asset_id ?? ""} onChange={e => change(s => ({ ...s, logo: { ...s.logo, asset_id: e.target.value || null, visible: true } }), true)}>
            <option value="">None</option>{images.map(a => <option key={a.id} value={a.id}>{a.filename}</option>)}</select></label>
        {state.logo.asset_id && <div className="flex gap-2">
          <select aria-label="Logo position" className={inp} value={state.logo.pos} onChange={e => change(s => ({ ...s, logo: { ...s.logo, pos: e.target.value as StageState["logo"]["pos"] } }), true)}>
            <option value="tl">Top left</option><option value="tr">Top right</option><option value="bl">Bottom left</option><option value="br">Bottom right</option></select>
          <input aria-label="Logo size" type="range" min={4} max={40} value={state.logo.size} onChange={e => change(s => ({ ...s, logo: { ...s.logo, size: +e.target.value } }))} />
        </div>}
        {([["bg_image", "Background image", "Fills the picture behind everyone"], ["overlay", "Overlay", "A full-frame PNG on top (use transparency for frames)"]] as const).map(([k, label, hint]) =>
          <label key={k} className="block" title={hint}>{label}
            <select aria-label={label} className={inp} value={state[k].asset_id ?? ""} onChange={e => change(s => ({ ...s, [k]: { ...s[k], asset_id: e.target.value || null, visible: true } }), true)}>
              <option value="">None</option>{images.map(a => <option key={a.id} value={a.id}>{a.filename}</option>)}</select></label>)}
        {!images.length && <p className="text-mute">{call === api ? "Upload a PNG/JPEG/WebP on the dashboard to use it as a logo, background or overlay." : "The host picks the images."}</p>}
      </div>

      <div className={sec} data-testid="brand-kits">
        <div className={lbl}>Brand kits</div>
        {kits.length === 0 && <p className="text-mute">{call === api ? "Save this studio's colours, logo and pictures to reuse them in any studio in the workspace." : "No brand kits saved yet."}</p>}
        {kits.map(k => <div key={k.id} className="flex items-center gap-2">
          <span className="truncate">{k.name}</span>
          <button className="ml-auto rounded border border-line px-2 hover:border-accent" aria-label={`Apply brand kit ${k.name}`}
            onClick={async () => { try { const r = await call<{ state: StageState }>(`${base}/brand-kits/${k.id}/apply`, { method: "POST" }); setState(r.state); setErr(""); } catch (e) { setErr((e as Error).message); } }}>Apply</button>
          {call === api && <button className="text-accent" aria-label={`Delete brand kit ${k.name}`}
            onClick={async () => { if (!confirm(`Delete brand kit "${k.name}" for the whole workspace?`)) return; try { await call(`${base}/brand-kits/${k.id}`, { method: "DELETE" }); setKits(l => l.filter(x => x.id !== k.id)); } catch (e) { setErr((e as Error).message); } }}>✕</button>}
        </div>)}
        {call === api && <form className="flex gap-2" onSubmit={async e => { e.preventDefault(); if (timer.current) clearTimeout(timer.current); await flush();
          try { setKits(await call(`${base}/brand-kits`, { method: "POST", body: JSON.stringify({ name: kitName }) })); setKitName(""); setErr(""); } catch (x) { setErr((x as Error).message); } }}>
          <input aria-label="Brand kit name" required className={inp} placeholder="Save this look as a kit" maxLength={40} value={kitName} onChange={e => setKitName(e.target.value)} />
          <button className="rounded border border-line px-2 hover:border-accent">Save</button></form>}
        <p className="text-mute">A kit keeps the background, name tags, logo, pictures and the lower-third and banner colours, not the layout or what's showing.</p>
      </div>

      {call === api && <div className={sec} data-testid="studio-templates">
        <div className={lbl}>Studio templates</div>
        {tpls.length === 0 && <p className="text-mute">Save this studio's scenes, rundown and custom layout as a template, then load them into another studio for the next episode.</p>}
        {tpls.map(t => <div key={t.id} className="flex items-center gap-2" data-testid="studio-template">
          <span className="min-w-0 flex-1 truncate" title={t.scenes.join(", ")}>{t.name} <span className="text-mute">· {count(t.scenes.length, "scene")} · {count(t.steps, "step")}{t.custom_boxes ? " · custom layout" : ""}</span></span>
          <button className="rounded border border-line px-2 hover:border-accent" aria-label={`Load template ${t.name}`} onClick={async () => {
            if (!confirm(`Load "${t.name}"? It replaces this studio's saved scenes, rundown and custom layout. What is on the stream now stays.`)) return;
            if (timer.current) clearTimeout(timer.current); await flush();
            try { const r = await call<{ state: StageState; scenes: Scene[]; rundown: { steps: { id: string; label: string; command: string }[]; at: number } }>(`${base}/templates/${t.id}/load`, { method: "POST" });
              setState(r.state); setScenes(r.scenes); setRd(r.rundown); setSaid({ ok: true, text: `Loaded “${t.name}”: ${count(r.scenes.length, "scene")}, ${count(r.rundown.steps.length, "rundown step")}` }); setErr(""); }
            catch (e) { setErr((e as Error).message); } }}>Load</button>
          <button className="text-accent" aria-label={`Delete template ${t.name}`}
            onClick={async () => { if (!confirm(`Delete template "${t.name}" for the whole workspace?`)) return; try { await call(`${base}/templates/${t.id}`, { method: "DELETE" }); setTpls(l => l.filter(x => x.id !== t.id)); } catch (e) { setErr((e as Error).message); } }}>✕</button>
        </div>)}
        <form className="flex gap-2" onSubmit={async e => { e.preventDefault(); if (timer.current) clearTimeout(timer.current); await flush();
          try { setTpls(await call(`${base}/templates`, { method: "POST", body: JSON.stringify({ name: tplName }) })); setTplName(""); setErr(""); } catch (x) { setErr((x as Error).message); } }}>
          <input aria-label="Template name" required className={inp} placeholder="Save this show as a template" maxLength={60} value={tplName} onChange={e => setTplName(e.target.value)} />
          <button className="rounded border border-line px-2 hover:border-accent">Save</button></form>
        <p className="text-mute">Same name updates it. Who is backstage, what is showing and where the rundown has got to are not saved.</p>
      </div>}

      <div className={sec} data-testid="qr-controls">
        <div className={lbl}>QR code on screen</div>
        <input aria-label="QR code link" className={inp} placeholder="https://… (event page, sign-up form)" maxLength={300} value={state.qr.link}
          onChange={e => change(s => ({ ...s, qr: { ...s.qr, link: e.target.value } }))} />
        <input aria-label="QR code label" className={inp} placeholder="Label, e.g. Scan to register" maxLength={40} value={state.qr.label}
          onChange={e => change(s => ({ ...s, qr: { ...s.qr, label: e.target.value } }))} />
        <div className="flex gap-1">
          <select aria-label="QR code position" className={inp} value={state.qr.pos} onChange={e => change(s => ({ ...s, qr: { ...s.qr, pos: e.target.value as StageState["qr"]["pos"] } }), true)}>
            <option value="tl">Top left</option><option value="tr">Top right</option><option value="bl">Bottom left</option><option value="br">Bottom right</option></select>
          <select aria-label="QR code size" className={inp} value={state.qr.size} onChange={e => change(s => ({ ...s, qr: { ...s.qr, size: Number(e.target.value) } }), true)}>
            {[12, 16, 20, 26].map(n => <option key={n} value={n}>{n === 12 ? "Small" : n === 16 ? "Medium" : n === 20 ? "Large" : "Extra large"}</option>)}</select></div>
        {state.qr.visible
          ? <button className="w-full rounded border border-accent py-1 text-accent" onClick={() => change(s => ({ ...s, qr: { ...s.qr, visible: false } }), true)}>Hide QR code</button>
          : <button className="w-full rounded border border-line py-1 hover:border-accent disabled:opacity-50" disabled={!qrOk(state.qr.link)}
              title={qrOk(state.qr.link) ? "Show it on the stream" : "Enter a link starting with http:// or https://"}
              onClick={() => change(s => ({ ...s, qr: { ...s.qr, link: s.qr.link.trim(), visible: true } }), true)}>Show QR code</button>}
        <p className="text-mute">Viewers point their phone camera at the stream to open the link. Keep it Medium or larger so it scans after streaming compresses the picture.</p>
      </div>

      <div className={sec}>
        <div className={lbl}>Countdown</div>
        <input aria-label="Countdown title" className={inp} maxLength={60} value={state.countdown.title} onChange={e => change(s => ({ ...s, countdown: { ...s.countdown, title: e.target.value } }))} />
        {state.countdown.visible
          ? <button className="w-full rounded border border-accent py-1 text-accent" onClick={() => change(s => ({ ...s, countdown: { ...s.countdown, visible: false } }), true)}>Hide countdown</button>
          : <div className="flex flex-wrap gap-1">{[1, 2, 5, 10, 15].map(m =>
              <button key={m} className="rounded border border-line px-2 py-1 hover:border-accent" aria-label={`Start a ${m} minute countdown`}
                onClick={() => change(s => ({ ...s, countdown: { ...s.countdown, visible: true, ends_at: new Date(serverNow() + m * 60000).toISOString() } }), true)}>{m} min</button>)}</div>}
        <p className="text-mute">Covers the whole picture until you hide it; says "Starting now" when it reaches zero.</p>
      </div>

      <div className={sec}>
        <div className={lbl}>Lower third</div>
        <input aria-label="Lower third title" className={inp} placeholder="Name" maxLength={80} value={state.lower_third.title} onChange={e => change(s => ({ ...s, lower_third: { ...s.lower_third, title: e.target.value } }))} />
        <input aria-label="Lower third subtitle" className={inp} placeholder="Title / role" maxLength={120} value={state.lower_third.subtitle} onChange={e => change(s => ({ ...s, lower_third: { ...s.lower_third, subtitle: e.target.value } }))} />
        <div className="flex items-center gap-2"><input type="color" aria-label="Lower third colour" value={state.lower_third.color} onChange={e => change(s => ({ ...s, lower_third: { ...s.lower_third, color: e.target.value } }))} />
          {state.lower_third.visible
            ? <button className="flex-1 rounded border border-accent py-1 text-accent" onClick={() => { if (hideTimer.current) clearTimeout(hideTimer.current); change(s => ({ ...s, lower_third: { ...s.lower_third, visible: false } }), true); }}>Hide</button>
            : <><button className="flex-1 rounded bg-accent py-1 font-medium text-black disabled:opacity-40" disabled={!state.lower_third.title} onClick={() => showLowerThird()}>Show</button>
              <button className="flex-1 rounded border border-line py-1 hover:border-accent disabled:opacity-40" disabled={!state.lower_third.title} onClick={() => showLowerThird(8)}>Show 8 s</button></>}
        </div>
      </div>

      <div className={sec}>
        <div className={lbl}>Banner</div>
        <input aria-label="Banner text" className={inp} placeholder="Message along the bottom" maxLength={200} value={state.banner.text} onChange={e => change(s => ({ ...s, banner: { ...s.banner, text: e.target.value } }))} />
        <button className={`w-full rounded py-1 ${state.banner.visible ? "border border-accent text-accent" : "border border-line hover:border-accent"} disabled:opacity-40`} disabled={!state.banner.text && !state.banner.visible}
          onClick={() => change(s => ({ ...s, banner: { ...s.banner, visible: !s.banner.visible } }), true)}>{state.banner.visible ? "Hide banner" : "Show banner"}</button>
      </div>

      <div className={sec}>
        <div className="flex items-baseline gap-2"><span className={lbl}>Saved scenes</span>
          {scenes.length > 0 && <span className="text-[10px] text-mute" data-testid="scene-keys-hint">press {scenes.length > 1 ? `1–${Math.min(9, scenes.length)}` : "1"} to switch</span>}</div>
        {scenes.map((sc, i) => (
          <div key={sc.id} className="flex items-center gap-2">
            <button className="flex min-w-0 flex-1 items-center gap-2 rounded border border-line px-1.5 py-1 text-left hover:border-accent" title={`Switch to "${sc.name}"`}
              onClick={() => applyScene(sc)} aria-keyshortcuts={i < 9 ? String(i + 1) : undefined}>
              {i < 9 && <kbd className="w-3 shrink-0 text-center text-[10px] text-mute" data-testid="scene-key">{i + 1}</kbd>}
              <SceneThumb state={sc.state} people={parts} /><span className="truncate">{sc.name} <span className="text-mute">· {sc.state.layout}</span></span></button>
            <button aria-label={`Move ${sc.name} up`} title="Move up" className="text-mute hover:text-ink disabled:opacity-30" disabled={i === 0}
              onClick={() => sceneCall(() => call(`${base}/scenes/order`, { method: "PUT", body: JSON.stringify({ ids: moved(scenes.map(x => x.id), i, -1) }) }))}>↑</button>
            <button aria-label={`Move ${sc.name} down`} title="Move down" className="text-mute hover:text-ink disabled:opacity-30" disabled={i === scenes.length - 1}
              onClick={() => sceneCall(() => call(`${base}/scenes/order`, { method: "PUT", body: JSON.stringify({ ids: moved(scenes.map(x => x.id), i, 1) }) }))}>↓</button>
            <button aria-label={`Rename ${sc.name}`} title="Rename" className="text-mute hover:text-ink" onClick={() => setEditing({ id: sc.id, name: sc.name })}>✎</button>
            <button aria-label={`Duplicate ${sc.name}`} title="Duplicate" className="text-mute hover:text-ink" onClick={() => sceneCall(() => call(`${base}/scenes/${sc.id}/duplicate`, { method: "POST" }))}>⧉</button>
            <button aria-label={`Delete scene ${sc.name}`} className="text-accent" onClick={() => confirm(`Delete scene "${sc.name}"?`) && sceneCall(async () => { await call(`${base}/scenes/${sc.id}`, { method: "DELETE" }); return { scenes: scenes.filter(x => x.id !== sc.id) }; })}>✕</button>
          </div>))}
        {editing && <form className="flex gap-2" onSubmit={e => { e.preventDefault(); const ed = editing; sceneCall(() => call(`${base}/scenes/${ed.id}`, { method: "PATCH", body: JSON.stringify({ name: ed.name }) })).then(() => setEditing(null)); }}>
          <input aria-label="New scene name" autoFocus required className={inp} maxLength={40} value={editing.name} onChange={e => setEditing({ ...editing, name: e.target.value })}
            onKeyDown={e => { if (e.key === "Escape") setEditing(null); }} />
          <button className="rounded border border-line px-2 hover:border-accent">Rename</button>
          <button type="button" className="text-mute" onClick={() => setEditing(null)}>Cancel</button></form>}
        <form className="flex gap-2" onSubmit={e => { e.preventDefault(); if (timer.current) { clearTimeout(timer.current); } flush().then(() => sceneCall(() => call(`${base}/scenes`, { method: "POST", body: JSON.stringify({ name }) }))).then(() => setName("")); }}>
          <input aria-label="Scene name" required className={inp} placeholder="Name this look" maxLength={40} value={name} onChange={e => setName(e.target.value)} />
          <button className="rounded border border-line px-2 hover:border-accent">Save</button></form>
      </div>
      {err && <p role="alert" className="text-accent">{err}</p>}
      <span hidden data-tick={tick} />
    </section>
  );
}
