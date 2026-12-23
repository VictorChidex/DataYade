"use client";
import { useEffect, useRef, useState } from "react";
import * as T from "@/lib/timeline";
import { fontCss, type FontInfo } from "@/lib/fonts";

/** How tall a boxed title's letters really are (measured on a canvas in its font), so its box can be drawn the size the
 * export draws it. Cached per font and words; measured again once web fonts finish loading. null for titles without a box. */
export function useInk(fonts: FontInfo[]): (tx: T.TextSpec) => T.Ink | null {
  const cache = useRef(new Map<string, T.Ink>()), canvas = useRef<HTMLCanvasElement | null>(null);
  const [, setLoaded] = useState(0);
  useEffect(() => {
    const done = () => { cache.current.clear(); setLoaded(x => x + 1); };
    document.fonts?.addEventListener("loadingdone", done);
    return () => document.fonts?.removeEventListener("loadingdone", done);
  }, []);
  return (tx: T.TextSpec) => {
    if (!tx.box || typeof document === "undefined") return null;
    const font = `${tx.italic ? "italic " : ""}${tx.bold ? 700 : 400} 100px ${fontCss(fonts, tx.font)}`, key = `${font}|${tx.content}`;
    let ink = cache.current.get(key);
    if (!ink) {
      const ctx = (canvas.current ??= document.createElement("canvas")).getContext("2d");
      if (!ctx) return null;
      ctx.font = font; ink = T.measureInk(ctx, tx.content); cache.current.set(key, ink);
    }
    return ink;
  };
}
