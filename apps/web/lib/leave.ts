/** Why someone left the live room, in words. The numbers are LiveKit's DisconnectReason values (kept here so this file
 * has no dependencies and can be tested on its own). */
export const REASON = { UNKNOWN: 0, CLIENT_INITIATED: 1, DUPLICATE_IDENTITY: 2, SERVER_SHUTDOWN: 3, PARTICIPANT_REMOVED: 4, ROOM_DELETED: 5 } as const;

/** The notice to show on the pre-join screen after leaving, or "" when the person left on purpose. */
export function leaveNotice(reason: number | undefined, role: "host" | "guest"): string {
  switch (reason) {
    case REASON.CLIENT_INITIATED: return "";
    case REASON.PARTICIPANT_REMOVED:
      return role === "guest" ? "The host removed you from the studio." : "You were removed from the studio.";
    case REASON.DUPLICATE_IDENTITY: return "You joined this studio from another tab or device, so this one was disconnected.";
    case REASON.ROOM_DELETED: return role === "guest" ? "The host closed the studio." : "The studio room was closed.";
    case REASON.SERVER_SHUTDOWN: return "The live server restarted. Join again in a moment.";
    default: return "The connection to the studio was lost. Check your network and join again.";
  }
}

/** The error to show when joining failed before the room ever connected. A failed signal connection means the live
 * server (LiveKit) can't be reached at all, which on a local install almost always means Docker isn't running. */
export function joinError(message: string, role: "host" | "guest"): string {
  if (/signal connection|failed to fetch|websocket|networkerror|ECONNREFUSED/i.test(message))
    return role === "host"
      ? "Couldn't reach the live studio server. On this computer that usually means Docker Desktop isn't running: start it, then restart DataYade (scripts\\local.ps1) and join again."
      : "Couldn't reach the live studio server. Ask the host to check it's running, then join again.";
  return message || "Couldn't join the studio. Try again in a moment.";
}
