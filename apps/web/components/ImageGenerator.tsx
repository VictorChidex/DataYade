"use client";
// Make a picture from a text prompt on this server's GPU (Stable Diffusion 1.5). Results go into the media library.
import { useCallback, useEffect, useState } from "react";
import { api, BASE } from "@/lib/api";
import { allowanceText, blockedWhy, busy, jobState, type ImageStatus } from "@/lib/images";

const SIZES: [string, string][] = [["square", "Square 512 × 512"], ["landscape", "Landscape 768 × 512"], ["portrait", "Portrait 512 × 768"]];

export default function ImageGenerator({ ws, onClose }: { ws: string; onClose: () => void }) {
  const [s, setS] = useState<ImageStatus | null>(null); const [err, setErr] = useState("");
  const [prompt, setPrompt] = useState(""); const [negative, setNegative] = useState(""); const [size, setSize] = useState("square");
  const [steps, setSteps] = useState(25); const [seed, setSeed] = useState(""); const [sending, setSending] = useState(false);
  const [token, setToken] = useState("");
  const load = useCallback(() => api<ImageStatus>(`/workspaces/${ws}/images`).then(setS, e => setErr((e as Error).message)), [ws]);
  useEffect(() => { load(); api<{ access_token: string }>("/auth/media-token").then(t => setToken(t.access_token), () => {}); }, [load]);
  useEffect(() => { if (!s || !busy(s.jobs)) return; const t = setInterval(load, 2000); return () => clearInterval(t); }, [s, load]);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  const why = blockedWhy(s, prompt);
  async function make(e: React.FormEvent) {
    e.preventDefault(); if (why || sending) return;
    setSending(true); setErr("");
    try {
      await api(`/workspaces/${ws}/images`, { method: "POST", body: JSON.stringify({ prompt, negative, size, steps, ...(seed.trim() ? { seed: Number(seed) } : {}) }) });
      await load();
    } catch (e) { setErr((e as Error).message); } finally { setSending(false); }
  }
  const inp = "w-full rounded border border-line bg-raised px-2 py-1";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <div role="dialog" aria-label="AI pictures" data-testid="image-generator" className="max-h-[85vh] w-[760px] max-w-[95vw] overflow-auto rounded-lg border border-line bg-panel p-4 text-sm" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">AI pictures</h2>
          <button aria-label="Close" className="text-mute hover:text-ink" onClick={onClose}>✕</button></div>
        {s && !s.ready && <p className="mb-3 rounded border border-line bg-raised p-2" data-testid="image-not-ready">
          <b>Not set up on this computer.</b> {s.reason}. Pictures are made on the computer running DataYade, on an NVIDIA graphics card;
          see <code>docs/GPU_PC_SETUP.md</code> in the DataYade folder.</p>}
        <form onSubmit={make} className="space-y-2">
          <textarea aria-label="Describe the picture" className={inp} rows={3} maxLength={500} placeholder="e.g. a cosy podcast studio with warm lights, two microphones, photo"
            value={prompt} onChange={e => setPrompt(e.target.value)} />
          <input aria-label="Leave out" className={inp} maxLength={300} placeholder="Leave out (optional), e.g. text, blurry, watermark" value={negative} onChange={e => setNegative(e.target.value)} />
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select aria-label="Size" className="rounded border border-line bg-raised px-1.5 py-1" value={size} onChange={e => setSize(e.target.value)}>
              {SIZES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
            <label className="flex items-center gap-1" title="More steps: more detail, slower">Steps
              <input aria-label="Steps" type="number" min={10} max={40} className="w-14 rounded border border-line bg-raised px-1 py-0.5" value={steps} onChange={e => setSteps(Number(e.target.value))} /></label>
            <label className="flex items-center gap-1" title="The same seed and prompt make the same picture">Seed
              <input aria-label="Seed" inputMode="numeric" className="w-28 rounded border border-line bg-raised px-1 py-0.5" placeholder="random" value={seed} onChange={e => setSeed(e.target.value.replace(/\D/g, ""))} /></label>
            <button className="ml-auto rounded border border-accent px-3 py-1 text-accent disabled:opacity-40" disabled={!!why || sending} title={why || undefined}>{sending ? "Sending…" : "Make picture"}</button>
          </div>
          <p className="text-xs text-mute">{s ? allowanceText(s.used, s.limit) + ". " : ""}Made with Stable Diffusion 1.5 on this server ({s?.licence ?? "licence"}: no harmful or illegal uses).</p>
        </form>
        {err && <p role="alert" className="mt-2 text-accent">{err}</p>}
        {s && s.jobs.length > 0 && <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3" data-testid="image-jobs">
          {s.jobs.map(j => <figure key={j.id} className="rounded border border-line p-1 text-xs" data-testid="image-job" data-status={j.status}>
            {j.status === "ready" && j.asset_id && token
              /* eslint-disable-next-line @next/next/no-img-element */
              ? <img src={`${BASE}/workspaces/${ws}/assets/${j.asset_id}/content?t=${token}`} alt={j.prompt} className="w-full rounded" style={{ aspectRatio: `${j.width} / ${j.height}` }} />
              : <div className="flex w-full items-center justify-center rounded bg-raised p-2 text-center text-mute" style={{ aspectRatio: `${j.width} / ${j.height}` }}>{jobState(j)}</div>}
            <figcaption className="mt-1 line-clamp-2" title={j.prompt}>{j.prompt}</figcaption>
            <div className="flex items-center gap-2 text-mute">{j.status === "ready" ? jobState(j) : ""}<span>seed {j.seed}</span>
              <button type="button" className="ml-auto underline hover:text-ink" onClick={() => { setPrompt(j.prompt); setNegative(j.negative); setSeed(String(j.seed)); setSteps(j.steps);
                setSize(j.width > j.height ? "landscape" : j.height > j.width ? "portrait" : "square"); }}>Reuse</button></div>
          </figure>)}</div>}
        <p className="mt-3 text-xs text-mute">Finished pictures are in the media library, tagged “ai”, ready to use in a project.</p>
      </div>
    </div>
  );
}
