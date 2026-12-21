"use client";
import { useEffect, useState } from "react";
import { Waiting, waitingText } from "@/lib/lobby";

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/** Waiting room for hosts and co-hosts: switch it on or off, let guests in or turn them away. */
export default function LobbyPanel({ base, call, onCohostLink }: { base: string; call: Call; onCohostLink?: () => Promise<string> }) {
  const [on, setOn] = useState(false);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [err, setErr] = useState("");
  const [cohostLink, setCohostLink] = useState("");

  useEffect(() => {
    let stop = false;
    const load = () => call<{ waiting_room: boolean; waiting: Waiting[] }>(`${base}/lobby`)
      .then(r => { if (!stop) { setOn(r.waiting_room); setWaiting(r.waiting); setErr(""); } })
      .catch(e => { if (!stop) setErr((e as Error).message); });
    load();
    const t = window.setInterval(load, 3000);
    return () => { stop = true; clearInterval(t); };
  }, [base, call]);

  async function decide(id: string, d: "admit" | "deny") {
    setWaiting(w => w.filter(x => x.id !== id));
    try { await call(`${base}/lobby/${id}/${d}`, { method: "POST" }); } catch (e) { setErr((e as Error).message); }
  }

  return (
    <section className="space-y-2 rounded border border-line p-2" data-testid="lobby">
      <div className="flex items-center justify-between">
        <span className="uppercase tracking-wide text-mute">Waiting room</span>
        <label className="flex items-center gap-1"><input type="checkbox" aria-label="Waiting room" checked={on}
          onChange={async e => { const v = e.target.checked; setOn(v); try { await call(`${base}/settings`, { method: "PATCH", body: JSON.stringify({ waiting_room: v }) }); } catch (x) { setOn(!v); setErr((x as Error).message); } }} />
          {on ? "On" : "Off"}</label>
      </div>
      <p className="text-mute">{on ? "Guests wait here until you let them in." : "Guests with a link join straight away."}</p>
      {waiting.length > 0 && <p role="status" className="font-medium text-ink">{waitingText(waiting.map(w => w.name))}</p>}
      <ul className="space-y-1">
        {waiting.map(w => <li key={w.id} className="flex items-center gap-2">
          <span className="truncate">{w.name}</span>
          <button className="ml-auto rounded bg-ok px-2 text-black" aria-label={`Let ${w.name} in`} onClick={() => decide(w.id, "admit")}>Let in</button>
          <button className="rounded border border-line px-2" aria-label={`Turn ${w.name} away`} onClick={() => decide(w.id, "deny")}>Turn away</button>
        </li>)}
      </ul>
      {onCohostLink && <div className="space-y-1">
        <button className="underline" onClick={async () => { try { setCohostLink(await onCohostLink()); } catch (e) { setErr((e as Error).message); } }}>Make a co-host link</button>
        {cohostLink && <><input readOnly aria-label="Co-host link" value={cohostLink} className="w-full rounded border border-line bg-raised p-1.5" onFocus={e => e.currentTarget.select()} />
          <p className="text-mute">A co-host skips the waiting room, can let guests in, remove guests and change the stage. Shown once; revoke it to take those powers away.</p></>}
      </div>}
      {err && <p role="alert" className="text-accent">{err}</p>}
    </section>
  );
}
