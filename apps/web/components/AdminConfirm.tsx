"use client";
// The "confirm it's you" prompt for admin changes (see lib/adminConfirm).
import { useEffect, useRef, useState } from "react";
import { Creds, setAsker } from "@/lib/adminConfirm";

export default function AdminConfirm() {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [pw, setPw] = useState(""); const [code, setCode] = useState("");
  const done = useRef<((c: Creds | null) => void) | null>(null);

  useEffect(() => {
    setAsker(err => new Promise(resolve => { done.current = resolve; setError(err); setPw(""); setCode(""); setOpen(true); }));
    return () => setAsker(null);
  }, []);
  const finish = (c: Creds | null) => { setOpen(false); done.current?.(c); done.current = null; };
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60" role="dialog" aria-modal="true" aria-label="Confirm it's you" data-testid="admin-confirm">
      <form className="w-80 space-y-3 rounded-xl border border-line bg-panel p-5 text-sm" onSubmit={e => { e.preventDefault(); finish({ password: pw, code: code.trim() }); }}>
        <h2 className="font-medium">Confirm it&apos;s you</h2>
        <p className="text-xs text-mute">Admin changes need your password again. You won&apos;t be asked again for 10 minutes on this page.</p>
        <input autoFocus required type="password" autoComplete="current-password" value={pw} onChange={e => setPw(e.target.value)} placeholder="Password" aria-label="Password" className="w-full rounded border border-line bg-raised px-2 py-1" />
        <input value={code} onChange={e => setCode(e.target.value)} placeholder="Authenticator code (if 2-step is on)" aria-label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" className="w-full rounded border border-line bg-raised px-2 py-1" />
        {error && <p className="text-xs text-accent">{error}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" className="rounded border border-line px-3 py-1" onClick={() => finish(null)}>Cancel</button>
          <button className="rounded bg-accent px-3 py-1 font-medium text-black">Confirm</button>
        </div>
      </form>
    </div>
  );
}
