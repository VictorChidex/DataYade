// The dashboard bell: wording helpers for GET /notifications.
export type Note = { id: string; kind: string; text: string; link: string; workspace_id: string; workspace: string; read: boolean; at: string };

/** "just now", "5 min ago", "3 h ago", "2 days ago", then the date. */
export function timeAgo(at: string, now = Date.now()): string {
  const s = Math.max(0, (now - Date.parse(at)) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86400) { const d = Math.floor(s / 86400); return `${d} day${d === 1 ? "" : "s"} ago`; }
  return new Date(at).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** The number on the bell: nothing at 0, "9+" past nine. */
export const badge = (unread: number) => unread <= 0 ? "" : unread > 9 ? "9+" : String(unread);

/** An icon per kind, so failures stand out. */
export const icon = (kind: string) => kind.endsWith(".failed") ? "⚠️" : kind === "project.approved" ? "✅" : kind === "project.changes_requested" ? "✏️" : kind === "project.review_requested" ? "👀" : kind.startsWith("webinar.") ? "🎟️" : kind.startsWith("export.") ? "🎬" : kind.startsWith("recording.") ? "⏺️" : kind.startsWith("transcript.") ? "📝" : kind.startsWith("broadcast.") ? "📡" : "•";
