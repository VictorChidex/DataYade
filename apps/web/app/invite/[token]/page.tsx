"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { api, ensureSession } from "@/lib/api";

export default function Invite() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => { ensureSession().then(setSignedIn); }, []);
  async function accept() {
    setBusy(true); setErr("");
    try { await api("/invitations/accept", { method: "POST", body: JSON.stringify({ token }) }); router.push("/dashboard"); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }
  function toLogin() { sessionStorage.setItem("dy_next", `/invite/${token}`); router.push("/"); }
  return (
    <AuthCard title="Join a workspace">
      {signedIn === null && <p className="text-sm text-mute">…</p>}
      {signedIn === false && <>
        <p className="text-sm text-mute">Sign in (or create an account) using the email address this invitation was sent to, then you will return here.</p>
        <button onClick={toLogin} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black">Sign in to continue</button></>}
      {signedIn && <>
        <p className="text-sm text-mute">Accept this invitation with your current account.</p>
        {err && <p role="alert" className="text-sm text-accent">{err}</p>}
        <button disabled={busy} onClick={accept} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : "Accept invitation"}</button></>}
      <Link href="/dashboard" className="block text-center text-xs text-mute hover:text-ink">Cancel</Link>
    </AuthCard>
  );
}
