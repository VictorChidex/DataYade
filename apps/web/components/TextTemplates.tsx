"use client";
// The text template gallery (CapCut-style): pick a category, see each template's look, click one to add a new title
// at the playhead, or to restyle the selected title or every title on its track (all the subtitles at once).
import { useState } from "react";
import * as T from "@/lib/timeline";
import { CATEGORIES, type Category, layerLook, type TextTemplate, templatesIn } from "@/lib/textTemplates";
import { fontCss, type FontInfo } from "@/lib/fonts";
import { useInk } from "@/lib/useInk";

export type TemplateTarget = { trackTitles: number } | null;

export default function TextTemplates({ fonts, target, onPick, onClose }: {
  fonts: FontInfo[];
  /** The selected title (null: none, so a template adds a new title). */
  target: TemplateTarget;
  onPick: (tpl: TextTemplate, scope: "new" | "one" | "track") => void;
  onClose: () => void;
}) {
  const [cat, setCat] = useState<Category>(target && target.trackTitles > 1 ? "Subtitles" : "Titles");
  const [scope, setScope] = useState<"new" | "one" | "track">(target ? (target.trackTitles > 1 ? "track" : "one") : "new");
  const motionName = (tpl: TextTemplate) => {
    const m = tpl.motion, parts: string[] = [];
    if (m.fade_in) parts.push(`In: ${T.STYLE_NAMES[m.in_style ?? "fade"]}`);
    if (m.fade_out) parts.push(`Out: ${T.TITLE_OUT_STYLES[m.out_style ?? "fade"]}`);
    if (tpl.look.loop && tpl.look.loop !== "none") parts.push(`While showing: ${tpl.look.loop}`);
    if (tpl.look.highlight) parts.push("Lights up each spoken word");
    return parts.join(" · ") || "No motion";
  };
  return (
    <div role="dialog" aria-label="Text templates" data-testid="text-templates" className="fixed inset-0 z-50 flex bg-black/70 p-6"
      onKeyDown={e => { if (e.key === "Escape") onClose(); e.stopPropagation(); }} onClick={onClose}>
      <div className="flex min-h-0 w-full flex-col rounded-lg border border-line bg-bg p-4" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 className="text-base font-semibold">Text templates</h2>
          <div className="flex items-center gap-3 text-xs" role="radiogroup" aria-label="What a template changes">
            {target ? <>
              <label><input type="radio" name="tpl-scope" checked={scope === "one"} onChange={() => setScope("one")} /> Restyle the selected title (and add the template&apos;s other layers round it)</label>
              {target.trackTitles > 1 && <label><input type="radio" name="tpl-scope" checked={scope === "track"} onChange={() => setScope("track")} /> Restyle all {target.trackTitles} titles on its track (every subtitle)</label>}
              <label><input type="radio" name="tpl-scope" checked={scope === "new"} onChange={() => setScope("new")} /> Add a new title at the playhead</label>
            </> : <span className="text-mute">Click a template to add it as a new title at the playhead. Select a title (or a subtitle) first to restyle it instead.</span>}
          </div>
          <button className="rounded border border-line px-2 py-1 text-sm" onClick={onClose}>Close</button>
        </div>
        <div className="mb-3 flex gap-1" role="tablist">
          {CATEGORIES.map(c => <button key={c} role="tab" aria-selected={cat === c} onClick={() => setCat(c)}
            className={`rounded px-3 py-1 text-sm ${cat === c ? "bg-accent text-white" : "border border-line"}`}>{c}</button>)}
        </div>
        {scope !== "new" && <p className="mb-2 text-xs text-mute">The words (and when each one is spoken) stay as they are; the font, colours, effects and how the text comes in and goes out change. One undo puts it back.</p>}
        <div className="grid min-h-0 flex-1 grid-cols-2 content-start gap-3 overflow-auto lg:grid-cols-3">
          {templatesIn(cat).map(tpl => (
            <button key={tpl.key} data-testid="text-template" data-key={tpl.key} onClick={() => onPick(tpl, scope)}
              title={`${tpl.name}: ${motionName(tpl)}`}
              className="flex flex-col overflow-hidden rounded border border-line text-left hover:border-accent focus:border-accent">
              <Preview tpl={tpl} fonts={fonts} />
              <span className="flex items-baseline justify-between px-2 pt-1 text-sm font-medium">{tpl.name}
                {!!tpl.layers?.length && <span className="text-[10px] font-normal text-mute" title="These layers go on text tracks of their own, whether you add the template or restyle one title with it; restyling every subtitle on a track uses only the main one">{tpl.layers.length + 1} layers</span>}</span>
              <span className="px-2 pb-2 text-[11px] text-mute">{motionName(tpl)}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

/** The template's look on a small 16:9 picture: every layer, where it would be on the video. Small text is drawn
 * larger than on the video so the card can be read (all layers by the same amount, so they keep their proportions). */
function Preview({ tpl, fonts }: { tpl: TextTemplate; fonts: FontInfo[] }) {
  const main: T.TextSpec = { content: tpl.sample, size: 72, color: "#ffffff", position: "bottom", box: false, ...tpl.look };
  const layers: T.TextSpec[] = [main, ...(tpl.layers ?? []).map(l => ({ content: l.content, size: 48, color: "#ffffff", position: "center" as const, box: false, ...layerLook(main, l) }))];
  const biggest = Math.max(...layers.map(l => l.size));
  const zoom = biggest < 90 ? Math.min(tpl.layers?.length ? 1.5 : 2.2, 110 / biggest) : 1;
  // layers keep their distance from the main title in proportion to the enlarged text
  const mid = T.textCentre(main), at = (tx: T.TextSpec) => mid + (T.textCentre(tx) - mid) * zoom;
  const unit = (px: number) => `${(px * zoom / 1080) * 100}cqh`;
  const inkOf = useInk(fonts);   // boxes the size the export draws them
  return (
    <div className="relative w-full overflow-hidden bg-gradient-to-br from-stone-600 via-stone-800 to-neutral-950" style={{ aspectRatio: "16/9", containerType: "size" }}>
      {layers.map((tx, k) => {
        const grad = T.gradientCss(tx);
        const words = k === 0 && tx.highlight ? tx.content.split(/(\s+)/) : null;   // show the highlight on the second word
        return (
          <div key={k} className="absolute left-1/2 w-max whitespace-pre leading-tight"
            style={{ top: `${at(tx) * 100}%`, transform: `translate(${T.alignShift(tx)}, -50%) translateX(${T.textShiftX(tx) * 100}cqw)`,
              textAlign: tx.align ?? "center", fontSize: unit(tx.size), color: tx.color, fontFamily: fontCss(fonts, tx.font), fontWeight: tx.bold ? 700 : 400, fontStyle: tx.italic ? "italic" : "normal",
              letterSpacing: tx.letter_spacing ? unit(tx.letter_spacing) : undefined, textShadow: grad ? undefined : T.textShadowCss(tx, unit),
              ...(tx.line_spacing ? { lineHeight: `calc(1.15em + ${unit(tx.line_spacing)})` } : {}) }}>
            <span style={T.boxBlockCss(tx, inkOf(tx), unit)}>
              <span style={grad ? { ...grad, display: "inline-block" } : undefined}>
                {words ? words.map((w, j) => <span key={j} style={j === 2 ? { color: tx.highlight } : undefined}>{w}</span>) : tx.content}
              </span>
            </span>
          </div>
        );
      })}
    </div>
  );
}
