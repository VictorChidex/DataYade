"use client";
import { useCallback, useEffect, useState } from "react";
import { api, Workspace } from "@/lib/api";

type Member = { user_id: string; name: string; email: string; role: string };
type Pending = { id: string; email: string; role: string };
const RANK: Record<string, number> = { viewer: 1, editor: 2, admin: 3, owner: 4 };

export default function TeamPanel({ ws, me, onCreated }: { ws: Workspace; me: string; onCreated: () => void }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [pending, setPending] = useState<Pending[]>([]);
  const [email, setEmail] = useState(""); const [role, setRole] = useState("editor");
  const [link, setLink] = useState(""); const [err, setErr] = useState("");
  const [team, setTeam] = useState("");
  const canAdmin = RANK[ws.role] >= 3, isOwner = ws.role === "owner";

  const load = useCallback(async () => {
    setErr("");
    try {
      setMembers(await api<Member[]>(`/workspaces/${ws.id}/members`));
      setPending(canAdmin ? await api<Pending[]>(`/workspaces/${ws.id}/invitations`) : []);
    } catch (e) { setErr((e as Error).message); }
  }, [ws.id, canAdmin]);
  useEffect(() => { load(); setLink(""); }, [load]);

  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); } catch (e) { setErr((e as Error).message); } };
  const inp = "rounded-md bg-raised border border-line px-3 py-2 text-sm";

  return (
    <section aria-label="Team">
      <h2 className="mb-3 text-sm font-medium text-mute uppercase tracking-wide">Team · {ws.name}</h2>
      <form className="mb-4 flex gap-2" onSubmit={async e => { e.preventDefault(); await run(() => api("/workspaces", { method: "POST", body: JSON.stringify({ name: team }) })); setTeam(""); onCreated(); }}>
        <input required value={team} onChange={e => setTeam(e.target.value)} placeholder="New team workspace name" className={inp} />
        <button className="rounded-md border border-line px-4 text-sm hover:border-accent">Create team</button>
      </form>
      {ws.kind === "personal" ? <p className="text-sm text-mute">This is your personal workspace. Create a team workspace to invite people.</p> : (<>
        {canAdmin && (
          <form className="mb-4 flex flex-wrap gap-2" onSubmit={e => { e.preventDefault(); run(async () => {
            const r = await api<{ path: string }>(`/workspaces/${ws.id}/invitations`, { method: "POST", body: JSON.stringify({ email, role }) });
            setLink(`${location.origin}${r.path}`); setEmail("");
          }); }}>
            <input required type="email" aria-label="Invite email" value={email} onChange={e => setEmail(e.target.value)} placeholder="person@example.com" className={inp} />
            <select aria-label="Invite role" value={role} onChange={e => setRole(e.target.value)} className={inp}>
              <option value="viewer">Viewer</option><option value="editor">Editor</option>{isOwner && <option value="admin">Admin</option>}</select>
            <button className="rounded-md bg-accent px-4 text-sm font-medium text-black">Invite</button>
          </form>)}
        {link && <div className="mb-4 rounded-md border border-line bg-panel p-3 text-xs space-y-1"><div className="text-mute">Invitation link (shown once, also emailed):</div>
          <input readOnly aria-label="Invitation link" value={link} onFocus={e => e.currentTarget.select()} className="w-full rounded border border-line bg-raised p-1.5" /></div>}
        <ul className="space-y-1 text-sm" aria-label="Members">
          {members.map(m => {
            const mine = m.user_id === me;
            const manage = !mine && (isOwner || (ws.role === "admin" && RANK[m.role] <= 2));
            return (
              <li key={m.user_id} className="flex items-center gap-3 rounded border border-line bg-panel px-3 py-2">
                <span className="flex-1 truncate">{m.name || m.email} <span className="text-mute">{m.name ? m.email : ""}{mine ? " (you)" : ""}</span></span>
                {manage ? <select aria-label={`Role of ${m.email}`} value={m.role} className={inp + " !py-1"} onChange={e => run(() => api(`/workspaces/${ws.id}/members/${m.user_id}`, { method: "PATCH", body: JSON.stringify({ role: e.target.value }) }))}>
                  <option value="viewer">Viewer</option><option value="editor">Editor</option>{isOwner && <><option value="admin">Admin</option><option value="owner">Owner</option></>}</select>
                  : <span className="text-xs uppercase text-mute">{m.role}</span>}
                {(manage || mine) && <button className="text-xs text-accent hover:underline" onClick={() => confirm(mine ? "Leave this workspace?" : `Remove ${m.email}?`) && run(() => api(`/workspaces/${ws.id}/members/${m.user_id}`, { method: "DELETE" }))}>{mine ? "Leave" : "Remove"}</button>}
              </li>);
          })}
        </ul>
        {pending.length > 0 && <><div className="mt-4 mb-1 text-xs uppercase text-mute">Pending invitations</div>
          <ul className="space-y-1 text-sm">{pending.map(p => <li key={p.id} className="flex items-center gap-3 rounded border border-dashed border-line px-3 py-1.5"><span className="flex-1">{p.email} <span className="text-mute">as {p.role}</span></span>
            <button className="text-xs text-accent hover:underline" onClick={() => run(() => api(`/workspaces/${ws.id}/invitations/${p.id}`, { method: "DELETE" }))}>Revoke</button></li>)}</ul></>}
      </>)}
      {err && <p role="alert" className="mt-2 text-sm text-accent">{err}</p>}
    </section>
  );
}
