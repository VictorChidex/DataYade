/** The bridge to the desktop app's native commands. On the web (no Tauri) every function is a harmless no-op, so
 *  screens call these without checking where they run. Components never talk to Tauri directly. */

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

/** Tauri injects this into pages it is allowed to talk to (see apps/desktop/src-tauri/capabilities/local-web.json). */
function invoker(w: unknown = typeof window === "undefined" ? undefined : window): Invoke | null {
  const t = (w as { __TAURI_INTERNALS__?: { invoke?: Invoke } } | undefined)?.__TAURI_INTERNALS__;
  return typeof t?.invoke === "function" ? t.invoke : null;
}

export function isDesktop(w?: unknown): boolean {
  return invoker(w) !== null;
}

/** A system notification in the desktop app; false (and nothing shown) on the web or if it fails. */
export async function notify(title: string, body = "", w?: unknown): Promise<boolean> {
  const inv = invoker(w);
  if (!inv) return false;
  try {
    await inv("notify", { title, body });
    return true;
  } catch {
    return false;
  }
}

/** The notification for an export that just ended, or null when the change is not worth one (still running,
 *  already ended before, or cancelled by the person themselves). */
export function exportNotice(prev: string | undefined, next: string, name: string, error = ""): { title: string; body: string } | null {
  const ended = (s?: string) => s === "done" || s === "failed" || s === "cancelled";
  if (!prev || ended(prev) || !ended(next) || next === "cancelled") return null;
  const what = name.trim() || "Your project";
  return next === "done"
    ? { title: "Export finished", body: `${what} is ready to download.` }
    : { title: "Export failed", body: `${what}: ${error.trim() || "the export did not finish."}` };
}
