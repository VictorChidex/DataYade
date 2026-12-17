"use client";
import Link from "next/link";
import { useState } from "react";
import AuthCard, { inputCls } from "@/components/AuthCard";
import { api } from "@/lib/api";

export default function Forgot() {
  const [email, setEmail] = useState(""); const [sent, setSent] = useState(false); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    try { await api("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }); setSent(true); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  return (
    <AuthCard title="Reset your password">
      {sent ? <p role="status" className="text-sm text-mute">If an account exists for that address, a reset link is on its way. It expires in one hour.</p> : (
        <form onSubmit={go} className="space-y-4">
          <input className={inputCls} type="email" required aria-label="Email" placeholder="Your account email" value={email} onChange={e => setEmail(e.target.value)} />
          {err && <p role="alert" className="text-sm text-accent">{err}</p>}
          <button disabled={busy} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : "Send reset link"}</button>
        </form>)}
      <Link href="/" className="block text-center text-xs text-mute hover:text-ink">Back to sign in</Link>
    </AuthCard>
  );
}
