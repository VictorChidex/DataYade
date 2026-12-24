# Typography system: phase reports

The professional typography brief is built in seven phases, and each phase is tested and pushed before the next starts. Each report says what was really built and checked, and what wasn't.

| Phase | Scope | State |
|---|---|---|
| 1 | Font catalogue: index, licences, classes, search API, fonts on demand | **done (v1.197.0)** |
| 2 | Font Library screen: search, filters, live previews, compare, grid and list, favourites; picker in the editor | **done (v1.198.0)** |
| 3 | Typography controls and effects: spacing, case, gradient, stroke, glow, 3D extrusion (depth, side colour, direction), neon, chrome and other effects; custom font upload (TTF, OTF, WOFF, WOFF2) | **3a done (v1.199.0)**: 3D (shaded sides since v1.235.0), glow and neon, line spacing; **3b done (v1.200.0)**: gradients, chrome, gold (gradients run across or diagonally too since v1.219.0, and out from the middle since v1.232.0); **3c done (v1.201.0)**: your own fonts |
| 4 | Motion typography: rotation (handle, slider), rotation keyframes, entrance, exit and continuous animations | planned |
| 5 | Recommendations and pairings, 25 curated collections, presets and templates | planned |
| 6 | Integration: thumbnail maker, captions, brand kit, studio overlays | planned |
| 7 | Performance and accessibility pass across the whole library | planned |

## Phase 1: the font catalogue (v1.197.0)

### What was implemented
- **The index:** Google Fonts' open-licence families, read from their repository's metadata. That's 2,048 families with 3,796 styles, 600 of them variable fonts.
  - The licences are OFL 2,001, Apache 2.0 42 and UFL 5. All allow commercial use and embedding in videos and images.
  - Each family keeps its licence, designer, copyright line, languages, styles and their files, variable axes, the date it was added, and its source address.
- **Classes:** the brief's taxonomy as 159 classes in groups A–K. The brief numbers 161, but "Old English" and "Marker Fonts" appear twice.
  - 140 are typeface classes. Every one has fonts, and every family is in at least one class.
  - 19 are effects: holographic, animated, 3D, extruded, shadow, outline, inline, double-line, cut-out, layered, textured, glitch, neon, chrome, metallic, engraved, embossed, letterpress and watercolor. These are drawing treatments, not fonts. The few real fonts drawn that way (Bungee Shade, Rock 3D, Tilt Neon) are listed in them, and phase 3 adds the effects themselves.
- **How fonts are sorted:** by Google's own style tags and scores, its categories, language coverage and variable axes, plus whole words in names ("Condensed", "Stencil").
  - "Chalk" and "Tagging" have no Google tag, so they list named families.
  - Google's tags are noisy, so thresholds were set by reading the results. For example, Google gives the elegant script Tillana a Halloween score of 75, so "Horror" only takes scores of 95 and up.
- **Fonts on demand:** a family's file is downloaded the first time a preview or export needs it, checked, and kept.
  - The check covers the font header, that every table sits inside the file, and that the required tables are there. HTML pages, truncated files and junk are refused.
  - Only the approved source address can be downloaded from.
- **Search and the rest of the API:**
  - search, where every word must match the name, designer, a class, a style tag or a language;
  - filters for class, category, commercial use, variable, multilingual, script, downloaded and favourites;
  - sorting by popular, recently used, A–Z and newest, with paging;
  - favourites (up to 500), "used" counts per person, the class list with counts, and one family's licence details;
  - a font file route for previews. It serves only open-licence library files, never fonts installed on the computer.
- **Titles and exports:** a title can name a library family (`gf-…`). The export takes the nearest style (slant first, then the weight closest to bold or regular), downloads it if needed, and draws it. Files whose names FFmpeg can't take, such as Google's `Name[wdth,wght].ttf`, are copied under a safe name.
- **Web security policy:** fonts may now load from the API's address.

### Files
- `apps/api/app/fonttaxonomy.py`: the 159 classes and the rules that sort fonts into them.
- `apps/api/app/fontlib.py`: metadata reader, index download (`python -m app.fontlib sync`), offline re-sort (`reclassify`), file check, download on demand.
- `apps/api/app/routers/fontlib.py`: the API.
- `apps/api/app/models.py` and `migrations/versions/0043_font_library.py`: `font_families`, `font_favorites`, `font_uses`.
- `apps/api/app/fonts.py`: library families in exports (`library_path`, `pick_style`).
- `apps/api/app/timeline.py`: titles accept library ids.
- `apps/web/next.config.mjs`: `font-src` allows the API.
- Tests: `apps/api/tests/test_fontlib.py`, `apps/api/tests/test_fonts.py`.

### Architecture
- The index lives in the database (one row per family, with JSON for styles, tags and classes, and text columns for filtering). The metadata files are cached in `data/fonts/google/<licence>/<family>/`, and downloaded font files sit beside them. `data/` is not in git.
- Search runs in SQL on the filters, then sorts in Python, because "popular" and "recently used" depend on per-person data.
- Font files are served with a year-long immutable cache header, so the browser downloads each file once.
- No new packages were added. Downloads use the standard library, from fixed https addresses only, with a generic user agent that carries no personal details.

### Tests
- **Automated:**
  - `test_fontlib.py` (9 tests): metadata reading, including escaped quotes and a broken file refused; the class rules; the file check refusing 5 kinds of bad file and any other address; search and every filter and sort; favourites and recently used; download on first use, kept with no second download; bad file names refused, and a bad download neither kept nor served; offline re-sort; search over 1,504 families (the slowest query 326 ms on this laptop).
  - `test_fonts.py` (2 new tests): the nearest style picked, and a real export drawn in a library font under a bracketed variable-font name, matching the font it really is.
- **On the real index (2,048 families):**
  - Searches took 50–90 ms with a filter and about 430 ms for an unfiltered page.
  - Eight families were downloaded on first use and drawn in the browser in 54–232 ms (`docs/guide/12-font-library-samples.jpg`).
  - A real 1080p export of a title in Creepster (`docs/guide/13-library-font-export.jpg`).

### Outstanding issues
- The editor's font picker still lists only the 27 system fonts. Library fonts reach titles through the API only, until phase 2.
- Variable fonts export at their default weight. Bold on a variable-only family doesn't get heavier; true instancing would need fontTools, which isn't approved.
- Classes follow Google's tags, which are imperfect. A designer would move some fonts.
- An unfiltered listing takes about 430 ms (sorting in Python). It's fine for the screen; a SQL ordering could speed it up.
- Search is word matching, not ranked by relevance.
- Only Google Fonts so far. The brief's 10,000+ target would need more sources, and each new source needs approval.

### Next phase
Phase 2, the Font Library screen:
- a searchable grid and list with live previews in each font (loaded only as they scroll into view);
- filters by class group and the other filters above, favourites, and side-by-side comparison;
- each font's licence panel;
- the editor's font picker switched to the library, with recently used and favourites at the top.

## Phase 2: the Font Library screen and the editor's picker (v1.198.0)

### What was implemented
- **The Font Library screen** at `/fonts`, linked from the dashboard:
  - **Search** as you type (debounced; every word must match the name, designer, class, style tag or language). Out-of-order answers are ignored, so a slow search can't replace a newer one.
  - **Classes** in their groups A–K with counts, plus kind, commercial use, variable, multilingual and favourites filters. Choosing an effect class says it's a look DataYade will draw, and lists the fonts already drawn that way.
  - **Sorting** by most used, recently used by you, A–Z and newest.
  - **Previews** in your own words at your size, as a grid or list, 48 at a time. Each preview downloads its font only when it scrolls into view, and each file is loaded once per page.
  - **Compare** up to four fonts in your text. The list keeps fonts from earlier searches.
  - **Details** for each font: every style drawn from its own file, the licence and what it allows, the copyright line, licence and source links, languages and classes.
  - **Favourites** (★).
- **The editor:**
  - The title's font menu shows its library font by name and has "Browse the font library…" (also a link under the menu). This opens the same screen as a picker with a Use button; the font in use is outlined.
  - Picking a font records it as used, which feeds "most used" and "recently used".
  - Titles in library fonts are drawn in the preview from the real files, every style, so bold and italic match the export.
  - Notes say when a font has no real bold or italic, or is a variable font, which exports at its regular weight.

### Files
- `apps/web/lib/fontLibrary.ts` (+ tests): API shapes, the query, names, class groups, licence, style and language lines, compare, style notes.
- `apps/web/lib/fontLoader.ts`: loads font files into the page with the FontFace API, once each.
- `apps/web/components/FontLibrary.tsx`: the screen, used both as a page and as the editor's picker.
- `apps/web/app/fonts/page.tsx`, `apps/web/app/dashboard/page.tsx` (link), `apps/web/app/editor/[ws]/[id]/page.tsx` (menu, picker, preview loading).
- `apps/web/lib/fonts.ts`: library keys draw as `"dy-gf-…"`.

### Architecture
- Library families are added to the page under prefixed names (`dy-gf-lobster`), so a font installed on the viewer's computer with the same name is never used instead. The preview always matches the file the export uses.
- One component serves both the page and the picker; the picker passes `onPick` and the current font.
- No new packages.

### Tests
- **Automated:** 285 web tests (7 new for the library helpers and library CSS names); type check clean.
- **In the browser:**
  - the screen lists 2,048 fonts with previews, and the Horror filter shows 11, each drawn in itself;
  - compare and Butcherman's details (licence, copyright, classes) work;
  - in the editor, "elegant script" found 38 fonts; Tangerine was picked, made bold and exported, and the exported frame matches the preview.

  Screenshots: `docs/guide/14`–`19`.

### Outstanding issues
- The details panel has no dimmed background.
- The first preview of each font needs internet access, through the API.
- Thumbnails, captions and studio overlays still use the system fonts (phase 6).

### Next phase
Phase 3, typography controls and effects:
- letter and line spacing, case, gradient fill, stroke, glow;
- 3D extrusion with depth, side colour and direction;
- neon, chrome and other effects drawn in both the preview and the export;
- uploading your own fonts (TTF, OTF, WOFF, WOFF2), checked before use.

## Phase 3a: 3D extrusion, glow and neon, line spacing (v1.199.0)

### What was implemented
- **3D extrusion:**
  - Settings: depth 0–60 (px on a 1080-high frame), side colour, and direction (down-right, down-left, up-right, up-left, down, up).
  - The export draws up to 16 copies of the title in the side colour, stepped evenly to the full depth, farthest first, then the letters on top. An outline carries through the sides, and a background box goes under everything.
- **Glow and neon:**
  - Settings: radius 0–60 and colour.
  - The export draws the letters in the glow colour on a clear layer *of that colour*, so only the transparency is blurred and the glow fades out instead of darkening. The blur size is half the radius, the layer is made a little stronger, and it's laid under the letters only for the title's time.
  - Neon is a ready-made look: pale letters with a strong glow.
- **Line spacing** for multi-line titles: −60 to 200.
- **Looks** in the title panel: Neon, Neon pink, 3D, Retro 3D, No effects. Only the effect settings change.
- **Preview:** the same 3D offsets and glow radius as CSS text shadows, with the nearest side on top and the glow under everything. "Apply this look to all titles" carries the effects.

### Files
- `apps/api/app/timeline.py`: the new title settings, the directions, and `TextSpec.extrusion()`.
- `apps/api/app/renderer.py`: the box, glow, sides and letters as layers.
- `apps/api/tests/test_text_effects.py`.
- `apps/web/lib/timeline.ts`: `extrusion()`, `TEXT_LOOKS`, `textShadowCss` and apply-to-all; tests in `lib/timeline.test.ts`.
- `apps/web/app/editor/[ws]/[id]/page.tsx`: the Effects section of the title panel.

### Tests
- **On real exports:**
  - 3D sides: red sides appear, the letters stay on top, and the sides' centre lies down-right or up-left of the letters as set.
  - Glow: cyan halo pixels outnumber the letters, a bigger radius glows wider (3,789 against 1,547 pixels), and nothing shows before the title starts.
  - Line spacing: 120 at 1080 moves the second line by 40 px at 360.
- **Web:** 286 tests.
- **In the browser:** Retro 3D on Impact and Neon pink were exported, and the frames match the preview (`docs/guide/20`–`23`).

### Outstanding issues
- Solid 3D sides only (no shading); glow in one colour.
- The preview glow is CSS shadows, close to but not exactly the export's blur.
- Highlighted spoken-word captions glow since v1.241.0 (outer glow colour included), have 3D sides since v1.242.0 (shading included) and line spacing since v1.243.0. A box turns line spacing off in the export (glow and 3D stay since v1.247.0).
- Still to come in 3b: letter spacing, gradient fill, chrome and metallic, other effect classes, and uploading your own fonts.

### Next phase
Phase 3b: letter spacing, gradient fills, chrome and metallic looks, and uploading your own fonts (TTF, OTF, WOFF, WOFF2), checked before use. Rotation and rotation keyframes come with phase 4.

## Phase 3b: gradient fills, chrome and gold (v1.200.0)

### What was implemented
- **The `gradient` setting:** 2–4 colours, top to bottom.
- **In the export:**
  - The FFmpeg `gradients` source runs from the top to the bottom of the title's lines.
  - It is cut to the letters with `alphamerge`, using a white-on-black drawtext mask of the same text, font, size and spacing.
  - It is laid over the letters only for the title's time.
  - The letters underneath are drawn invisibly, so their outline, shadow and box still show without a plain-colour edge.
- **In the preview:** a copy of the title with the gradient clipped to its letters (`background-clip: text`), above the shadowed letters.
- **Looks:**
  - Chrome: white, grey, white, dark grey, with a dark outline.
  - Gold: pale, amber, pale, brown, with a dark brown outline.
  - Sunset: yellow, coral, violet.
  - "No effects" now removes the gradient too.

### Files
- `apps/api/app/timeline.py` and `apps/api/app/renderer.py`
- `apps/api/tests/test_text_effects.py`
- `apps/web/lib/timeline.ts` (`gradientCss`, `TEXT_LOOKS`) and `lib/timeline.test.ts`
- The editor's Effects section

### Tests
- **On a real export:** red is above blue, with no white letters left showing.
- **Validation:** 1 colour, 5 colours and colour names are refused.
- **Web:** 286 tests.
- **In the browser:** Gold was exported, and the frame matches the preview (`docs/guide/24`–`25`).

### Outstanding issues
- Top-to-bottom only.
- The gradient spans the lines' box, not each letter's exact height.
- Not drawn on highlighted spoken-word captions.

### Next phase
Phase 3c covers:
- uploading your own fonts (TTF, OTF, WOFF, WOFF2), checked before use and kept per workspace;
- letter spacing, which needs drawing each character on its own, since FFmpeg's drawtext has no tracking setting.

## Phase 3c: uploading your own fonts (v1.201.0)

### What was implemented
- **Upload:** a workspace uploads TTF, OTF or WOFF files. Each file is checked before it's kept:
  - WOFF is unpacked with zlib, with every table's size checked so a small file can't unpack to a huge one.
  - The result must pass `fontlib.validate` (header, table directory inside the file, cmap/name/outline tables) and be a single font.
  - The OS/2 embedding setting must not be "restricted licence".
- **Families:** the family name (name IDs 16/1), weight (OS/2 usWeightClass) and italic (fsSelection, or head macStyle) come from the font itself. Styles of one family share an id and appear as one font with bold and italic.
- **Privacy:**
  - Uploads are kept per workspace and listed only there.
  - The font library and every family endpoint hide other workspaces' uploads.
  - Exports and stills draw an uploaded font only for its own workspace.
  - Deleting a workspace removes its fonts.
- **Editor and Font library screen:** "Your fonts", an upload control (a real file input, so keyboards and screen readers reach it), Delete, and a licence reminder.

### Files
- `apps/api/app/fontupload.py` (new)
- `app/routers/fontlib.py` (upload, list and delete, plus the privacy checks)
- `app/fonts.py` (`WORKSPACE` context, `up-` paths), `app/jobs.py`, `app/routers/render.py`, `app/timeline.py`, `app/privacy.py`
- `tests/test_font_upload.py`
- `apps/web/lib/fontLibrary.ts` (`isUpload`, `uploadProblem`, licence line), `components/FontLibrary.tsx`, the editor, the dashboard link, `app/fonts/page.tsx`

### Tests
- **API:** 5 tests on real font files, covering the WOFF round trip, refusals, privacy, an export and deletion.
- **Web:** checks run before upload.
- **In the browser:** Special Elite was uploaded as WOFF, previewed, used on a title and exported, and the frame shows the uploaded face (`docs/guide/26`–`27`).

### Outstanding issues
- WOFF2 needs the `brotli` package, which hasn't been approved or installed.
- Font collections aren't accepted.
- Uploaded fonts aren't classified into the classes.
- The licence is the uploader's responsibility beyond the embedding setting.
- Letter spacing is still to do (drawtext has no tracking).

### Next phase
Phase 4: motion typography. Rotation (a drag handle and an angle), rotation keyframes, and title animations: typewriter, fade or slide by word, pop.

## Phase 4b: Canva-style animation and turning titles (v1.204.0)
- **Research:** Canva's transitions and text animations, compared with DataYade, are in `docs/CANVA_COMPARISON.md`. This phase builds the gaps that fit a video timeline.
- **Titles come in with:** Line by line, Stomp, Bounce, Tumble, Neon flicker, and line, circle or colour wipes. They go out with Tumble, Neon flicker or the wipes.
- **While showing:** Breathe, Sway, Float.
- **Turning:**
  - an angle (slider, number, or the round handle on the preview, with Shift for 15° steps);
  - angle keyframes with ease, up to ±3600° for spins, shown as ◆ on the timeline.
  - The title turns about its own centre and keeps its place.
- **Checked:** export tests measuring every style; web tests on the preview's curves; and a browser comparison of preview and export (`docs/guide/32`–`33`).
- **Not yet:** turning spoken-word captions. Per-word motion came later: Ascend ("rise", v1.206.0) and Burst (v1.238.0).

## Phase 4a: transitions and title animations (v1.202.0)

### What was implemented
- **Clip settings:** `in_style` and `out_style` on every clip, timed by its `fade_in` / `fade_out`.
- **Video:** fade, slide (left, right, up, down), zoom.
- **Titles:**
  - Comes in: fade, slide (4 directions), pop, typewriter, word by word.
  - Goes out: fade, slide, zoom.
- **The curves** (used by both the export and the preview):
  - slide in: (1 − u)³ of the frame still to go; slide out: u³ gone;
  - pop: 0.6 + 0.4 × ease-out-back, opacity reaching full in the first 30%;
  - zoom out: 1 + 0.3 u², fading;
  - typing: piece *j* of *n* appears at duration × *j* / *n*, in reading order.
- **How titles are drawn:** a moving title is drawn whole (box, glow, 3D, gradient) on its own clear layer and animated as one.
  - Typing uses a per-line reveal mask.
  - Letter widths come from the font (cmap formats 4 and 12, hmtx), so reveals land on letter edges.

### Files
- `apps/api/app/timeline.py`
- `app/renderer.py` (`_slide_exprs`, `_zoom_expr`, `_title_motion`, `reveal_steps`, `_reveal`, `advances`)
- `tests/test_transitions.py`
- `apps/web/lib/timeline.ts` (`clipMotion`, `typedChars`, style lists) and its tests
- The editor (preview, clip panel, the title's Animation section)

### Tests
- **Exports:** 7 tests that measure positions, sizes and the letters typed.
- **Web:** 1 test of the same numbers.
- **In the browser:** the typewriter preview and export match (`docs/guide/28`–`29`), and all 12 in-styles match too (`docs/guide/30`).

### Outstanding issues
- Spoken-word captions don't animate.
- Typewriter reveals ignore kerning.
- Rotation (a drag handle and keyframes), bounce and per-letter effects come next.

### Next phase
Phase 4b (above) built rotating titles and bounce.

## Phase 4c: titles rise in word by word (v1.206.0)
- "Rise word by word" (Canva's Ascend) comes in one word at a time: each fades in while coming up 0.6 of the font size, easing out. Each word takes 40% of the time, and the last one lands at the end.
- The export cuts the title into word tiles (`rise_tiles`) and moves each one. The preview moves each word as an inline block (`riseWords`).

- Blur (v1.207.0): titles come into focus and go out of focus. The blur's sigma is 0.25 of the font size and eases to sharp; it is CSS blur() in the preview and a gblur changed once a frame in the export.

- Letter by letter (v1.208.0): letters fade in or out one after another (a geq mask per line in the export, per-character opacity in the preview).
- Dragging (v1.208.0): any title can be dragged from 3% to 97% of the height; its position (top/middle/bottom) changes when the nudge would pass ±50%.

### Next phase
- spoken-word captions with animations.

## Phase 5: letter spacing, alignment, boxes and templates (v1.212.0)
- Letter spacing is in thousandths of an em, as in CSS (0 to 100). The export reads each letter's advance from the font's cmap and hmtx tables (`advances()`). It draws one drawtext per letter on a shared baseline (`y_align=baseline`), because FFmpeg's drawtext has no letter spacing.
- Line up left, centre or right moves the whole block, and `text_align` lines up the lines within it. The preview uses CSS `text-align` and a matching translate.
- A box has its own colour, solidness and padding, and is drawn by one `drawbox` round a spaced block. Highlighted captions take the box and spacing through ASS `BackColour` and `Spacing`.
- The template gallery uses only fonts that are installed, and checks that in a test. Its palette is ivory #f5f0e6, gold #c9a96e and navy #0f1b2d.
