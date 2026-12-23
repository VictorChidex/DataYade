import test from "node:test";
import assert from "node:assert/strict";
import * as T from "./timeline.ts";
import { addFromTemplate, applyTemplate, layersOf, restyleWithLayers, CATEGORIES, fitMotion, templateByKey, TEXT_TEMPLATES, templatesIn, type TextTemplate } from "./textTemplates.ts";

// Fonts installed where exports run (GET /fonts); a template must not need a download.
const INSTALLED = ["", "times", "georgia", "palatino", "cambria", "constantia", "arial", "segoe", "calibri", "verdana", "tahoma", "trebuchet", "candara", "corbel",
  "franklin", "bahnschrift", "impact", "arialblack", "segoescript", "segoeprint", "inkfree", "gabriola", "comic", "mvboli", "courier", "consolas", "lucidaconsole", "cascadia"];
const hex = /^#[0-9a-fA-F]{6}$/;

test("every text template is something the server accepts and the export can draw", () => {
  const keys = new Set<string>();
  const looks = (t: TextTemplate) => [{ l: t.look, m: t.motion, words: t.sample }, ...(t.layers ?? []).map(x => ({ l: x.look, m: x.motion, words: x.content }))];
  for (const t of TEXT_TEMPLATES) {
    assert.ok(!keys.has(t.key), `${t.key} twice`); keys.add(t.key);
    assert.ok(CATEGORIES.includes(t.category), t.key);
    for (const x of t.layers ?? []) assert.ok(Math.abs(x.dy) < 0.3 && (x.delay ?? 0) < (t.length ?? 3) - 0.5, t.key);
    for (const { l, m: motion, words } of looks(t)) {
    const tt = { ...t, motion, sample: words };
    assert.ok(INSTALLED.includes(l.font ?? ""), `${t.key}: font ${l.font} is not installed`);
    if (l.size !== undefined) assert.ok(l.size >= 8 && l.size <= 400, t.key);
    assert.ok((l.outline ?? 0) <= 12 && (l.shadow ?? 0) <= 12 && (l.glow ?? 0) <= 60 && (l.extrude ?? 0) <= 60, t.key);
    assert.ok(Math.abs(l.offset_x ?? 0) <= 0.5 && Math.abs(l.offset_y ?? 0) <= 0.5, t.key);
    assert.ok((l.gradient ?? []).length <= 4 && (l.gradient ?? []).length !== 1, t.key);
    for (const c of [l.color, l.outline_color, l.glow_color, l.extrude_color, l.highlight || undefined, t.motion.wipe_color, ...(l.gradient ?? [])]) if (c !== undefined) assert.match(c, hex, t.key);
    assert.ok((l.letter_spacing ?? 0) <= 100 && !T.tooManySpaced({ content: words, letter_spacing: l.letter_spacing }), t.key);
    assert.ok((l.box_opacity ?? 0.5) >= 0 && (l.box_opacity ?? 0.5) <= 1 && (l.box_pad ?? 0) <= 200, t.key);
    if (l.box_color !== undefined) assert.match(l.box_color, hex, t.key);
    if (tt.motion.in_style) assert.ok(tt.motion.in_style in T.TITLE_IN_STYLES, `${t.key}: ${tt.motion.in_style}`);
    if (tt.motion.out_style) assert.ok(tt.motion.out_style in T.TITLE_OUT_STYLES, `${t.key}: ${tt.motion.out_style}`);
    assert.ok(tt.sample.trim() && tt.sample.length <= 500, t.key);
    if (l.highlight) assert.ok((!tt.motion.fade_in || T.CAPTION_IN.includes(tt.motion.in_style ?? "fade")) &&
      (!tt.motion.fade_out || T.CAPTION_OUT.includes(tt.motion.out_style ?? "fade")), `${t.key}: spoken-word captions use only the caption styles`);
    }
  }
  for (const c of CATEGORIES) assert.ok(templatesIn(c).length >= 4, `${c} has a few to choose from`);
});

test("a template's entrance and exit shrink to fit a short subtitle", () => {
  assert.deepEqual(fitMotion({ in_style: "zoom", fade_in: 0.2 }, 3), { in_style: "zoom", fade_in: 0.2, out_style: "fade", fade_out: 0 });
  const m = fitMotion({ in_style: "blur", fade_in: 0.9, out_style: "blur", fade_out: 0.6 }, 1);
  assert.ok(m.fade_in + m.fade_out <= 0.9 + 1e-9 && m.fade_in > m.fade_out, "in proportion, with a moment fully shown");
  assert.deepEqual(fitMotion({ in_style: "color-right", fade_in: 0.5, wipe_color: "#dc2626" }, 4).wipe_color, "#dc2626");
});

const txt = (tl: T.Timeline) => tl.tracks.find(t => t.kind === "text")!;
const captions = (): T.Timeline => {
  let tl = T.addTrack(T.emptyTimeline(), "text");
  const tr = tl.tracks.find(t => t.kind === "text")!.id;
  tl = T.addClip(tl, tr, { asset_id: "", start: 0, duration: 1.2, in_point: 0, speed: 1, volume: 1, muted: false,
    text: { content: "hello there", size: 44, color: "#ffffff", position: "bottom", box: true, words: [[0, 0.5], [0.5, 1.1]], extrude: 20, offset_x: 0 } });
  tl = T.addClip(tl, tr, { asset_id: "", start: 1.2, duration: 2, in_point: 0, speed: 1, volume: 1, muted: false,
    text: { content: "second line", size: 44, color: "#ffffff", position: "bottom", box: true, rotate: 10 } });
  return tl;
};

test("applying a template restyles one title, or every subtitle on the track, and keeps the words", () => {
  const tl = captions(), [a, b] = txt(tl).clips, karaoke = templateByKey("sub-gold")!;
  const one = applyTemplate(tl, a.id, karaoke, "one");
  const [a1, b1] = txt(one).clips;
  assert.equal(a1.text!.content, "hello there"); assert.deepEqual(a1.text!.words, [[0, 0.5], [0.5, 1.1]]);
  assert.equal(a1.text!.highlight, "#f2c14e"); assert.equal(a1.text!.font, "arialblack");
  assert.equal(a1.text!.extrude, 0, "the old 3D is gone: a template is the whole look");
  assert.equal(a1.fade_in, 0.15); assert.equal(a1.in_style, "zoom", "a quick pop in, which spoken-word captions can do");
  assert.deepEqual(b1, b, "the other subtitle is untouched");
  const all = txt(applyTemplate(tl, a.id, karaoke, "track")).clips;
  assert.ok(all.every(c => c.text!.font === "arialblack"));
  assert.equal(all[1].text!.rotate, 10, "a turn stays");
  // A lower third moves sideways, but spoken-word captions stay centred (they can't move sideways).
  const lt = txt(applyTemplate(tl, a.id, templateByKey("lt-executive")!, "track")).clips;
  assert.equal(lt[0].text!.offset_x, 0); assert.equal(lt[0].text!.align, "center");
  assert.equal(lt[1].text!.offset_x, -0.42); assert.equal(lt[1].text!.align, "left");
  assert.equal(lt.length, 2, "restyling adds no layers");
  // Titles without a position keep where they are.
  const moved = T.setText(tl, b.id, { position: "top", offset_y: 0.1 });
  const big = txt(applyTemplate(moved, b.id, templateByKey("gl-neon")!, "one")).clips[1];
  assert.equal(big.text!.position, "center", "neon sets the middle");
  const locked = { ...tl, tracks: tl.tracks.map(t => ({ ...t, locked: true })) };
  assert.equal(applyTemplate(locked, a.id, karaoke, "track"), locked);
});

test("adding a template puts all its layers at the playhead, each on its own text track, staggered", () => {
  const tpl = templateByKey("lt-broadcast")!;
  const r = addFromTemplate(T.emptyTimeline(), 5, tpl);
  const c = T.findClip(r.tl, r.id)!.clip;
  assert.equal(c.start, 5); assert.equal(c.duration, 5);
  assert.equal(c.text!.content, "JORDAN BLAKE"); assert.equal(c.text!.letter_spacing, 6); assert.equal(c.text!.box_color, "#0f1b2d");
  assert.equal(c.in_style, "color-right"); assert.equal(c.wipe_color, "#f2c14e");
  assert.equal(r.ids.length, 2);
  const role = T.findClip(r.tl, r.ids[1])!;
  assert.notEqual(role.track.id, T.findClip(r.tl, r.id)!.track.id, "its own track");
  assert.equal(role.clip.start, 5.35); assert.ok(Math.abs(role.clip.start + role.clip.duration - 10) < 1e-9, "goes out with the name");
  assert.equal(role.clip.text!.align, "left"); assert.equal(role.clip.text!.offset_x, -0.42, "lined up with the name");
  assert.ok(Math.abs(role.clip.text!.offset_y! - (-0.07 + 0.072)) < 1e-9, "just under it");
  // Three layers: two more tracks; adding another later reuses them where they are free.
  const three = addFromTemplate(T.emptyTimeline(), 0, templateByKey("lt-executive")!);
  assert.equal(three.ids.length, 3); assert.equal(three.tl.tracks.filter(t => t.kind === "text").length, 3);
  const again = addFromTemplate(three.tl, 20, templateByKey("lt-executive")!);
  assert.equal(again.tl.tracks.filter(t => t.kind === "text").length, 3);
  const empty = T.addTrack(T.emptyTimeline(), "text");
  const locked = { ...empty, tracks: empty.tracks.map(t => (t.kind === "text" ? { ...t, locked: true } : t)) };
  assert.equal(addFromTemplate(locked, 0, templateByKey("sub-clean")!).id, "");
});

test("restyling one title with a layered template adds the other layers round it, with sample words to fill in", () => {
  let tl = T.addTrack(T.emptyTimeline(), "text");
  const tr = tl.tracks.find(t => t.kind === "text")!.id;
  tl = T.addClip(tl, tr, { asset_id: "", start: 4, duration: 5, in_point: 0, speed: 1, volume: 1, muted: false,
    text: { content: "Ada Obi", size: 60, color: "#ffffff", position: "center", box: false, rotate: 5 } });
  const id = txt(tl).clips[0].id, exec = templateByKey("lt-executive")!;
  const r = restyleWithLayers(tl, id, exec);
  assert.equal(r.ids.length, 1 + exec.layers!.length); assert.equal(r.ids[0], id);
  const main = T.findClip(r.tl, id)!.clip;
  assert.equal(main.text!.content, "Ada Obi"); assert.equal(main.text!.rotate, 5); assert.equal(main.start, 4);
  for (const [k, lid] of r.ids.slice(1).entries()) {
    const f = T.findClip(r.tl, lid)!, layer = exec.layers![k];
    assert.equal(f.clip.text!.content, layer.content, "the sample words, to be changed");
    assert.notEqual(f.track.id, tr, "each layer on a text track of its own");
    assert.ok(Math.abs(f.clip.start + f.clip.duration - 9) < 1e-9, "ends with the title");
    assert.equal(f.clip.text!.position, main.text!.position);
    assert.ok(Math.abs(f.clip.text!.offset_y! - Math.max(-0.5, Math.min(0.5, (main.text!.offset_y ?? 0) + layer.dy))) < 1e-9, "placed from where the title sits");
  }
  // a spoken-word caption gets the look only; a template without layers adds none; a locked track is left alone
  const caps = captions(), capId = txt(caps).clips[0].id;
  assert.deepEqual(restyleWithLayers(caps, capId, exec).ids, [capId]);
  assert.equal(restyleWithLayers(tl, id, templateByKey("sub-clean")!).ids.length, 1);
  const locked = { ...tl, tracks: tl.tracks.map(t => ({ ...t, locked: t.id === tr })) };
  assert.deepEqual(restyleWithLayers(locked, id, exec), { tl: locked, ids: [] });
});

test("restyling again swaps the layers an earlier template gave the title; copies keep or drop the link sensibly", () => {
  const made = addFromTemplate(T.emptyTimeline(), 0, templateByKey("lt-executive")!);
  assert.deepEqual(new Set(layersOf(made.tl, made.id)), new Set(made.ids.slice(1)), "a template's own layers know their title");
  const editorial = TEXT_TEMPLATES.find(t => t.key !== "lt-executive" && (t.layers?.length ?? 0) >= 2)!;
  const once = restyleWithLayers(made.tl, made.id, editorial);
  const twice = restyleWithLayers(once.tl, made.id, editorial);
  const count = (tl: T.Timeline) => tl.tracks.flatMap(t => t.clips).length;
  assert.equal(count(once.tl), 1 + editorial.layers!.length, "the Executive layers went");
  assert.equal(count(twice.tl), count(once.tl), "no second set");
  assert.deepEqual(new Set(layersOf(twice.tl, made.id)), new Set(twice.ids.slice(1)));
  for (const id of made.ids.slice(1)) assert.equal(T.findClip(once.tl, id), null);
  // a single copy of a layer stands alone, so restyling the title leaves it
  const lone = T.duplicateClip(once.tl, once.ids[1]);
  const copy = lone.tracks.flatMap(t => t.clips).find(c => !once.tl.tracks.some(t => t.clips.some(x => x.id === c.id)))!;
  assert.equal(copy.group, undefined);
  assert.ok(T.findClip(restyleWithLayers(lone, made.id, editorial).tl, copy.id));
  // a group copy with its title: the copied layers follow the copied title
  const dup = T.duplicateGroup(once.tl, once.ids)!;
  assert.deepEqual(new Set(layersOf(dup.tl, dup.ids.find(i => T.findClip(dup.tl, i)!.clip.text!.content === T.findClip(once.tl, made.id)!.clip.text!.content)!)), new Set(dup.ids.filter(i => T.findClip(dup.tl, i)!.clip.group)));
  assert.equal(layersOf(dup.tl, made.id).length, editorial.layers!.length, "the original keeps only its own");
});

test("a click on a template's title or any of its layers picks up the whole set, title first", () => {
  const made = addFromTemplate(T.emptyTimeline(), 0, templateByKey("lt-executive")!);
  const [head, ...layers] = made.ids;
  assert.deepEqual(T.groupOf(made.tl, head), made.ids);
  for (const l of layers) assert.deepEqual(new Set(T.groupOf(made.tl, l)), new Set(made.ids));
  assert.equal(T.groupOf(made.tl, layers[0])[0], head, "the title leads");
  // a plain title is on its own; a missing id gives nothing
  let tl = T.addTrack(made.tl, "text");
  const plain = T.addText(tl, 30); tl = plain.tl;
  assert.deepEqual(T.groupOf(tl, plain.id), [plain.id]);
  assert.deepEqual(T.groupOf(tl, "nope"), []);
  // a layer on a locked track drops out; a layer whose title was deleted stands alone
  const lockLayer = T.findClip(made.tl, layers[0])!.track.id;
  const locked = { ...made.tl, tracks: made.tl.tracks.map(t => ({ ...t, locked: t.id === lockLayer })) };
  assert.deepEqual(T.groupOf(locked, head), [head, ...layers.slice(1)]);
  const orphan = { ...made.tl, tracks: made.tl.tracks.map(t => ({ ...t, clips: t.clips.filter(c => c.id !== head) })) };
  assert.deepEqual(T.groupOf(orphan, layers[0]), [layers[0]]);
});

test("titles grouped by hand move as one, survive a restyle, and come apart with Ungroup", () => {
  let tl = T.addTrack(T.emptyTimeline(), "text");
  const a = T.addText(tl, 0); tl = a.tl;
  tl = T.addTrack(tl, "text");
  const tr2 = tl.tracks.filter(t => t.kind === "text")[1].id;
  tl = T.addClip(tl, tr2, { asset_id: "", start: 0, duration: 3, in_point: 0, speed: 1, volume: 1, muted: false, text: { content: "sub line", size: 40, color: "#ffffff", position: "bottom", box: false } });
  const b = tl.tracks.find(t => t.id === tr2)!.clips[0].id;
  assert.equal(T.groupTitles(tl, [a.id]), null, "one title is no group");
  const g = T.groupTitles(tl, [a.id, b])!;
  assert.deepEqual(g.ids, [a.id, b]);
  assert.equal(T.findClip(g.tl, b)!.clip.group, "+" + a.id, "marked as made by hand");
  assert.deepEqual(T.groupOf(g.tl, b), [a.id, b]);
  assert.deepEqual(layersOf(g.tl, a.id), [], "not a template layer");
  // restyling the title adds the template's layers and leaves the hand-grouped title alone
  const exec = templateByKey("lt-executive")!;
  const r = restyleWithLayers(g.tl, a.id, exec);
  assert.ok(T.findClip(r.tl, b), "still there");
  const again = restyleWithLayers(r.tl, a.id, exec);
  assert.ok(T.findClip(again.tl, b), "still there after a second restyle");
  assert.equal(T.groupOf(again.tl, a.id).length, 1 + exec.layers!.length + 1, "the title, its template layers and the hand-grouped title");
  // grouping a template's layer with another title joins the template's set under its title
  const made = addFromTemplate(T.addTrack(g.tl, "text"), 20, exec);
  const joined = T.groupTitles(made.tl, [made.ids[1], a.id])!;
  assert.equal(joined.ids[0], made.id, "the template's title leads");
  assert.equal(joined.ids.length, made.ids.length + 2);
  assert.deepEqual(new Set(layersOf(joined.tl, made.id)), new Set(made.ids.slice(1)), "its layers stay its template layers");
  // a group copied whole keeps its hand-made link to the copied title
  const dup = T.duplicateGroup(g.tl, g.ids)!;
  assert.equal(T.findClip(dup.tl, dup.ids[1])!.clip.group, "+" + dup.ids[0]);
  // Ungroup frees everyone
  const u = T.ungroup(g.tl, [b]);
  assert.equal(u.count, 2);
  assert.deepEqual(T.groupOf(u.tl, b), [b]);
  assert.equal(T.ungroup(u.tl, [b]).count, 0);
});
