"use client";
// The bell (dashboard, editor and studio): things that finished or happened while you were elsewhere. Polls every 30 s.
// In the editor and the studio a notification opens in a new tab, so the edit or the live show stays where it is.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { badge, icon, Note, timeAgo } from "@/lib/notifications";

export const openInNewTab = (n: Note) => { window.open(n.link || "/dashboard", "_blank", "noopener"); };

export default function NotificationBell({ onOpen, align = "left" }: { onOpen: (n: Note) => void; align?: "left" | "right" }) {
  const [data, setData] = useState<{ unread: number; items: Note[] }>({ unread: 0, items: [] });
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const load = useCallback(() => api<{ unread: number; items: Note[] }>("/notifications").then(setData, () => {}), []);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (document.visibilityState === "visible") load(); }, 30_000);
    return () => clearInterval(t);
  }, [load]);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); window.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); window.removeEventListener("keydown", esc); };
  }, [open]);
  const read = async (ids: string[]) => { await api("/notifications/read", { method: "POST", body: JSON.stringify({ ids }) }).catch(() => {}); load(); };
  const b = badge(data.unread);
  return (
    <div className="relative" ref={box}>
      <button aria-label={data.unread ? `Notifications, ${data.unread} unread` : "Notifications"} data-testid="bell"
        className="relative rounded px-1 text-base leading-none hover:bg-raised" onClick={() => { setOpen(o => !o); if (!open) load(); }}>
        🔔{b && <span className="absolute -right-1.5 -top-1 rounded-full bg-accent px-1 text-[10px] font-semibold text-white" data-testid="bell-count">{b}</span>}
      </button>
      {open && <div role="dialog" aria-label="Notifications" data-testid="notifications" className={`absolute ${align === "right" ? "right-0" : "left-0"} top-7 z-50 w-80 rounded-lg border border-line bg-panel p-2 text-sm shadow-xl`}>
        <div className="mb-1 flex items-center justify-between px-1"><span className="font-semibold">Notifications</span>
          {data.unread > 0 && <button className="text-xs text-mute underline hover:text-ink" onClick={() => read([])}>Mark all read</button>}</div>
        {data.items.length ? <ul className="max-h-96 overflow-auto">{data.items.map(n => <li key={n.id}>
          <button className={`flex w-full gap-2 rounded px-1 py-1.5 text-left hover:bg-raised ${n.read ? "text-mute" : ""}`}
            onClick={() => { if (!n.read) read([n.id]); setOpen(false); onOpen(n); }}>
            <span aria-hidden>{icon(n.kind)}</span>
            <span className="min-w-0 flex-1"><span className="block break-words">{n.text}</span>
              <span className="text-xs text-mute">{timeAgo(n.at)}{n.workspace ? ` · ${n.workspace}` : ""}</span></span>
            {!n.read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-accent" aria-label="unread" />}
          </button></li>)}</ul>
          : <p className="px-1 py-3 text-mute">Nothing yet. Finished exports, recordings and transcripts, webinar sign-ups and broadcasts that stopped on their own show up here.</p>}
      </div>}
    </div>
  );
}
