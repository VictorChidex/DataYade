// Plain-English lines for the workspace activity history (GET /workspaces/{w}/activity).
export type ActivityItem = {
  id: string; action: string; at: string;
  actor: { name: string; email: string } | null;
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
    case "project.trashed": return `moved project ${q(d.name)} to the trash`;
    case "project.restored": return `restored project ${q(d.name)} from the trash`;
    case "project.deleted": return `deleted project ${q(d.name)} for good`;
    case "project.review_requested": return `asked for a review of ${q(d.name)}`;
    case "project.review_withdrawn": return `withdrew the review request for ${q(d.name)}`;
    case "project.approved": return `approved ${q(d.name)}`;
    case "project.changes_requested": return `asked for changes to ${q(d.name)}`;
    case "project.trash_emptied": return `emptied the trash (${d.count} project${d.count === 1 ? "" : "s"})`;
    case "asset.deleted": return `deleted the file ${q(d.name)}`;
    case "asset.proxy_retry": return "retried a preview copy";
    case "assets.tag_rename": return `renamed a tag (${d.files} file${d.files === 1 ? "" : "s"})`;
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
    case "studio.host_join": return d.studio ? `opened studio ${q(d.studio)}` : "opened a studio";
    case "studio.invite_created": return `made a ${d.cohost ? "co-host" : "guest"} link${st}`;
    case "studio.invite_revoked": return "withdrew a studio link";
    case "studio.guest_join": return `a guest joined${st}`;
    case "studio.guest_waiting": return `a guest is waiting${st}`;
    case "studio.guest_admitted": return `let a guest in${st}`;
    case "studio.guest_denied": return `turned a guest away${st}`;
    case "studio.guest_removed": return `removed a guest${st}`;
    case "studio.settings": return `turned the waiting room ${d.waiting_room ? "on" : "off"}${st}`;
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
    case "recording.expired": return "an old studio recording was deleted (retention setting)";
    case "local_recording.started": return `started local recording${st}`;
    case "local_recording.stopped": return `stopped local recording${st}`;
    case "webinar.create": return `scheduled a webinar${st}`;
    default: return i.action;
  }
}

/** "Ada" for a person, "DataYade" for things the platform did by itself. */
export function activityWho(i: ActivityItem): string {
  return i.actor ? i.actor.name : (i.action.startsWith("studio.guest_") ? "" : "DataYade");
}
