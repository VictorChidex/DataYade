// Plain-English lines for the workspace activity history (GET /workspaces/{w}/activity).
export type ActivityItem = {
  id: string; action: string; at: string;
  actor: { id?: string; name: string; email: string } | null;
  detail: Record<string, unknown> & { name?: string; studio?: string; member?: { name: string; email: string } | null };
};

const q = (s: unknown) => `“${String(s ?? "")}”`;

/** What happened, without the who and when (shown beside it). Unknown actions fall back to their code. */
export function activityText(i: ActivityItem): string {
  const d = i.detail ?? {};
  const st = d.studio ? ` in studio ${q(d.studio)}` : "";
  const member = d.member ? d.member.name : "a member";
  switch (i.action) {
    case "project.created": return `created project ${q(d.name)}`;
    case "project.renamed": return `renamed project ${q(d.from)} to ${q(d.to)}`;
    case "project.trashed": return `moved project ${q(d.name)} to the trash`;
    case "project.restored": return `restored project ${q(d.name)} from the trash`;
    case "project.deleted": return `deleted project ${q(d.name)} for good`;
    case "project.review_requested": return `asked for a review of ${q(d.name)}`;
    case "project.review_withdrawn": return `withdrew the review request for ${q(d.name)}`;
    case "project.approved": return `approved ${q(d.name)}`;
    case "project.changes_requested": return `asked for changes to ${q(d.name)}`;
    case "project.trash_emptied": return `emptied the trash (${d.count} project${d.count === 1 ? "" : "s"})`;
    case "asset.uploaded": return `uploaded the file ${q(d.name)}`;
    case "asset.deleted": return `deleted the file ${q(d.name)}`;
    case "asset.proxy_retry": return "retried a preview copy";
    case "assets.tag_rename": return `renamed a tag (${d.files} file${d.files === 1 ? "" : "s"})`;
    case "ai.voice": return "made an AI voiceover";
    case "ai.clean": return "cleaned up a recording's sound";
    case "image.generate": return "made an AI picture";
    case "transcript.start": return "started a transcript";
    case "transcript.auto": return "started an automatic transcript";
    case "transcript.edit": return "edited a transcript";
    case "workspace.invited": return `invited someone as ${d.role}`;
    case "workspace.invite_revoked": return "withdrew an invitation";
    case "workspace.invite_accepted": return "joined the workspace";
    case "workspace.role_changed": return `changed ${member}'s role from ${d.from} to ${d.to}`;
    case "workspace.member_removed": return `removed ${member}`;
    case "workspace.left": return "left the workspace";
    case "workspace.settings": return "changed the workspace settings";
    case "workspace.bookends": return "changed the workspace intro and outro";
    case "studio.host_join": return d.studio ? `opened studio ${q(d.studio)}` : "opened a studio";
    case "studio.invite_created": return `made a ${d.cohost ? "co-host" : "guest"} link${st}`;
    case "studio.invite_revoked": return "withdrew a studio link";
    case "studio.guest_join": return `a guest joined${st}`;
    case "studio.guest_waiting": return `a guest is waiting${st}`;
    case "studio.guest_admitted": return `let a guest in${st}`;
    case "studio.guest_denied": return `turned a guest away${st}`;
    case "studio.guest_removed": return `removed a guest${st}`;
    case "studio.settings": return `turned the waiting room ${d.waiting_room ? "on" : "off"}${st}`;
    case "studio_template.saved": return `saved the studio template ${q(d.name)}`;
    case "studio_template.loaded": return `loaded a studio template${st}`;
    case "studio_template.deleted": return "deleted a studio template";
    case "stage.scene_saved": return `saved the scene ${q(d.name)}${st}`;
    case "brand_kit.saved": return `saved the brand kit ${q(d.name)}`;
    case "brand_kit.deleted": return "deleted a brand kit";
    case "destination.created": return `added a ${d.platform} stream destination`;
    case "destination.deleted": return "removed a stream destination";
    case "broadcast.start": return `went live${st}`;
    case "broadcast.stop": return `ended the broadcast${st}`;
    case "broadcast.reconnect": return `the stream reconnected${st}`;
    case "broadcast.partial": return `some destinations failed${st}`;
    case "broadcast.failed": return `the broadcast stopped on an error${st}`;
    case "broadcast.limit": return `the broadcast stopped at the plan's live-minutes limit${st}`;
    case "recording.start": return `started recording${st}`;
    case "recording.stop": return `stopped recording${st}`;
    case "recording.pause": return `paused the recording${st}`;
    case "recording.resume": return `carried on recording${st}`;
    case "recording.expired": return "an old studio recording was deleted (retention setting)";
    case "local_recording.started": return `started local recording${st}`;
    case "local_recording.stopped": return `stopped local recording${st}`;
    case "webinar.create": return `scheduled a webinar${st}`;
    default: return i.action;
  }
}

/** The kinds the history can be narrowed to (the server's `kind`), with their menu labels. */
export const ACTIVITY_KINDS: [string, string][] = [["", "Everything"], ["projects", "Projects"], ["files", "Files, transcripts and AI"],
  ["members", "Members"], ["studios", "Studios"], ["live", "Live, recordings and webinars"], ["brand", "Brand kits"]];

/** The request path for one page of the history, with the chosen kind and person (empty = all). */
export function activityPath(ws: string, o: { kind?: string; actor?: string; before?: string }): string {
  const p = new URLSearchParams();
  if (o.kind) p.set("kind", o.kind);
  if (o.actor) p.set("actor", o.actor);
  if (o.before) p.set("before", o.before);
  const qs = p.toString();
  return `/workspaces/${ws}/activity${qs ? `?${qs}` : ""}`;
}

/** Whether an entry matches the search words: every word must appear in who did it, what happened or their email (case ignored). */
export function activityMatches(i: ActivityItem, search: string): boolean {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = `${activityWho(i)} ${i.actor?.email ?? ""} ${activityText(i)}`.toLowerCase();
  return words.every(w => hay.includes(w));
}

/** The people seen in the loaded entries, for the person menu: [id, name], once each, by name. */
export function activityPeople(items: ActivityItem[]): [string, string][] {
  const m = new Map<string, string>();
  for (const i of items) if (i.actor?.id) m.set(i.actor.id, i.actor.name);
  return [...m].sort((a, b) => a[1].localeCompare(b[1]));
}

/** "Ada" for a person, "DataYade" for things the platform did by itself. */
export function activityWho(i: ActivityItem): string {
  return i.actor ? i.actor.name : (i.action.startsWith("studio.guest_") ? "" : "DataYade");
}
