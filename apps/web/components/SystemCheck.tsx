"use client";
// "This computer": the hardware compatibility check for the machine DataYade's processing runs on, and where
// heavy work can run. Hidden when the server says it's not ours to see (hosted, not an admin).
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Status = "pass" | "warn" | "fail";
type Check = { key: string; status: Status; label: string; detail: string };
type Mode = { key: string; label: string; available: boolean; detail: string };
type AiPart = { key: string; label: string; ready: boolean; detail: string };
type Report = {
  overall: Status; checked_at: number; checks: Check[]; modes: Mode[]; ai?: AiPart[];
  facts: { os: string; arch: string; cpu: string; cores: number; ram_gb: number | null; gpus: string[] };
};

const MARK: Record<Status, { sign: string; cls: string; word: string }> = {
  pass: { sign: "✓", cls: "text-ok", word: "OK" },
  warn: { sign: "!", cls: "text-yellow-400", word: "Warning" },
  fail: { sign: "✕", cls: "text-accent", word: "Problem" },
};

export default function SystemCheck({ card, btn }: { card: string; btn: string }) {
  const [r, setR] = useState<Report | null>(null);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState(true);
  const [err, setErr] = useState("");

  const load = useCallback(async (refresh = false) => {
    setBusy(true); setErr("");
    try { setR(await api<Report>(`/system/capabilities${refresh ? "?refresh=true" : ""}`)); }
    catch (e) { const m = (e as Error).message; if (/admin/i.test(m)) setHidden(true); else setErr(m); }
    finally { setBusy(false); }
  }, []);
  useEffect(() => { load(); }, [load]);

  if (hidden) return null;
  return (
    <section className={card} aria-label="This computer" data-testid="system-check">
      <h2 className="font-medium">This computer {r && <span className={`ml-2 text-xs ${MARK[r.overall].cls}`}>{r.overall === "pass" ? "ready" : r.overall === "warn" ? "works, with warnings" : "needs attention"}</span>}</h2>
      {busy && !r && <p className="text-mute">Checking the processor, memory, disk, graphics and video encoders…</p>}
      {err && <p role="alert" className="text-accent">{err}</p>}
      {r && <>
        <p className="text-mute">{r.facts.cpu} · {r.facts.cores} threads · {r.facts.ram_gb ?? "?"} GB memory · {r.facts.gpus.join(", ") || "no graphics adapter found"} · {r.facts.os} ({r.facts.arch})</p>
        <ul className="space-y-1.5">
          {r.checks.map(c => (
            <li key={c.key} className="flex gap-2" data-check={c.key} data-status={c.status}>
              <span aria-label={MARK[c.status].word} className={`w-4 shrink-0 text-center font-semibold ${MARK[c.status].cls}`}>{MARK[c.status].sign}</span>
              <span><span className="font-medium">{c.label}:</span> <span className="text-mute">{c.detail}</span></span>
            </li>
          ))}
        </ul>
        {!!r.ai?.length && <>
          <h3 className="pt-1 font-medium">AI features</h3>
          <ul className="space-y-1" data-testid="ai-parts">
            {r.ai.map(p => (
              <li key={p.key} data-ai={p.key} data-ready={p.ready}>
                <span className={p.ready ? "text-ok" : "text-mute"}>{p.ready ? "Ready" : "Not set up"}</span> · <span className="font-medium">{p.label}</span> <span className="text-mute">— {p.detail}</span>
              </li>
            ))}
          </ul>
          {r.ai.some(p => !p.ready) && <p className="text-xs text-mute">AI features are optional. On a PC with an NVIDIA graphics card, <code>scripts\setup-gpu.ps1</code> sets them up (see <code>docs/GPU_PC_SETUP.md</code>).</p>}
        </>}
        <h3 className="pt-1 font-medium">Where processing runs</h3>
        <ul className="space-y-1">
          {r.modes.map(m => (
            <li key={m.key} data-mode={m.key} data-available={m.available}>
              <span className={m.available ? "text-ok" : "text-mute"}>{m.available ? "Available" : "Not available"}</span> · <span className="font-medium">{m.label}</span> <span className="text-mute">— {m.detail}</span>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-3">
          <button className={btn} disabled={busy} onClick={() => load(true)}>{busy ? "Checking…" : "Check again"}</button>
          <span className="text-xs text-mute">Checked {new Date(r.checked_at * 1000).toLocaleString()}</span>
        </div>
      </>}
    </section>
  );
}
