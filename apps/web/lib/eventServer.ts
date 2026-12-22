// Server side only: the public event info for metadata and the preview picture.
import type { EventInfo } from "@/lib/webinar";

const API = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export async function fetchEvent(slug: string): Promise<EventInfo | null> {
  try {
    const r = await fetch(`${API}/events/${encodeURIComponent(slug)}`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    return r.ok ? ((await r.json()) as EventInfo) : null;
  } catch { return null; }
}
