"use client";
import { serverNow, syncServerTime } from "@/lib/servertime";
import { Participant, Room, Track } from "livekit-client";
import { useEffect, useRef, useState } from "react";
import { clipAt, computeTiles, countdownText, H, logoBox, onStage, PartLite, qrBox, StageClip, StageState, W } from "@/lib/stage";

export type PartView = PartLite & { name: string; cam?: Track; screen?: Track; mic?: Track; screenAudio?: Track };

export function partsFromRoom(room: Room | null, includeLocal = true): PartView[] {
  if (!room) return [];
  const list: Participant[] = [...(includeLocal ? [room.localParticipant] : []), ...Array.from(room.remoteParticipants.values())];
  return list.map(p => {
    const cam = p.getTrackPublication(Track.Source.Camera), scr = p.getTrackPublication(Track.Source.ScreenShare);
    return { identity: p.identity, name: p.name || p.identity, hasScreen: !!scr?.track && !scr.isMuted,
      cam: cam && !cam.isMuted ? cam.track : undefined, screen: scr?.track, mic: p.getTrackPublication(Track.Source.Microphone)?.track,
      screenAudio: p.getTrackPublication(Track.Source.ScreenShareAudio)?.track };
  });
}

function Media({ track, fit }: { track?: Track; fit: "cover" | "contain" }) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => { const el = ref.current; if (el && track) { track.attach(el); return () => { track.detach(el); }; } }, [track]);
  return <video ref={ref} autoPlay playsInline muted style={{ width: "100%", height: "100%", objectFit: fit, visibility: track ? "visible" : "hidden" }} />;
}

function Sound({ track }: { track?: Track }) {
  const ref = useRef<HTMLAudioElement>(null);
  useEffect(() => { const el = ref.current; if (el && track) { track.attach(el); return () => { track.detach(el); }; } }, [track]);
  return <audio ref={ref} autoPlay />;
}

/** Draws the 1280x720 programme picture, scaled to fit its parent. Used by the live preview and by the page Egress records. */
export default function SceneStage({ state, parts, apiBase, playAudio = false, fill = false }:
  { state: StageState; parts: PartView[]; apiBase: string; playAudio?: boolean; fill?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [k, setK] = useState(0.3);
  useEffect(() => {
    const el = box.current; if (!el) return;
    const fit = () => setK(fill ? Math.min(el.clientWidth / W, el.clientHeight / H) : el.clientWidth / W);
    fit(); const ro = new ResizeObserver(fit); ro.observe(el); return () => ro.disconnect();
  }, [fill]);

  useEffect(() => { syncServerTime(apiBase); }, [apiBase]);   // timed things follow the server's clock, not this computer's
  const cd = state.countdown;
  const [now, setNow] = useState(() => serverNow());
  useEffect(() => {
    if (!cd.visible) return;
    const t = window.setInterval(() => setNow(serverNow()), 250);
    return () => clearInterval(t);
  }, [cd.visible]);
  const left = countdownText(cd.ends_at, now);
  const tiles = computeTiles(state, parts);
  const byId = new Map(parts.map(p => [p.identity, p]));
  const lt = state.lower_third, bn = state.banner, lg = state.logo;
  const font = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";

  return (
    <div ref={box} style={fill ? { position: "fixed", inset: 0, background: "#000", display: "grid", placeItems: "center", overflow: "hidden" }
      : { position: "relative", width: "100%", aspectRatio: "16 / 9", overflow: "hidden", background: "#000" }} data-testid="scene-stage" data-layout={state.layout}>
      <div style={{ position: fill ? "relative" : "absolute", left: 0, top: 0, width: W, height: H, transform: `scale(${k})`, transformOrigin: fill ? "center center" : "top left",
        background: state.background, fontFamily: font, overflow: "hidden", ...(fill ? { margin: `${-(H - H * k) / 2}px ${-(W - W * k) / 2}px` } : {}) }}>
        {state.bg_image.visible && state.bg_image.url && /* eslint-disable-next-line @next/next/no-img-element */
          <img src={apiBase + state.bg_image.url} alt="" data-testid="stage-bg" style={{ position: "absolute", inset: 0, width: W, height: H, objectFit: "cover" }} />}
        {tiles.map(t => {
          const p = byId.get(t.identity)!;
          return (
            <div key={t.key} data-testid="stage-tile" data-identity={t.identity} data-kind={t.kind}
              style={{ position: "absolute", left: t.x, top: t.y, width: t.w, height: t.h, borderRadius: t.w >= W ? 0 : 14, overflow: "hidden", background: "#15171c",
                transition: "all 450ms cubic-bezier(.2,.8,.2,1)", boxShadow: "0 6px 24px rgba(0,0,0,.45)" }}>
              <Media track={t.kind === "screen" ? p.screen : p.cam} fit={t.fit} />
              {t.kind === "camera" && !p.cam && <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", fontSize: Math.min(t.h * 0.4, 120), color: "#7b8190" }}>{(p.name || "?").slice(0, 1).toUpperCase()}</div>}
              {state.names && !lt.visible && <div style={{ position: "absolute", left: 12, bottom: 12, padding: "4px 12px", borderRadius: 8, background: "rgba(0,0,0,.6)", color: "#fff", fontSize: t.w >= 600 ? 24 : 16 }}>
                {p.name}{t.kind === "screen" ? " · screen" : ""}</div>}
            </div>);
        })}
        {state.overlay.visible && state.overlay.url && /* eslint-disable-next-line @next/next/no-img-element */
          <img src={apiBase + state.overlay.url} alt="" data-testid="stage-overlay" style={{ position: "absolute", inset: 0, width: W, height: H, objectFit: "cover", pointerEvents: "none" }} />}
        {lg.visible && lg.url && /* eslint-disable-next-line @next/next/no-img-element */ <img src={apiBase + lg.url} alt="" style={{ position: "absolute", ...logoBox(lg.pos, lg.size), height: "auto", objectFit: "contain" }} />}
        {state.qr.visible && state.qr.url && <div data-testid="stage-qr" style={{ position: "absolute", ...qrBox(state.qr.pos, state.qr.size, bn.visible), transition: "bottom 300ms", background: "#fff", borderRadius: 12, padding: 10, textAlign: "center", color: "#111", boxShadow: "0 4px 18px rgba(0,0,0,.35)" }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={apiBase + state.qr.url} alt="" style={{ width: "100%", height: "auto", display: "block", imageRendering: "pixelated" }} />
          {state.qr.label && <div style={{ marginTop: 6, fontSize: Math.max(18, (W * state.qr.size) / 100 / 9), fontWeight: 700, lineHeight: 1.15 }}>{state.qr.label}</div>}</div>}
        <div aria-hidden={!lt.visible} data-testid="lower-third" style={{ position: "absolute", left: 56, bottom: bn.visible ? 112 : 64, maxWidth: 840, display: "flex", background: "rgba(10,11,14,.88)", color: "#fff", borderRadius: 6,
          overflow: "hidden", transform: lt.visible ? "translateX(0)" : "translateX(-120%)", opacity: lt.visible ? 1 : 0, transition: "transform 500ms cubic-bezier(.2,.8,.2,1), opacity 300ms, bottom 300ms" }}>
          <div style={{ width: 10, background: lt.color }} />
          <div style={{ padding: "12px 28px 12px 20px" }}>
            <div style={{ fontSize: 38, fontWeight: 700, lineHeight: 1.15 }}>{lt.title}</div>
            {lt.subtitle && <div style={{ fontSize: 24, opacity: 0.85, marginTop: 2 }}>{lt.subtitle}</div>}
          </div>
        </div>
        <div aria-hidden={!bn.visible} data-testid="banner" style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 64, background: bn.color, color: "#fff", display: "grid", placeItems: "center",
          fontSize: 28, fontWeight: 600, padding: "0 40px", transform: bn.visible ? "translateY(0)" : "translateY(100%)", transition: "transform 450ms cubic-bezier(.2,.8,.2,1)" }}>{bn.text}</div>
        {cd.visible && <div data-testid="stage-countdown" style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", alignContent: "center", gap: 8,
          background: "rgba(8,9,12,.72)", color: "#fff", textAlign: "center" }}>
          <div style={{ fontSize: 56, fontWeight: 700 }}>{cd.title}</div>
          <div style={{ fontSize: 120, fontWeight: 800, fontVariantNumeric: "tabular-nums", lineHeight: 1 }}>{left || (cd.ends_at ? "Starting now" : "")}</div>
        </div>}
        <ClipPlayer clip={state.clip} apiBase={apiBase} playAudio={playAudio} />
        {playAudio && onStage(state, parts).map(p => <span key={p.identity}><Sound track={p.mic} /><Sound track={p.screenAudio} /></span>)}
      </div>
    </div>
  );
}

/** The clip on the stream: a video covers the whole picture (with its sound where this screen plays audio, i.e. the
 * recorded/streamed page); an audio clip only plays there, and shows a small note in the host's preview. Joining late
 * seeks to the right second; it ends by itself. */
function ClipPlayer({ clip, apiBase, playAudio }: { clip: StageClip; apiBase: string; playAudio: boolean }) {
  const [now, setNow] = useState(() => serverNow());
  const pos = clipAt(clip, now);
  useEffect(() => {
    setNow(serverNow());
    if (!clip.visible || !clip.started_at) return;
    const t = window.setInterval(() => setNow(serverNow()), 500);
    return () => clearInterval(t);
  }, [clip.visible, clip.started_at, clip.url]);
  if (!pos.playing || !clip.url) return null;
  const seek = (el: HTMLMediaElement) => { const p = clipAt(clip, serverNow()); if (p.playing && Math.abs(el.currentTime - p.offset) > 0.5) el.currentTime = p.offset; el.play().catch(() => {}); };
  const key = `${clip.url}@${clip.started_at}`;
  if (clip.kind === "audio") return <>
    {playAudio && <audio key={key} src={apiBase + clip.url} autoPlay onLoadedMetadata={e => seek(e.currentTarget)} />}
    {!playAudio && <div data-testid="stage-clip-audio" style={{ position: "absolute", top: 16, left: 16, padding: "6px 14px", borderRadius: 8, background: "rgba(0,0,0,.6)", color: "#fff", fontSize: 22 }}>♪ {clip.name}</div>}
  </>;
  return <video key={key} data-testid="stage-clip" src={apiBase + clip.url} autoPlay playsInline muted={!playAudio} onLoadedMetadata={e => seek(e.currentTarget)}
    style={{ position: "absolute", inset: 0, width: W, height: H, objectFit: "contain", background: "#000" }} />;
}
