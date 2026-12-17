"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import StudioRoom, { RoomInfo } from "@/components/StudioRoom";
import { BASE } from "@/lib/api";

export default function GuestJoin() {
  const { token } = useParams<{ token: string }>();
  const [name, setName] = useState("");
  const [info, setInfo] = useState<RoomInfo | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await fetch(`${BASE}/guest/join`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, name }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Could not join");
      setInfo(j);
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  if (info) return <StudioRoom info={info} role="guest" />;
  return (
    <main className="grid min-h-screen place-items-center p-6">
      <form onSubmit={go} className="w-full max-w-sm space-y-4 rounded-xl border border-line bg-panel p-8">
        <h1 className="text-xl font-semibold">Join the studio</h1>
        <p className="text-sm text-mute">You have been invited as a guest. Pick a display name to continue.</p>
        <input aria-label="Your name" required maxLength={60} value={name} onChange={e => setName(e.target.value)} placeholder="Your name" className="w-full rounded-md border border-line bg-raised px-3 py-2 text-sm" />
        {err && <p role="alert" className="text-sm text-accent">{err}</p>}
        <button disabled={busy || !name.trim()} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : "Continue"}</button>
      </form>
    </main>
  );
}
