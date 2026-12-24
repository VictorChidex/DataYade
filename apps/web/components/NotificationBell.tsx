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
  const [settings, setSettings] = useState<{ off: string[]; kinds: { key: string; label: string }[] } | null>(null);   // shown instead of the list
  const toggleKind = async (key: string, on: boolean) => {
    if (!settings) return;
    const off = on ? settings.off.filter(k => k !== key) : [...settings.off, key];
    setSettings({ ...settings, off });
    await api<typeof settings>("/notifications/settings", { method: "PUT", body: JSON.stringify({ off }) }).then(setSettings, () => {});
  };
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
        <div className="mb-1 flex items-center justify-between gap-2 px-1"><span className="flex-1 font-semibold">{settings ? "What to tell you about" : "Notifications"}</span>
          {!settings && data.unread > 0 && <button className="text-xs text-mute underline hover:text-ink" onClick={() => read([])}>Mark all read</button>}
          <button className="text-xs text-mute underline hover:text-ink" aria-label={settings ? "Back to notifications" : "Notification settings"}
            onClick={() => settings ? setSettings(null) : api<NonNullable<typeof settings>>("/notifications/settings").then(setSettings, () => {})}>{settings ? "Back" : "Settings"}</button></div>
        {settings ? <div className="space-y-1 px-1 py-1" data-testid="notification-settings">
          {settings.kinds.map(k => <label key={k.key} className="flex items-center gap-2"><input type="checkbox" aria-label={k.label} checked={!settings.off.includes(k.key)} onChange={e => toggleKind(k.key, e.target.checked)} />{k.label}</label>)}
          <p className="pt-1 text-xs text-mute">For you, in every workspace. Something that failed is always shown, even for a kind you turned off.</p>
        </div> : data.items.length ? <ul className="max-h-96 overflow-auto">{data.items.map(n => <li key={n.id}>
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
