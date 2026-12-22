// The picture shown with a shared event link: title, host and time on the studio's dark background.
import { ImageResponse } from "next/og";
import { fetchEvent } from "@/lib/eventServer";
import { utcWhen } from "@/lib/webinar";

export const size = { width: 1200, height: 630 };
export const contentType = "image/png";
export const alt = "Event";

export default async function Image({ params }: { params: Promise<{ slug: string }> }) {
  const ev = await fetchEvent((await params).slug);
  const title = ev?.title ?? "Event";
  const line = !ev ? "" : ev.status === "live" ? "LIVE NOW" : ev.status === "ended" ? "Watch the replay" : utcWhen(ev.starts_at);
  return new ImageResponse(
    <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between", padding: 72, background: "#0b0c10", color: "#f5f5f7" }}>
      <div style={{ display: "flex", fontSize: 30, color: "#9aa0aa" }}>{ev?.host ? `${ev.host} presents` : "DataYade"}</div>
      <div style={{ display: "flex", fontSize: title.length > 60 ? 56 : 72, fontWeight: 700, lineHeight: 1.1 }}>{title.slice(0, 120)}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 20, fontSize: 34 }}>
        <div style={{ display: "flex", width: 16, height: 16, borderRadius: 8, background: "#e5484d" }} />
        <div style={{ display: "flex", color: ev?.status === "live" ? "#e5484d" : "#f5f5f7" }}>{line}</div>
      </div>
    </div>,
    size,
  );
}
