"use client";
// Records this participant's own camera + microphone in the browser while the host has local recording on, and
// uploads it in chunks as it goes, so the saved file has full quality whatever the connection did to the live picture.
import { Room, RoomEvent, Track } from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { BASE } from "@/lib/api";
import { ChunkUploader, mb, pickMime } from "@/lib/localrec";

type Info = { token: string; workspace_id?: string; studio_id?: string };
type Cur = { take: string; track: string; rec: MediaRecorder; up: ChunkUploader; done?: boolean };

export default function LocalRecorder({ room, info }: { room: Room; info: Info }) {
  const base = `${BASE}/workspaces/${info.workspace_id}/studios/${info.studio_id}/local-takes`;
  const [take, setTake] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "recording" | "finishing" | "saved" | "failed">("idle");
  const [msg, setMsg] = useState("");
  const [, force] = useState(0);
  const cur = useRef<Cur | null>(null);
  const starting = useRef(false);
  const [devices, setDevices] = useState(0);   // bumps when this person's camera or microphone (re)appears

  // someone joining while a take is on (or coming back after a reload) has no camera yet at the first check
  useEffect(() => {
    const bump = () => setDevices(n => n + 1);
    room.on(RoomEvent.LocalTrackPublished, bump).on(RoomEvent.LocalTrackUnpublished, bump);
    return () => { room.off(RoomEvent.LocalTrackPublished, bump).off(RoomEvent.LocalTrackUnpublished, bump); };
  }, [room]);
  const finishing = useRef<ChunkUploader | null>(null);

  const req = useCallback((path: string, init: RequestInit = {}) =>
    fetch(base + path, { ...init, headers: { "X-Room-Token": info.token, ...(init.body && typeof init.body === "string" ? { "Content-Type": "application/json" } : {}) } }), [base, info.token]);

  useEffect(() => {
    let stop = false;
    const poll = async () => { try { const r = await req("/active"); if (r.ok && !stop) setTake((await r.json()).take_id); } catch { /* offline: keep the last answer */ } };
    void poll();
    const t = setInterval(poll, 3000);
    return () => { stop = true; clearInterval(t); };
  }, [req]);

  const finish = useCallback(async (c: Cur) => {
    if (c.done) return;
    c.done = true;
    if (cur.current === c) cur.current = null;
    if (c.rec.state !== "inactive") await new Promise<void>(res => { c.rec.onstop = () => res(); c.rec.stop(); });
    finishing.current = c.up; setState("finishing");
    await c.up.idle();
    if (c.up.error) { setState("failed"); setMsg(c.up.error); return; }
    try {
      const r = await req(`/${c.take}/tracks/${c.track}/complete`, { method: "POST" });
      if (r.ok) { setState("saved"); setMsg(""); }
      else { const j = await r.json().catch(() => ({})); setState("failed"); setMsg(typeof j.detail === "string" ? j.detail : `Saving failed (${r.status})`); }
    } catch { setState("failed"); setMsg("Couldn't reach the server to finish your local recording"); }
    finishing.current = null;
  }, [req]);

  const begin = useCallback(async (takeId: string) => {
    if (starting.current) return;
    starting.current = true;
    try { await start(takeId); } finally { starting.current = false; }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room, req]);

  const start = async (takeId: string) => {
    const lp = room.localParticipant;
    const tracks = [lp.getTrackPublication(Track.Source.Camera)?.track?.mediaStreamTrack, lp.getTrackPublication(Track.Source.Microphone)?.track?.mediaStreamTrack]
      .filter((t): t is MediaStreamTrack => !!t && t.readyState === "live");
    if (!tracks.length) { setState("idle"); setMsg("Local recording is on, but you have no camera or microphone to record."); return; }
    const mime = typeof MediaRecorder === "undefined" ? "" : pickMime(t => MediaRecorder.isTypeSupported(t), tracks.some(t => t.kind === "video"));
    if (!mime) { setState("failed"); setMsg("This browser can't record locally."); return; }
    let id = "";
    try {
      const r = await req(`/${takeId}/tracks`, { method: "POST", body: "{}" });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) { setState("failed"); setMsg(typeof j.detail === "string" ? j.detail : "Local recording couldn't start"); return; }
      id = j.id;
    } catch { setState("failed"); setMsg("Local recording couldn't start: server unreachable"); return; }
    const up = new ChunkUploader(async (off, b) => {
      const x = await req(`/${takeId}/tracks/${id}?offset=${off}`, { method: "PUT", body: b });
      const j = await x.json().catch(() => ({}));
      return x.ok ? { ok: true, received: j.received } : { ok: false, status: x.status, detail: typeof j.detail === "string" ? j.detail : "" };
    }, undefined, 40, () => force(n => n + 1));
    const rec = new MediaRecorder(new MediaStream(tracks), { mimeType: mime, videoBitsPerSecond: 5_000_000, audioBitsPerSecond: 128_000 });
    rec.ondataavailable = e => up.push(e.data);
    const c: Cur = { take: takeId, track: id, rec, up };
    rec.onerror = () => { setMsg("Recording stopped unexpectedly; what was recorded is being saved"); void finish(c); };
    rec.start(4000);
    cur.current = c; setState("recording"); setMsg("");
  };

  useEffect(() => {
    const c = cur.current;
    if (take && !c) void begin(take);
    else if (c && c.take !== take) void finish(c);
  }, [take, devices, begin, finish]);

  // leaving the studio stops the recording and sends what's left; closing the tab mid-upload asks first
  useEffect(() => () => { if (cur.current) void finish(cur.current); }, [finish]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (cur.current || finishing.current) e.preventDefault(); };
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, []);

  const up = cur.current?.up ?? finishing.current;
  if (state === "recording" && up)
    return <span data-testid="local-rec" className="rounded bg-accent px-2 py-0.5 text-[10px] font-bold text-black" title="Your camera and microphone are recorded on this computer at full quality and uploaded as you go">
      ● Recording you locally · {mb(up.sent)} sent{up.queued > 2e6 ? ` · ${mb(up.queued)} waiting` : ""}</span>;
  if (state === "finishing" && up) return <span data-testid="local-rec" className="text-xs text-mute">Sending your local recording… {mb(up.queued)} left — keep this page open</span>;
  if (state === "saved") return <span data-testid="local-rec" className="text-xs text-ok">Your local recording was saved</span>;
  if (msg) return <span data-testid="local-rec" role={state === "failed" ? "alert" : undefined} className="text-xs text-accent">{msg}</span>;
  return null;
}
