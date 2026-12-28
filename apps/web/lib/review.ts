// The approval stage on the dashboard: where a project stands, in a few words.
export type Reviewable = { revision: number; review_status?: string; review_note?: string; review_revision?: number | null };
export type ReviewBadge = { text: string; tone: "wait" | "ok" | "warn" | "stale" } | null;

export function reviewBadge(p: Reviewable): ReviewBadge {
  switch (p.review_status) {
    case "review": return { text: p.review_revision != null && p.revision > p.review_revision ? "In review (edited since)" : "In review", tone: "wait" };
    case "changes": return { text: "Changes asked", tone: "warn" };
    case "approved": return p.review_revision != null && p.revision > p.review_revision
      ? { text: "Edited since approval", tone: "stale" } : { text: "Approved ✓", tone: "ok" };
    default: return null;
  }
}

/** What this person can do next: editors ask (or withdraw), owners and admins decide on a waiting review. */
export function reviewActions(p: Reviewable, role: string): ("request" | "withdraw" | "approve" | "changes")[] {
  const admin = role === "owner" || role === "admin", editor = admin || role === "editor";
  if (!editor) return [];
  if (p.review_status === "review") return admin ? ["approve", "changes", "withdraw"] : ["withdraw"];
  const stale = p.review_status === "approved" && p.review_revision != null && p.revision > p.review_revision;
  return p.review_status === "approved" && !stale ? [] : ["request"];
}

/** Whether a project may be exported where the workspace exports approved projects only: approved as it is now. */
export const approvedNow = (p: Reviewable) => p.review_status === "approved" && p.review_revision != null && p.revision === p.review_revision;

export const ACTION_LABELS = { request: "Ask for review", withdraw: "Withdraw review", approve: "Approve", changes: "Ask for changes" } as const;

export const needsReview = (ps: Reviewable[]) => ps.filter(p => p.review_status === "review").length;

export type ReviewStep = { step: "request" | "withdraw" | "approve" | "changes"; by: string; note: string; revision: number | null; at: string };

/** One line of the review history: "Sam approved revision 4: “ship it”". */
export function stepLine(s: ReviewStep): string {
  const what = { request: "asked for a review of", withdraw: "withdrew the review of", approve: "approved", changes: "asked for changes to" }[s.step];
  return `${s.by} ${what} ${s.revision != null ? `revision ${s.revision}` : "it"}${s.note ? `: “${s.note}”` : ""}`;
}
