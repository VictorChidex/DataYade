"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { api } from "@/lib/api";

export default function Verify() {
  const { token } = useParams<{ token: string }>();
  const [state, setState] = useState<"working" | "ok" | "bad">("working");
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true; // single-use token: never submit twice (React strict mode)
    api("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) }).then(() => setState("ok"), () => setState("bad"));
  }, [token]);
  return (
    <AuthCard title="Email verification">
      {state === "working" && <p className="text-sm text-mute">Checking your link…</p>}
      {state === "ok" && <p role="status" className="text-sm">Your email address is confirmed.</p>}
      {state === "bad" && <p role="alert" className="text-sm text-accent">This link is invalid or has expired. Sign in and choose “Resend email” on your dashboard.</p>}
      <Link href="/dashboard" className="block text-center text-xs text-mute hover:text-ink">Go to dashboard</Link>
    </AuthCard>
  );
}
