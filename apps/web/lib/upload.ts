import { api, Asset } from "@/lib/api";

/** Files below this go in one request (simple, and what the server has always accepted). Bigger ones are sent in chunks. */
export const CHUNKED_FROM = 8 * 1024 * 1024;
const RETRIES = 5;

type Session = { id: string; size: number; received: number; chunk_size: number };
const wait = (ms: number) => new Promise(r => setTimeout(r, ms));
const key = (ws: string, f: File) => `dy-upload:${ws}:${f.name}:${f.size}:${f.lastModified}`;

/**
 * Upload a file. Small files: one request. Large files: resumable chunks with automatic retry; if the page is closed or the
 * connection drops for good, choosing the same file again continues from what the server already has.
 * `onProgress` gets 0..1.
 */
export async function uploadFile(ws: string, file: File, onProgress: (p: number) => void = () => {}): Promise<Asset> {
  if (file.size < CHUNKED_FROM) {
    const fd = new FormData(); fd.append("file", file);
    onProgress(0);
    const a = await api<Asset>(`/workspaces/${ws}/assets`, { method: "POST", body: fd });
    onProgress(1);
    return a;
  }
  const k = key(ws, file);
  let s: Session | null = null;
  const saved = typeof localStorage !== "undefined" ? localStorage.getItem(k) : null;
  if (saved) { // resume what an earlier attempt left on the server, if it is still there
    try { s = await api<Session>(`/workspaces/${ws}/uploads/${saved}`); } catch { s = null; localStorage.removeItem(k); }
  }
  if (!s) {
    s = await api<Session>(`/workspaces/${ws}/uploads`, { method: "POST", body: JSON.stringify({ filename: file.name, size: file.size }) });
    localStorage.setItem(k, s.id);
  }
  let at = s.received;
  onProgress(at / file.size);
  while (at < file.size) {
    const end = Math.min(file.size, at + s.chunk_size);
    for (let attempt = 1; ; attempt++) {
      try {
        const r = await api<Session>(`/workspaces/${ws}/uploads/${s.id}?offset=${at}`, { method: "PUT", body: file.slice(at, end) });
        at = r.received; break;
      } catch (e) {
        const msg = (e as Error).message;
        // out of step (an earlier attempt of this chunk did land): ask the server where it is and carry on from there
        if (/Expected offset (\d+)/.test(msg)) { at = Number(/Expected offset (\d+)/.exec(msg)![1]); break; }
        // refused for good (wrong type, too big, no longer exists): do not retry, and forget the session
        if (/not found|Unsupported|too large|quota|size limit/i.test(msg)) { localStorage.removeItem(k); throw e; }
        if (attempt >= RETRIES) throw new Error(`Upload interrupted at ${Math.round((at / file.size) * 100)}%. Choose the same file again to continue. (${msg})`);
        await wait(Math.min(8000, 500 * 2 ** attempt)); // network hiccup: back off and try this chunk again
      }
    }
    onProgress(at / file.size);
  }
  try {
    const a = await api<Asset>(`/workspaces/${ws}/uploads/${s.id}/complete`, { method: "POST" });
    localStorage.removeItem(k);
    onProgress(1);
    return a;
  } catch (e) {
    if (/not found/i.test((e as Error).message) || /Unsupported/.test((e as Error).message)) localStorage.removeItem(k);
    throw e;
  }
}
