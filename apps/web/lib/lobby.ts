/** Studio waiting room and co-host helpers. */

export type GuestJoin = {
  studio_name: string; url: string; token: string; room: string; identity: string;
  waiting: boolean; request_id: string; wait_token: string;
  cohost_key: string; workspace_id: string; studio_id: string;
};
export type WaitReply = { status: "waiting" | "admitted" | "denied" | "expired" } & Partial<GuestJoin>;
export type Waiting = { id: string; name: string; since: string };

/** What a waiting guest sees for each reply; `join` is set once they were let in. */
export function waitStep(r: WaitReply): { done: boolean; join?: GuestJoin; message: string } {
  if (r.status === "admitted" && r.token) return { done: true, join: r as GuestJoin, message: "" };
  if (r.status === "denied") return { done: true, message: "The host didn't let you in this time." };
  if (r.status === "expired") return { done: true, message: "You waited too long. Open the invite link again to ask once more." };
  return { done: false, message: "Waiting for the host to let you in…" };
}

/** "Ada is waiting", "Ada and Bo are waiting", "3 people are waiting". */
export function waitingText(names: string[]): string {
  if (!names.length) return "Nobody is waiting.";
  if (names.length === 1) return `${names[0]} is waiting`;
  if (names.length === 2) return `${names[0]} and ${names[1]} are waiting`;
  return `${names.length} people are waiting`;
}

/** Calls the studio's endpoints with a co-host key (co-hosts have no account). Same errors as `api`. */
export function keyApi(base: string, key: string, f: typeof fetch = (...a) => fetch(...a)) {
  return async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("X-Studio-Key", key);
    if (typeof init.body === "string") headers.set("Content-Type", "application/json");
    const r = await f(base + path, { ...init, headers });
    if (!r.ok) {
      const e = await r.json().catch(() => ({}));
      throw new Error(typeof e.detail === "string" ? e.detail : `Request failed (${r.status})`);
    }
    return (r.status === 204 ? undefined : await r.json()) as T;
  };
}
