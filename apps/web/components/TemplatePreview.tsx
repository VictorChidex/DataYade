// The small picture on a template card and under the starter picker (see lib/templatePreview).
import { previewOf } from "@/lib/templatePreview";

export default function TemplatePreview({ doc, height = 72 }: { doc: unknown; height?: number }) {
  const p = previewOf(doc);
  if (!p) return null;
  const fh = height - 14, fw = Math.round(fh * p.w / p.h);
  return (
    <div className="shrink-0" data-testid="template-preview" aria-hidden title={`${p.w}×${p.h}`}>
      <div className="relative overflow-hidden rounded-sm bg-black" style={{ width: fw, height: fh }}>
        {p.texts.map((t, i) => <span key={i} className="absolute left-1/2 max-w-[94%] -translate-x-1/2 -translate-y-1/2 truncate whitespace-nowrap px-0.5 font-bold leading-tight"
          style={{ top: `${t.y * 100}%`, fontSize: Math.max(5, t.size * fh), color: t.color, background: t.box ? "rgba(0,0,0,.6)" : undefined }}>{t.content}</span>)}
      </div>
      <div className="relative mt-0.5 space-y-px" style={{ width: Math.max(fw, 48) }}>
        {p.rows.map((r, i) => <div key={i} className="relative h-0.5">{r.bars.map((b, j) => <span key={j} className={`absolute h-full ${r.kind === "text" ? "bg-violet-400" : r.kind === "audio" ? "bg-emerald-500" : "bg-sky-500"}`}
          style={{ left: `${b.x * 100}%`, width: `${b.w * 100}%` }} />)}</div>)}
        {p.markers.map((m, i) => <span key={i} className="absolute -top-px h-[calc(100%+2px)] w-px bg-amber-300" style={{ left: `${m * 100}%` }} />)}
      </div>
    </div>
  );
}
