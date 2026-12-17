"use client";
import { useEffect, useState } from "react";
import { api, Asset } from "@/lib/api";
import type { Clip } from "@/lib/timeline";

// How picky the detector is: quieter threshold + longer gap = only obvious dead air.
const LEVELS = {
  gentle: { label: "Gentle (long pauses)", threshold_db: -40, min_seconds: 1.0 },
  normal: { label: "Normal", threshold_db: -35, min_seconds: 0.6 },
  tight: { label: "Tight (short pauses)", threshold_db: -30, min_seconds: 0.35 },
} as const;
type Level = keyof typeof LEVELS;

export default function SilencePanel({ ws, asset, clip, btn, onCut }: { ws: string; asset: Asset; clip: Clip; btn: string; onCut: (ranges: [number, number][]) => void }) {
  const [level, setLevel] = useState<Level>("normal");
  const [found, setFound] = useState<[number, number][] | null>(null);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => { setFound(null); setMsg(""); setErr(""); }, [asset.id, clip.id, clip.in_point, clip.duration, clip.speed, level]);

  // only the part of each silence that falls inside what this clip actually plays
  const sp = clip.speed || 1, w0 = clip.in_point, w1 = clip.in_point + clip.duration * sp;
  const inside = (found ?? []).map(([a, b]) => [Math.max(a, w0), Math.min(b, w1)] as [number, number]).filter(([a, b]) => b - a > 0.05);
  const saved = inside.reduce((n, [a, b]) => n + (b - a) / sp, 0);
  const disabled = !!clip.reverse || !!clip.freeze;

  return (
    <section aria-label="Silences" className="space-y-2 border-t border-line pt-3" data-testid="silences">
      <div className="uppercase tracking-wide text-mute">Silences</div>
      {disabled ? <p className="text-mute">Not available on reversed or frozen clips.</p> : <>
        <select aria-label="Silence sensitivity" className="w-full rounded border border-line bg-raised p-1" value={level} onChange={e => setLevel(e.target.value as Level)}>
          {(Object.keys(LEVELS) as Level[]).map(k => <option key={k} value={k}>{LEVELS[k].label}</option>)}
        </select>
        <button className={btn + " w-full"} disabled={busy} onClick={async () => {
          setBusy(true); setErr(""); setMsg("");
          try {
            const L = LEVELS[level];
            const r = await api<{ silences: [number, number][] }>(`/workspaces/${ws}/assets/${asset.id}/silences?threshold_db=${L.threshold_db}&min_seconds=${L.min_seconds}`);
            setFound(r.silences);
            if (!r.silences.length) setMsg("No silences found at this setting.");
          } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
        }}>Find silences</button>
        {found && inside.length > 0 && <button className={btn + " w-full !bg-accent !text-black"} onClick={() => {
          onCut(inside); setMsg(`Removed ${inside.length} silence${inside.length > 1 ? "s" : ""} (${saved.toFixed(1)}s). Undo brings them back.`); setFound(null);
        }}>Remove {inside.length} silence{inside.length > 1 ? "s" : ""} ({saved.toFixed(1)}s)</button>}
        {found && found.length > 0 && inside.length === 0 && <p className="text-mute">None in the part of the clip you kept.</p>}
      </>}
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
