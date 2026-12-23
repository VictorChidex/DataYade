"use client";
// The Font Library: search Google Fonts' open-licence families, filter by the typography classes, preview your own
// words in each, compare up to four, keep favourites, and (in the editor) pick one for a title.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import {
  CATEGORIES, classGroups, faceName, languagesLine, UPLOAD_TYPES, uploadProblem, libraryQuery, licenceLine, NO_FILTERS, PAGE, SAMPLES, SORTS, stylesLine, toggleCompare,
  type LibFilters, type LibFont, type LibPage, type Taxonomy,
} from "@/lib/fontLibrary";
import { family as loadFamily, loadAll, loadRegular } from "@/lib/fontLoader";

const inp = "rounded border border-line bg-raised p-1.5 text-sm";
const chip = (on: boolean) => `rounded-full border px-2 py-0.5 text-xs ${on ? "border-accent bg-accent text-black" : "border-line text-mute hover:text-ink"}`;

/** A preview line that loads its font only once it scrolls into view. */
function Preview({ f, text, size }: { f: LibFont; text: string; size: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"wait" | "ok" | "bad">("wait");
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const io = new IntersectionObserver(es => {
      if (es.some(e => e.isIntersecting)) { io.disconnect(); loadRegular(f).then(ok => setState(ok ? "ok" : "bad")); }
    }, { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, [f]);
  return (
    <div ref={ref} data-testid="font-preview" className={`overflow-hidden text-ellipsis whitespace-nowrap leading-snug transition-opacity ${state === "wait" ? "opacity-30" : ""}`}
      style={{ fontFamily: state === "ok" ? `"${faceName(f.id)}", sans-serif` : "sans-serif", fontSize: size }} title={state === "bad" ? "Couldn't load this font" : undefined}>
      {text || f.name}
    </div>
  );
}

function Details({ id, text, onClose, onPick, onFav }: { id: string; text: string; onClose: () => void; onPick?: (f: LibFont) => void; onFav: (f: LibFont) => void }) {
  const [f, setF] = useState<LibFont | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => { setReady(false); loadFamily(id).then(x => { setF(x); if (x) loadAll(x).then(() => setReady(true)); }); }, [id]);
  // Esc closes the details first (not the picker or page around them); caught before anyone else sees the key
  const close = useRef(onClose); close.current = onClose;
  const sheet = useRef<HTMLElement>(null);
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;   // focus goes back there when the details close
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close.current(); return; }
      // Tab and Shift+Tab go round the panel's own controls, never out to the page behind it
      const panel = sheet.current;
      if (e.key !== "Tab" || !panel) return;
      const stops = [...panel.querySelectorAll<HTMLElement>("button, a[href], input, select, textarea, [tabindex]:not([tabindex='-1'])")].filter(el => !el.hasAttribute("disabled") && el.offsetParent !== null);
      if (!stops.length) return;
      const at = stops.indexOf(document.activeElement as HTMLElement);
      if (e.shiftKey ? at <= 0 : at === -1 || at === stops.length - 1) { e.preventDefault(); (e.shiftKey ? stops[stops.length - 1] : stops[0]).focus(); }
    };
    window.addEventListener("keydown", onKey, true);
    return () => { window.removeEventListener("keydown", onKey, true); if (back?.isConnected) back.focus(); };
  }, []);
  // the page behind stays put: no wheel scrolling through the dimmed backdrop
  const shade = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = shade.current, stop = (e: WheelEvent) => e.preventDefault();
    el?.addEventListener("wheel", stop, { passive: false });
    return () => el?.removeEventListener("wheel", stop);
  }, [f]);
  if (!f) return null;
  return (<>
    <div ref={shade} data-testid="details-backdrop" aria-hidden className="fixed inset-0 z-50 bg-black/60" onClick={onClose} />
    <aside ref={sheet} role="dialog" aria-modal="true" aria-label={`${f.name} details`} className="fixed inset-y-0 right-0 z-50 w-full max-w-lg overflow-y-auto overscroll-contain border-l border-line bg-panel p-5 shadow-2xl">
      <div className="flex items-start justify-between gap-2">
        <div><h2 className="text-xl font-semibold">{f.name}</h2><p className="text-xs text-mute">{f.designer || "Unknown designer"} · {stylesLine(f)}</p></div>
        <button autoFocus className="rounded border border-line px-2 py-1 text-sm" onClick={onClose} aria-label="Close details" title="Close (Esc)">✕</button>
      </div>
      <div className="mt-3 flex gap-2">
        {onPick && <button className="rounded bg-accent px-3 py-1.5 text-sm font-medium text-black" onClick={() => onPick(f)}>Use this font</button>}
        <button className="rounded border border-line px-3 py-1.5 text-sm" onClick={() => { onFav(f); setF({ ...f, favorite: !f.favorite }); }}>{f.favorite ? "★ Favourite" : "☆ Add to favourites"}</button>
      </div>
      <h3 className="mt-5 text-xs font-semibold uppercase tracking-wide text-mute">Styles</h3>
      <ul className={`mt-2 space-y-2 ${ready ? "" : "opacity-40"}`}>
        {f.styles.map(s => <li key={s.filename} className="rounded border border-line p-2">
          <div className="text-[11px] text-mute">{s.weight} {s.style}</div>
          <div className="truncate text-2xl" style={{ fontFamily: `"${faceName(f.id)}"`, fontWeight: s.weight, fontStyle: s.style }}>{text || f.name}</div>
        </li>)}
      </ul>
      <h3 className="mt-5 text-xs font-semibold uppercase tracking-wide text-mute">Licence</h3>
      <p className="mt-1 text-sm">{licenceLine(f)}</p>
      {f.license_note && <p className="mt-1 text-xs text-mute">{f.license_note}</p>}
      {f.attribution && <p className="mt-1 text-xs text-mute" data-testid="font-attribution">{f.attribution}</p>}
      <p className="mt-1 text-xs"><a className="underline" href={f.license_url} target="_blank" rel="noreferrer">Licence text</a> · <a className="underline" href={f.source_url} target="_blank" rel="noreferrer">Source</a></p>
      <h3 className="mt-5 text-xs font-semibold uppercase tracking-wide text-mute">Languages</h3>
      <p className="mt-1 text-sm">{languagesLine(f.subsets, 12) || "—"}</p>
      <h3 className="mt-5 text-xs font-semibold uppercase tracking-wide text-mute">Classes</h3>
      <p className="mt-1 flex flex-wrap gap-1">{(f.class_labels ?? []).map(c => <span key={c} className="rounded-full border border-line px-2 py-0.5 text-xs">{c}</span>)}</p>
    </aside>
  </>
  );
}

export default function FontLibrary({ onPick, current, workspace }: { onPick?: (f: LibFont) => void; current?: string; workspace?: string }) {
  const [mine, setMine] = useState<LibFont[] | null>(null);   // the workspace's uploaded fonts, when "Your fonts" is shown
  const [showMine, setShowMine] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [tax, setTax] = useState<Taxonomy | null>(null);
  const [filters, setFilters] = useState<LibFilters>(NO_FILTERS);
  const [q, setQ] = useState("");
  const [page, setPage] = useState<LibPage | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [text, setText] = useState(SAMPLES[0]);
  const [size, setSize] = useState(32);
  const [view, setView] = useState<"grid" | "list">("grid");
  const [open, setOpen] = useState<string | null>(null);
  const [compare, setCompare] = useState<string[]>([]);
  const [openGroups, setOpenGroups] = useState<string[]>([]);
  const seq = useRef(0);
  const seen = useRef(new Map<string, LibFont>());   // every family shown so far: the compare list outlives a new search

  useEffect(() => { api<Taxonomy>("/fonts/taxonomy").then(setTax).catch(e => setErr((e as Error).message)); }, []);
  useEffect(() => { const t = setTimeout(() => setFilters(f => ({ ...f, q })), 250); return () => clearTimeout(t); }, [q]);   // search as you type, not on every key

  const load = useCallback(async (offset: number) => {
    const n = ++seq.current;
    setBusy(true); setErr("");
    try {
      const r = await api<LibPage>(`/fonts/library?${libraryQuery(filters, offset)}`);
      if (n !== seq.current) return;   // a newer search finished first
      for (const f of r.fonts) seen.current.set(f.id, f);
      setPage(p => offset && p ? { ...r, fonts: [...p.fonts, ...r.fonts] } : r);
    } catch (e) { if (n === seq.current) setErr((e as Error).message); }
    finally { if (n === seq.current) setBusy(false); }
  }, [filters]);
  useEffect(() => { load(0); }, [load]);

  const loadMine = useCallback(async () => {
    if (!workspace) return;
    const r = await api<{ fonts: LibFont[] }>(`/fonts/workspaces/${workspace}/uploads`);
    for (const f of r.fonts) seen.current.set(f.id, f);
    setMine(r.fonts);
  }, [workspace]);
  useEffect(() => { loadMine().catch(() => {}); }, [loadMine]);
  const upload = async (file: File | undefined) => {
    if (!file || !workspace) return;
    const bad = uploadProblem(file.name, file.size);
    if (bad) { setErr(bad); return; }
    setUploading(true); setErr("");
    try {
      const body = new FormData(); body.append("file", file);
      const f = await api<LibFont>(`/fonts/workspaces/${workspace}/uploads`, { method: "POST", body });
      await loadMine(); setShowMine(true); setOpen(null);
      setErr(""); setNote(`Added ${f.name} (${f.styles.length} style${f.styles.length === 1 ? "" : "s"})`);
    } catch (e) { setErr((e as Error).message); }
    finally { setUploading(false); }
  };
  const remove = async (f: LibFont) => {
    if (!workspace || !confirm(`Delete ${f.name} from this workspace's fonts? Titles using it will be drawn in the default font.`)) return;
    await api(`/fonts/workspaces/${workspace}/uploads/${f.id}`, { method: "DELETE" }).catch(e => setErr((e as Error).message));
    await loadMine().catch(() => {});
  };
  const set = (p: Partial<LibFilters>) => { setShowMine(false); setFilters(f => ({ ...f, ...p })); };
  const fav = async (f: LibFont) => {
    await api(`/fonts/favorites/${f.id}`, { method: f.favorite ? "DELETE" : "PUT" }).catch(e => setErr((e as Error).message));
    setPage(p => p && { ...p, fonts: filters.favorites && f.favorite ? p.fonts.filter(x => x.id !== f.id) : p.fonts.map(x => x.id === f.id ? { ...x, favorite: !x.favorite } : x) });
  };
  const pick = onPick && ((f: LibFont) => { api(`/fonts/library/${f.id}/used`, { method: "POST" }).catch(() => {}); onPick(f); });
  const byId = seen.current;
  const selected = tax?.classes.find(c => c.key === filters.cls);

  return (
    <div className="flex min-h-0 flex-1 gap-4" data-testid="font-library">
      <nav aria-label="Font classes" className="w-56 shrink-0 space-y-3 overflow-y-auto pr-1 text-sm">
        {workspace && <div className="space-y-1 rounded border border-line p-2" data-testid="your-fonts">
          <button className={chip(showMine) + " w-full"} aria-pressed={showMine} onClick={() => setShowMine(s => !s)}>Your fonts {mine ? <span className="opacity-60">{mine.length}</span> : null}</button>
          <label className={`block w-full cursor-pointer rounded border border-line py-1 text-center text-xs hover:border-accent ${uploading ? "pointer-events-none opacity-50" : ""}`}>
            {uploading ? "Checking the font…" : "Upload a font (TTF, OTF, WOFF)"}
            <input type="file" aria-label="Upload a font" accept={UPLOAD_TYPES} className="sr-only" disabled={uploading}
              onChange={e => { const f = e.target.files?.[0]; e.target.value = ""; upload(f); }} /></label>
          <p className="text-[10px] leading-snug text-mute">Only this workspace sees it. Make sure its licence lets you use it in videos.</p>
        </div>}
        <select aria-label="Kind" className={`${inp} w-full`} value={filters.category} onChange={e => set({ category: e.target.value })}>
          {CATEGORIES.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
        </select>
        <select aria-label="Sort" className={`${inp} w-full`} value={filters.sort} onChange={e => set({ sort: e.target.value as LibFilters["sort"] })}>
          {SORTS.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
        <div className="space-y-1">
          {([["favorites", "★ My favourites"], ["commercial", "Free for commercial use"], ["variable", "Variable fonts"], ["multilingual", "Multilingual (4+ scripts)"]] as const).map(([k, l]) =>
            <label key={k} className="flex items-center gap-2"><input type="checkbox" checked={filters[k]} onChange={e => set({ [k]: e.target.checked })} />{l}</label>)}
        </div>
        <div>
          <button className={chip(!filters.cls)} onClick={() => set({ cls: "" })}>All classes</button>
          {tax && classGroups(tax).map(g => {
            const on = openGroups.includes(g.group) || g.classes.some(c => c.key === filters.cls);
            return <div key={g.group} className="mt-2">
              <button className="w-full text-left text-xs font-semibold uppercase tracking-wide text-mute hover:text-ink" aria-expanded={on}
                onClick={() => setOpenGroups(o => o.includes(g.group) ? o.filter(x => x !== g.group) : [...o, g.group])}>{on ? "▾" : "▸"} {g.group} · {g.label}</button>
              {on && <div className="mt-1 flex flex-wrap gap-1">{g.classes.map(c =>
                <button key={c.key} className={chip(filters.cls === c.key)} onClick={() => set({ cls: filters.cls === c.key ? "" : c.key })}
                  title={c.kind === "effect" ? "A look drawn as an effect; these are the fonts already drawn that way" : undefined}>
                  {c.label.replace(/ Fonts$| Typography$/, "")} <span className="opacity-60">{c.count}</span></button>)}</div>}
            </div>;
          })}
        </div>
      </nav>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-2">
          <input aria-label="Search fonts" className={`${inp} min-w-48 flex-1`} placeholder={`Search ${tax?.families.toLocaleString() ?? ""} fonts: name, designer, style, language…`} value={q} onChange={e => setQ(e.target.value)} />
          <input aria-label="Preview text" className={`${inp} w-64`} value={text} onChange={e => setText(e.target.value)} list="font-samples" />
          <datalist id="font-samples">{SAMPLES.map(s => <option key={s} value={s} />)}</datalist>
          <label className="flex items-center gap-1 text-xs text-mute">Size<input aria-label="Preview size" type="range" min={14} max={96} value={size} onChange={e => setSize(+e.target.value)} /></label>
          <div className="flex overflow-hidden rounded border border-line text-xs">
            {(["grid", "list"] as const).map(v => <button key={v} aria-pressed={view === v} className={`px-2 py-1 ${view === v ? "bg-accent text-black" : ""}`} onClick={() => setView(v)}>{v === "grid" ? "Grid" : "List"}</button>)}
          </div>
        </div>
        <p className="mt-2 text-xs text-mute" aria-live="polite">
          {showMine ? `${mine?.length ?? 0} uploaded font${mine?.length === 1 ? "" : "s"} in this workspace` : busy && !page ? "Loading…" : page ? `${page.total.toLocaleString()} font${page.total === 1 ? "" : "s"}${selected ? ` in ${selected.label}` : ""}${filters.q ? ` matching “${filters.q}”` : ""}` : ""}
          {selected?.kind === "effect" && " · this is a look DataYade draws as an effect; these fonts already have it built in"}
          {note && !err && <span className="text-ok"> · {note}</span>}
          {err && <span className="text-accent"> · {err}</span>}
        </p>

        {compare.length > 0 && <div className="mt-2 rounded-lg border border-accent/60 bg-raised p-3" data-testid="font-compare">
          <div className="mb-1 flex items-center justify-between text-xs text-mute"><span>Comparing {compare.length} of 4</span><button className="underline" onClick={() => setCompare([])}>Clear</button></div>
          {compare.map(id => { const f = byId.get(id); return f && <div key={id} className="flex items-center gap-3 border-t border-line py-1 first:border-0">
            <span className="w-36 shrink-0 truncate text-xs text-mute">{f.name}</span><div className="min-w-0 flex-1"><Preview f={f} text={text} size={size} /></div>
            {pick && <button className="text-xs underline" onClick={() => pick(f)}>Use</button>}</div>; })}
        </div>}

        <ul className={`mt-3 min-h-0 flex-1 overflow-y-auto ${view === "grid" ? "grid auto-rows-min grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-3" : "space-y-1"}`}>
          {(showMine ? mine ?? [] : page?.fonts ?? []).map(f => (
            <li key={f.id} className={`rounded-lg border bg-panel ${current === f.id ? "border-accent" : "border-line"} ${view === "grid" ? "p-3" : "flex items-center gap-3 px-3 py-2"}`}>
              <div className={view === "grid" ? "flex items-start justify-between gap-2" : "w-48 shrink-0"}>
                <button className="min-w-0 text-left" onClick={() => setOpen(f.id)}>
                  <div className="truncate text-sm font-medium">{f.name}</div>
                  <div className="truncate text-[11px] text-mute">{f.designer || "—"} · {stylesLine(f)}</div>
                </button>
                {view === "grid" && <button aria-label={f.favorite ? `Remove ${f.name} from favourites` : `Add ${f.name} to favourites`} className="text-lg leading-none text-accent" onClick={() => fav(f)}>{f.favorite ? "★" : "☆"}</button>}
              </div>
              <div className={view === "grid" ? "mt-2 min-h-12" : "min-w-0 flex-1"}><Preview f={f} text={text} size={view === "grid" ? Math.min(size, 40) : size} /></div>
              <div className={`flex items-center gap-2 text-[11px] text-mute ${view === "grid" ? "mt-2" : "shrink-0"}`}>
                <span title={licenceLine(f)} className="rounded border border-line px-1">{f.license === "Apache-2.0" ? "Apache" : f.license === "upload" ? "Yours" : f.license}</span>
                <label className="flex items-center gap-1"><input type="checkbox" checked={compare.includes(f.id)} onChange={() => setCompare(c => toggleCompare(c, f.id))} />Compare</label>
                {view === "list" && <button aria-label={f.favorite ? `Remove ${f.name} from favourites` : `Add ${f.name} to favourites`} className="text-base text-accent" onClick={() => fav(f)}>{f.favorite ? "★" : "☆"}</button>}
                {showMine && <button className="text-[11px] underline hover:text-accent" onClick={() => remove(f)}>Delete</button>}
                {pick && <button className="ml-auto rounded bg-accent px-2 py-0.5 font-medium text-black" onClick={() => pick(f)}>{current === f.id ? "In use" : "Use"}</button>}
              </div>
            </li>))}
          {showMine && !mine?.length && <li className="text-sm text-mute">No uploaded fonts yet. Upload a TTF, OTF or WOFF file: its bold and italic files join the same font.</li>}
          {!showMine && page && page.fonts.length < page.total && <li className={view === "grid" ? "col-span-full" : ""}>
            <button className="w-full rounded border border-line py-2 text-sm hover:border-accent disabled:opacity-50" disabled={busy} onClick={() => load(page.fonts.length)}>
              {busy ? "Loading…" : `Show ${Math.min(PAGE, page.total - page.fonts.length)} more`}</button></li>}
          {!showMine && page && !page.total && <li className="text-sm text-mute">No fonts match. Try fewer words or another class.</li>}
        </ul>
      </section>
      {open && <Details id={open} text={text} onClose={() => setOpen(null)} onPick={pick} onFav={fav} />}
    </div>
  );
}
