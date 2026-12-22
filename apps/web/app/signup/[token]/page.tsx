"use client";
// The emailed sign-up link: creates the account and signs in (once).
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { api, setToken } from "@/lib/api";

export default function FinishSignup() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const [err, setErr] = useState("");
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true; // single-use link: never submit twice (React strict mode)
    api<{ access_token: string }>("/auth/register/complete", { method: "POST", body: JSON.stringify({ token }) }).then(r => {
      setToken(r.access_token);
      const next = localStorage.getItem("dy_signup_next"); localStorage.removeItem("dy_signup_next");
      router.replace(next && /^\/[a-z]/.test(next) ? next : "/dashboard"); // same-site paths only
    }, e => setErr((e as Error).message));
  }, [token, router]);
  return (
    <AuthCard title="Finish signing up">
      {err ? <p role="alert" className="text-sm text-accent">{err}</p> : <p className="text-sm text-mute">Creating your account…</p>}
      {err && <Link href="/" className="block text-center text-xs text-mute hover:text-ink">Go to sign in</Link>}
    </AuthCard>
  );
}
