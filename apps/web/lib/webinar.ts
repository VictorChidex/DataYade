/** Webinar helpers shared by the host panel and the public event page (pure, tested in webinar.test.ts). */
export type EventInfo = { title: string; description: string; starts_at: string; duration_minutes: number; status: "scheduled" | "live" | "ended";
  host: string; can_register: boolean; registration_note: string; has_replay: boolean; waitlist?: boolean };

/** "in 2 days", "in 3 h 5 min", "in 45 s", or "" once it has started. */
export function startsIn(startsAt: string, now: number): string {
  const s = Math.floor((Date.parse(startsAt) - now) / 1000);
  if (!(s > 0)) return "";
  if (s >= 2 * 86400) return `in ${Math.floor(s / 86400)} days`;
  if (s >= 3600) return `in ${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
  if (s >= 60) return `in ${Math.floor(s / 60)} min ${s % 60} s`;
  return `in ${s} s`;
}

/** Value for <input type="datetime-local"> in the viewer's own time zone. */
export function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** The personal watch secret: from the link (?t=) first, else saved earlier for this event. */
export function pickToken(search: string, saved: string | null): string | null {
  const t = new URLSearchParams(search).get("t");
  return t && t.length >= 10 ? t : saved;
}

/** Calendar file (.ics) so people can add the event to their calendar. */
export function ics(ev: { title: string; description: string; starts_at: string; duration_minutes: number }, url: string): string {
  const f = (ms: number) => new Date(ms).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const esc = (s: string) => s.replace(/\\/g, "\\\\").replace(/[,;]/g, m => "\\" + m).replace(/\r?\n/g, "\\n");
  const start = Date.parse(ev.starts_at);
  return ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DataYade//Webinar//EN", "BEGIN:VEVENT", `UID:${f(start)}-${encodeURIComponent(url).slice(-40)}@datayade`,
    `DTSTAMP:${f(Date.now())}`, `DTSTART:${f(start)}`, `DTEND:${f(start + ev.duration_minutes * 60000)}`, `SUMMARY:${esc(ev.title)}`,
    `DESCRIPTION:${esc((ev.description ? ev.description + "\n\n" : "") + "Watch: " + url)}`, `URL:${url}`, "END:VEVENT", "END:VCALENDAR", ""].join("\r\n");
}

/** "Add to calendar" links for web calendars. They carry the public event page (never the personal link: calendar
 * entries get shared and synced). */
export function calendarLinks(ev: { title: string; description: string; starts_at: string; duration_minutes: number }, url: string) {
  const start = new Date(ev.starts_at), end = new Date(start.getTime() + ev.duration_minutes * 60000);
  const g = (d: Date) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const details = (ev.description ? ev.description.slice(0, 800) + "\n\n" : "") + "Watch: " + url;
  const q = (o: Record<string, string>) => new URLSearchParams(o).toString();
  const outlook = (host: string) => `https://${host}/calendar/0/action/compose?` + q({ path: "/calendar/action/compose", rru: "addevent",
    subject: ev.title, startdt: start.toISOString(), enddt: end.toISOString(), body: details, location: url });
  return {
    google: "https://calendar.google.com/calendar/render?" + q({ action: "TEMPLATE", text: ev.title, dates: `${g(start)}/${g(end)}`, details, location: url }),
    outlook: outlook("outlook.live.com"),
    office: outlook("outlook.office.com"),
  };
}

export type AudienceQuestion = { id: string; text: string; status: "open" | "answered" | "hidden"; votes: number; name: string; created_at: string; mine?: boolean; voted?: boolean };

/** Banner text for showing a question on screen: "Ada asks: …", within the banner's 200 characters. */
export function questionBanner(q: { name: string; text: string }): string {
  const who = (q.name.trim().split(/\s+/)[0] || "Someone").slice(0, 40);
  const head = `${who} asks: `;
  const room = 200 - head.length;
  const t = q.text.trim().replace(/\s+/g, " ");
  return head + (t.length > room ? t.slice(0, room - 1).trimEnd() + "…" : t);
}

/** The reader's time zone at the event's start (daylight saving included), for email times: minutes east of UTC and
 * the browser's short name for it ("EST", "GMT+1"). */
export function zoneAt(startsAt: string, locale?: string): { tz_offset: number; tz_label: string } {
  const d = new Date(startsAt);
  const label = new Intl.DateTimeFormat(locale, { timeZoneName: "short" }).formatToParts(d).find(p => p.type === "timeZoneName")?.value ?? "";
  return { tz_offset: -d.getTimezoneOffset(), tz_label: label.slice(0, 16) };
}

/** "Thu 1 Jul 2027, 16:00 UTC": for previews, which are made on the server and can't know the reader's zone. */
export function utcWhen(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const p = (n: number) => String(n).padStart(2, "0");
  return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
}

/** Page title and link-preview text for an event page (shared links in chats and social posts). Event pages are
 * unlisted: search engines are asked not to index them. */
export function eventMeta(ev: Pick<EventInfo, "title" | "description" | "starts_at" | "host" | "status">) {
  const title = ev.host ? `${ev.title} · ${ev.host}` : ev.title;
  const lead = ev.status === "live" ? "Live now" : ev.status === "ended" ? "Replay" : utcWhen(ev.starts_at);
  const desc = ev.description.replace(/\s+/g, " ").trim();
  const description = [lead, desc.length > 160 ? desc.slice(0, 159).trimEnd() + "…" : desc].filter(Boolean).join(" · ");
  return { title, description, robots: { index: false, follow: false },
    openGraph: { title, description, type: "website" as const, siteName: "DataYade" },
    twitter: { card: "summary_large_image" as const, title, description } };
}

export type Poll = { id: string; question: string; options: string[]; status: "draft" | "open" | "closed"; total: number;
  created_at: string; counts?: number[]; my_vote?: number | null; /** viewers may pick several answers */ multi?: boolean; my_votes?: number[];
  /** a quiz: `correct` (the right answers) reaches viewers once it's closed, with `got_it`; the host always has it, with `right` (how many got it) */
  quiz?: boolean; correct?: number[]; got_it?: boolean | null; right?: number };

/** A viewer's running quiz score, or null before any quiz has closed. */
export function scoreLine(s?: { right: number; of: number } | null): string | null {
  if (!s || !s.of) return null;
  return `Quiz score: ${s.right} of ${s.of} right${s.right === s.of ? (s.of > 1 ? " — all of them!" : "") : ""}`;
}

export type QuizBoard = { quizzes: number; players: number; top: { name: string; right: number }[] };

/** Leaderboard rows with places: people tied on right answers share a place (1, 2, 2, 4). */
export function boardPlaces(top: QuizBoard["top"]): { place: number; name: string; right: number }[] {
  return top.map((r, i) => ({ ...r, place: top.findIndex(x => x.right === r.right) + 1 || i + 1 }));
}

/** Marking an answer right in the host's form: one right answer unless viewers may pick several (tap again to unmark). */
export function toggleCorrect(correct: number[], i: number, multi: boolean): number[] {
  if (correct.includes(i)) return correct.filter(x => x !== i);
  return multi ? [...correct, i].sort((a, b) => a - b) : [i];
}

/** The marked answers' positions once blank answer boxes are left out (what the server numbers them by). */
export function quizIndexes(opts: string[], correct: number[]): number[] {
  const kept = opts.map((o, i) => [o.trim(), i] as const).filter(([o]) => o).map(([, i]) => i);
  return correct.map(c => kept.indexOf(c)).filter(i => i >= 0).sort((a, b) => a - b);
}

/** Whole-number percentages for each answer that add up to 100 (largest remainders), or all 0 with no votes. */
export function percents(counts: number[]): number[] {
  const total = counts.reduce((a, b) => a + b, 0);
  if (!total) return counts.map(() => 0);
  const raw = counts.map(c => (c * 100) / total);
  const out = raw.map(Math.floor);
  let left = 100 - out.reduce((a, b) => a + b, 0);
  raw.map((r, i) => [r - Math.floor(r), i] as const).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left > 0) { out[i]++; left--; } });
  return out;
}

/** A poll's percentages: shares of the votes (adding up to 100), or with several answers allowed, the share of voters who
 *  picked each answer (so they can add up to more than 100). */
export function pollPercents(p: Pick<Poll, "options" | "counts" | "multi" | "total">): number[] {
  const counts = p.counts ?? p.options.map(() => 0);
  if (!p.multi) return percents(counts);
  return counts.map(c => (p.total > 0 ? Math.round((c * 100) / p.total) : 0));
}

/** The answers a viewer has picked: several on a multi poll, else the one. */
export const myPicks = (p: Pick<Poll, "my_vote" | "my_votes">): number[] => p.my_votes ?? (p.my_vote == null ? [] : [p.my_vote]);

/** A viewer's new set of answers after tapping one: a multi poll toggles it (never down to none); otherwise it replaces the vote. */
export function togglePick(p: Pick<Poll, "my_vote" | "my_votes" | "multi">, i: number): number[] {
  if (!p.multi) return [i];
  const cur = myPicks(p);
  const next = cur.includes(i) ? cur.filter(x => x !== i) : [...cur, i].sort((a, b) => a - b);
  return next.length ? next : cur;
}

/** "Poll: Which tip next? · Cuts 50% · Colour 33% · Audio 17%" for the stream's banner (with several answers allowed: "(pick any)", shares of voters). */
export function pollBanner(p: Pick<Poll, "question" | "options" | "counts"> & Partial<Pick<Poll, "multi" | "total" | "correct" | "status">>): string {
  const pc = pollPercents({ ...p, multi: !!p.multi, total: p.total ?? 0 });
  const right = p.status === "closed" ? new Set(p.correct ?? []) : new Set<number>();   // a closed quiz shows its answer
  const opts = p.options.map((o, i) => `${o}${right.has(i) ? " ✓" : ""} ${pc[i]}%`);
  if (p.multi) return [`Poll (pick any): ${p.question}`, ...opts].join(" · ").slice(0, 200);
  return [`${right.size ? "Quiz" : "Poll"}: ${p.question}`, ...opts].join(" · ").slice(0, 200);
}

/** Whether the stream banner still shows what a panel put there. Polls and audience questions share the one banner;
 * when the other (or the host's own banner box) takes it or switches it off, the panel stops claiming it. */
export function bannerStillMine(banner: { visible: boolean; text: string }, written: string | null): boolean {
  return written !== null && banner.visible && banner.text === written;
}

/** What a reply answers: a short quote (the first 80 characters), or only that it's gone (the host hid it). */
export type ChatQuote = { id: number; gone?: boolean; name?: string; host?: boolean; text?: string };
/** A message's emoji reactions: how many of each, and which ones are this person's. */
export type ChatLikes = { counts: Record<string, number>; mine: string[] };
export type ChatMessage = { id: number; name: string; text: string; host: boolean; created_at: string; mine?: boolean; hidden?: boolean; reply_to?: ChatQuote; reactions?: ChatLikes };
export const CHAT_EMOJI = ["👍", "❤️", "😂", "🎉", "👀"];
export const REACTED_SCAN = 200;   // the server sends the reactions of this many newest messages with each poll

/** Puts the reactions that came with a poll onto the messages. The newest REACTED_SCAN messages missing from `likes`
 * have none (any they had were taken off); older ones keep what they had. */
export function withLikes(list: ChatMessage[], likes: Record<string, ChatLikes> = {}): ChatMessage[] {
  const from = list.length - REACTED_SCAN;
  return list.map((m, i) => {
    const l = likes[String(m.id)];
    if (l) return { ...m, reactions: l };
    if (i >= from && m.reactions) { const { reactions: _, ...rest } = m; return rest; }
    return m;
  });
}

/** One message's reactions changed (from the answer to a tap). */
export const setLikes = (list: ChatMessage[], id: number, l: ChatLikes): ChatMessage[] =>
  list.map(m => m.id !== id ? m : Object.keys(l.counts).length ? { ...m, reactions: l } : (({ reactions: _, ...rest }) => rest)(m));

/** The line shown above a reply: "Ann: How do I export a short…", "Sam (host): …", or "a removed message". */
export function quoteLine(q: ChatQuote): string {
  if (q.gone || !q.text) return "a removed message";
  const cut = q.text.length > 60 ? q.text.slice(0, 60).trimEnd() + "…" : q.text;
  return `${q.name ?? ""}${q.host ? " (host)" : ""}: ${cut}`;
}

/** Adds newly fetched messages to the list (no doubles, in order), drops removed ones, keeps the newest `keep`. */
export function mergeChat(list: ChatMessage[], incoming: ChatMessage[], removed: number[] = [], keep = 300): ChatMessage[] {
  const gone = new Set(removed);
  const byId = new Map(list.map(m => [m.id, m]));
  for (const m of incoming) byId.set(m.id, m);
  return [...byId.values()].filter(m => !gone.has(m.id)).sort((a, b) => a.id - b.id).slice(-keep);
}

/** How many floating emoji to draw for counts that just arrived: own taps (already drawn when tapped) are taken off,
 * and each kind is capped so a burst stays readable. `mine` is updated in place. */
/** The host's reaction strip: each reaction tapped so far, in the viewers' button order, with the taps since the last
 * look (`recent`) so a burst can be highlighted. */
export function reactionStrip(choices: string[], totals: Record<string, number>, recent: Record<string, number>) {
  return choices.filter(e => (totals[e] ?? 0) > 0).map(e => ({ emoji: e, total: totals[e], recent: recent[e] ?? 0 }));
}

export function toFloat(counts: Record<string, number>, mine: Record<string, number>, cap = 8): [string, number][] {
  const out: [string, number][] = [];
  for (const [e, n] of Object.entries(counts)) {
    const own = Math.min(mine[e] ?? 0, n);
    mine[e] = (mine[e] ?? 0) - own;
    const k = Math.min(n - own, cap);
    if (k > 0) out.push([e, k]);
  }
  return out;
}

/** "42 reactions (👏 30, 🔥 12)": the webinar's reaction totals for the attendance line, or "" when there are none. */
export function reactionsText(totals: Record<string, number> | undefined): string {
  const parts = Object.entries(totals ?? {}).filter(([, n]) => n > 0);
  const sum = parts.reduce((s, [, n]) => s + n, 0);
  return sum ? `${sum} reaction${sum === 1 ? "" : "s"} (${parts.map(([e, n]) => `${e} ${n}`).join(", ")})` : "";
}
