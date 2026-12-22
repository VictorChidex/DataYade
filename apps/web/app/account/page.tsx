"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, download, ensureSession, setToken, Workspace } from "@/lib/api";
import SystemCheck from "@/components/SystemCheck";

type Me = { id: string; email: string; name: string; email_verified: boolean; two_factor?: boolean };
type Sess = { id: string; started: string; last_active: string; ip: string; device: string };
type Check = { erase: { id: string; name: string }[]; leave: { id: string; name: string }[]; blockers: { workspace: string; name: string; members: number }[] };

const card = "space-y-3 rounded-xl border border-line bg-panel p-5";
const inp = "w-full rounded border border-line bg-raised p-2 text-sm";
const btn = "rounded border border-line px-3 py-1.5 text-sm hover:border-accent";
const danger = "rounded bg-accent px-3 py-1.5 text-sm font-medium text-black disabled:opacity-40";

export default function Account() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [name, setName] = useState("");
  const [sessions, setSessions] = useState<Sess[]>([]);
  const [teams, setTeams] = useState<Workspace[]>([]);
  const [check, setCheck] = useState<Check | null>(null);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [pw, setPw] = useState(""); const [confirm, setConfirm] = useState("");
  const [delCode, setDelCode] = useState("");
  const [mfaSetup, setMfaSetup] = useState<{ secret: string; uri: string; qr?: string; code: string } | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [sec, setSec] = useState({ password: "", code: "" });
  const [pwf, setPwf] = useState({ current: "", next: "", again: "", code: "" });
  const [em, setEm] = useState({ email: "", password: "", code: "" });
  const [teamDel, setTeamDel] = useState<{ ws: Workspace; pw: string; confirm: string; code: string } | null>(null);

  const load = useCallback(async () => {
    if (!(await ensureSession())) { router.replace("/"); return; }
    const [m, s, w, c] = await Promise.all([api<Me>("/auth/me"), api<Sess[]>("/auth/sessions"), api<Workspace[]>("/workspaces"), api<Check>("/account/deletion-check")]);
    setMe(m); setName(m.name); setSessions(s); setTeams(w.filter(x => x.kind === "team" && x.role === "owner")); setCheck(c);
  }, [router]);
  useEffect(() => { load().catch(e => setErr((e as Error).message)); }, [load]);

  const run = async (fn: () => Promise<void>, ok = "") => {
    setBusy(true); setErr(""); setMsg("");
    try { await fn(); if (ok) setMsg(ok); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  if (!me) return <main className="p-8 text-sm text-mute">{err || "Loading…"}</main>;
  return (
    <main className="mx-auto max-w-2xl space-y-5 p-6 text-sm">
      <div className="flex items-center"><h1 className="text-xl font-semibold">Account &amp; privacy</h1><Link href="/dashboard" className="ml-auto text-mute hover:text-ink">← Dashboard</Link></div>
      {msg && <p role="status" className="rounded border border-line bg-raised p-2">{msg}</p>}
      {err && <p role="alert" className="rounded border border-accent p-2 text-accent">{err}</p>}

      <section className={card} aria-label="Profile">
        <h2 className="font-medium">Profile</h2>
        <p className="text-mute">{me.email} {me.email_verified ? "· verified" : "· not verified yet"}</p>
        <form className="flex gap-2" onSubmit={e => { e.preventDefault(); run(async () => { const u = await api<Me>("/account/profile", { method: "PATCH", body: JSON.stringify({ name }) }); setMe(u); }, "Name saved."); }}>
          <input aria-label="Display name" className={inp} value={name} maxLength={120} required onChange={e => setName(e.target.value)} />
          <button className={btn} disabled={busy}>Save</button>
        </form>
      </section>


      <section className={card} aria-label="Change password">
        <h2 className="font-medium">Change password</h2>
        <p className="text-mute">At least 10 characters, not a common password, and not containing your name or email. Your other devices are signed out; this one stays signed in.</p>
        <form className="space-y-2" onSubmit={e => { e.preventDefault();
          if (pwf.next !== pwf.again) { setErr("The new passwords don't match"); setMsg(""); return; }
          run(async () => {
            const r = await api<{ access_token: string }>("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: pwf.current, new_password: pwf.next, code: pwf.code }) });
            setToken(r.access_token); setPwf({ current: "", next: "", again: "", code: "" }); setSessions(await api<Sess[]>("/auth/sessions"));
          }, "Password changed. Your other devices were signed out."); }}>
          <input aria-label="Current password" type="password" required autoComplete="current-password" className={inp} placeholder="Current password" value={pwf.current} onChange={e => setPwf({ ...pwf, current: e.target.value })} />
          <input aria-label="New password" type="password" required minLength={10} autoComplete="new-password" className={inp} placeholder="New password (10+ characters)" value={pwf.next} onChange={e => setPwf({ ...pwf, next: e.target.value })} />
          <input aria-label="Repeat new password" type="password" required minLength={10} autoComplete="new-password" className={inp} placeholder="Repeat new password" value={pwf.again} onChange={e => setPwf({ ...pwf, again: e.target.value })} />
          {me.two_factor && <input aria-label="Authenticator code to change password" required className={inp} placeholder="Authenticator or recovery code" autoComplete="one-time-code" value={pwf.code} onChange={e => setPwf({ ...pwf, code: e.target.value })} />}
          <button className={btn} disabled={busy}>Change password</button>
        </form>
        <p className="text-xs text-mute">Forgot it? Sign out and use “Forgot your password?” on the sign-in page.</p>
      </section>

      <section className={card} aria-label="Two-step verification">
        <h2 className="font-medium">Two-step verification {me.two_factor ? <span className="ml-2 rounded bg-ok px-2 py-0.5 text-[10px] uppercase text-black">on</span> : <span className="ml-2 rounded bg-raised px-2 py-0.5 text-[10px] uppercase text-mute">off</span>}</h2>
        {recovery && <div role="status" className="space-y-2 rounded border border-accent p-3" data-testid="recovery-codes">
          <p><b>Save these recovery codes now.</b> Each works once if you lose your phone. They will not be shown again.</p>
          <pre className="select-all font-mono text-sm">{recovery.join("\n")}</pre>
          <div className="flex gap-2"><button className={btn} onClick={() => navigator.clipboard?.writeText(recovery.join("\n"))}>Copy</button><button className={btn} onClick={() => setRecovery(null)}>I saved them</button></div>
        </div>}
        {!me.two_factor && !mfaSetup && <>
          <p className="text-mute">Ask for a code from an authenticator app (Google Authenticator, Authy, 1Password, Aegis…) as well as your password when you sign in.</p>
          <form className="flex gap-2" onSubmit={e => { e.preventDefault(); run(async () => { const r = await api<{ secret: string; uri: string; qr?: string }>("/auth/2fa/setup", { method: "POST", body: JSON.stringify({ password: sec.password }) }); setMfaSetup({ ...r, code: "" }); setSec({ password: "", code: "" }); }); }}>
            <input aria-label="Password to set up two-step" type="password" autoComplete="current-password" className={inp} placeholder="Your password" value={sec.password} onChange={e => setSec({ ...sec, password: e.target.value })} />
            <button className={btn} disabled={busy || !sec.password}>Set up</button></form></>}
        {mfaSetup && <form className="space-y-2" onSubmit={e => { e.preventDefault(); run(async () => { const r = await api<{ recovery_codes: string[] }>("/auth/2fa/enable", { method: "POST", body: JSON.stringify({ code: mfaSetup.code }) }); setRecovery(r.recovery_codes); setMfaSetup(null); await load(); }, "Two-step verification is on."); }}>
          <p>1. In your authenticator app choose “scan a QR code” and point your phone at this code:</p>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {mfaSetup.qr?.startsWith("data:image/png;base64,") && <img src={mfaSetup.qr} alt="QR code for your authenticator app" width={180} height={180} className="rounded bg-white" data-testid="totp-qr" style={{ imageRendering: "pixelated" }} />}
          <p className="text-mute">Can't scan? Choose “enter a setup key” and type this key (or open it on your phone: <a className="underline" href={mfaSetup.uri}>setup link</a>):</p>
          <p className="select-all break-all rounded bg-raised p-2 font-mono text-sm" data-testid="totp-secret">{mfaSetup.secret}</p>
          <p>2. Enter the 6-digit code the app shows to confirm:</p>
          <div className="flex gap-2"><input aria-label="Code from your app" className={inp} inputMode="numeric" autoComplete="one-time-code" maxLength={8} placeholder="123456" value={mfaSetup.code} onChange={e => setMfaSetup({ ...mfaSetup, code: e.target.value })} />
            <button className={btn} disabled={busy || !mfaSetup.code}>Turn on</button><button type="button" className={btn} onClick={() => setMfaSetup(null)}>Cancel</button></div>
        </form>}
        {me.two_factor && <form className="space-y-2" onSubmit={e => e.preventDefault()}>
          <input aria-label="Password" type="password" autoComplete="current-password" className={inp} placeholder="Your password" value={sec.password} onChange={e => setSec({ ...sec, password: e.target.value })} />
          <input aria-label="Authenticator or recovery code" className={inp} placeholder="Code from your app (or a recovery code)" autoComplete="one-time-code" value={sec.code} onChange={e => setSec({ ...sec, code: e.target.value })} />
          <div className="flex gap-2">
            <button className={btn} disabled={busy || !sec.password || !sec.code} onClick={() => run(async () => { const r = await api<{ recovery_codes: string[] }>("/auth/2fa/recovery-codes", { method: "POST", body: JSON.stringify(sec) }); setRecovery(r.recovery_codes); setSec({ password: "", code: "" }); })}>New recovery codes</button>
            <button className={danger} disabled={busy || !sec.password || !sec.code} onClick={() => run(async () => { await api("/auth/2fa/disable", { method: "POST", body: JSON.stringify(sec) }); setSec({ password: "", code: "" }); await load(); }, "Two-step verification is off.")}>Turn off</button></div>
        </form>}
      </section>

      <section className={card} aria-label="Change email">
        <h2 className="font-medium">Change email</h2>
        <p className="text-mute">We send a link to the new address; nothing changes until you open it. Afterwards every device is signed out.</p>
        <form className="space-y-2" onSubmit={e => { e.preventDefault(); run(async () => { const r = await api<{ detail: string }>("/account/email", { method: "POST", body: JSON.stringify({ new_email: em.email, password: em.password, code: em.code }) }); setEm({ email: "", password: "", code: "" }); setMsg(r.detail); }); }}>
          <input aria-label="New email address" type="email" required className={inp} placeholder="New email address" value={em.email} onChange={e => setEm({ ...em, email: e.target.value })} />
          <input aria-label="Password to change email" type="password" required autoComplete="current-password" className={inp} placeholder="Your password" value={em.password} onChange={e => setEm({ ...em, password: e.target.value })} />
          {me.two_factor && <input aria-label="Authenticator code to change email" required className={inp} placeholder="Authenticator code" autoComplete="one-time-code" value={em.code} onChange={e => setEm({ ...em, code: e.target.value })} />}
          <button className={btn} disabled={busy}>Send confirmation link</button>
        </form>
      </section>

      <section className={card} aria-label="Sessions">
        <h2 className="font-medium">Where you&apos;re signed in</h2>
        <ul className="space-y-1">{sessions.map(s => <li key={s.id} className="text-mute">{s.device || "Unknown device"} · {s.ip || "?"} · started {new Date(s.started).toLocaleString()}</li>)}</ul>
        <button className={btn} disabled={busy} onClick={() => run(async () => { await api("/auth/logout-all", { method: "POST" }); setToken(null); router.replace("/"); })}>Sign out everywhere</button>
      </section>

      <SystemCheck card={card} btn={btn} />

      <section className={card} aria-label="Your data">
        <h2 className="font-medium">Download your data</h2>
        <p className="text-mute">A zip with your account and everything in the workspaces you belong to, as readable JSON. Passwords, session tokens and saved stream keys are never included.</p>
        <div className="flex gap-2">
          <button className={btn} disabled={busy} onClick={() => run(() => download("/account/export", "dataYade-export.zip"), "Export downloaded (without media files).")}>Download data</button>
          <button className={btn} disabled={busy} onClick={() => run(() => download("/account/export?media=true", "dataYade-export-with-media.zip"), "Export downloaded (with media files).")}>Download data + media files</button>
        </div>
        <p className="text-xs text-mute">Details on what we keep and for how long: <Link className="underline" href="/privacy">privacy notice</Link>.</p>
      </section>

      {teams.length > 0 && <section className={card} aria-label="Delete a team">
        <h2 className="font-medium">Delete a team</h2>
        <p className="text-mute">Permanently erases a team&apos;s projects, media, studios and members&apos; access to it. Only owners can do this.</p>
        {teams.map(t => <div key={t.id} className="flex items-center"><span>{t.name}</span><button className={`ml-auto ${btn}`} onClick={() => setTeamDel({ ws: t, pw: "", confirm: "", code: "" })}>Delete…</button></div>)}
        {teamDel && <form className="space-y-2 rounded border border-accent p-3" onSubmit={e => { e.preventDefault(); run(async () => {
          await api(`/account/workspaces/${teamDel.ws.id}/delete`, { method: "POST", body: JSON.stringify({ password: teamDel.pw, confirm: teamDel.confirm, code: teamDel.code }) });
          setTeamDel(null); await load(); }, "Team deleted."); }}>
          <p>This cannot be undone. Type <b>{teamDel.ws.name}</b> and your password.</p>
          <input aria-label="Team name to confirm" className={inp} value={teamDel.confirm} onChange={e => setTeamDel({ ...teamDel, confirm: e.target.value })} />
          <input aria-label="Password to delete team" type="password" autoComplete="current-password" className={inp} value={teamDel.pw} onChange={e => setTeamDel({ ...teamDel, pw: e.target.value })} />
          {me.two_factor && <input aria-label="Authenticator code for team deletion" className={inp} placeholder="Authenticator code" autoComplete="one-time-code" value={teamDel.code} onChange={e => setTeamDel({ ...teamDel, code: e.target.value })} />}
          <div className="flex gap-2"><button className={danger} disabled={busy || !teamDel.pw || !teamDel.confirm}>Delete team forever</button><button type="button" className={btn} onClick={() => setTeamDel(null)}>Cancel</button></div>
        </form>}
      </section>}

      <section className={`${card} border-accent`} aria-label="Delete account">
        <h2 className="font-medium text-accent">Delete my account</h2>
        {check && <ul className="list-disc space-y-1 pl-5 text-mute">
          <li>Erased for good (no undo, no grace period): your sign-in, {check.erase.length ? <>and the workspaces <b>{check.erase.map(x => x.name).join(", ")}</b> with all their media and projects</> : "and your data"}.</li>
          {check.leave.length > 0 && <li>You&apos;ll leave <b>{check.leave.map(x => x.name).join(", ")}</b>; files you uploaded there stay with the team.</li>}
          <li>Anything that is live on a stream right now is stopped.</li>
        </ul>}
        {check && check.blockers.length > 0
          ? <p role="alert" className="text-accent">You are the only owner of {check.blockers.map(b => `${b.name} (${b.members} other member${b.members > 1 ? "s" : ""})`).join(", ")}. Make someone else an owner, or delete the team above, before deleting your account.</p>
          : <form className="space-y-2" onSubmit={e => { e.preventDefault(); run(async () => { await api("/account/delete", { method: "POST", body: JSON.stringify({ password: pw, confirm, code: delCode }) }); setToken(null); router.replace("/?deleted=1"); }); }}>
            <input aria-label="Type your email to confirm" className={inp} placeholder={`Type ${me.email} to confirm`} value={confirm} onChange={e => setConfirm(e.target.value)} />
            <input aria-label="Password" type="password" autoComplete="current-password" className={inp} placeholder="Your password" value={pw} onChange={e => setPw(e.target.value)} />
            {me.two_factor && <input aria-label="Authenticator code for account deletion" className={inp} placeholder="Authenticator or recovery code" autoComplete="one-time-code" value={delCode} onChange={e => setDelCode(e.target.value)} />}
            <button className={danger} disabled={busy || !pw || confirm.trim().toLowerCase() !== me.email.toLowerCase()}>Delete my account forever</button>
          </form>}
      </section>
    </main>
  );
}
