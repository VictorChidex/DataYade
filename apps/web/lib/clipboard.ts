import type { ClipboardItem, GroupClipboard } from "./timeline.ts";

/** The editor clipboard, kept in this browser so clips copied in one project (or tab) can be pasted into another of the same workspace. */
export type Copied = ClipboardItem | GroupClipboard;
type Store = Pick<Storage, "getItem" | "setItem">;
const KEY = "dy_clipboard";
const KINDS = new Set(["video", "audio", "text"]);

export function saveClipboard(store: Store, ws: string, item: Copied): boolean {
  try { store.setItem(KEY, JSON.stringify({ v: 1, ws, item })); return true; } catch { return false; } // full or blocked: this tab still has it
}

const clipOk = (c: unknown): c is { asset_id: string; start: number; duration: number } => {
  const x = c as Record<string, unknown> | null;
  return !!x && typeof x.start === "number" && typeof x.duration === "number" && x.duration > 0 && typeof (x.asset_id ?? "") === "string";
};

/**
 * What can be pasted here. "other-workspace": copied in a different workspace (its media is not here);
 * "missing-media": some clip's file has since been deleted from the library. Anything damaged reads as empty.
 */
export function loadClipboard(store: Store, ws: string, hasAsset: (id: string) => boolean):
  { item: Copied } | { error: "empty" | "other-workspace" | "missing-media" } {
  let raw: unknown;
  try { raw = JSON.parse(store.getItem(KEY) ?? "null"); } catch { return { error: "empty" }; }
  const r = raw as { v?: number; ws?: string; item?: Record<string, unknown> } | null;
  if (!r || r.v !== 1 || typeof r.ws !== "string" || !r.item) return { error: "empty" };
  const it = r.item;
  const parts = Array.isArray(it.items) ? it.items as { kind?: string; clip?: unknown; trackId?: unknown }[] : [it as { kind?: string; clip?: unknown }];
  if (!parts.length || !parts.every(p => KINDS.has(p.kind ?? "") && clipOk(p.clip))) return { error: "empty" };
  if (Array.isArray(it.items) && typeof it.origin !== "number") return { error: "empty" };
  if (r.ws !== ws) return { error: "other-workspace" };
  if (parts.some(p => p.kind !== "text" && !hasAsset((p.clip as { asset_id: string }).asset_id))) return { error: "missing-media" };
  return { item: it as unknown as Copied };
}
