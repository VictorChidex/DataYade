"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import AuthCard, { inputCls } from "@/components/AuthCard";
import { api } from "@/lib/api";

export default function Reset() {
  const { token } = useParams<{ token: string }>();
  const [pw, setPw] = useState(""); const [done, setDone] = useState(false); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try { await api("/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password: pw }) }); setDone(true); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  return (
    <AuthCard title="Choose a new password">
      {done ? <p role="status" className="text-sm">Password changed. All devices were signed out. <Link className="text-accent underline" href="/">Sign in</Link></p> : (
        <form onSubmit={go} className="space-y-4">
          <input className={inputCls} type="password" required minLength={10} aria-label="New password" placeholder="New password (10+ characters)" autoComplete="new-password" value={pw} onChange={e => setPw(e.target.value)} />
          {err && <p role="alert" className="text-sm text-accent">{err}</p>}
          <button disabled={busy} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : "Change password"}</button>
        </form>)}
    </AuthCard>
  );
}
