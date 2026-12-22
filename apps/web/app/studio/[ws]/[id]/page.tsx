"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import GoLive from "@/components/GoLive";
import LobbyPanel from "@/components/LobbyPanel";
import LocalTakesPanel from "@/components/LocalTakesPanel";
import RecordPanel from "@/components/RecordPanel";
import ScenesPanel from "@/components/ScenesPanel";
import AudienceQuestions from "@/components/AudienceQuestions";
import WebinarPolls from "@/components/WebinarPolls";
import WebinarChatPanel from "@/components/WebinarChatPanel";
import StudioRoom, { RoomInfo } from "@/components/StudioRoom";
import { api, ensureSession } from "@/lib/api";

export default function HostStudio() {
  const { ws, id } = useParams<{ ws: string; id: string }>();
  const router = useRouter();
  const [info, setInfo] = useState<RoomInfo | null>(null);
  const [link, setLink] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    ensureSession().then(ok => { if (!ok) router.replace("/"); });
    api<RoomInfo>(`/workspaces/${ws}/studios/${id}/host-token`, { method: "POST" }).then(r => setInfo({ ...r, workspace_id: ws, studio_id: id })).catch(e => setErr((e as Error).message));
  }, [ws, id, router]);
  if (err) return <p role="alert" className="p-8 text-accent">{err}</p>;
  if (!info) return <p className="p-8 text-mute">Preparing studio…</p>;
  return <StudioRoom info={info} role="host"
    onInvite={async () => { const r = await api<{ path: string }>(`/workspaces/${ws}/studios/${id}/invites`, { method: "POST", body: JSON.stringify({ label: "Guest", expires_minutes: 120, max_uses: 5 }) }); setLink(`${location.origin}${r.path}`); }}
    onRemove={async identity => { await api(`/workspaces/${ws}/studios/${id}/participants/${identity}/remove`, { method: "POST" }); }}
    inviteLink={link} panel={({ room, tick }) => <><LobbyPanel base={`/workspaces/${ws}/studios/${id}`} call={api}
      onCohostLink={async () => { const r = await api<{ path: string }>(`/workspaces/${ws}/studios/${id}/invites`, { method: "POST", body: JSON.stringify({ label: "Co-host", expires_minutes: 240, max_uses: 2, cohost: true, allow_screen: true }) }); return `${location.origin}${r.path}`; }} /><GoLive ws={ws} studio={id} /><RecordPanel ws={ws} studio={id} /><LocalTakesPanel base={`/workspaces/${ws}/studios/${id}`} call={api}
      onEdit={async take => { const p = await api<{ id: string }>(`/workspaces/${ws}/studios/${id}/local-takes/${take}/project`, { method: "POST" }); router.push(`/editor/${ws}/${p.id}`); }} /><ScenesPanel ws={ws} studio={id} room={room} tick={tick} /><WebinarChatPanel ws={ws} studio={id} /><WebinarPolls ws={ws} studio={id} room={room} /><AudienceQuestions ws={ws} studio={id} room={room} /></>} onLeave={() => router.push("/dashboard")} />;
}
