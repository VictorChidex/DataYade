import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_PREFS, MEDIA_FILTERS, MEDIA_SORTS, PROJECT_SORTS, parsePrefs, serializePrefs, LOUDNESS_TARGETS, cleanArtist, PREFS_KEY, savePrefs, setPrefsPusher, syncPrefsFromAccount } from "./prefs.ts";
import { SORT_LABELS } from "./projects.ts";
import { MEDIA_FILTER_LABELS, MEDIA_SORT_LABELS } from "./media.ts";

const styles = ["classic", "minimal", "pop"];

test("parsePrefs returns defaults for missing or corrupt data", () => {
  for (const raw of [null, undefined, "", "not json", "[]", "7", "null"]) assert.deepEqual(parsePrefs(raw, styles), DEFAULT_PREFS);
});

test("parsePrefs keeps valid values and repairs invalid ones field by field", () => {
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: false, pps: 120, captionStyle: "pop", projectSort: "name", mediaFilter: "audio", follow: false, followCentre: false, chapters: false, mediaSort: "size", silenceLevel: "normal", silenceLeave: 0, snapPx: 16, cutAll: true, captionWords: 2, captionHighlight: "#39ff14", loudness: "podcast", artist: "The Show", album: "" }), styles), { snap: false, pps: 120, captionStyle: "pop", projectSort: "name", mediaFilter: "audio", follow: false, followCentre: false, chapters: false, mediaSort: "size", silenceLevel: "normal", silenceLeave: 0, snapPx: 16, cutAll: true, captionWords: 2, captionHighlight: "#39ff14", loudness: "podcast", artist: "The Show" , thumbPos: "bottom", thumbSide: "center", thumbLook: "box", thumbColor: "#ffffff", thumbSubColor: "", thumbFont: "", thumbBold: false, thumbSize: "", thumbEdge: "#000000", rampCurve: "linear", rampAll: false, captionMine: "", album: "" });
  assert.deepEqual(parsePrefs(JSON.stringify({ snap: "no", pps: 9999, captionStyle: "gone" }), styles), { snap: true, pps: 240, captionStyle: "classic", projectSort: "recent", mediaFilter: "all", follow: true, followCentre: false, chapters: true, mediaSort: "newest", silenceLevel: "normal", silenceLeave: 0, snapPx: 8, cutAll: false, captionWords: 0, captionHighlight: "", loudness: "", artist: "" , thumbPos: "bottom", thumbSide: "center", thumbLook: "box", thumbColor: "#ffffff", thumbSubColor: "", thumbFont: "", thumbBold: false, thumbSize: "", thumbEdge: "#000000", rampCurve: "linear", rampAll: false, captionMine: "", album: "" });
  assert.equal(parsePrefs(JSON.stringify({ pps: 1 }), styles).pps, 10);
  assert.equal(parsePrefs(JSON.stringify({ pps: "fast" }), styles).pps, 60);
  assert.equal(parsePrefs(JSON.stringify({ pps: null }), styles).pps, 60);
});

test("serialize then parse round-trips and stores nothing else", () => {
  const p = { snap: false, pps: 33, captionStyle: "minimal", projectSort: "oldest", mediaFilter: "image", follow: false, followCentre: true, chapters: true, mediaSort: "duration", silenceLevel: "gentle", silenceLeave: 0.8, snapPx: 24, cutAll: true, captionWords: 1, captionHighlight: "#ffe600", loudness: "youtube", artist: "", album: "Season 2",
    thumbPos: "top", thumbSide: "left", thumbLook: "outline", thumbColor: "#ffcc00", thumbSubColor: "#00e5ff", thumbFont: "georgia", thumbBold: true, thumbSize: "720p", thumbEdge: "#ff0000", rampCurve: "out", rampAll: true, captionMine: "c1|64|#ffe600|bottom|0|5|#000000|4|#000000|arialblack|1|0|#000000|0.55" };
  assert.deepEqual(parsePrefs(serializePrefs(p), styles), p);
  assert.deepEqual(Object.keys(JSON.parse(serializePrefs(p))).sort(), ["captionStyle", "chapters", "follow", "followCentre", "mediaFilter", "mediaSort", "pps", "projectSort", "captionWords", "captionHighlight", "cutAll", "silenceLeave", "silenceLevel", "snap", "snapPx", "loudness", "artist", "album", "thumbPos", "thumbSide", "thumbLook", "thumbColor", "thumbSubColor", "thumbFont", "thumbBold", "thumbSize", "thumbEdge", "rampCurve", "rampAll", "captionMine"].sort());
});

test("dashboard choices are validated and the allowed lists match the real sort and filter keys", () => {
  assert.deepEqual(PROJECT_SORTS.sort(), Object.keys(SORT_LABELS).sort());
  assert.deepEqual(MEDIA_FILTERS.sort(), Object.keys(MEDIA_FILTER_LABELS).sort());
  assert.deepEqual([...MEDIA_SORTS].sort(), Object.keys(MEDIA_SORT_LABELS).sort());
  const bad = parsePrefs(JSON.stringify({ projectSort: "random", mediaFilter: 5 }), styles);
  assert.equal(bad.projectSort, "recent"); assert.equal(bad.mediaFilter, "all");
  assert.equal(parsePrefs(JSON.stringify({ projectSort: "name-desc" }), styles).projectSort, "name-desc");
});

test("follow and chapters default to on and only accept booleans", () => {
  const d = parsePrefs(JSON.stringify({ follow: "no", chapters: 0 }), styles);
  assert.equal(d.follow, true); assert.equal(d.chapters, true);
  const off = parsePrefs(JSON.stringify({ follow: false, chapters: false }), styles);
  assert.equal(off.follow, false); assert.equal(off.chapters, false);
});

test("silence settings are remembered and validated, and the levels match the panel", async () => {
  const { readFileSync } = await import("node:fs");
  const P = await import("./prefs.ts");
  assert.equal(P.DEFAULT_PREFS.silenceLevel, "normal"); assert.equal(P.DEFAULT_PREFS.silenceLeave, 0);
  const p = P.parsePrefs(JSON.stringify({ silenceLevel: "tight", silenceLeave: 0.4 }), []);
  assert.equal(p.silenceLevel, "tight"); assert.equal(p.silenceLeave, 0.4);
  const bad = P.parsePrefs(JSON.stringify({ silenceLevel: "loud", silenceLeave: 0.3 }), []);
  assert.equal(bad.silenceLevel, "normal"); assert.equal(bad.silenceLeave, 0, "only the offered amounts are accepted");
  assert.equal(P.parsePrefs(P.serializePrefs(p), []).silenceLeave, 0.4);
  const panel = readFileSync(new URL("../components/SilencePanel.tsx", import.meta.url), "utf8");
  for (const k of P.SILENCE_LEVELS) assert.match(panel, new RegExp(`\\b${k}: \\{ label`), `panel offers ${k}`);
});

test("centred follow is off by default and only accepts a boolean", () => {
  assert.equal(parsePrefs(JSON.stringify({ followCentre: "yes" }), styles).followCentre, false);
  assert.equal(parsePrefs(JSON.stringify({ followCentre: true }), styles).followCentre, true);
});

test("snap distance is one of the offered choices", () => {
  assert.equal(parsePrefs(JSON.stringify({ snapPx: 4 }), []).snapPx, 4);
  assert.equal(parsePrefs(JSON.stringify({ snapPx: 7 }), []).snapPx, 8, "not offered: default");
  assert.equal(parsePrefs(JSON.stringify({ snapPx: "16" }), []).snapPx, 8);
});

test("the export loudness target is remembered only when it is a known one", () => {
  assert.equal(parsePrefs(JSON.stringify({ loudness: "broadcast" }), styles).loudness, "broadcast");
  assert.equal(parsePrefs(JSON.stringify({ loudness: "loud" }), styles).loudness, "");
  assert.equal(parsePrefs(JSON.stringify({ loudness: 3 }), styles).loudness, "");
  assert.deepEqual(LOUDNESS_TARGETS.map(t => t.key), ["", "podcast", "youtube", "broadcast"]);
});

test("the artist name is one line of at most 120 characters", () => {
  assert.equal(cleanArtist("The Sunday\nShow"), "The Sunday Show");
  assert.equal(cleanArtist("x".repeat(200)).length, 120);
  assert.equal(parsePrefs(JSON.stringify({ artist: 5 }), styles).artist, "");
  assert.equal(parsePrefs(JSON.stringify({ artist: "  DataYade Radio" }), styles).artist, "DataYade Radio");
  assert.equal(parsePrefs(JSON.stringify({ album: " Season\n2 " }), styles).album, "Season 2", "the album is cleaned the same way");
  assert.equal(parsePrefs(JSON.stringify({ album: 3 }), styles).album, "");
});

// a stand-in for the browser's localStorage, for the account sync tests
const store = new Map<string, string>();
(globalThis as { localStorage?: unknown }).localStorage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };

test("syncPrefsFromAccount: the account's preferences win and replace this browser's", async () => {
  store.set(PREFS_KEY, serializePrefs({ ...DEFAULT_PREFS, snap: true, pps: 60 }));
  let sent: unknown = null;
  const p = await syncPrefsFromAccount(styles, async () => ({ snap: false, pps: 120, captionStyle: "gone" }), async x => { sent = x; });
  assert.equal(p.snap, false); assert.equal(p.pps, 120);
  assert.equal(p.captionStyle, "classic", "checked like the local copy: an unknown style falls back");
  assert.equal(parsePrefs(store.get(PREFS_KEY), styles).pps, 120, "stored in this browser too");
  assert.equal(sent, null, "nothing sent back");
});

test("syncPrefsFromAccount: an account with none gets this browser's; a failure keeps the local copy", async () => {
  store.set(PREFS_KEY, serializePrefs({ ...DEFAULT_PREFS, pps: 33, artist: "The Show" }));
  let sent: Record<string, unknown> | null = null;
  const p = await syncPrefsFromAccount(styles, async () => ({}), async x => { sent = x as Record<string, unknown>; });
  assert.equal(p.pps, 33);
  assert.equal(sent!.pps, 33); assert.equal(sent!.artist, "The Show");
  const off = await syncPrefsFromAccount(styles, async () => { throw new Error("offline"); }, async () => { throw new Error("no"); });
  assert.equal(off.pps, 33, "offline: this browser's copy");
});

test("savePrefs sends the whole set to the account once, a second after the last change", async () => {
  store.set(PREFS_KEY, serializePrefs(DEFAULT_PREFS));
  const sent: Record<string, unknown>[] = [];
  setPrefsPusher(async x => { sent.push(x); });
  savePrefs({ pps: 90 }, styles); savePrefs({ snap: false }, styles);
  assert.equal(sent.length, 0, "not at once");
  await new Promise(r => setTimeout(r, 1100));
  assert.equal(sent.length, 1, "one send for both changes");
  assert.equal(sent[0].pps, 90); assert.equal(sent[0].snap, false); assert.equal(sent[0].projectSort, "recent", "the whole set");
  setPrefsPusher(null);
  savePrefs({ pps: 100 }, styles);
  await new Promise(r => setTimeout(r, 1100));
  assert.equal(sent.length, 1, "no pusher: this browser only");
});

test("pages without the caption styles keep the saved caption style instead of resetting it", () => {
  const raw = JSON.stringify({ ...DEFAULT_PREFS, captionStyle: "pop" });
  assert.equal(parsePrefs(raw, []).captionStyle, "pop", "no list: kept");
  assert.equal(parsePrefs(raw, ["classic"]).captionStyle, "classic", "a list without it: reset");
  assert.equal(parsePrefs(JSON.stringify({ captionStyle: "<script>" }), []).captionStyle, "classic", "an odd value is still refused");
  store.set(PREFS_KEY, raw);
  savePrefs({ silenceLevel: "tight" }, []);
  assert.equal(parsePrefs(store.get(PREFS_KEY), styles).captionStyle, "pop", "changing the silence level no longer forgets the caption style");
});

test("the thumbnail maker's remembered choices are checked like the rest", () => {
  const bad = parsePrefs(JSON.stringify({ thumbPos: "left", thumbSide: "top", thumbLook: "glow", thumbColor: "red", thumbSubColor: "#12345", thumbFont: "gf-roboto", thumbBold: "yes", thumbSize: "<script>" }), styles);
  assert.deepEqual([bad.thumbPos, bad.thumbSide, bad.thumbLook, bad.thumbColor, bad.thumbSubColor, bad.thumbFont, bad.thumbBold, bad.thumbSize],
    ["bottom", "center", "box", "#ffffff", "", "", false, ""], "unknown values fall back; a library font isn't kept (it belongs to one workspace)");
  assert.equal(parsePrefs(JSON.stringify({ thumbColor: "#FFCC00" }), styles).thumbColor, "#ffcc00");
  assert.equal(parsePrefs(null, styles).thumbSubColor, "", "no subtitle colour: the title's");
  assert.equal(parsePrefs(JSON.stringify({ thumbEdge: "red" }), styles).thumbEdge, "#000000", "the outline / shadow colour: black unless a colour");
});

test("the speed ramp's shape and 'All tracks follow' are remembered, and checked", () => {
  assert.deepEqual([parsePrefs(null, styles).rampCurve, parsePrefs(null, styles).rampAll], ["linear", false], "off by default, as before");
  const bad = parsePrefs(JSON.stringify({ rampCurve: "back", rampAll: "yes" }), styles);
  assert.deepEqual([bad.rampCurve, bad.rampAll], ["linear", false]);
  const ok = parsePrefs(JSON.stringify({ rampCurve: "smooth", rampAll: true }), styles);
  assert.deepEqual([ok.rampCurve, ok.rampAll], ["smooth", true]);
});
