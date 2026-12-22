"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, setToken } from "@/lib/api";

export default function Login() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [f, setF] = useState({ email: "", password: "", name: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [deleted, setDeleted] = useState(false);
  const [mfa, setMfa] = useState<{ token: string; code: string } | null>(null);
  const [sent, setSent] = useState("");
  useEffect(() => { setDeleted(new URLSearchParams(location.search).has("deleted")); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      let r: { access_token?: string; mfa_required?: boolean; mfa_token?: string };
      if (mfa) r = await api(`/auth/login/2fa`, { method: "POST", body: JSON.stringify({ mfa_token: mfa.token, code: mfa.code }) });
      else if (mode === "register") {
        const s = await api<{ message: string }>(`/auth/register`, { method: "POST", body: JSON.stringify(f) });
        // the link may open in another tab: carry "where to go next" (e.g. an invite) over in localStorage
        const next = sessionStorage.getItem("dy_next"); if (next) localStorage.setItem("dy_signup_next", next);
        setSent(s.message); setF(x => ({ ...x, password: "" })); return;
      }
      else r = await api(`/auth/login`, { method: "POST", body: JSON.stringify({ email: f.email, password: f.password }) });
      if (r.mfa_required) { setMfa({ token: r.mfa_token!, code: "" }); setF(x => ({ ...x, password: "" })); return; }
      setToken(r.access_token!);
      const next = sessionStorage.getItem("dy_next"); sessionStorage.removeItem("dy_next");
      router.push(next && /^\/[a-z]/.test(next) ? next : "/dashboard"); // same-site paths only
    } catch (x) { setErr((x as Error).message); if (mfa && /sign in again/i.test((x as Error).message)) setMfa(null); } finally { setBusy(false); }
  }
  const input = "w-full rounded-md bg-raised border border-line px-3 py-2 text-sm outline-none focus:border-accent";
  return (
    <main className="min-h-screen grid place-items-center p-6">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-xl border border-line bg-panel p-8">
        <h1 className="text-xl font-semibold">DataYade <span className="text-accent">Studio</span></h1>
        {deleted && <p role="status" className="rounded border border-line bg-raised p-2 text-sm">Your account and its data were deleted.</p>}
        {sent ? <>
          <p role="status" className="text-sm" data-testid="signup-sent">{sent}</p>
          <p className="text-xs text-mute">Sent to {f.email}. Nothing there after a few minutes? Check spam, or try again.</p>
          <button type="button" onClick={() => { setSent(""); setMode("login"); }} className="w-full text-xs text-mute hover:text-ink">Back to sign in</button>
        </> : mfa ? <>
          <p className="text-sm text-mute">Two-step verification: enter the 6-digit code from your authenticator app, or one of your recovery codes.</p>
          <input className={input} aria-label="Verification code" autoFocus required autoComplete="one-time-code" inputMode="text" maxLength={20} placeholder="123456" value={mfa.code} onChange={e => setMfa({ ...mfa, code: e.target.value })} />
          {err && <p role="alert" className="text-sm text-accent">{err}</p>}
          <button disabled={busy || !mfa.code.trim()} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : "Verify"}</button>
          <button type="button" onClick={() => { setMfa(null); setErr(""); }} className="w-full text-xs text-mute hover:text-ink">Back</button>
        </> : <>
        <p className="text-sm text-mute">{mode === "login" ? "Sign in to your workspace" : "Create your account"}</p>
        {mode === "register" && <input className={input} placeholder="Name" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />}
        <input className={input} type="email" required placeholder="Email" value={f.email} onChange={e => setF({ ...f, email: e.target.value })} />
        <input className={input} type="password" required minLength={10} placeholder="Password (10+ characters)" autoComplete={mode === "login" ? "current-password" : "new-password"} value={f.password} onChange={e => setF({ ...f, password: e.target.value })} />
        {err && <p role="alert" className="text-sm text-accent">{err}</p>}
        <button disabled={busy} className="w-full rounded-md bg-accent py-2 text-sm font-medium text-black disabled:opacity-50">{busy ? "…" : mode === "login" ? "Sign in" : "Create account"}</button>
        {mode === "login" && <Link href="/forgot-password" className="block text-center text-xs text-mute hover:text-ink">Forgot your password?</Link>}
        <button type="button" onClick={() => setMode(mode === "login" ? "register" : "login")} className="w-full text-xs text-mute hover:text-ink">
          {mode === "login" ? "Need an account? Register" : "Have an account? Sign in"}
        </button>
        </>}
        <p className="text-center text-xs text-mute">By creating an account you agree we store your data as described in the <a className="underline" href="/privacy">privacy notice</a>.</p>
      </form>
    </main>
  );
}
