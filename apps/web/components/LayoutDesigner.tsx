"use client";
import { useRef, useState } from "react";
import { MAX_SLOTS, placeSlot, SLOT_PRESETS, type Slot } from "@/lib/stage";

/** Draw a custom layout: boxes on a small 16:9 picture, dragged to move and by the corner to size. People fill the
 * person boxes in order (featured first); a screen box shows a shared screen; later boxes sit on top. */
export default function LayoutDesigner({ initial, onUse, onCancel }: { initial: Slot[]; onUse: (s: Slot[]) => void; onCancel: () => void }) {
  const [boxes, setBoxes] = useState<Slot[]>(initial.length ? initial : SLOT_PRESETS[0].slots);
  const [sel, setSel] = useState(0);
  const [keep, setKeep] = useState(true);
  const area = useRef<HTMLDivElement>(null);
  const drag = useRef<{ i: number; mode: "move" | "size"; x0: number; y0: number; from: Slot } | null>(null);

  function down(e: React.PointerEvent, i: number, mode: "move" | "size") {
    e.preventDefault(); e.stopPropagation(); setSel(i);
    try { (e.target as Element).setPointerCapture(e.pointerId); } catch { /* not an active pointer: moves still reach the area */ }
    drag.current = { i, mode, x0: e.clientX, y0: e.clientY, from: boxes[i] };
  }
  function move(e: React.PointerEvent) {
    const d = drag.current, r = area.current?.getBoundingClientRect();
    if (!d || !r) return;
    const nb = placeSlot(d.from, ((e.clientX - d.x0) / r.width) * 100, ((e.clientY - d.y0) / r.height) * 100, d.mode, keep);
    setBoxes(bs => bs.map((b, k) => (k === d.i ? nb : b)));
  }
  const b = boxes[sel];
  const btn = "rounded border border-line px-2 py-0.5 hover:border-accent disabled:opacity-40";
  return (
    <div className="space-y-1.5" data-testid="layout-designer">
      <div className="flex flex-wrap gap-1">{SLOT_PRESETS.map(p => <button key={p.name} className={btn} onClick={() => { setBoxes(p.slots); setSel(0); }}>{p.name}</button>)}</div>
      <div ref={area} onPointerMove={move} onPointerUp={() => { drag.current = null; }} className="relative w-full touch-none select-none overflow-hidden rounded border border-line bg-black" style={{ aspectRatio: "16 / 9" }}>
        {boxes.map((s, i) => (
          <div key={i} data-testid="layout-box" onPointerDown={e => down(e, i, "move")}
            className={`absolute flex cursor-move items-center justify-center border text-[10px] ${i === sel ? "border-accent" : "border-white/40"} ${s.kind === "screen" ? "bg-[#3a4150]" : "bg-[#5b6170]"}`}
            style={{ left: `${s.x}%`, top: `${s.y}%`, width: `${s.w}%`, height: `${s.h}%` }}>
            {i + 1}{s.kind === "screen" ? " · screen" : ""}
            <span aria-label={`Resize box ${i + 1}`} onPointerDown={e => down(e, i, "size")} className="absolute bottom-0 right-0 h-2.5 w-2.5 cursor-nwse-resize bg-accent" />
          </div>))}
      </div>
      {b && <div className="flex flex-wrap items-center gap-1">
        <span className="text-mute">Box {sel + 1}:</span>
        <select aria-label="Box shows" className="rounded border border-line bg-raised px-1 py-0.5" value={b.kind} onChange={e => setBoxes(boxes.map((x, k) => k === sel ? { ...x, kind: e.target.value as Slot["kind"] } : x))}>
          <option value="person">a person</option><option value="screen">a shared screen</option></select>
        <span className="font-mono text-mute">{b.x},{b.y} {b.w}×{b.h}%</span>
        <button className={btn} disabled={boxes.length <= 1} onClick={() => { setBoxes(boxes.filter((_, k) => k !== sel)); setSel(0); }}>Remove</button>
        <button className={btn} disabled={sel === boxes.length - 1} title="Later boxes are drawn on top" onClick={() => { setBoxes([...boxes.filter((_, k) => k !== sel), b]); setSel(boxes.length - 1); }}>To front</button>
      </div>}
      <div className="flex flex-wrap items-center gap-1">
        <button className={btn} disabled={boxes.length >= MAX_SLOTS} onClick={() => { setBoxes([...boxes, { x: 35, y: 35, w: 30, h: 30, kind: "person" }]); setSel(boxes.length); }}>+ Box</button>
        <label className="flex items-center gap-1 text-mute"><input type="checkbox" checked={keep} onChange={e => setKeep(e.target.checked)} /> keep boxes 16:9</label>
        <button className="ml-auto rounded border border-accent px-2 py-0.5 text-accent" onClick={() => onUse(boxes)}>Use on stream</button>
        <button className={btn} onClick={onCancel}>Cancel</button>
      </div>
      <p className="text-mute">Drag a box to move it and its corner to resize. People fill the boxes in order, featured person first; anyone without a box is heard but not seen. A screen box shows a shared screen and stays empty without one.</p>
    </div>
  );
}
