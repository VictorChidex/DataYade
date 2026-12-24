// Web addresses in chat messages, split out so they can be shown as links. Only http(s) addresses (and "www." ones, which
// get https://) become links: anything else, like javascript: or data:, stays plain text.
export type LinkPart = { text: string; href?: string };

const URL_RE = /\b(?:https?:\/\/|www\.)[^\s<>"'`]+/gi;
const TRAIL = /[.,;:!?'"”’»]+$/;

/** Cut punctuation that ends a sentence off the end of an address, and a closing bracket with no opening one in it. */
function trimEnd(u: string): string {
  let s = u.replace(TRAIL, "");
  for (const [open, close] of [["(", ")"], ["[", "]"]] as const) {
    while (s.endsWith(close) && s.split(open).length < s.split(close).length) s = s.slice(0, -1).replace(TRAIL, "");
  }
  return s;
}

/** The message as plain text pieces and link pieces, in order; joined together they give back the message unchanged. */
export function linkParts(message: string): LinkPart[] {
  const out: LinkPart[] = [];
  let at = 0;
  for (const m of message.matchAll(URL_RE)) {
    const raw = trimEnd(m[0]), start = m.index ?? 0;
    const href = /^https?:\/\//i.test(raw) ? raw : `https://${raw}`;
    let ok = false;
    try { const u = new URL(href); ok = (u.protocol === "http:" || u.protocol === "https:") && u.hostname.includes("."); } catch { ok = false; }
    if (!ok || raw.length < 5) continue;
    if (start > at) out.push({ text: message.slice(at, start) });
    out.push({ text: raw, href });
    at = start + raw.length;
  }
  if (at < message.length || !out.length) out.push({ text: message.slice(at) });
  return out;
}

/** A long address shortened for display (the link itself keeps the whole address). */
export const shortLink = (s: string, max = 60) => (s.length > max ? s.slice(0, max - 1) + "…" : s);
