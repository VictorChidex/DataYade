import { whileUnreachable } from "./retry";

export const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export type Workspace = { id: string; name: string; kind: string; plan_key: string; role: string; auto_captions?: boolean; recording_retention_days?: number; require_approval?: boolean };
export type Project = { id: string; name: string; kind: string; revision: number; folder?: string; is_template?: boolean; document?: unknown; review_status?: string; review_note?: string; review_revision?: number | null };
export type Asset = { id: string; filename: string; media_type: string; size: number; source?: string; tags?: string[]; folder?: string; captions?: { status: string; progress: number; count: number } | null; meta?: { duration?: number; width?: number; height?: number; has_audio?: boolean; proxy?: string } };
export type Usage = { plan: string; storage_used_mb: number; storage_limit_mb: number; resets_on?: string; exports_used?: number; exports_limit?: number; transcription_minutes_used?: number; transcription_minutes_limit?: number; broadcast_minutes_used?: number; broadcast_minutes_limit?: number };

// The access token lives only in memory (not localStorage, so XSS cannot read it for later use).
// The long-lived credential is an httpOnly refresh cookie the browser sends only to /auth/*.
if (typeof window !== "undefined") localStorage.removeItem("dy_token"); // legacy: tokens used to be kept here
let access: string | null = null;
let inflight: Promise<boolean> | null = null;
export const setToken = (t: string | null) => { access = t; };

/** Try to get a fresh access token from the refresh cookie. Concurrent callers share one request. */
export function refreshSession(): Promise<boolean> {
  // a server that can't be reached (restarting, briefly down) is tried again for a few seconds: only an answer
  // saying the session is gone counts as signed out, never "couldn't connect"
  inflight ??= whileUnreachable(() => fetch(BASE + "/auth/refresh", { method: "POST", credentials: "include" }))
    .then(async r => { if (!r.ok) { access = null; return false; } access = (await r.json()).access_token; return true; })
    .catch(() => false)
    .finally(() => { inflight = null; });
  return inflight;
}
/** True if there is (or can be restored) a signed-in session. */
export const ensureSession = async () => access !== null || (await refreshSession());
export async function signOut() {
  await fetch(BASE + "/auth/logout", { method: "POST", credentials: "include" }).catch(() => {});
  access = null;
}

const NO_RETRY = /^\/auth\/(login|register|refresh|logout|forgot-password|reset-password|verify-email)/;

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const send = () => {
    const headers = new Headers(init.headers);
    if (access) headers.set("Authorization", `Bearer ${access}`);
    if (typeof init.body === "string") headers.set("Content-Type", "application/json");
    return fetch(BASE + path, { ...init, headers, credentials: "include" });
  };
  if (access === null && !NO_RETRY.test(path)) await refreshSession(); // fresh page load: restore the session before the first call
  let r = await send();
  if (r.status === 401 && !NO_RETRY.test(path) && (await refreshSession())) r = await send();
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(typeof e.detail === "string" ? e.detail : `Request failed (${r.status})`);
  }
  return r.status === 204 ? (undefined as T) : r.json();
}

/** Download a file the API streams (e.g. the data export). Needs the in-memory token, so it can't be a plain link. */
export async function download(path: string, filename: string): Promise<void> {
  if (access === null) await refreshSession();
  let r = await fetch(BASE + path, { headers: { Authorization: `Bearer ${access}` }, credentials: "include" });
  if (r.status === 401 && (await refreshSession())) r = await fetch(BASE + path, { headers: { Authorization: `Bearer ${access}` }, credentials: "include" });
  if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(typeof e.detail === "string" ? e.detail : `Download failed (${r.status})`); }
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

/** An object URL for an image the API serves behind sign-in (revoke it when done). */
export async function blobUrl(path: string): Promise<string> {
  if (access === null) await refreshSession();
  let r = await fetch(BASE + path, { headers: { Authorization: `Bearer ${access}` }, credentials: "include" });
  if (r.status === 401 && (await refreshSession())) r = await fetch(BASE + path, { headers: { Authorization: `Bearer ${access}` }, credentials: "include" });
  if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(typeof e.detail === "string" ? e.detail : `Could not load (${r.status})`); }
  return URL.createObjectURL(await r.blob());
}
