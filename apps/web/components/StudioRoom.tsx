"use client";
import { ConnectionQuality, LocalVideoTrack, Participant, Room, RoomEvent, Track } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import StudioChat from "@/components/StudioChat";
import StudioPoll from "@/components/StudioPoll";
import StudioQA from "@/components/StudioQA";
import { leaveNotice } from "@/lib/leave";

export type RoomInfo = { url: string; token: string; identity: string; studio_name: string };
type Props = { info: RoomInfo; role: "host" | "guest"; onRemove?: (identity: string) => void; onInvite?: () => void; inviteLink?: string; onLeave?: () => void; panel?: React.ReactNode | ((ctx: { room: Room | null; tick: number }) => React.ReactNode) };

const QUALITY: Record<string, string> = { [ConnectionQuality.Excellent]: "excellent", [ConnectionQuality.Good]: "good", [ConnectionQuality.Poor]: "poor", [ConnectionQuality.Lost]: "lost", [ConnectionQuality.Unknown]: "…" };

/** Animated canvas used as a camera when no webcam is available (dev, demos, automated tests). */
function testPatternTrack(label: string): { track: MediaStreamTrack; stop: () => void } {
  const cv = document.createElement("canvas"); cv.width = 640; cv.height = 360;
  const g = cv.getContext("2d")!; let timer = 0, n = 0;
  const draw = () => {
    n++; const hue = (n * 2) % 360;
    g.fillStyle = `hsl(${hue},60%,35%)`; g.fillRect(0, 0, 640, 360);
    g.fillStyle = "#fff"; g.font = "bold 40px sans-serif"; g.fillText(label, 24, 70);
    g.font = "28px monospace"; g.fillText(new Date().toISOString().slice(11, 23), 24, 330);
    g.fillRect((n * 6) % 600, 150, 40, 40);
  };
  draw();
  timer = window.setInterval(draw, 33); // a timer, not rAF: rAF stops in hidden tabs and the stream would freeze
  const track = cv.captureStream(30).getVideoTracks()[0];
  return { track, stop: () => { clearInterval(timer); track.stop(); } };
}

export default function StudioRoom({ info, role, onRemove, onInvite, inviteLink, onLeave, panel }: Props) {
  const roomRef = useRef<Room | null>(null);
  const patternStop = useRef<(() => void) | null>(null);
  const [tick, bump] = useState(0);
  const [status, setStatus] = useState<"idle" | "connecting" | "live" | "error">("idle");
  const [muted, setMuted] = useState<ReadonlySet<string>>(new Set());   // guests whose chat (and questions) the host turned off
  const [notice, setNotice] = useState("");   // why the last session ended, if not on purpose
  const [err, setErr] = useState("");
  const [cams, setCams] = useState<MediaDeviceInfo[]>([]);
  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);
  const [camId, setCamId] = useState(""); const [micId, setMicId] = useState("");
  const [source, setSource] = useState<"camera" | "pattern" | "none">("camera");
  const [micOn, setMicOn] = useState(true); const [camOn, setCamOn] = useState(true);

  const refresh = useCallback(() => bump(x => x + 1), []);
  useEffect(() => {
    navigator.mediaDevices?.enumerateDevices().then(d => { setCams(d.filter(x => x.kind === "videoinput")); setMics(d.filter(x => x.kind === "audioinput")); }).catch(() => {});
  }, []);

  async function join() {
    setStatus("connecting"); setErr(""); setNotice("");
    const room = new Room({ adaptiveStream: true, dynacast: true });
    roomRef.current = room;
    for (const ev of [RoomEvent.ParticipantConnected, RoomEvent.ParticipantDisconnected, RoomEvent.TrackSubscribed, RoomEvent.TrackUnsubscribed,
      RoomEvent.TrackMuted, RoomEvent.TrackUnmuted, RoomEvent.LocalTrackPublished, RoomEvent.LocalTrackUnpublished, RoomEvent.ConnectionQualityChanged, RoomEvent.TrackPublished, RoomEvent.RecordingStatusChanged])
      room.on(ev, refresh);
    room.on(RoomEvent.Disconnected, reason => { patternStop.current?.(); setNotice(leaveNotice(reason, role)); setStatus("idle"); refresh(); });
    try {
      await room.connect(info.url, info.token);
      setStatus("live");
      const lp = room.localParticipant;
      // Each device is optional: a missing webcam/mic must not prevent joining (guests can still watch).
      if (source === "pattern") {
        const p = testPatternTrack(role === "host" ? "HOST" : "GUEST"); patternStop.current = p.stop;
        await lp.publishTrack(new LocalVideoTrack(p.track), { source: Track.Source.Camera });
      } else if (source === "camera") {
        await lp.setCameraEnabled(true, camId ? { deviceId: camId } : undefined).catch(e => setErr(`Camera unavailable: ${e.message}`));
      }
      if (micId !== "off") await lp.setMicrophoneEnabled(true, micId ? { deviceId: micId } : undefined).catch(e => setErr(x => x || `Microphone unavailable: ${e.message}`));
      setMicOn(lp.isMicrophoneEnabled); setCamOn(lp.isCameraEnabled);
      refresh();
    } catch (e) { setStatus("error"); setErr((e as Error).message); }
  }

  async function leave() { patternStop.current?.(); await roomRef.current?.disconnect(); setStatus("idle"); onLeave?.(); }
  useEffect(() => () => { patternStop.current?.(); roomRef.current?.disconnect(); }, []);

  const room = roomRef.current;
  const sharing = !!room?.localParticipant.getTrackPublication(Track.Source.ScreenShare);
  const canShare = role === "host" || grantsScreen(info.token);
  const parts: Participant[] = room ? [room.localParticipant, ...Array.from(room.remoteParticipants.values())] : [];
  const btn = "rounded border border-line bg-raised px-3 py-1.5 text-xs hover:border-accent disabled:opacity-40";

  return (
    <div className="flex h-screen flex-col" data-testid="studio-room" data-status={status}>
      <header className="flex items-center gap-3 border-b border-line bg-panel px-4 py-2 text-sm">
        <b>{info.studio_name}</b>
        <span className={`rounded px-2 py-0.5 text-[10px] uppercase ${status === "live" ? "bg-ok text-black" : "bg-raised text-mute"}`}>{status === "live" ? "● live room" : status}</span>
        {room?.isRecording && <span data-testid="rec-badge" className="rounded bg-accent px-2 py-0.5 text-[10px] font-bold uppercase text-black" title="This studio is being recorded or streamed">● REC</span>}
        <span className="text-xs text-mute">{role === "host" ? "Host" : "Guest"} · {parts.length} in room</span>
        <div className="ml-auto flex gap-2">
          {status === "live" && <>
            <button className={btn} onClick={async () => { const on = !micOn; await room!.localParticipant.setMicrophoneEnabled(on); setMicOn(on); refresh(); }}>{micOn ? "Mute mic" : "Unmute mic"}</button>
            <button className={btn} onClick={async () => { const on = !camOn; if (source === "pattern") { room!.localParticipant.getTrackPublication(Track.Source.Camera)?.[on ? "unmute" : "mute"](); } else await room!.localParticipant.setCameraEnabled(on); setCamOn(on); refresh(); }}>{camOn ? "Camera off" : "Camera on"}</button>
            {canShare && <button className={btn} onClick={async () => { try { await room!.localParticipant.setScreenShareEnabled(!sharing); } catch (e) { setErr(`Screen share: ${(e as Error).message}`); } refresh(); }}>{sharing ? "Stop sharing" : "Share screen"}</button>}
            {role === "host" && <button className={btn} onClick={onInvite}>Invite guest</button>}
            <button className={btn + " !border-accent text-accent"} onClick={leave}>Leave</button>
          </>}
        </div>
      </header>

      {status !== "live" && (
        <div className="mx-auto mt-10 w-full max-w-md space-y-4 rounded-xl border border-line bg-panel p-6 text-sm">
          {notice && <p role="status" data-testid="leave-notice" className="rounded border border-accent/60 bg-raised p-2 text-ink">{notice}</p>}
          <h2 className="text-lg font-semibold">Pre-broadcast check</h2>
          <label className="block">Video source
            <select aria-label="Video source" className="mt-1 w-full rounded border border-line bg-raised p-2" value={source} onChange={e => setSource(e.target.value as typeof source)}>
              <option value="camera">Camera</option><option value="pattern">Test pattern (no camera needed)</option><option value="none">No video (watch / audio only)</option></select></label>
          {source === "camera" && <label className="block">Camera
            <select aria-label="Camera" className="mt-1 w-full rounded border border-line bg-raised p-2" value={camId} onChange={e => setCamId(e.target.value)}>
              <option value="">Default</option>{cams.map(d => <option key={d.deviceId} value={d.deviceId}>{d.label || "Camera"}</option>)}</select></label>}
          <label className="block">Microphone
            <select aria-label="Microphone" className="mt-1 w-full rounded border border-line bg-raised p-2" value={micId} onChange={e => setMicId(e.target.value)}>
              <option value="">Default</option><option value="off">No microphone (listen only)</option>{mics.map(d => <option key={d.deviceId} value={d.deviceId}>{d.label || "Microphone"}</option>)}</select></label>
          <button className="w-full rounded bg-accent py-2 font-medium text-black disabled:opacity-50" disabled={status === "connecting"} onClick={join}>{status === "connecting" ? "Connecting…" : role === "host" ? "Enter studio" : "Join"}</button>
          <p className="text-xs text-mute">This studio can be recorded or streamed live. A red <b>● REC</b> badge shows at the top whenever it is.</p>
          {err && <p role="alert" className="text-accent">{err}</p>}
        </div>
      )}

      {status === "live" && (
        <div className="flex min-h-0 flex-1">
          <main className="grid flex-1 auto-rows-fr gap-3 overflow-auto p-4" style={{ gridTemplateColumns: `repeat(${Math.min(3, Math.max(1, Math.ceil(Math.sqrt(parts.length))))}, minmax(0, 1fr))` }}>
            {parts.flatMap(p => [
              <Tile key={p.identity} p={p} local={p.isLocal} canRemove={role === "host" && !p.isLocal && !p.identity.startsWith("host-")} onRemove={onRemove} />,
              ...(p.getTrackPublication(Track.Source.ScreenShare)?.track ? [<Tile key={p.identity + ":screen"} p={p} local={p.isLocal} source="screen" canRemove={false} />] : []),
            ])}
          </main>
          <aside className="w-80 space-y-3 overflow-y-auto border-l border-line bg-panel p-3 text-xs">
            {room && <StudioChat room={room} role={role} onMuted={setMuted} />}
            {room && <StudioPoll room={room} role={role} />}
            {room && <StudioQA room={room} role={role} muted={muted} />}
            {typeof panel === "function" ? panel({ room, tick }) : panel}
            {err && <p role="alert" className="text-accent">{err}</p>}
            {inviteLink && <><div className="uppercase tracking-wide text-mute">Guest link (shown once)</div>
              <input readOnly aria-label="Guest link" value={inviteLink} className="w-full rounded border border-line bg-raised p-1.5" onFocus={e => e.currentTarget.select()} />
              <p className="text-mute">Anyone with this link can join until it expires. Revoke it from the invites list.</p></>}
          </aside>
        </div>
      )}
    </div>
  );
}

function grantsScreen(token: string): boolean {
  try { return (JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).video?.canPublishSources ?? []).includes("screen_share"); } catch { return false; }
}

function Tile({ p, local, canRemove, onRemove, source = "camera" }: { p: Participant; local: boolean; canRemove: boolean; onRemove?: (id: string) => void; source?: "camera" | "screen" }) {
  const vRef = useRef<HTMLVideoElement>(null), aRef = useRef<HTMLAudioElement>(null);
  const cam = p.getTrackPublication(source === "screen" ? Track.Source.ScreenShare : Track.Source.Camera), mic = p.getTrackPublication(Track.Source.Microphone);
  const vt = cam?.track, at = source === "screen" ? p.getTrackPublication(Track.Source.ScreenShareAudio)?.track : mic?.track, hasVideo = !!vt && !cam?.isMuted;
  useEffect(() => { const el = vRef.current; if (el && vt) { vt.attach(el); return () => { vt.detach(el); }; } }, [vt]);
  useEffect(() => { const el = aRef.current; if (el && at && !local) { at.attach(el); return () => { at.detach(el); }; } }, [at, local]);
  return (
    <div className="relative overflow-hidden rounded-lg border border-line bg-black" data-testid="tile" data-identity={p.identity} data-local={local} data-has-video={hasVideo}>
      <video ref={vRef} autoPlay playsInline muted={local} className={`h-full w-full object-cover ${hasVideo ? "" : "invisible"}`} />
      <audio ref={aRef} autoPlay />
      {!hasVideo && <div className="absolute inset-0 grid place-items-center text-4xl text-mute">{(p.name || p.identity).slice(0, 1).toUpperCase()}</div>}
      <div className="absolute bottom-0 left-0 right-0 flex items-center gap-2 bg-black/60 px-2 py-1 text-xs">
        <span className="truncate">{p.name || p.identity}{local ? " (you)" : ""}</span>
        <span title="microphone">{mic && !mic.isMuted ? "🎙" : "🔇"}</span>
        <span className="text-mute">{QUALITY[p.connectionQuality] ?? ""}</span>
        {canRemove && <button className="ml-auto rounded bg-accent px-1.5 text-black" onClick={() => onRemove?.(p.identity)}>Remove</button>}
      </div>
    </div>
  );
}
