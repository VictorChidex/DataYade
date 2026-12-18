"use client";
import { useEffect, useState } from "react";
import { loadPrefs, savePrefs, SILENCE_LEAVES } from "@/lib/prefs";
import { api, Asset } from "@/lib/api";
import { leavePause, silencesInClip, type Clip } from "@/lib/timeline";

// How picky the detector is: quieter threshold + longer gap = only obvious dead air.
const LEVELS = {
  gentle: { label: "Gentle (long pauses)", threshold_db: -40, min_seconds: 1.0 },
  normal: { label: "Normal", threshold_db: -35, min_seconds: 0.6 },
  tight: { label: "Tight (short pauses)", threshold_db: -30, min_seconds: 0.35 },
} as const;
type Level = keyof typeof LEVELS;

const clock = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;

export default function SilencePanel({ ws, asset, clip, btn, onCut, onSeek }: { ws: string; asset: Asset; clip: Clip; btn: string; onCut: (ranges: [number, number][]) => void; onSeek?: (t: number) => void }) {
  const [level, setLevelState] = useState<Level>("normal");
  const [found, setFound] = useState<[number, number][] | null>(null);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [leave, setLeaveState] = useState(0);                  // seconds of each pause to keep, as played
  // both choices are remembered in this browser (editor preferences)
  useEffect(() => { const p = loadPrefs([]); if (p.silenceLevel in LEVELS) setLevelState(p.silenceLevel as Level); setLeaveState(p.silenceLeave); }, []);
  const setLevel = (v: Level) => { setLevelState(v); savePrefs({ silenceLevel: v }, []); };
  const setLeave = (v: number) => { setLeaveState(v); savePrefs({ silenceLeave: v }, []); };
  const [skip, setSkip] = useState<Set<number>>(new Set());   // silences the user unticked (kept), by list position
  useEffect(() => { setFound(null); setMsg(""); setErr(""); setSkip(new Set()); }, [asset.id, clip.id, clip.in_point, clip.duration, clip.speed, level]);

  // only the part of each silence that falls inside what this clip actually plays
  const list = silencesInClip(found ?? [], clip);
  const chosen = list.filter((_, i) => !skip.has(i));
  const inside = leavePause(chosen.map(x => x.src), leave, clip.speed || 1);
  const saved = inside.reduce((n, [a, b]) => n + (b - a) / (clip.speed || 1), 0);
  const toggle = (i: number) => setSkip(s => { const n = new Set(s); if (n.has(i)) n.delete(i); else n.add(i); return n; });
  const disabled = !!clip.reverse || !!clip.freeze;

  return (
    <section aria-label="Silences" className="space-y-2 border-t border-line pt-3" data-testid="silences">
      <div className="uppercase tracking-wide text-mute">Silences</div>
      {disabled ? <p className="text-mute">Not available on reversed or frozen clips.</p> : <>
        <select aria-label="Silence sensitivity" className="w-full rounded border border-line bg-raised p-1" value={level} onChange={e => setLevel(e.target.value as Level)}>
          {(Object.keys(LEVELS) as Level[]).map(k => <option key={k} value={k}>{LEVELS[k].label}</option>)}
        </select>
        <select aria-label="Pause to leave" className="w-full rounded border border-line bg-raised p-1" value={leave} onChange={e => setLeave(+e.target.value)}
          title="Keeps this much of each pause, so the cut does not sound clipped">
          {SILENCE_LEAVES.map(v => <option key={v} value={v}>{v ? `Leave ${v} s of each pause` : "Cut pauses completely"}</option>)}
        </select>
        <button className={btn + " w-full"} disabled={busy} onClick={async () => {
          setBusy(true); setErr(""); setMsg("");
          try {
            const L = LEVELS[level];
            const r = await api<{ silences: [number, number][] }>(`/workspaces/${ws}/assets/${asset.id}/silences?threshold_db=${L.threshold_db}&min_seconds=${L.min_seconds}`);
            setFound(r.silences); setSkip(new Set());
            if (!r.silences.length) setMsg("No silences found at this setting.");
          } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
        }}>Find silences</button>
        {found && list.length > 0 && <>
          <div className="flex items-center justify-between text-mute"><span>{list.length} found · untick any to keep</span>
            <button className="underline" onClick={() => setSkip(skip.size ? new Set() : new Set(list.map((_, i) => i)))}>{skip.size ? "Tick all" : "Untick all"}</button></div>
          <ul className="max-h-48 space-y-0.5 overflow-y-auto" data-testid="silence-list">
            {list.map((x, i) => (
              <li key={i} className="flex items-center gap-1.5">
                <input type="checkbox" aria-label={`Remove the silence at ${clock(x.at)}`} checked={!skip.has(i)} onChange={() => toggle(i)} />
                <button className="font-mono text-accent hover:underline" title="Move the playhead to just before this silence, to listen to it"
                  onClick={() => onSeek?.(Math.max(clip.start, x.at - 1))}>{clock(x.at)}</button>
                <span className="text-mute">{x.len.toFixed(1)}s</span>
              </li>))}
          </ul></>}
        {found && inside.length > 0 && <button className={btn + " w-full !bg-accent !text-black"} onClick={() => {
          onCut(inside); setMsg(`Removed ${inside.length} silence${inside.length > 1 ? "s" : ""} (${saved.toFixed(1)}s). Undo brings them back.`); setFound(null);
        }}>Remove {inside.length} silence{inside.length > 1 ? "s" : ""} ({saved.toFixed(1)}s)</button>}
        {found && list.length > 0 && inside.length === 0 && <p className="text-mute">{chosen.length ? "The ticked pauses are no longer than the pause to leave: nothing to remove." : "All unticked: nothing will be removed."}</p>}
        {found && found.length > 0 && list.length === 0 && <p className="text-mute">None in the part of the clip you kept.</p>}
      </>}
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
