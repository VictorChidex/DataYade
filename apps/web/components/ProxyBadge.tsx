"use client";
import { useState } from "react";
import { api, type Asset } from "@/lib/api";
import { proxyBadge } from "@/lib/media";

/** "Preview…" while a large video's light copy is being made; "Preview copy failed" with a Retry button (editors) when it failed. */
export default function ProxyBadge({ ws, asset, canRetry, onChanged }: { ws: string; asset: Asset; canRetry: boolean; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const b = proxyBadge(asset);
  if (!b) return null;
  async function retry() {
    setBusy(true); setErr("");
    try { await api(`/workspaces/${ws}/assets/${asset.id}/proxy/retry`, { method: "POST" }); onChanged(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  return (
    <span className="inline-flex shrink-0 items-center gap-1" data-testid="proxy-badge" data-state={asset.meta?.proxy ?? "pending"}>
      <span title={err || b.title} className={`whitespace-nowrap rounded px-1 text-[10px] font-semibold ${b.tone === "bad" ? "bg-red-500/20 text-red-300" : "bg-amber-500/20 text-amber-300"}`}>{b.label}</span>
      {b.tone === "bad" && canRetry && <button disabled={busy} onClick={retry} aria-label={`Retry the preview copy of ${asset.filename}`}
        className="text-[10px] text-accent hover:underline disabled:opacity-50">{busy ? "…" : "Retry"}</button>}
    </span>
  );
}
