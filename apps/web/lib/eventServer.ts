// Server side only: the public event info for metadata, the preview picture and the page's status code.
import { cache } from "react";
import type { EventInfo } from "@/lib/webinar";

const API = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

/** The event, "missing" when the server says there is no such event, or null when it couldn't be asked (the page then
 * loads in the browser as usual). Once per request. */
export const lookupEvent = cache(async (slug: string): Promise<EventInfo | "missing" | null> => {
  try {
    const r = await fetch(`${API}/events/${encodeURIComponent(slug)}`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (r.status === 404) return "missing";
    return r.ok ? ((await r.json()) as EventInfo) : null;
  } catch { return null; }
});

export async function fetchEvent(slug: string): Promise<EventInfo | null> {
  const ev = await lookupEvent(slug);
  return ev === "missing" ? null : ev;
}
