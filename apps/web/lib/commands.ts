// Typed production commands for the studio stage ("focus on Alice", "lower third Jane Doe, CEO", "5 minute countdown").
// Rules, not a model: free, instant, predictable. Pure: state in, state out, so it is unit-tested and undo is a stack.
import { qrOk } from "./qr.ts";
import type { Layout, StageState } from "./stage.ts";

export type Person = { identity: string; name: string };
export type Outcome =
  | { ok: true; state: StageState; said: string[] }
  | { ok: true; scene: { id: string; name: string }; said: string[] }
  | { ok: false; error: string };

export type Bookends = { intro?: { id: string; name: string } | null; outro?: { id: string; name: string } | null };
export const EXAMPLES = [
  "grid", "focus on Alice", "solo Bob", "take Carol off stage", "bring Carol back",
  "lower third Jane Doe, CEO", "hide lower third", "banner Q&A starts now", "5 minute countdown",
  "show qr https://example.com/signup", "clean screen", "scene Intro", "names off", "play intro", "stop clip",
];

const LAYOUT_WORDS: [RegExp, Layout, string][] = [
  [/^(grid|gallery|everyone|show everyone|all)$/, "grid", "grid"],
  [/^(speaker|speaker view|spotlight|featured)$/, "speaker", "speaker"],
  [/^(side|side by side|side-by-side|split)$/, "side", "side by side"],
  [/^(solo|one person|single)$/, "solo", "solo"],
  [/^(screen|screen share|screenshare|presentation|slides)$/, "screen", "screen share"],
];

const clean = (s: string) => s.trim().replace(/\s+/g, " ");
const low = (s: string) => clean(s).toLowerCase();

/** The one person a name points at: exact name, else a unique name or first-name prefix. */
export function findPerson(q: string, people: Person[]): Person | string {
  const n = low(q).replace(/^(the )?(guest|host|speaker) /, "");
  if (!n) return "Say who, for example “focus on Alice”.";
  const exact = people.filter(p => low(p.name) === n);
  if (exact.length === 1) return exact[0];
  const pre = people.filter(p => low(p.name).startsWith(n) || low(p.name).split(" ").some(w => w.startsWith(n)));
  if (pre.length === 1) return pre[0];
  if (pre.length > 1) return `“${clean(q)}” could be ${pre.map(p => p.name).join(" or ")}: use more of the name.`;
  return people.length ? `Nobody called “${clean(q)}” is here (here: ${people.map(p => p.name).join(", ")}).` : "Nobody is in the studio yet.";
}

function minutesFrom(s: string): number | null {
  const m = s.match(/(\d+(?:\.\d+)?)\s*(m|min|mins|minute|minutes|s|sec|secs|second|seconds)\b/);
  if (!m) return null;
  const v = parseFloat(m[1]) / (/^s/.test(m[2]) ? 60 : 1);
  return v > 0 && v <= 180 ? v : null;
}

/** One command. Returns the new state and what it did, or an error a person can act on. */
function one(cmd: string, s: StageState, people: Person[], now: number, media: Bookends): { state: StageState; said: string } | string {
  const raw = clean(cmd);
  const c = raw.toLowerCase().replace(/[.!]+$/, "").replace(/^(please |can you |could you |now |ok |okay )+/, "").replace(/ please$/, "");
  const rest = (re: RegExp) => clean(raw.slice(raw.toLowerCase().search(re)).replace(re, ""));

  // layouts: "grid", "switch to speaker view", "layout side by side"
  const lay = c.replace(/^(switch|change|go|cut)( back)? to /, "").replace(/^(layout|use|show) /, "").replace(/ (layout|view|mode)$/, "");
  for (const [re, layout, label] of LAYOUT_WORDS) if (re.test(lay)) return { state: { ...s, layout }, said: `Layout: ${label}` };
  if (/^(custom|my|my own|designed)$/.test(lay)) return s.custom.length ? { state: { ...s, layout: "custom" }, said: "Layout: custom" }
    : "No custom layout is designed yet: make one under “Custom layout” in the Scenes panel.";

  // people
  let m;
  if ((m = c.match(/^(focus on|focus|feature|spotlight|switch to|cut to|show) (.+)$/)) && !/^(names?|logo|qr|banner|lower third|countdown|everyone)\b/.test(m[2])) {
    const p = findPerson(m[2], people); if (typeof p === "string") return p;
    return { state: { ...s, layout: s.layout === "grid" || s.layout === "side" ? "speaker" : s.layout, focus: p.identity, offstage: s.offstage.filter(x => x !== p.identity) },
      said: `Featuring ${p.name}` };
  }
  if ((m = c.match(/^(solo|only) (.+)$/))) {
    const p = findPerson(m[2], people); if (typeof p === "string") return p;
    return { state: { ...s, layout: "solo", focus: p.identity, offstage: s.offstage.filter(x => x !== p.identity) }, said: `Only ${p.name} on the stream` };
  }
  if ((m = c.match(/^(?:take|move|send|put) (.+?) (?:off stage|off the stream|offstage|backstage|off)$/)) || (m = c.match(/^(?:hide|remove|backstage) (.+)$/))) {
    if (!/^(names?|logo|qr( code)?|banner|lower third|countdown|everything|all)$/.test(m[1])) {
      const p = findPerson(m[1], people); if (typeof p === "string") return p;
      return { state: { ...s, offstage: [...new Set([...s.offstage, p.identity])], focus: s.focus === p.identity ? null : s.focus }, said: `${p.name} is backstage` };
    }
  }
  if ((m = c.match(/^(?:bring|put|add) (.+?)(?: back)?(?: on stage| onstage| on| on the stream| in)?(?: back)?$/)) && !/^(names?|logo|qr|banner|lower third|countdown)\b/.test(m[1])) {
    const p = findPerson(m[1], people); if (typeof p === "string") return p;
    return { state: { ...s, offstage: s.offstage.filter(x => x !== p.identity) }, said: `${p.name} is on the stream` };
  }
  if (/^(everyone|all) (on stage|back|on)$|^bring everyone (back|on)/.test(c)) return { state: { ...s, offstage: [], layout: "grid", focus: null }, said: "Everyone on the stream, grid" };

  // clips on the stream: "play intro", "play the outro", "stop clip"
  if ((m = c.match(/^(?:play|roll|run|start)(?: the)? (intro|outro)(?: video| clip)?$/))) {
    const b = media[m[1] as "intro" | "outro"];
    if (!b) return `No ${m[1]} is chosen for this workspace (pick one in the editor's Intro & outro box).`;
    return { state: { ...s, clip: { ...s.clip, asset_id: b.id, visible: true, started_at: new Date(now).toISOString() } }, said: `Playing the ${m[1]}: ${b.name}` };
  }
  if (/^(stop|end|cut|hide)( the)? (clip|video|intro|outro|playback)$/.test(c)) return { state: { ...s, clip: { ...s.clip, visible: false } }, said: "Clip stopped" };

  // hiding things
  if (/^(clean|clear)( the)?( screen| stage| up| everything)?$|^hide (everything|all)$/.test(c))
    return { state: { ...s, lower_third: { ...s.lower_third, visible: false }, banner: { ...s.banner, visible: false }, qr: { ...s.qr, visible: false }, countdown: { ...s.countdown, visible: false } },
      said: "Cleared the lower third, banner, QR code and countdown" };
  if (/^(hide|remove|clear|drop) (the )?lower ?third$|^lower ?third off$/.test(c)) return { state: { ...s, lower_third: { ...s.lower_third, visible: false } }, said: "Lower third hidden" };
  if (/^(hide|remove|clear|drop) (the )?banner$|^banner off$/.test(c)) return { state: { ...s, banner: { ...s.banner, visible: false } }, said: "Banner hidden" };
  if (/^(hide|remove|stop|cancel|end) (the )?countdown$|^countdown off$/.test(c)) return { state: { ...s, countdown: { ...s.countdown, visible: false } }, said: "Countdown hidden" };
  if (/^(hide|remove) (the )?qr( code)?$|^qr( code)? off$/.test(c)) return { state: { ...s, qr: { ...s.qr, visible: false } }, said: "QR code hidden" };
  if (/^(hide|remove) (the )?logo$|^logo off$/.test(c)) return { state: { ...s, logo: { ...s.logo, visible: false } }, said: "Logo hidden" };
  if (/^(show|add) (the )?logo$|^logo on$/.test(c)) return s.logo.url || s.logo.asset_id ? { state: { ...s, logo: { ...s.logo, visible: true } }, said: "Logo shown" } : "No logo is chosen yet: pick one under Look.";
  if (/^(hide|remove) (the )?(name tags|names)$|^(name tags|names) off$/.test(c)) return { state: { ...s, names: false }, said: "Name tags off" };
  if (/^(show|add) (the )?(name tags|names)$|^(name tags|names) on$/.test(c)) return { state: { ...s, names: true }, said: "Name tags on" };

  // lower third: "lower third Jane Doe, CEO" / "lower third Jane Doe - CEO" / "show lower third"
  if (/^(show |add |put up )?(a |the )?lower ?third\b/.test(c)) {
    const t = rest(/^(show |add |put up )?(a |the )?lower ?third\s*(:|for)?\s*/i);
    if (!t) return s.lower_third.title ? { state: { ...s, lower_third: { ...s.lower_third, visible: true } }, said: `Lower third: ${s.lower_third.title}` } : "Say what it says, for example “lower third Jane Doe, CEO”.";
    const [title, ...sub] = t.split(/\s*(?:,| - | – | — |\|)\s*/);
    return { state: { ...s, lower_third: { ...s.lower_third, visible: true, title: title.slice(0, 80), subtitle: sub.join(", ").slice(0, 120) } }, said: `Lower third: ${title}${sub.length ? ` (${sub.join(", ")})` : ""}` };
  }
  // banner: "banner Q&A starts now"
  if (/^(show |add |put up )?(a |the )?banner\b/.test(c)) {
    const t = rest(/^(show |add |put up )?(a |the )?banner\s*(:|saying|that says)?\s*/i).replace(/^["“]|["”]$/g, "");
    if (!t) return s.banner.text ? { state: { ...s, banner: { ...s.banner, visible: true } }, said: "Banner shown" } : "Say what it says, for example “banner Q&A starts now”.";
    return { state: { ...s, banner: { ...s.banner, visible: true, text: t.slice(0, 200) } }, said: `Banner: ${t.slice(0, 200)}` };
  }
  // countdown: "5 minute countdown", "countdown 90 seconds Back soon", "start a 10 min countdown"
  if (/countdown|count down/.test(c)) {
    const mins = minutesFrom(c);
    if (mins === null) return "Say how long, for example “5 minute countdown” (up to 180 minutes).";
    const title = clean(raw.replace(/^(start |show |add )?(a |the )?/i, "").replace(/(\d+(?:\.\d+)?)\s*(m|min|mins|minute|minutes|s|sec|secs|second|seconds)\b/i, "").replace(/count ?down/i, "").replace(/^(for|of)\s+/i, "").replace(/^[-:,\s]+|[-:,\s]+$/g, ""));
    const label = mins >= 1 ? `${+mins.toFixed(1)} min` : `${Math.round(mins * 60)} s`;
    return { state: { ...s, countdown: { visible: true, title: (title || s.countdown.title || "Starting soon").slice(0, 60), ends_at: new Date(now + mins * 60000).toISOString() } }, said: `Countdown: ${label}` };
  }
  // QR: "show qr https://…", "qr https://… Scan to register", "show qr"
  if (/^(show |add |put up )?(a |the )?qr( code)?\b/.test(c)) {
    const t = rest(/^(show |add |put up )?(a |the )?qr( code)?\s*(for|to)?\s*/i);
    const [link, ...label] = t.split(" ");
    if (!t) return qrOk(s.qr.link) ? { state: { ...s, qr: { ...s.qr, visible: true } }, said: "QR code shown" } : "Say the link, for example “show qr https://example.com”.";
    if (!qrOk(link)) return "The QR code needs a web link starting with http:// or https://.";
    return { state: { ...s, qr: { ...s.qr, visible: true, link, label: label.length ? label.join(" ").slice(0, 40) : s.qr.label, url: s.qr.link === link ? s.qr.url : null } }, said: `QR code: ${link}` };
  }
  return `I don't know “${raw}”. Try: ${EXAMPLES.slice(0, 6).join(" · ")}.`;
}

/** A line of commands joined by ";" or " then ". All or nothing: one bad command changes nothing.
 *  "scene NAME" switches to a saved scene and must be on its own. */
export function runCommands(input: string, state: StageState, people: Person[], scenes: { id: string; name: string }[] = [], now = Date.now(), media: Bookends = {}): Outcome {
  const line = clean(input);
  if (!line) return { ok: false, error: "Type a command, for example “focus on Alice”." };
  if (line.length > 400) return { ok: false, error: "That's too long: one or two commands at a time." };
  const sm = line.match(/^(?:go to |switch to |use |apply )?(?:the )?scene (.+)$/i);
  if (sm) {
    const q = low(sm[1]);
    const hit = scenes.filter(x => low(x.name) === q);
    const pre = hit.length ? hit : scenes.filter(x => low(x.name).startsWith(q));
    if (pre.length === 1) return { ok: true, scene: pre[0], said: [`Scene: ${pre[0].name}`] };
    return { ok: false, error: pre.length ? `“${sm[1]}” could be ${pre.map(x => x.name).join(" or ")}.` : scenes.length ? `No saved scene called “${sm[1]}” (saved: ${scenes.map(x => x.name).join(", ")}).` : "No scenes are saved yet." };
  }
  const parts = line.split(/\s*;\s*|\s+then\s+/i).filter(Boolean);
  if (parts.length > 6) return { ok: false, error: "Up to 6 commands at a time." };
  let s = state; const said: string[] = [];
  for (const p of parts) {
    const r = one(p, s, people, now, media);
    if (typeof r === "string") return { ok: false, error: parts.length > 1 ? `“${clean(p)}”: ${r} Nothing was changed.` : r };
    s = r.state; said.push(r.said);
  }
  return { ok: true, state: s, said };
}

/** Check a rundown before saving: each step is tried in order on the stage as the steps before it leave it.
 * "blocking": the command itself isn't understood (fix before saving). "warning": it depends on who or what is
 * there at show time (a guest not in yet, a scene or intro not made yet), so it can be saved. */
export function checkSteps(steps: { command: string }[], state: StageState, people: Person[], scenes: { id: string; name: string }[] = [], media: Bookends = {}, now = Date.now()):
  ({ level: "ok" } | { level: "warning" | "blocking"; text: string })[] {
  let s = state;
  return steps.map(st => {
    const r = runCommands(st.command, s, people, scenes, now, media);
    if (r.ok) { if ("state" in r) s = r.state; return { level: "ok" as const }; }
    const soft = /(^|: )(Nobody|No saved scene|No scenes|No (intro|outro) is chosen|No logo|No custom layout|“[^”]*” could be)/.test(r.error);
    return { level: soft ? "warning" as const : "blocking" as const, text: r.error };
  });
}
