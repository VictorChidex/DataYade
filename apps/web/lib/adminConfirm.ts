// Admin changes need the password again (and the 2FA code when it's on). The server answers a change with
// CONFIRM_NEEDED until then; the confirmation lasts 10 minutes and is kept in this page's memory only.
import { api } from "./api";
import { confirmValid } from "./admin";

export const CONFIRM_NEEDED = "Confirm it's you to make admin changes";
export type Creds = { password: string; code: string };
/** Shows the prompt; resolves with what was typed, or null if cancelled. `error` is the last attempt's problem. */
export type Asker = (error: string) => Promise<Creds | null>;

let token = "";
let until = 0;
let asker: Asker | null = null;

export function setAsker(a: Asker | null) { asker = a; }


async function confirmNow(): Promise<boolean> {
  let error = "";
  for (;;) {
    const c = asker ? await asker(error) : null;
    if (!c) return false;
    try {
      const r = await api<{ token: string; expires_in: number }>("/admin/confirm", { method: "POST", body: JSON.stringify(c) });
      token = r.token; until = Date.now() + r.expires_in * 1000;
      return true;
    } catch (e) { error = (e as Error).message; }
  }
}

/** An admin change: asks for the password first when there's no fresh confirmation, and once more if the server
 * refuses the one it has. */
export async function adminChange<T>(path: string, init: RequestInit = {}): Promise<T> {
  const send = () => { const h = new Headers(init.headers); h.set("X-Admin-Confirm", token); return api<T>(path, { ...init, headers: h }); };
  if (!confirmValid(until, Date.now()) && !(await confirmNow())) throw new Error("Cancelled: the change was not made");
  try { return await send(); }
  catch (e) {
    if ((e as Error).message !== CONFIRM_NEEDED) throw e;
    token = ""; until = 0;
    if (!(await confirmNow())) throw new Error("Cancelled: the change was not made");
    return send();
  }
}
