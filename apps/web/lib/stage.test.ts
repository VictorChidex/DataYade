import assert from "node:assert/strict";
import test from "node:test";
import * as S from "./stage.ts";

const P = (...ids: string[]): S.PartLite[] => ids.map(identity => ({ identity, hasScreen: false }));
const st = (o: Partial<S.StageState> = {}): S.StageState => ({ ...S.DEFAULT_STAGE, ...o });
const inside = (t: S.Tile) => t.x >= -0.01 && t.y >= -0.01 && t.x + t.w <= S.W + 0.01 && t.y + t.h <= S.H + 0.01 && t.w > 0 && t.h > 0;
const overlap = (a: S.Tile, b: S.Tile) => a.x < b.x + b.w - 0.5 && b.x < a.x + a.w - 0.5 && a.y < b.y + b.h - 0.5 && b.y < a.y + a.h - 0.5;

test("every layout keeps tiles on-canvas and non-overlapping for 1..9 people", () => {
  for (const layout of ["grid", "speaker", "side", "solo"] as const)
    for (let n = 1; n <= 9; n++) {
      const tiles = S.computeTiles(st({ layout }), P(...Array.from({ length: n }, (_, i) => `p${i}`)));
      assert.ok(tiles.length >= 1, `${layout} n=${n}`);
      tiles.forEach(t => assert.ok(inside(t), `${layout} n=${n} off-canvas ${JSON.stringify(t)}`));
      for (let i = 0; i < tiles.length; i++) for (let j = i + 1; j < tiles.length; j++) assert.ok(!overlap(tiles[i], tiles[j]), `${layout} n=${n} overlap`);
    }
});
test("backstage people are not on stage; empty stage is empty", () => {
  assert.deepEqual(S.computeTiles(st({ offstage: ["a"] }), P("a", "b")).map(t => t.identity), ["b"]);
  assert.deepEqual(S.computeTiles(st({ offstage: ["a", "b"] }), P("a", "b")), []);
  assert.deepEqual(S.computeTiles(st(), []), []);
});
test("the egress recorder participant never appears on stage", () => {
  assert.deepEqual(S.computeTiles(st(), P("EG_abc", "host")).map(t => t.identity), ["host"]);
});
test("speaker puts the focus person big and the rest in the strip; unknown focus falls back to first", () => {
  const t = S.computeTiles(st({ layout: "speaker", focus: "c" }), P("a", "b", "c"));
  assert.equal(t[0].identity, "c"); assert.ok(t[0].w > t[1].w * 2);
  assert.equal(S.computeTiles(st({ layout: "speaker", focus: "ghost" }), P("a", "b"))[0].identity, "a");
});
test("solo shows exactly one full-bleed tile", () => {
  const t = S.computeTiles(st({ layout: "solo", focus: "b" }), P("a", "b"));
  assert.equal(t.length, 1); assert.deepEqual([t[0].identity, t[0].w, t[0].h], ["b", S.W, S.H]);
});
test("screen layout shows the shared screen big and falls back to speaker if nobody shares", () => {
  const parts: S.PartLite[] = [{ identity: "a", hasScreen: false }, { identity: "b", hasScreen: true }];
  const t = S.computeTiles(st({ layout: "screen" }), parts);
  assert.equal(t[0].kind, "screen"); assert.equal(t[0].identity, "b"); assert.equal(t[0].fit, "contain");
  assert.deepEqual(t.slice(1).map(x => x.identity).sort(), ["a", "b"]);
  const none = S.computeTiles(st({ layout: "screen" }), P("a", "b"));
  assert.ok(none.every(x => x.kind === "camera") && none.length === 2);
});
test("a screen share from someone backstage is not shown", () => {
  const t = S.computeTiles(st({ layout: "screen", offstage: ["b"] }), [{ identity: "a", hasScreen: false }, { identity: "b", hasScreen: true }]);
  assert.ok(t.every(x => x.kind === "camera" && x.identity === "a"));
});
test("parseStage survives garbage and rejects unsafe values", () => {
  assert.deepEqual(S.parseStage("not json"), S.DEFAULT_STAGE);
  assert.deepEqual(S.parseStage(""), S.DEFAULT_STAGE);
  const s = S.parseStage(JSON.stringify({ layout: "evil", background: "url(javascript:1)", logo: { url: "http://evil/x.png", size: 9999, pos: "middle" }, lower_third: { visible: true, title: "x".repeat(500), color: "red" }, offstage: ["a", 5, null] }));
  assert.equal(s.layout, "grid"); assert.equal(s.background, "#0b0c0f"); assert.equal(s.logo.url, null); assert.equal(s.logo.size, 40);
  assert.equal(s.logo.pos, "tr"); assert.equal(s.lower_third.title.length, 80); assert.equal(s.lower_third.color, "#e5484d"); assert.deepEqual(s.offstage, ["a"]);
  assert.equal(S.parseStage(JSON.stringify({ logo: { url: "/overlay/" + "a".repeat(32) + "/" + "b".repeat(32) } })).logo.url, "/overlay/" + "a".repeat(32) + "/" + "b".repeat(32));
});

test("a visible banner reserves its height: no tile (except full-bleed solo) runs underneath it", () => {
  const banner = { visible: true, text: "x", color: "#111111" };
  for (const layout of ["grid", "speaker", "side"] as const)
    for (let n = 1; n <= 6; n++) {
      const tiles = S.computeTiles(st({ layout, banner }), P(...Array.from({ length: n }, (_, i) => `p${i}`)));
      tiles.forEach(t => assert.ok(t.y + t.h <= S.H - S.BANNER_H + 0.01, `${layout} n=${n} tile bottom ${t.y + t.h}`));
    }
  assert.equal(S.computeTiles(st({ layout: "solo", banner }), P("a"))[0].h, S.H);
  assert.equal(S.computeTiles(st({ layout: "grid" }), P("a"))[0].h > 0, true);
});

test("scene thumbnails show the layout, overlays and colours", () => {
  const st = (o: Partial<S.StageState>): S.StageState => ({ ...S.DEFAULT_STAGE, ...o });
  const cams = (r: S.ThumbRect[]) => r.filter(x => x.kind === "camera" || x.kind === "screen");
  assert.equal(cams(S.sceneThumb(st({ layout: "grid" }), [])).length, 3, "empty room: three stand-ins");
  assert.equal(cams(S.sceneThumb(st({ layout: "solo" }), P("a", "b"))).length, 1);
  assert.equal(cams(S.sceneThumb(st({ layout: "grid" }), P("a"))).length, 3, "one person: stand-ins, so grid and solo differ");
  assert.equal(cams(S.sceneThumb(st({ layout: "grid" }), P("a", "b"))).length, 2, "the people in the room");
  assert.equal(cams(S.sceneThumb(st({ layout: "grid", offstage: ["a", "b"] }), P("a", "b"))).length, 3, "nobody left on stage: stand-ins");
  assert.equal(S.sceneThumb(st({ layout: "screen" }), [])[0].kind, "screen", "a stand-in shares a screen");
  const plain = S.sceneThumb(st({}), []);
  assert.ok(plain.every(r => r.kind === "camera"), "no overlays unless shown");
  const all = S.sceneThumb(st({ banner: { visible: true, text: "x", color: "#112233" }, lower_third: { visible: true, title: "t", subtitle: "", color: "#ff0000" },
    logo: { ...S.DEFAULT_STAGE.logo, url: "/overlay/a/b", pos: "br" } }), []);
  const k = (kind: string) => all.find(r => r.kind === kind)!;
  assert.equal(k("banner").fill, "#112233"); assert.equal(k("banner").y + k("banner").h, S.H);
  assert.equal(k("lower_third_bar").fill, "#ff0000");
  assert.ok(k("lower_third").y + k("lower_third").h <= k("banner").y, "the lower third sits above the banner");
  assert.ok(k("logo").x + k("logo").w <= S.W && k("logo").x > S.W / 2 && k("logo").y > S.H / 2, "bottom-right logo");
  assert.equal(S.sceneThumb(st({ logo: { ...S.DEFAULT_STAGE.logo, url: null } }), []).some(r => r.kind === "logo"), false, "no logo image: none drawn");
});

test("scene hotkeys: 1-9 pick saved scenes, but not while typing or with modifiers", () => {
  const k = (key: string, o: Partial<S.KeyLike> = {}) => S.sceneForKey({ key, ...o }, 3);
  assert.equal(k("1"), 0); assert.equal(k("3"), 2);
  assert.equal(k("4"), null, "only as many as there are scenes");
  assert.equal(k("0"), null); assert.equal(k("a"), null);
  assert.equal(k("1", { ctrlKey: true }), null); assert.equal(k("1", { altKey: true }), null); assert.equal(k("1", { metaKey: true }), null);
  assert.equal(k("1", { repeat: true }), null, "holding a key switches once");
  assert.equal(k("2", { target: { tagName: "TEXTAREA" } }), null, "typing in chat");
  assert.equal(k("2", { target: { tagName: "INPUT", type: "text" } }), null);
  assert.equal(k("2", { target: { tagName: "INPUT" } }), null, "an input with no type is a text box");
  assert.equal(k("2", { target: { tagName: "SELECT" } }), null);
  assert.equal(k("2", { target: { tagName: "DIV", isContentEditable: true } }), null);
  assert.equal(k("2", { target: { tagName: "INPUT", type: "checkbox" } }), 1, "a ticked box is not typing");
  assert.equal(k("2", { target: { tagName: "BUTTON" } }), 1);
});

test("moved: swaps with the neighbour, stays put at the ends", () => {
  assert.deepEqual(S.moved(["a", "b", "c"], 1, -1), ["b", "a", "c"]);
  assert.deepEqual(S.moved(["a", "b", "c"], 1, 1), ["a", "c", "b"]);
  assert.deepEqual(S.moved(["a", "b", "c"], 0, -1), ["a", "b", "c"]);
  assert.deepEqual(S.moved(["a", "b", "c"], 2, 1), ["a", "b", "c"]);
  const src = ["a", "b"]; S.moved(src, 0, 1); assert.deepEqual(src, ["a", "b"], "the original isn't changed");
});

test("parseStage: pictures only from signed paths; countdown checked", () => {
  const ok = "/overlay/" + "a".repeat(32) + "/" + "b".repeat(32);
  const s = S.parseStage(JSON.stringify({ bg_image: { url: ok }, overlay: { url: "https://evil.example/x.png" }, countdown: { visible: true, title: "x".repeat(99), ends_at: "nonsense" } }));
  assert.equal(s.bg_image.url, ok); assert.equal(s.overlay.url, null);
  assert.equal(s.countdown.visible, true); assert.equal(s.countdown.title.length, 60); assert.equal(s.countdown.ends_at, null);
  assert.deepEqual(S.parseStage("{}").countdown, S.DEFAULT_STAGE.countdown, "older room metadata without a countdown");
});

test("countdownText", () => {
  const t0 = Date.parse("2030-01-01T12:00:00Z");
  assert.equal(S.countdownText("2030-01-01T12:05:00Z", t0), "5:00");
  assert.equal(S.countdownText("2030-01-01T12:00:09Z", t0 + 0.5), "0:09");
  assert.equal(S.countdownText("2030-01-01T13:02:03Z", t0), "1:02:03");
  assert.equal(S.countdownText("2030-01-01T12:00:00Z", t0), "");
  assert.equal(S.countdownText("2030-01-01T11:00:00Z", t0), "");
  assert.equal(S.countdownText(null, t0), "");
});

test("qrBox lifts a bottom QR code above a showing banner, and parseStage keeps only signed QR images", async () => {
  const { qrBox, parseStage } = await import("./stage.ts");
  assert.equal(qrBox("br", 16, false).bottom, 28);
  assert.equal(qrBox("br", 16, true).bottom, 92);
  assert.equal(qrBox("tr", 16, true).top, 28);
  const ok = parseStage(JSON.stringify({ qr: { visible: true, link: "https://x.test/e", label: "Scan", url: "/qr/" + "b".repeat(32) + ".png?d=https%3A%2F%2Fx.test%2Fe", size: 99 } })).qr;
  assert.ok(ok.visible && ok.url && ok.size === 30 && ok.pos === "br");
  assert.equal(parseStage(JSON.stringify({ qr: { visible: true, url: "https://evil.test/x.png" } })).qr.url, null);
});

test("a clip on the stream: where it is, and only signed media addresses", async () => {
  const { clipAt, parseStage } = await import("./stage.ts");
  const start = Date.parse("2026-12-22T12:00:00Z");
  const c = { asset_id: "a", visible: true, started_at: "2026-12-22T12:00:00Z", url: "/overlay/media/" + "a".repeat(32) + "/" + "b".repeat(32), kind: "video" as const, duration: 10, name: "intro.mp4" };
  assert.deepEqual(clipAt(c, start + 4000), { playing: true, offset: 4, left: 6 });
  assert.equal(clipAt(c, start + 10000).playing, false, "ends by itself");
  assert.equal(clipAt({ ...c, visible: false }, start + 1000).playing, false);
  assert.equal(clipAt(c, start - 2000).offset, 0, "a start a little in the future (clock skew) plays from the beginning");
  const p = parseStage(JSON.stringify({ clip: c })).clip;
  assert.equal(p.url, c.url); assert.equal(p.duration, 10);
  const bad = parseStage(JSON.stringify({ clip: { ...c, url: "https://evil.test/x.mp4" } })).clip;
  assert.equal(bad.url, null); assert.equal(bad.visible, false);
});
