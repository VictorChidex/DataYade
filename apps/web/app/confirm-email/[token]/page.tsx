"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import AuthCard from "@/components/AuthCard";
import { api, setToken } from "@/lib/api";

export default function ConfirmEmail() {
  const { token } = useParams<{ token: string }>();
  const [state, setState] = useState<"working" | "ok" | string>("working");
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true; // single-use link: never submit twice (React strict mode)
    api("/auth/confirm-email-change", { method: "POST", body: JSON.stringify({ token }) }).then(() => { setToken(null); setState("ok"); }, e => setState((e as Error).message));
  }, [token]);
  return (
    <AuthCard title="Confirm new email">
      {state === "working" && <p className="text-sm text-mute">Checking your link…</p>}
      {state === "ok" && <p role="status" className="text-sm">Your email address was changed. For your safety every device was signed out; sign in again with the new address.</p>}
      {state !== "working" && state !== "ok" && <p role="alert" className="text-sm text-accent">{state}</p>}
      <Link href="/" className="block text-center text-xs text-mute hover:text-ink">Go to sign in</Link>
    </AuthCard>
  );
}
