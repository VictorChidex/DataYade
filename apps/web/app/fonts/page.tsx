"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ensureSession } from "@/lib/api";
import FontLibrary from "@/components/FontLibrary";

export default function Fonts() {
  const router = useRouter();
  const [ok, setOk] = useState(false);
  const [ws, setWs] = useState<string>();   // the dashboard's workspace (?ws=): its uploaded fonts show here too
  useEffect(() => { setWs(new URLSearchParams(location.search).get("ws") ?? undefined); }, []);
  useEffect(() => { ensureSession().then(s => s ? setOk(true) : router.replace("/")); }, [router]);
  if (!ok) return null;
  return (
    <main className="flex h-screen flex-col p-5">
      <header className="mb-4 flex items-center gap-3">
        <Link href="/dashboard" className="text-sm text-mute hover:text-ink">← Dashboard</Link>
        <h1 className="text-lg font-semibold">Font library</h1>
        <p className="text-xs text-mute">Open-licence fonts from Google Fonts. Each one downloads the first time you preview it; all are free to use in your videos.</p>
      </header>
      <FontLibrary workspace={ws} />
    </main>
  );
}
