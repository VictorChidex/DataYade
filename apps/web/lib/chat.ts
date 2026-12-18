/** Studio chat: text messages sent over the live room's data channel (LiveKit text streams). Nothing is stored on the
 * server: people see the messages sent while they are in the room. */
export const CHAT_TOPIC = "lk.chat";
export const MAX_CHAT = 500;   // characters in one message
export const KEEP_CHAT = 200;  // messages kept on screen

export type ChatMsg = { id: string; from: string; name: string; text: string; at: number; mine: boolean; host: boolean };

/** The message as it will be sent: trimmed, at most 3 lines in a row blank-free, cut to MAX_CHAT; "" = nothing to send. */
export function cleanChat(text: string): string {
  return text.replace(/\r\n?/g, "\n").replace(/\n{3,}/g, "\n\n").trim().slice(0, MAX_CHAT).trim();
}

/** Adds a message in time order, ignoring one already shown (same id) and keeping only the newest KEEP_CHAT. */
export function addChat(list: ChatMsg[], m: ChatMsg): ChatMsg[] {
  if (!m.text || list.some(x => x.id === m.id)) return list;
  const out = [...list, m];
  if (out.length > 1 && out[out.length - 2].at > m.at) out.sort((a, b) => a.at - b.at);
  return out.length > KEEP_CHAT ? out.slice(out.length - KEEP_CHAT) : out;
}

/** "14:05" in the viewer's own time. */
export function chatTime(at: number): string {
  const d = new Date(at);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** Messages in a row from the same person within 2 minutes share one name line. */
export function sameSender(prev: ChatMsg | undefined, m: ChatMsg): boolean {
  return !!prev && prev.from === m.from && m.at - prev.at < 120_000;
}
