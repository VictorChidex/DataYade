"use client";
// Rendered by LiveKit Egress in headless Chrome: this page IS the live stream's picture and sound.
// No login: Egress supplies a short-lived recorder token in the query string. It only ever subscribes.
import { Room, RoomEvent } from "livekit-client";
import { useEffect, useRef, useState } from "react";
import SceneStage, { partsFromRoom } from "@/components/SceneStage";
import { DEFAULT_STAGE, parseStage } from "@/lib/stage";

const API = process.env.NEXT_PUBLIC_EGRESS_API_URL ?? "http://host.docker.internal:8000/api/v1";

export default function EgressLayout() {
  const roomRef = useRef<Room | null>(null);
  const [, bump] = useState(0);
  const [state, setState] = useState(DEFAULT_STAGE);

  useEffect(() => {
    document.body.style.background = "#000"; document.body.style.margin = "0";
    const q = new URLSearchParams(location.search), url = q.get("url"), token = q.get("token");
    if (!url || !token) return;
    const room = new Room({ adaptiveStream: false, dynacast: false });
    roomRef.current = room;
    const refresh = () => bump(x => x + 1);
    for (const e of [RoomEvent.ParticipantConnected, RoomEvent.ParticipantDisconnected, RoomEvent.TrackSubscribed, RoomEvent.TrackUnsubscribed, RoomEvent.TrackMuted, RoomEvent.TrackUnmuted, RoomEvent.TrackPublished, RoomEvent.ParticipantNameChanged])
      room.on(e, refresh);
    room.on(RoomEvent.RoomMetadataChanged, md => setState(parseStage(md)));
    room.on(RoomEvent.Disconnected, () => console.log("END_RECORDING"));
    room.connect(url, token).then(() => { setState(parseStage(room.metadata)); refresh(); console.log("START_RECORDING"); })
      .catch(() => console.log("END_RECORDING"));
    return () => { room.disconnect(); };
  }, []);

  return <SceneStage state={state} parts={partsFromRoom(roomRef.current, false)} apiBase={API} playAudio fill />;
}
