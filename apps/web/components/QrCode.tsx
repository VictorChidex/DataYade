"use client";
// A QR code for a link, with PNG and SVG downloads (to print on a poster, or to open the link on a phone).
import { useEffect, useState } from "react";
import { blobUrl, download } from "@/lib/api";
import { qrFilename, qrOk, qrPath } from "@/lib/qr";

export default function QrCode({ link, name = "", size = 160 }: { link: string; name?: string; size?: number }) {
  const [src, setSrc] = useState(""); const [err, setErr] = useState("");
  useEffect(() => {
    if (!qrOk(link)) { setErr("Only web links can have a QR code."); return; }
    let url = ""; let gone = false;
    blobUrl(qrPath(link)).then(u => { if (gone) URL.revokeObjectURL(u); else { url = u; setSrc(u); } }, e => setErr((e as Error).message));
    return () => { gone = true; if (url) URL.revokeObjectURL(url); };
  }, [link]);
  if (err) return <p className="text-xs text-accent">{err}</p>;
  return (
    <div className="flex items-start gap-3 text-xs" data-testid="qr-code">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {src ? <img src={src} alt={`QR code for ${link}`} width={size} height={size} className="rounded bg-white p-1" /> : <div style={{ width: size, height: size }} className="rounded bg-raised" />}
      <div className="space-y-1">
        <p className="text-mute">Scan with a phone camera to open the link.</p>
        <button className="block underline" onClick={() => download(qrPath(link, "png"), qrFilename(name, "png")).catch(e => setErr((e as Error).message))}>Download PNG</button>
        <button className="block underline" onClick={() => download(qrPath(link, "svg"), qrFilename(name, "svg")).catch(e => setErr((e as Error).message))}>Download SVG (for print)</button>
      </div>
    </div>
  );
}
