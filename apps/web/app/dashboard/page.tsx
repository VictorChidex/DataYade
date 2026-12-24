"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import TeamPanel from "@/components/TeamPanel";
import WebinarsPanel from "@/components/WebinarsPanel";
import { uploadFile } from "@/lib/upload";
import { savePrefs, setPrefsPusher, syncPrefsFromAccount } from "@/lib/prefs";
import { TagEditor, TagManager } from "@/components/TagEditor";
import { resetText, usageMeters } from "@/lib/usage";
import UsageHistory from "@/components/UsageHistory";
import ActivityLog from "@/components/ActivityLog";
import BroadcastHistory from "@/components/BroadcastHistory";
import ImageGenerator from "@/components/ImageGenerator";
import AiVoice from "@/components/AiVoice";
import ContentCalendar from "@/components/ContentCalendar";
import NotificationBell from "@/components/NotificationBell";
import { ACTION_LABELS, needsReview, reviewActions, reviewBadge } from "@/lib/review";
import ProxyBadge from "@/components/ProxyBadge";
import FolderChips from "@/components/FolderChips";
import { MEDIA_DRAG, pickDropped, noMatchText, captionBadge, captionsPending, proxyWaiting, filterAssets, isMediaFilter, isMediaSort, MEDIA_FILTER_LABELS, MEDIA_SORT_LABELS, MediaFilter, MediaSort, sortAssets, tagCounts, tagQuery } from "@/lib/media";
import { ALL_FOLDERS, cleanFolder, filterSortProjects, folderList, inFolder, isSortKey, loadFolder, NO_FOLDER, PROJECT_DRAG, saveFolder, SORT_LABELS, SortKey, splitTemplates, validFolder, byType, typeCounts, typeLabel, TYPE_LABELS, ProjectType, TypeFilter } from "@/lib/projects";
import { api, Asset, ensureSession, Project, signOut, Usage, Workspace } from "@/lib/api";
import TemplatePreview from "@/components/TemplatePreview";

/** Choices for deleting old studio recordings (days; 0 = keep). Must match RETENTION_CHOICES in the API. */
const RETENTION = [0, 7, 14, 30, 60, 90, 180, 365];

export default function Dashboard() {
  const router = useRouter();
  const [ws, setWs] = useState<Workspace[]>([]);
  const [cur, setCur] = useState<string>("");
  const [allProjects, setProjects] = useState<Project[]>([]);
  const { projects, templates } = splitTemplates(allProjects);   // templates get their own row; folders, search and sort see projects only
  const [q, setQ] = useState("");
  const [mq, setMq] = useState(""); const [mk, setMk] = useState<MediaFilter>("all"); const [ms, setMs] = useState<MediaSort>("newest"); const [tagEdit, setTagEdit] = useState<string | null>(null); const [tagsOpen, setTagsOpen] = useState(false); const canEdit = ["owner", "admin", "editor"].includes(ws.find(x => x.id === cur)?.role ?? "");
  const [sort, setSort] = useState<SortKey>("recent");
  const [folder, setFolder] = useState(ALL_FOLDERS);
  const vf = validFolder(projects, folder), fl = folderList(projects);
  const [tf, setTf] = useState<TypeFilter>("all");
  const [onlyReview, setOnlyReview] = useState(false);
  const [reviewing, setReviewing] = useState<{ id: string; action: "request" | "changes"; note: string } | null>(null);
  const shown = filterSortProjects(byType(inFolder(projects, vf), tf), q, sort).filter(p => !onlyReview || p.review_status === "review");
  const [moving, setMoving] = useState<{ id: string; folder: string } | null>(null);
  const [folderEdit, setFolderEdit] = useState<string | null>(null);
  const [dropOn, setDropOn] = useState<string | null>(null);
  const [msgFolder, setMsgFolder] = useState("");
  useEffect(() => { if (cur) setFolder(loadFolder(localStorage, cur)); }, [cur]);
  const [mf, setMf] = useState(ALL_FOLDERS);
  const [mmove, setMmove] = useState<{ id: string; folder: string } | null>(null);
  useEffect(() => { if (cur) setMf(loadFolder(localStorage, cur, "media")); }, [cur]);
  const chooseMf = (f: string) => { setMf(f); if (cur) saveFolder(localStorage, cur, f, "media"); };
  const chooseFolder = (f: string) => { setFolder(f); setFolderEdit(null); if (cur) saveFolder(localStorage, cur, f); };
  useEffect(() => { let live = true;   // the account's preferences (as in the editor): they follow the person between browsers
    const put = (prefs: Record<string, unknown>) => api("/auth/me/editor-prefs", { method: "PUT", body: JSON.stringify(prefs) });
    syncPrefsFromAccount([], () => api("/auth/me/editor-prefs"), put).then(p => { if (!live) return; setPrefsPusher(put);
      if (isSortKey(p.projectSort)) setSort(p.projectSort); if (isMediaFilter(p.mediaFilter)) setMk(p.mediaFilter); if (isMediaSort(p.mediaSort)) setMs(p.mediaSort); });
    return () => { live = false; setPrefsPusher(null); }; }, []);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [history, setHistory] = useState(false);
  const [activity, setActivity] = useState(false);
  const [casts, setCasts] = useState(false);
  const [pics, setPics] = useState(false);
  const [voice, setVoice] = useState(false);
  const [cal, setCal] = useState(false);
  const [name, setName] = useState("");
  const [starters, setStarters] = useState<{ key: string; label: string; description: string; width: number; height: number; document?: unknown }[]>([]);
  const [starter, setStarter] = useState("");
  const [newKind, setNewKind] = useState<ProjectType>("video");
  useEffect(() => { api<typeof starters>("/starters").then(setStarters).catch(() => setStarters([])); }, []);
  const [studios, setStudios] = useState<{ id: string; name: string }[]>([]);
  const [sname, setSname] = useState("");
  const [stpls, setStpls] = useState<{ id: string; name: string; scenes: string[]; steps: number }[]>([]);
  const [stpl, setStpl] = useState("");
  const [err, setErr] = useState("");
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const [confirmDel, setConfirmDel] = useState<string | null>(null);
  const [trash, setTrash] = useState<{ id: string; name: string; days_left: number }[]>([]);
  const [confirmGone, setConfirmGone] = useState<string | null>(null);
  const [me, setMe] = useState<{ id: string; email: string; email_verified: boolean; is_admin?: boolean } | null>(null);
  const [resent, setResent] = useState("");
  const loadWs = useCallback(() => api<Workspace[]>("/workspaces").then(w => { setWs(w); return w; }), []);

  const load = useCallback(async (id: string) => {
    api<{ id: string; name: string; scenes: string[]; steps: number }[]>(`/workspaces/${id}/studio-templates`).then(setStpls).catch(() => setStpls([]));   // editors only; others get none
    try {
      const [p, a, u] = await Promise.all([
        api<Project[]>(`/workspaces/${id}/projects`),
        api<Asset[]>(`/workspaces/${id}/assets`),
        api<Usage>(`/workspaces/${id}/usage`),
      ]);
      setProjects(p); setAssets(a); setUsage(u);
      setTrash(await api<{ id: string; name: string; days_left: number }[]>(`/workspaces/${id}/projects/trash`).catch(() => []));
      setStudios(await api<{ id: string; name: string }[]>(`/workspaces/${id}/studios`).catch(() => []));
    } catch (e) { setErr((e as Error).message); }
  }, []);

  useEffect(() => {
    ensureSession().then(ok => { if (!ok) router.replace("/"); });
    api<{ id: string; email: string; email_verified: boolean; is_admin?: boolean }>("/auth/me").then(setMe).catch(() => {});
    loadWs().then(w => { if (w[0]) setCur(w[0].id); })
      .catch(() => router.replace("/"));
  }, [router, loadWs]);
  useEffect(() => { if (cur) load(cur); }, [cur, load]);
  const ccBusy = captionsPending(assets) || assets.some(proxyWaiting); // refresh while captions or preview copies are being made
  useEffect(() => { if (!ccBusy || !cur) return; const iv = setInterval(() => api<Asset[]>(`/workspaces/${cur}/assets`).then(setAssets).catch(() => {}), 3000); return () => clearInterval(iv); }, [ccBusy, cur]);

  async function create(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try {
      const p = await api<Project>(`/workspaces/${cur}/projects`, { method: "POST", body: JSON.stringify({ name, folder: vf === ALL_FOLDERS ? "" : vf, starter, ...(starter ? {} : { kind: newKind }) }) });
      setName("");
      if (starter) { setStarter(""); router.push(`/editor/${cur}/${p.id}`); } else load(cur);   // a starter opens straight in the editor
    }
    catch (x) { setErr((x as Error).message); }
  }
  async function renameProject(e: React.FormEvent) {
    e.preventDefault(); if (!renaming || !renaming.name.trim()) return; setErr("");
    const p = allProjects.find(x => x.id === renaming.id); if (!p) return;
    try { await api(`/workspaces/${cur}/projects/${p.id}`, { method: "PATCH", body: JSON.stringify({ name: renaming.name.trim(), base_revision: p.revision }) }); setRenaming(null); load(cur); }
    catch (x) { setErr((x as Error).message); load(cur); }
  }
  // templates: "Save as template" keeps a copy as a starting point; "Use template" makes a new project from one and opens it
  const [tplMsg, setTplMsg] = useState("");
  async function saveAsTemplate(p: Project) {
    setErr(""); setTplMsg("");
    try { await api(`/workspaces/${cur}/projects/${p.id}/duplicate`, { method: "POST", body: JSON.stringify({ template: true }) }); setTplMsg(`Saved “${p.name}” as a template`); load(cur); }
    catch (x) { setErr((x as Error).message); }
  }
  async function useTemplate(t: Project) {
    setErr("");
    try { const n = await api<Project>(`/workspaces/${cur}/projects/${t.id}/duplicate`, { method: "POST", body: JSON.stringify({}) }); router.push(`/editor/${cur}/${n.id}`); }
    catch (x) { setErr((x as Error).message); }
  }
  async function duplicateProject(id: string) {
    setErr("");
    try { await api(`/workspaces/${cur}/projects/${id}/duplicate`, { method: "POST" }); load(cur); } catch (x) { setErr((x as Error).message); }
  }
  async function restoreProject(id: string) {
    setErr("");
    try { await api(`/workspaces/${cur}/projects/${id}/restore`, { method: "POST" }); load(cur); } catch (x) { setErr((x as Error).message); }
  }
  const [confirmEmpty, setConfirmEmpty] = useState(false);
  async function emptyTrash() {
    setErr("");
    try { await api(`/workspaces/${cur}/projects/trash`, { method: "DELETE" }); setConfirmEmpty(false); load(cur); } catch (x) { setErr((x as Error).message); setConfirmEmpty(false); }
  }
  async function deleteForGood(id: string) {
    setErr("");
    try { await api(`/workspaces/${cur}/projects/${id}/permanent`, { method: "DELETE" }); setConfirmGone(null); load(cur); } catch (x) { setErr((x as Error).message); setConfirmGone(null); }
  }
  async function deleteProject(id: string) {
    setErr("");
    try { await api(`/workspaces/${cur}/projects/${id}`, { method: "DELETE" }); setConfirmDel(null); load(cur); } catch (x) { setErr((x as Error).message); setConfirmDel(null); }
  }
  async function createStudio(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try { await api(`/workspaces/${cur}/studios`, { method: "POST", body: JSON.stringify({ name: sname, template_id: stpl || null }) }); setSname(""); setStpl(""); load(cur); }
    catch (x) { setErr((x as Error).message); }
  }
  // files dropped on the media library from the computer: uploaded one by one
  const [dropping, setDropping] = useState(false);
  async function uploadDropped(list: FileList) {
    const { ok, skipped } = pickDropped([...list]);
    if (!ok.length) { setErr(`Not a video, sound or image file: ${skipped.join(", ")}`); return; }
    setDropping(true); let done = 0;
    try { for (const [i, f] of ok.entries()) { await uploadFile(cur, f, p => setErr(`Uploading ${i + 1} of ${ok.length}: ${f.name} ${Math.round(p * 100)}%`)); done++; }
      setErr(`Uploaded ${done} file${done === 1 ? "" : "s"}${skipped.length ? ` (skipped ${skipped.join(", ")})` : ""}`); }
    catch (x) { setErr(`${(x as Error).message} (${done} of ${ok.length} uploaded)`); }
    finally { setDropping(false); load(cur); }
  }
  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]; if (!file) return;
    setErr("");
    try { await uploadFile(cur, file, p => setErr(p < 1 ? `Uploading… ${Math.round(p * 100)}%` : "")); load(cur); }
    catch (x) { setErr((x as Error).message); }
    e.target.value = "";
  }

  return (
    <div className="min-h-screen grid grid-cols-[220px_1fr]">
      <aside className="border-r border-line bg-panel p-4 space-y-4">
        <div className="flex items-center justify-between"><div className="font-semibold">DataYade <span className="text-accent">Studio</span></div>
          <NotificationBell onOpen={n => { if (n.workspace_id && n.workspace_id !== cur) setCur(n.workspace_id); if (n.link && n.link !== "/dashboard") router.push(n.link); }} /></div>
        <select value={cur} onChange={e => setCur(e.target.value)} className="w-full rounded-md bg-raised border border-line px-2 py-1.5 text-sm">
          {ws.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select>
        {usage && <div className="text-xs text-mute space-y-2" data-testid="usage">
          <div>Plan: <span className="text-ink">{usage.plan}</span></div>
          {usageMeters(usage).map(m => <div key={m.key} data-meter={m.key} title={m.monthly ? "This month" : "In total"}>
            <div className="flex justify-between"><span>{m.label}{m.monthly ? <span className="opacity-60"> · month</span> : null}</span><span className={m.tone === "full" ? "text-red-400" : m.tone === "warn" ? "text-amber-300" : ""}>{m.text}</span></div>
            <div className="mt-0.5 h-1.5 rounded bg-raised"><div className={`h-full rounded ${m.tone === "full" ? "bg-red-500" : m.tone === "warn" ? "bg-amber-400" : "bg-ok"}`} style={{ width: `${m.pct}%` }} /></div>
          </div>)}
          {resetText(usage.resets_on) && <div className="opacity-70">{resetText(usage.resets_on)}</div>}
          <button className="underline hover:text-ink" onClick={() => setHistory(true)}>Usage history</button>
        </div>}
        {history && cur && <UsageHistory ws={cur} onClose={() => setHistory(false)} />}
        {(() => { const w = ws.find(x => x.id === cur); return w && (w.role === "owner" || w.role === "admin") ?
          <button className="block text-xs text-mute underline hover:text-ink" onClick={() => setActivity(true)}>Activity</button> : null; })()}
        {activity && cur && <ActivityLog ws={cur} onClose={() => setActivity(false)} />}
        {canEdit && <button className="block text-xs text-mute underline hover:text-ink" onClick={() => setCasts(true)}>Broadcasts</button>}
        {casts && cur && <BroadcastHistory ws={cur} onClose={() => setCasts(false)} />}
        {canEdit && <button className="block text-xs text-mute underline hover:text-ink" onClick={() => setPics(true)}>AI pictures</button>}
        {pics && cur && <ImageGenerator ws={cur} onClose={() => { setPics(false); load(cur); }} />}
        {canEdit && <button className="block text-xs text-mute underline hover:text-ink" onClick={() => setVoice(true)}>AI voice</button>}
        {voice && cur && <AiVoice ws={cur} onClose={() => { setVoice(false); load(cur); }} />}
        {cur && <button className="block text-xs text-mute underline hover:text-ink" onClick={() => setCal(true)}>Calendar</button>}
        {cal && cur && <ContentCalendar ws={cur} canEdit={canEdit} onClose={() => setCal(false)} />}
        <Link href={cur ? `/fonts?ws=${cur}` : "/fonts"} className="block text-xs text-mute underline hover:text-ink">Font library</Link>
        {(() => { const w = ws.find(x => x.id === cur); return w && (w.role === "owner" || w.role === "admin") ? (
          <label className="flex items-start gap-2 text-xs text-mute" title="Runs speech-to-text on this computer for every new video/audio upload and recording">
            <input type="checkbox" aria-label="Auto-transcribe new uploads" className="mt-0.5" checked={!!w.auto_captions}
              onChange={async e => { try { const u = await api<Workspace>(`/workspaces/${w.id}/settings`, { method: "PATCH", body: JSON.stringify({ auto_captions: e.target.checked }) }); setWs(l => l.map(x => x.id === u.id ? { ...x, auto_captions: u.auto_captions } : x)); } catch (x) { setErr((x as Error).message); } }} />
            <span>Auto-transcribe new uploads and recordings</span></label>) : null; })()}
        {(() => { const w = ws.find(x => x.id === cur); return w && (w.role === "owner" || w.role === "admin") ? (
          <label className="block space-y-1 text-xs text-mute" title="Studio recordings older than this are deleted automatically, once a day. Recordings used in any project are kept.">
            <span className="block">Delete studio recordings after</span>
            <select aria-label="Delete studio recordings after" className="w-full rounded border border-line bg-raised px-1 py-0.5 text-ink" value={w.recording_retention_days ?? 0}
              onChange={async e => { try { const u = await api<Workspace>(`/workspaces/${w.id}/settings`, { method: "PATCH", body: JSON.stringify({ recording_retention_days: Number(e.target.value) }) }); setWs(l => l.map(x => x.id === u.id ? { ...x, recording_retention_days: u.recording_retention_days } : x)); } catch (x) { setErr((x as Error).message); } }}>
              {RETENTION.map(d => <option key={d} value={d}>{d ? `${d} days` : "Never (keep them)"}</option>)}
            </select>
            {!!w.recording_retention_days && <span className="block">Recordings used in a project are kept.</span>}
          </label>) : null; })()}
        <Link href="/account" className="text-xs text-mute hover:text-ink">Account</Link>
        {me?.is_admin && <Link href="/admin" className="text-xs text-mute hover:text-ink">Admin</Link>}
        <button onClick={async () => { await signOut(); router.push("/"); }} className="text-xs text-mute hover:text-ink">Sign out</button>
      </aside>
      <main className="p-8 space-y-10">
        {err && <p role="alert" className="text-sm text-accent">{err}</p>}
        {me && !me.email_verified && (
          <div role="status" className="flex items-center gap-3 rounded-md border border-line bg-panel px-4 py-3 text-sm">
            <span className="flex-1">Please confirm <b>{me.email}</b> to invite people, add stream destinations and go live.</span>
            {resent ? <span className="text-mute">{resent}</span> : <button className="text-accent underline" onClick={async () => { try { const r = await api<{ status: string }>("/auth/resend-verification", { method: "POST" }); setResent(r.status === "sent" ? "Email sent" : "Already verified"); } catch (e) { setResent((e as Error).message); } }}>Resend email</button>}
          </div>)}
        <section>
          <h2 className="mb-3 text-sm font-medium text-mute uppercase tracking-wide">Projects</h2>
          <form onSubmit={create} className="mb-4 flex gap-2">
            <input required value={name} onChange={e => setName(e.target.value)} placeholder="New project name" className="rounded-md bg-raised border border-line px-3 py-2 text-sm" />
            {!!starters.length && <select aria-label="Start from" value={starter} onChange={e => setStarter(e.target.value)} title={starters.find(s => s.key === starter)?.description ?? "An empty project"}
              className="rounded-md bg-raised border border-line px-2 py-2 text-sm">
              <option value="">Blank project</option>
              {starters.map(s => <option key={s.key} value={s.key}>{s.label} · {s.width}×{s.height}</option>)}</select>}
            {!starter && <select aria-label="Project type" value={newKind} onChange={e => setNewKind(e.target.value as ProjectType)} title="Video exports MP4 by default; audio (podcasts, voice-overs) exports MP3"
              className="rounded-md bg-raised border border-line px-2 py-2 text-sm">
              {(Object.keys(TYPE_LABELS) as ProjectType[]).map(k => <option key={k} value={k}>{TYPE_LABELS[k]}</option>)}</select>}
            <button className="rounded-md bg-accent px-4 text-sm font-medium text-black">Create</button>
          </form>
          {starter && <div className="-mt-3 mb-4 flex items-center gap-3"><TemplatePreview doc={starters.find(s => s.key === starter)?.document} />
            <p className="text-xs text-mute" data-testid="starter-note">{starters.find(s => s.key === starter)?.description} Replace the placeholder titles with your own and drop your media on the timeline.</p></div>}
          {(templates.length > 0 || tplMsg) && <div className="mb-4" data-testid="templates">
            <div className="mb-2 flex items-center gap-3 text-xs"><span className="font-medium uppercase tracking-wide text-mute">Templates</span>
              <span className="text-mute" aria-live="polite">{tplMsg || "Start a new project from one: same tracks, titles, captions, markers and media."}</span></div>
            <ul className="flex flex-wrap gap-2">
              {templates.map(t => <li key={t.id} className="flex items-center gap-2 rounded-lg border border-dashed border-line bg-panel px-3 py-2 text-sm" data-testid="template-card">
                <TemplatePreview doc={t.document} height={56} />
                {renaming?.id === t.id ? <form onSubmit={renameProject} className="flex gap-1">
                  <input aria-label="Template name" autoFocus maxLength={160} className="w-40 rounded border border-line bg-raised px-2 py-0.5 text-sm" value={renaming.name} onChange={e => setRenaming({ id: t.id, name: e.target.value })} onKeyDown={e => { if (e.key === "Escape") setRenaming(null); }} />
                  <button className="rounded bg-accent px-2 text-xs font-medium text-black">Save</button></form>
                : <span className="font-medium">{t.name}</span>}
                {confirmDel === t.id ? <span className="flex gap-2 text-xs"><span className="text-accent">Move this template to the trash?</span>
                  <button className="text-accent underline" onClick={() => deleteProject(t.id)}>Yes</button><button className="underline" onClick={() => setConfirmDel(null)}>Keep</button></span>
                : <span className="flex gap-2 text-xs text-mute">
                  {canEdit && <button className="rounded bg-accent px-2 py-0.5 font-medium text-black" onClick={() => useTemplate(t)}>Use template</button>}
                  <Link className="hover:text-ink" href={`/editor/${cur}/${t.id}`} title="Change the template itself">Edit</Link>
                  {canEdit && <button className="hover:text-ink" onClick={() => setRenaming({ id: t.id, name: t.name })}>Rename</button>}
                  {canEdit && <button className="hover:text-accent" onClick={() => setConfirmDel(t.id)}>Delete</button>}</span>}
              </li>)}
            </ul></div>}
          <datalist id="dy-folders">{fl.folders.map(f => <option key={f.name} value={f.name} />)}</datalist>
          {!!fl.folders.length && <div className="mb-3 flex flex-wrap items-center gap-2 text-xs" data-testid="folders" role="group" aria-label="Folders">
            {[{ key: ALL_FOLDERS, label: "All", n: projects.length }, ...(fl.loose ? [{ key: NO_FOLDER, label: "No folder", n: fl.loose }] : []), ...fl.folders.map(f => ({ key: f.name, label: f.name, n: f.count }))].map(f => (
              <button key={f.key} aria-pressed={vf === f.key} onClick={() => chooseFolder(f.key)}
                onDragOver={e => { if (!canEdit || f.key === ALL_FOLDERS || !e.dataTransfer.types.includes(PROJECT_DRAG)) return; e.preventDefault(); e.dataTransfer.dropEffect = "move"; setDropOn(f.key); }}
                onDragLeave={() => setDropOn(d => (d === f.key ? null : d))}
                onDrop={async e => { e.preventDefault(); setDropOn(null); const id = e.dataTransfer.getData(PROJECT_DRAG); const p = projects.find(x => x.id === id);
                  if (!p || f.key === ALL_FOLDERS || (p.folder || "") === f.key) return;
                  try { await api(`/workspaces/${cur}/projects/${id}/folder`, { method: "PUT", body: JSON.stringify({ folder: f.key }) }); setMsgFolder(`Moved “${p.name}” to ${f.key ? f.key : "No folder"}`); load(cur); } catch (x) { setErr((x as Error).message); } }}
                className={`rounded-full border px-2.5 py-1 ${dropOn === f.key ? "border-accent bg-accent/20 text-ink" : vf === f.key ? "border-accent text-ink" : "border-line text-mute hover:text-ink"}`}>{f.key !== ALL_FOLDERS && f.key !== NO_FOLDER ? "📁 " : ""}{f.label} <span className="text-mute">{f.n}</span></button>))}
            {canEdit && vf !== ALL_FOLDERS && vf !== NO_FOLDER && (folderEdit === null
              ? <button className="text-mute underline hover:text-ink" onClick={() => setFolderEdit(vf)}>Rename folder</button>
              : <form className="flex items-center gap-1" onSubmit={async e => { e.preventDefault(); const to = cleanFolder(folderEdit);
                  try { await api(`/workspaces/${cur}/projects/folders/rename`, { method: "POST", body: JSON.stringify({ old: vf, new: to }) }); chooseFolder(to || ALL_FOLDERS); load(cur); } catch (x) { setErr((x as Error).message); } }}>
                  <input aria-label="Folder name" autoFocus maxLength={80} value={folderEdit} onChange={e => setFolderEdit(e.target.value)} onKeyDown={e => { if (e.key === "Escape") setFolderEdit(null); }} className="w-40 rounded border border-line bg-raised px-2 py-0.5" />
                  <button className="rounded bg-accent px-2 py-0.5 font-medium text-black">Save</button>
                  <button type="button" className="underline" onClick={() => setFolderEdit(null)}>Cancel</button>
                  <span className="text-mute">(empty = take the projects out of the folder)</span></form>)}
            {canEdit && <span className="text-mute" aria-live="polite" data-testid="folder-msg">{msgFolder || "Tip: drag a project onto a folder to file it"}</span>}
          </div>}
          {(() => { const n = typeCounts(inFolder(projects, vf)); return n.audio > 0 && n.video > 0 || tf !== "all" ? <div className="mb-3 flex flex-wrap items-center gap-2 text-xs" role="group" aria-label="Project type" data-testid="type-filter">
            {(["all", "video", "audio"] as TypeFilter[]).map(t => <button key={t} aria-pressed={tf === t} onClick={() => setTf(t)}
              className={`rounded-full border px-2.5 py-1 ${tf === t ? "border-accent text-ink" : "border-line text-mute hover:text-ink"}`}>{t === "all" ? "All types" : TYPE_LABELS[t]} <span className="text-mute">{n[t]}</span></button>)}
          </div> : null; })()}
          {(needsReview(projects) > 0 || onlyReview) && <div className="mb-3 text-xs" data-testid="review-filter">
            <button aria-pressed={onlyReview} onClick={() => setOnlyReview(v => !v)} className={`rounded-full border px-2.5 py-1 ${onlyReview ? "border-accent text-ink" : "border-line text-mute hover:text-ink"}`}>
              {onlyReview ? "Showing projects waiting for review · show all" : `${needsReview(projects)} waiting for review`}</button></div>}
          {projects.length > 1 && <div className="mb-3 flex flex-wrap gap-2">
            <input aria-label="Search projects" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="Search projects" className="min-w-0 flex-1 rounded-md bg-raised border border-line px-3 py-1.5 text-sm" />
            <select aria-label="Sort projects" value={sort} onChange={e => { if (isSortKey(e.target.value)) { setSort(e.target.value); savePrefs({ projectSort: e.target.value }, []); } }} className="rounded-md bg-raised border border-line px-2 py-1.5 text-sm">
              {(Object.keys(SORT_LABELS) as SortKey[]).map(k => <option key={k} value={k}>{SORT_LABELS[k]}</option>)}</select>
          </div>}
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {shown.map(p => (
              <li key={p.id} className="rounded-lg border border-line bg-panel hover:border-accent" data-testid="project-card"
                draggable={canEdit && !!fl.folders.length && renaming?.id !== p.id && moving?.id !== p.id}
                onDragStart={e => { e.dataTransfer.setData(PROJECT_DRAG, p.id); e.dataTransfer.effectAllowed = "move"; setMsgFolder(""); }}
                onDragEnd={() => setDropOn(null)}>
                {renaming?.id === p.id ? (
                  <form onSubmit={renameProject} className="flex gap-2 p-4">
                    <input aria-label="Project name" autoFocus maxLength={160} className="min-w-0 flex-1 rounded border border-line bg-raised px-2 py-1 text-sm" value={renaming.name} onChange={e => setRenaming({ id: p.id, name: e.target.value })} onKeyDown={e => { if (e.key === "Escape") setRenaming(null); }} />
                    <button className="rounded bg-accent px-3 text-xs font-medium text-black">Save</button>
                    <button type="button" className="text-xs text-mute underline" onClick={() => setRenaming(null)}>Cancel</button>
                  </form>
                ) : (
                  <Link href={`/editor/${cur}/${p.id}`} className="block p-4 pb-2"><div className="font-medium">{p.name}</div><div className="text-xs text-mute">{p.folder && vf === ALL_FOLDERS && <span data-testid="project-folder">📁 {p.folder} · </span>}<span data-testid="project-type">{typeLabel(p.kind)}</span> · rev {p.revision} · open editor →</div>
                    {(() => { const b = reviewBadge(p); return b && <div className="mt-1 text-xs" data-testid="review-badge">
                      <span className={`rounded px-1.5 py-0.5 ${b.tone === "ok" ? "bg-ok/20 text-ok" : b.tone === "warn" ? "bg-accent/20 text-accent" : "bg-raised text-mute"}`}>{b.text}</span>
                      {p.review_note && <span className="ml-1 text-mute">“{p.review_note}”</span>}</div>; })()}</Link>
                )}
                {reviewing?.id === p.id && <form className="flex flex-wrap items-center gap-2 px-4 pb-2 text-xs" data-testid="review-form" onSubmit={async e => { e.preventDefault();
                    try { await api(`/workspaces/${cur}/projects/${p.id}/review`, { method: "POST", body: JSON.stringify({ action: reviewing.action, note: reviewing.note }) }); setReviewing(null); load(cur); } catch (x) { setErr((x as Error).message); } }}>
                  <input aria-label={reviewing.action === "changes" ? "What should change" : "Note for the reviewer"} autoFocus maxLength={300} required={reviewing.action === "changes"}
                    placeholder={reviewing.action === "changes" ? "What should change?" : "Note for the reviewer (optional)"} value={reviewing.note}
                    onChange={e => setReviewing({ ...reviewing, note: e.target.value })} onKeyDown={e => { if (e.key === "Escape") setReviewing(null); }} className="min-w-0 flex-1 rounded border border-line bg-raised px-2 py-1" />
                  <button className="rounded bg-accent px-3 py-1 font-medium text-black">{ACTION_LABELS[reviewing.action]}</button>
                  <button type="button" className="text-mute underline" onClick={() => setReviewing(null)}>Cancel</button>
                </form>}
                {moving?.id === p.id && <form className="flex flex-wrap items-center gap-2 px-4 pb-2 text-xs" onSubmit={async e => { e.preventDefault();
                    try { await api(`/workspaces/${cur}/projects/${p.id}/folder`, { method: "PUT", body: JSON.stringify({ folder: cleanFolder(moving.folder) }) }); setMoving(null); load(cur); } catch (x) { setErr((x as Error).message); } }}>
                  <input aria-label="Move to folder" autoFocus list="dy-folders" maxLength={80} placeholder="Folder (empty = none)" value={moving.folder} onChange={e => setMoving({ id: p.id, folder: e.target.value })} onKeyDown={e => { if (e.key === "Escape") setMoving(null); }} className="min-w-0 flex-1 rounded border border-line bg-raised px-2 py-1" />
                  <button className="rounded bg-accent px-3 py-1 font-medium text-black">Move</button>
                  <button type="button" className="text-mute underline" onClick={() => setMoving(null)}>Cancel</button>
                </form>}
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 pb-3 text-xs text-mute [&_button]:whitespace-nowrap">
                  {confirmDel === p.id ? <>
                    <span className="text-accent">Move this project to the trash? You can restore it for 30 days. Its media stays in the library.</span>
                    <button className="text-accent underline" onClick={() => deleteProject(p.id)}>Yes, move to trash</button>
                    <button className="underline" onClick={() => setConfirmDel(null)}>Keep</button>
                  </> : <>
                    <button className="hover:text-ink" onClick={() => setRenaming({ id: p.id, name: p.name })}>Rename</button>
                    <button className="hover:text-ink" onClick={() => duplicateProject(p.id)}>Duplicate</button>
                    {canEdit && <button className="hover:text-ink" onClick={() => saveAsTemplate(p)} title="Keep a copy of this project as a starting point for new ones">Save as template</button>}
                    {canEdit && <button className="hover:text-ink" onClick={() => setMoving({ id: p.id, folder: p.folder ?? "" })}>Move to folder</button>}
                    {!p.is_template && reviewActions(p, ws.find(x => x.id === cur)?.role ?? "").map(a => <button key={a} className="hover:text-ink" data-review-action={a}
                      onClick={async () => { if (a === "request" || a === "changes") { setReviewing({ id: p.id, action: a, note: "" }); return; }
                        try { await api(`/workspaces/${cur}/projects/${p.id}/review`, { method: "POST", body: JSON.stringify({ action: a }) }); load(cur); } catch (x) { setErr((x as Error).message); } }}>{ACTION_LABELS[a]}</button>)}
                    {canEdit && <button className="hover:text-ink" title="Change what this project is for (sets the default export format; the timeline is not changed)"
                      onClick={async () => { try { await api(`/workspaces/${cur}/projects/${p.id}/kind`, { method: "PUT", body: JSON.stringify({ kind: p.kind === "audio" ? "video" : "audio" }) }); load(cur); } catch (x) { setErr((x as Error).message); } }}>{p.kind === "audio" ? "Make video" : "Make audio"}</button>}
                    <button className="hover:text-accent" onClick={() => setConfirmDel(p.id)}>Delete</button>
                  </>}
                </div>
              </li>))}
            {!projects.length && <li className="text-sm text-mute">No projects yet.</li>}
            {!!projects.length && !shown.length && <li className="text-sm text-mute" data-testid="no-match">{q.trim() ? <>No project matches “{q.trim()}”{vf !== ALL_FOLDERS && " in this folder"}.</> : "No projects in this folder."}</li>}
          </ul>
        </section>
        {me && ws.find(w => w.id === cur) && <TeamPanel ws={ws.find(w => w.id === cur)!} me={me.id} onCreated={() => loadWs().then(w => setCur(w[w.length - 1].id))} />}
        <section>
          <h2 className="mb-3 text-sm font-medium text-mute uppercase tracking-wide">Live studios</h2>
          <form onSubmit={createStudio} className="mb-4 flex gap-2">
            <input required value={sname} onChange={e => setSname(e.target.value)} placeholder="New studio name" className="rounded-md bg-raised border border-line px-3 py-2 text-sm" />
            {stpls.length > 0 && <select aria-label="New studio starts from" value={stpl} onChange={e => setStpl(e.target.value)} className="rounded-md bg-raised border border-line px-2 py-2 text-sm">
              <option value="">Empty studio</option>
              {stpls.map(t => <option key={t.id} value={t.id}>From “{t.name}” ({t.scenes.length} scene{t.scenes.length === 1 ? "" : "s"}, {t.steps} step{t.steps === 1 ? "" : "s"})</option>)}</select>}
            <button className="rounded-md bg-accent px-4 text-sm font-medium text-black">Create studio</button>
          </form>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {studios.map(s => <li key={s.id}><Link href={`/studio/${cur}/${s.id}`} className="block rounded-lg border border-line bg-panel p-4 hover:border-accent"><div className="font-medium">{s.name}</div><div className="text-xs text-mute">enter studio →</div></Link></li>)}
            {!studios.length && <li className="text-sm text-mute">No studios yet.</li>}
          </ul>
        </section>
        {cur && <WebinarsPanel key={cur} ws={cur} studios={studios} assets={assets} />}
        {!!trash.length && (<section data-testid="trash">
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <h2 className="text-sm font-medium text-mute uppercase tracking-wide">Trash</h2>
            {trash.length > 1 && (confirmEmpty ? <>
              <span className="text-xs text-accent">Delete all {trash.length} for good? This cannot be undone.</span>
              <button className="text-xs text-accent underline" onClick={emptyTrash}>Yes, empty the trash</button>
              <button className="text-xs underline" onClick={() => setConfirmEmpty(false)}>Keep</button>
            </> : <button className="text-xs text-mute hover:text-accent" onClick={() => setConfirmEmpty(true)}>Empty trash</button>)}
          </div>
          <ul className="space-y-1 text-sm">
            {trash.map(t => (<li key={t.id} className="flex flex-wrap items-center gap-x-3 border-b border-line py-1.5">
              <span className="min-w-0 flex-1 truncate">{t.name}</span>
              <span className="text-xs text-mute">{t.days_left} day{t.days_left === 1 ? "" : "s"} left</span>
              {confirmGone === t.id ? <>
                <span className="text-xs text-accent">Delete for good? This cannot be undone.</span>
                <button className="text-xs text-accent underline" onClick={() => deleteForGood(t.id)}>Yes, delete for good</button>
                <button className="text-xs underline" onClick={() => setConfirmGone(null)}>Keep</button>
              </> : <>
                <button className="text-xs underline hover:text-ink" onClick={() => restoreProject(t.id)}>Restore</button>
                <button className="text-xs text-mute hover:text-accent" onClick={() => setConfirmGone(t.id)}>Delete for good</button>
              </>}
            </li>))}
          </ul>
        </section>)}
        <section data-testid="media-library" onDragOver={e => { if (canEdit && e.dataTransfer.types.includes("Files")) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } }}
          onDrop={e => { if (!canEdit || !e.dataTransfer.files.length || e.dataTransfer.types.includes(MEDIA_DRAG)) return; e.preventDefault(); if (!dropping) uploadDropped(e.dataTransfer.files); }}>
          <h2 className="mb-3 text-sm font-medium text-mute uppercase tracking-wide">Media library {canEdit && <span className="ml-2 normal-case tracking-normal text-mute/70">· drop files here to upload</span>}</h2>
          <input type="file" accept="video/*,audio/*,image/*" onChange={upload} className="mb-4 text-sm" />
          <datalist id="dy-mfolders">{folderList(assets).folders.map(f => <option key={f.name} value={f.name} />)}</datalist>
          <FolderChips label="Media folders" items={assets} value={validFolder(assets, mf)} onChange={chooseMf} dragType={MEDIA_DRAG}
            onDropItem={canEdit ? async (id, folder) => { const a = assets.find(x => x.id === id); if (!a || (a.folder || "") === folder) return;
              try { await api(`/workspaces/${cur}/assets/${id}/folder`, { method: "PUT", body: JSON.stringify({ folder }) }); load(cur); } catch (x) { setErr((x as Error).message); } } : undefined}
            onRename={canEdit ? async (from, to) => { try { await api(`/workspaces/${cur}/assets/folders/rename`, { method: "POST", body: JSON.stringify({ old: from, new: to }) }); chooseMf(to || ALL_FOLDERS); load(cur); } catch (x) { setErr((x as Error).message); } } : undefined} />
          {(assets.length > 1 || mk !== "all" || !!mq) && (<div className="mb-3 flex flex-wrap gap-2">
            <input aria-label="Search media" type="search" value={mq} onChange={e => setMq(e.target.value)} placeholder="Search media" className="min-w-0 flex-1 rounded-md bg-raised border border-line px-3 py-1.5 text-sm" />
            <select aria-label="Filter media" value={mk} onChange={e => { if (isMediaFilter(e.target.value)) { setMk(e.target.value); savePrefs({ mediaFilter: e.target.value }, []); } }} className="rounded-md bg-raised border border-line px-2 py-1.5 text-sm">
              {(Object.keys(MEDIA_FILTER_LABELS) as MediaFilter[]).map(k => <option key={k} value={k}>{MEDIA_FILTER_LABELS[k]}</option>)}</select>
            <select aria-label="Sort media" value={ms} onChange={e => { if (isMediaSort(e.target.value)) { setMs(e.target.value); savePrefs({ mediaSort: e.target.value }, []); } }} className="rounded-md bg-raised border border-line px-2 py-1.5 text-sm">
              {(Object.keys(MEDIA_SORT_LABELS) as MediaSort[]).map(k => <option key={k} value={k}>{MEDIA_SORT_LABELS[k]}</option>)}</select>
          </div>)}
          <ul className="space-y-1 text-sm">
            {tagCounts(assets).length > 0 && <li className="flex flex-wrap items-center gap-1 pb-2 text-xs" data-testid="tag-cloud"><span className="text-mute">Tags:</span>
              {tagCounts(assets).map(([t, k]) => <button key={t} className={`rounded-full border px-2 py-0.5 ${mq.trim() === tagQuery(t) ? "border-accent text-accent" : "border-line text-mute hover:text-fg"}`} onClick={() => setMq(mq.trim() === tagQuery(t) ? "" : tagQuery(t))}>{t} <span className="opacity-60">{k}</span></button>)}
              {canEdit && <button className="ml-1 text-accent hover:underline" aria-expanded={tagsOpen} onClick={() => setTagsOpen(v => !v)}>{tagsOpen ? "Done" : "Manage"}</button>}</li>}
            {tagsOpen && canEdit && tagCounts(assets).length > 0 && <li><TagManager ws={cur} tags={tagCounts(assets)} onChanged={() => { setMq(""); load(cur); }} /></li>}
            {sortAssets(filterAssets(inFolder(assets, validFolder(assets, mf)), mq, mk), ms).map(a => <li key={a.id} className="border-b border-line py-1.5"
              draggable={canEdit && !!folderList(assets).folders.length && mmove?.id !== a.id && tagEdit !== a.id}
              onDragStart={e => { e.dataTransfer.setData(MEDIA_DRAG, a.id); e.dataTransfer.effectAllowed = "move"; }}>
              <div className="flex justify-between gap-2"><span className="flex min-w-0 items-center gap-2"><span className="truncate">{a.filename}</span>{(() => { const b = captionBadge(a.captions); return b && <span data-testid="cc-badge" title={b.title} className={`rounded px-1 text-[10px] font-semibold ${b.tone === "ok" ? "bg-emerald-500/20 text-emerald-300" : b.tone === "bad" ? "bg-red-500/20 text-red-300" : "bg-amber-500/20 text-amber-300"}`}>{b.label}</span>; })()}<ProxyBadge ws={cur} asset={a} canRetry={canEdit} onChanged={() => load(cur)} /></span><span className="shrink-0 text-mute">{a.media_type} · {(a.size / 1048576).toFixed(2)} MB
                {a.folder && validFolder(assets, mf) === ALL_FOLDERS && <span className="ml-2 text-xs" data-testid="media-folder">📁 {a.folder}</span>}
                {canEdit && <button className="ml-2 text-xs text-accent hover:underline" aria-label={`Move ${a.filename} to a folder`} onClick={() => setMmove(mmove?.id === a.id ? null : { id: a.id, folder: a.folder ?? "" })}>Folder</button>}
                {canEdit && <button className="ml-2 text-xs text-accent hover:underline" aria-label={`Edit tags of ${a.filename}`} onClick={() => setTagEdit(tagEdit === a.id ? null : a.id)}>Tags</button>}</span></div>
              {mmove?.id === a.id && <form className="mt-1 flex flex-wrap items-center gap-2 text-xs" onSubmit={async e => { e.preventDefault();
                  try { await api(`/workspaces/${cur}/assets/${a.id}/folder`, { method: "PUT", body: JSON.stringify({ folder: cleanFolder(mmove.folder) }) }); setMmove(null); load(cur); } catch (x) { setErr((x as Error).message); } }}>
                <input aria-label="Move media to folder" autoFocus list="dy-mfolders" maxLength={80} placeholder="Folder (empty = none)" value={mmove.folder} onChange={e => setMmove({ id: a.id, folder: e.target.value })} onKeyDown={e => { if (e.key === "Escape") setMmove(null); }} className="min-w-0 flex-1 rounded border border-line bg-raised px-2 py-1" />
                <button className="rounded bg-accent px-3 py-1 font-medium text-black">Move</button>
                <button type="button" className="text-mute underline" onClick={() => setMmove(null)}>Cancel</button></form>}
              {!!a.tags?.length && tagEdit !== a.id && <div className="mt-1 flex flex-wrap gap-1">{a.tags.map(t => <button key={t} className="rounded-full bg-raised px-2 py-0.5 text-[11px] text-mute hover:text-fg" title="Show files with this tag" onClick={() => setMq(tagQuery(t))}>{t}</button>)}</div>}
              {tagEdit === a.id && <TagEditor ws={cur} asset={a} onDone={saved => { setTagEdit(null); if (saved) load(cur); }} />}
            </li>)}
            {!assets.length && <li className="text-mute">No media uploaded.</li>}
            {!!assets.length && !filterAssets(inFolder(assets, validFolder(assets, mf)), mq, mk).length && <li className="text-mute" data-testid="no-media-match">{validFolder(assets, mf) === ALL_FOLDERS ? noMatchText(mq, mk) : "Nothing here in this folder."} <button className="text-accent hover:underline" onClick={() => { setMq(""); setMk("all"); savePrefs({ mediaFilter: "all" }, []); chooseMf(ALL_FOLDERS); }}>Show all media ({assets.length})</button></li>}
          </ul>
        </section>
      </main>
    </div>
  );
}
