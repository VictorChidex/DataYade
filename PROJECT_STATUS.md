# Project Status (single source of truth)

Updated: 2026-12-23 (v1.212.0: text templates)

## What actually works (tested)
- **API** (`apps/api`, FastAPI + SQLAlchemy + SQLite): register/login (Argon2id + JWT), personal workspace auto-creation, team workspace creation, RBAC (owner/admin/editor/viewer), projects CRUD with optimistic-concurrency revisions, media upload (magic-byte type check, streamed size cap, per-plan storage quota, SHA-256 dedupe), asset download/delete, usage endpoint, config-driven plan tiers seeded in DB, audit log + usage ledger tables.
- **Tests:** 5 pytest API tests pass (auth, tenant isolation, concurrency 409, upload rules/dedupe, quota + viewer role).
- **Web** (`apps/web`, Next.js 16 + Tailwind 4): login/register, dashboard with workspace switcher, storage meter, project create/list, media upload/list. `tsc` and `next build` pass. Register → dashboard → create project verified manually in a browser against the live API. File upload through the browser UI was NOT exercised manually (covered by API tests only).

## Phase 2 (video engine) — backend done, no editor UI yet
- FFmpeg 9.1 (gyan.dev *full* build, installed via winget) auto-discovered (`DY_FFMPEG_DIR` override).
- ffprobe metadata (duration, size, fps, audio) stored on every upload and render.
- Versioned timeline JSON schema (`app/timeline.py`): video/image/audio tracks, clips with start/in-point/duration/speed/volume/mute; validated on project save.
- Pure `timeline -> ffmpeg` command builder (`app/renderer.py`): layered overlay compositing, trims, speed (video+audio), gaps, audio mixing with limiter, letterboxing; presets 1080p, 720p, 9:16, 1:1, 4:5.
- Render jobs: background worker, progress from FFmpeg, cancel, idempotency key, restart recovery, plan limits (monthly exports, max resolution), output saved to the media library as a `render` asset. Failed/cancelled jobs record no export usage.
- Hardware encoding: verified-by-test-encode selection (NVENC / QSV / VideoToolbox, else libx264). This machine uses **h264_qsv**.
- Tests: 12 pytest pass, including real renders with pixel checks (red@1s, black gap@2.5s, blue@4s), speed, 9:16 output size, cancel, bad input, hardware path.
- Not yet: transitions, effects, keyframes, text, reverse/freeze, waveform, proxies, browser playback/timeline UI, chunked uploads, temp-file cleanup policy.
- Dev DB was deleted once to apply the new schema (only held my smoke-test account); a real migration tool (Alembic) is still pending.

## Editor UI v0 (`/editor/[ws]/[id]`) — verified in a real browser
- Media bin (upload, add-at-playhead), multitrack timeline (ruler, zoom, scrub, add video/audio tracks), drag-move with snapping and cross-track moves, left/right trim handles, split (S), duplicate, delete, speed/volume/mute inspector, canvas aspect (16:9, 9:16, 1:1, 4:5, 720p), undo/redo (100 steps), save with revision-conflict detection, Ctrl shortcuts.
- Preview player streams via short-lived media-scope tokens (Range supported); topmost video/image clip + topmost audio-track clip, source time verified frame-accurate against a burned-in timecode.
- Export button -> render job with live progress, cancel, download link; result lands in the media bin.
- Browser run: added 2 clips, split, dragged, exported; saved doc and the 11.13 s render (1920 wide, audio) matched the timeline.
- Tests: 12 `node --test` unit tests for the edit logic; 13 API tests (incl. media-token scope + Range). `tsc` and `next build` clean.
- **Limits:** preview is not a mixed/composited preview (export is authoritative); no chroma-key/masks/LUTs, no easing curves, multi-select, or per-track lock/hide; no autosave; no mobile layout; keyboard/pointer paths only manually tried (drag, split, export); undo/redo, trim and speed edits are unit-tested but not hand-tried in the browser.

## Phase 2c — thumbnails, waveforms, text clips (verified in browser + tests)
- **Thumbnails:** `GET /assets/{id}/thumb` (cached JPEG, media-token auth); shown in the bin and as clip backgrounds.
- **Waveforms:** `GET /assets/{id}/waveform` (50 peaks/s decoded by FFmpeg, cached); drawn on audio/video clips, reflecting trim, speed and volume. Cache files deleted with the asset.
- **Text clips:** new `text` track kind (content, size, hex colour, top/centre/bottom, optional box). Editor: "+ Text", inspector editing, live preview overlay. Export burns text in with FFmpeg `drawtext`; text goes via a temp file and colour is strictly validated, so user input never reaches the filtergraph unescaped.
- Needs a system font (Arial/Segoe/DejaVu auto-detected; `DY_FONT_FILE` overrides); render returns 503 with a clear message if none.
- Verified: exported frame at 2 s showed the title matching the preview; pytest checks red-text pixels appear only during the clip's time range and that special characters (`% ' : [ ] , ;`) render safely.
- Tests now: 16 API, 13 editor-logic. `tsc` and `next build` clean.
- Limits: one font, no per-title fonts/animation/fades, preview font is browser Arial vs export font (size/position match, glyph shapes may differ slightly), waveform is drawn at fixed vertical scale, no multi-line alignment options.

## Phase 2d — fades, crossfade, ripple, track lock/hide, autosave, proxies
- **Fades:** per-clip `fade_in` / `fade_out` (video via alpha, audio via afade); overlapping clips + fade-in = **crossfade**. Rule (preview and export agree): on one track the later-starting clip draws on top. Editor: sliders + "Crossfade with previous" (overlaps 1 s and fades in; timeline gets shorter by that overlap).
- **Ripple delete** (button / Shift+Delete), **track lock** (rejects every edit) and **hide** (excluded from preview, duration and export), both persisted in the project.
- **Autosave** 2 s after the last edit + browser warning when leaving with unsaved changes.
- **Preview proxies:** videos taller than 720 p get a 540 p short-GOP proxy in the background; the editor streams it when ready, export always uses originals.
- **Bugs found and fixed while building this** (all now covered by tests): (1) re-exporting an unchanged project crashed on the library's unique-hash rule and left the job stuck at "running" — now reuses the identical asset and the worker always records a final status; (2) overlapping clips stacked by array order, which drag edits scramble — now by start time; (3) SQLite write contention between request threads and workers — WAL mode, longer lock timeout, sparse progress writes, no DB session held during encodes; (4) tests were writing into the real `data/` cache — now isolated via `tests/conftest.py`.
- Verified in browser: lock rejected a Delete; crossfade + export produced a 7.0 s file whose mid-transition frame is a true blend; proxy for the 1080 p upload became ready; autosave saved without clicking.
- Tests: 22 API (run twice, stable ~25 s), 19 editor-logic; `tsc`/`next build` clean.
- Limits: crossfade audio is not a matched pair (new clip fades in over the previous clip's audio, which simply ends); preview shows a fading clip over black, not over the clip beneath; no transition types other than fade; no effects/keyframes yet; hidden/locked are per-project (not per-user).

## Smooth audio joins (v1.21.0)
- **What it does:** wherever two audio clips on one track touch and the sound does not simply carry on (different file, speed, or a jump in the source: every cut made by silence removal, filler-word removal, transcript editing or splitting-and-moving), export adds a 12 ms fade-out and fade-in either side. This removes the click a waveform jump makes. Joins that continue the same source are untouched, so no audible dip on ordinary splits; gaps already have silence; your own fades are respected; the start and end of the timeline are not faded.
- **Honest naming:** this is a short de-click fade, not a long crossfade (a true crossfade needs overlapping clips and shortens the timeline). No setting and no UI change.
- **Verified:** 3 new tests measured on rendered audio (the level dips to under 15% at a cut, recovers to full within 30 ms, no dip when the source continues, explicit fades kept, edge cases for speed/gaps/lone clips); full API suite run.
- **Not built:** adjustable fade length; crossfade of overlapping clips.

## Titles anywhere: sideways placement, fitted box (v1.209.0)
- **Model:** `TextSpec.offset_x` (−0.5..0.5 of the width).
- **Export:** a still title's drawtext x moves by it. A moving or turned title is drawn in the middle of its own layer (where its reveals and masks expect it), and the layer is laid over that far across.
- **Editor:**
  - `dragTitle` handles both directions (with Shift to keep to one), `textShiftX`, `sideLabel`, and a "Sideways" slider.
  - The title element is now as wide as its text (`w-max`, centred with translate), so the dashed outline fits.
  - The preview box sets its width from 46vh x the aspect ratio, so it is always the picture's shape.
- **Checked:**
  - `test_canva_motion.py::test_titles_move_sideways` checks still, moving and turned titles at 75%, 25% and 80% across.
  - A web test for `dragTitle`.
  - In the browser, "Fade in" in "Transition test" was dragged to the top left and turned 30°; the export put its centre where the settings say.

## Second test pass (v1.277.1)
This pass covers what the first one didn't. It ran against scratch APIs with their own data, and a separate test website on port 3011, so the real install kept running.
- **Desktop app:**
  - 10 Rust tests passed, and the debug build compiles.
  - Run for real with `DATAYADE_SELFTEST=1`: it opened, reused the running DataYade, and its self-test wrote "notify ok". Closing it left DataYade running.
- **Second API pass, 79 checks; 77 passed, and the other 2 are webinar chat, which is open only while live and was then checked live below:**
  - weak password refused; change password (the old one stops working); forgot and reset by emailed link (single use);
  - profile; email change confirmed from the new address;
  - 2FA setup (QR), wrong code refused, enabled with 10 recovery codes, sign-in with a code and with a recovery code (single use), a spent code not replayable;
  - a team with editor and viewer invited by email and accepted. The viewer can't create, rename or upload, the editor can't invite, and an outsider sees nothing. Review requested and approved; a role changed; a member removed loses access;
  - notifications; activity log;
  - webinar: event page, registration with confirmation email, question, poll and vote, poll CSV, cancel;
  - studio waiting room: the guest waits, the host admits, and the guest gets a room pass;
  - templates, bookends, usage history, QR, AI pictures status;
  - admin: needs password + 2FA again; Internal plan set (no quotas); cost and guard pages; the emergency stop refuses exports, then resumes;
  - team deletion (typed name + code) and account deletion, after which sign-in is refused.
- **In the browser (test website):**
  - forgot and reset password pages; sign-in;
  - the admin page, and its plan switch through the confirm box and the password box;
  - webinar: scheduled from the dashboard, attendee registered on the event page, doors opened, the attendee watched the host live, chat both ways, a reaction, a question, and a poll opened from the studio and voted on (the host saw 1 vote);
  - local recording: 17.9 s uploaded while recording, saved to the library, "Edit together" opened a project;
  - waiting room: on from the studio, an invite link with QR, the guest waited, the host let them in;
  - 2FA turned on from the account page, then signed in again through the code screen with a recovery code;
  - privacy page; an unknown event (404 page); a bad guest link ("invalid, expired or full").
- **Found and fixed:** two-step sign-in refused for hours after a password change (CHANGELOG 1.277.1).
- **Needs your go-ahead (asked, not answered):**
  - a real email through Gmail;
  - `npm audit`;
  - installing DeepFilterNet for noise clean-up;
  - a guest on your phone over Wi-Fi;
  - a short test stream to YouTube or Twitch.

## Production test run (v1.277.0)
A full test on this PC on 30 Dec 2026. It ran on a scratch copy, with its own empty database and folders, so no real data was touched. It used the production web build, a real browser, and Docker for the studio.
- **Automated:**
  - API 529 passed, then the full suite again with the fixes.
  - Web logic 382 passed. The type check is clean and the production build compiles.
  - `scripts/prod-check.py` against an API in production mode: 37 of 37 passed. That covers sign-up, isolation between accounts, forged tokens, rate limits, refresh rotation and theft detection, and a load of 20 clients (p95 483 ms) with 4 exports at once.
- **End to end against the scratch API, 62 checks:**
  - sign-up by emailed link; upload (simple and resumable); a non-media file refused; thumbnails, waveforms and range streaming;
  - AI voice (Kokoro), with its speech transcribed back by Whisper; SRT/VTT captions; filler words and highlights;
  - a timeline with video, picture, title (typewriter) and voice-over, exported as MP4 1280×720 h264/aac, vertical 1080×1920, MP3 with podcast loudness, and WAV, each checked with ffprobe;
  - a project thumbnail, duplicate, trash and restore;
  - a team, an invitation, members; a studio with a host token, a guest link, a scene, a brand kit, a stream destination and a webinar;
  - notifications, activity, 2FA status, data export; the admin area refused to a non-admin.
- **In the browser:**
  - sign-up; the dashboard and its meters; the editor (preview plays, a title added, autosaved, undone); account; the font library.
  - The studio with Docker: joined with the test pattern; recorded 45 s (1280×720 with sound) to the library while live; the local receiver got H.264 and AAC; the broadcast stopped with its minutes counted.
  - A guest joined from a second tab; host and guest saw each other, and chat reached the guest.
- **Production settings:** it refuses the built-in secret key; API docs are hidden; HSTS is sent; the cookie is Secure and HttpOnly; CORS refuses other sites; 5 bad logins lock the address; no secrets in git; security headers and CSP are on the site.
- **Backups:** a backup and restore of the scratch data matched byte for byte. The real newest backup passed its zip test and a database integrity check.
- **Found and fixed:** the empty font library on a new install; exact font names buried in the results; signed out by a brief API outage (see CHANGELOG 1.277.0). Also the check script's out-of-date refresh test.
- **Not covered:**
  - noise clean-up (its tool isn't installed);
  - a guest on another device;
  - real YouTube/Twitch;
  - a real email delivery (the scratch copy wrote emails to disk);
  - the desktop app;
  - `npm audit` (it sends the package list to npm, so it was not run without asking).

## Internal plan with no quotas (v1.276.0)
- **Why:** the admin's own workspace shouldn't hit customer quotas. It also shouldn't skip them automatically just for being an admin, and it should never escape the platform-wide safety limits.
- **How:**
  - `plans.py` seeds an `internal` plan; quota limits are `UNLIMITED` (10,000,000, the existing largest allowed limit), and export height, length and upload size use the Enterprise ceilings.
  - It's seeded on API start like the other plans, and it's assigned through the existing admin plan picker, which writes the audit log.
  - The spending guard never looked at plans, so it applies unchanged.
  - Web `usageMeters`/`liveLeftText` treat a limit ≥ `UNLIMITED` as "no limit" with an empty bar.
- **Checked:**
  - New API test: the plan is listed and can be assigned; usage reports unlimited; with the emergency stop on, an Internal workspace's export is refused (503), and it's accepted again once resumed.
  - test_admin and test_guard: 10 passed. Web tests: 378 passed. tsc is clean.
  - The browser check is waiting for the running local copy to restart, because plans are seeded at API start.

## A daily backup on start (v1.275.1)
- **How:**
  - `backup.py auto` backs up when the newest `dataYade-YYYYMMDD-HHMMSS.zip` is at least 24 h old, judged by the time in its name.
  - It needs free space of at least twice the data's size.
  - `prune` then deletes all but the newest 5. It only ever touches files matching that exact name pattern.
  - `local.ps1` runs it before starting the servers.
- **Checked:**
  - On a scratch data folder:
    - the first run made a backup and a run 2 h later skipped;
    - with seven older dated backups plus two unrelated zips, keep=3 left exactly three dated backups, and both unrelated files were untouched;
    - a simulated 100-byte-free disk skipped with the reason;
    - a missing database skipped.
  - Real runs: the first `local.ps1` start made a 425 MB backup ("Auto backup made …") and started DataYade. The second start reported "skipped: last backup 0 h ago". Both stopped cleanly.
- No API or web code changed.

## Local use: one-click start, backup and restore (v1.275.0)
- **Why:** the plan is to use DataYade on this PC first and move it to the cloud later.
- **How:**
  - `scripts/local.ps1` (PowerShell 5.1) checks the ports and installs dependencies on first run. It rebuilds the website when a file under app/lib/components is newer than `.next/BUILD_ID`.
  - It runs the checks, starts LiveKit with `docker compose up -d --pull never livekit` if `docker info` works, and starts uvicorn and `next start` with logs in data/logs. It waits for both on 127.0.0.1.
  - On exit it stops both process trees with `taskkill /T`. `next start` runs as npx → cmd → node, so stopping the top process alone left node holding port 3000 in the first test.
  - `scripts/backup.py` (standard library only; it doesn't import the app) takes a SQLite online-backup snapshot and zips it with media, fonts and recordings. Media is stored uncompressed, other files compressed.
  - Restore checks the zip (needs dataYade.db and backup.json, and has no unsafe paths). It refuses while port 8000 answers, moves the current database and folders to data/before-restore-<time>/, then unpacks.
- **Checked:**
  - Backup of the real data (into a scratch folder) took 3 s: 2,286 files, 425 MB.
  - Restoring into a scratch folder gave the same 2,285 media/font files byte for byte. The restored database passed `integrity_check` with the same users/projects/assets counts as the live one (5/45/107), so the WAL contents were included.
  - A second restore moved the first aside. The running-API guard reported my API.
  - `local.ps1` forced build: the checks printed correctly. The first two runs found real bugs, both fixed:
    - the readiness check used "localhost", which tried IPv6;
    - the website probe hit /login, which returns 404.
  - Third run: "DataYade is running". The editor loaded through it in the browser, signed in, with the project and 79 media items.
  - Stopping its API made the script report it and stop the website too, leaving both ports free.
  - With my test servers on the ports it refused: "Port 8000 is already in use".
- **Not checked:**
  - the LiveKit branch, because Docker Desktop isn't running on this PC right now;
  - the real-email branch, because every test run here uses console mail;
  - Ctrl+C itself, since a background run can't be sent it (the same `finally` cleanup ran on the crash path).
- No API or web code changed, so the test suites weren't rerun.

## Join a title with the next one (v1.274.25)
- **How:**
  - `nextTitle` finds the title starting soonest after this one ends on the same track.
  - `joinTitles` deletes it and stretches the first over both. The texts are joined with a space, or kept on a new line if the first ends with one, and the second's fade-out is carried over.
  - Split followed by join gives the original text back (unit-tested).
- **Checked:**
  - New unit test (377 web tests pass).
  - In the editor on "Silence check", I selected "Welcome to the Sunday show." on T1. A real click on Join next gave one title, "Welcome to the Sunday show. Today we are talking about Local First Software.", from 0 to 279.6 px (0–4.66 s). T2 was untouched.
  - Undo and a reload restored the original four titles.
- Web only; the API suite wasn't rerun.

## Split a long title in two (v1.274.24)
- **How:**
  - `splitTitleText` picks the break. It prefers a newline (within 30% of the middle), then a sentence end (within 25%), then a comma, semicolon, colon or dash (within 20%), then the nearest space. It returns null for a single word.
  - `splitTitle` cuts with the existing `splitAt` at the length-weighted time and sets each half's text.
- **Checked:**
  - Two new unit tests (376 web tests pass). One expectation was wrong at first: a sentence end far from the middle correctly loses to the middle space.
  - In the editor on "Silence check", a real click on "Split in two" for "Today we are talking about Local First Software." gave "Today we are talking" and "about Local First Software.". They were 54.6 and 73.8 px, together the original 128.4 px.
  - Undo and a reload restored the original four titles.
- Web only; the API suite wasn't rerun.

## Too-fast titles marked on the timeline (v1.274.23)
- **How:** a memoised `fastTitles` set. Matching clips get an amber inset bottom shadow, so the clip keeps its size and borders, and a `data-fast` attribute.
- **Checked:**
  - In the editor on "Silence check", all four titles (all about 19–22/s) showed the amber underline (seen in a zoomed screenshot).
  - "All 4 fast" removed every underline, and Undo brought all four back.
  - After a reload the saved titles had their old widths.
- Web only; no new unit test (it reuses the tested `fastTitles`). The API suite wasn't rerun.

## Fix every too-fast title at once (v1.274.22)
- **How:**
  - `fastTitles` lists the too-fast titles on unlocked tracks.
  - `makeAllReadable` runs `makeReadable` on each, so it only ever lengthens and never moves another clip. The order doesn't matter, then.
  - The button shows in the reading-speed row when there's at least one other fast title.
- **Checked:**
  - New unit test, including a title with no room (374 web tests pass).
  - In the editor on "Silence check", selecting a title showed "All 4 fast" (the 1.4 s "Welcome" titles are about 19/s too).
  - A real click said "Lengthened 4 titles". The clips grew to 1.6 s and 2.9 s, and the button went away.
  - Undo and a reload put all four back at their old widths.
- Web only; the API suite wasn't rerun.

## Reading speed for titles (v1.274.21)
- **How:**
  - `readingSpeed`, `readableDuration` and `makeReadable` in lib/timeline, with `READ_CPS` = 17. Spaces count, and runs of them count once.
  - The readable time is at least 1 s, rounded up to a tenth.
  - `makeReadable` extends with `trimRight` up to the next clip's start on the same track. It reports when it ran out of room or had none.
- **Checked:**
  - New unit test (373 web tests pass).
  - In the editor on "Silence check", selecting "Today we are talking about Local First Software." showed "48 chars · 22.4/s · too fast to read".
  - A real click on Make readable said "Lengthened to 2.9 s"; the row then read 16.6/s and the clip grew from 128 to 174 px.
  - Undo restored it, and after a reload all four titles had their old positions and widths.
- Web only; the API suite wasn't rerun.

## Tidy title text (v1.274.20)
- **How:**
  - `tidyText` and `tidyTitles` in lib/timeline. Web addresses (http(s):// or www.) are swapped for placeholders while the rules run, then put back.
  - A missing space is added only after , ; and …, because adding one after . or : broke "e.g." in testing.
  - Opening quotes are recognised at a line start or after a space, bracket or dash; every other straight quote becomes a closing one or an apostrophe.
- **Checked:**
  - Two new unit tests, including abbreviations, times, numbers and a web address (372 web tests pass).
  - In the editor on "Silence check", I typed `  Hello   there ,it's "live"...see www.example.com/a,b  ` into a title. A real click on Tidy gave "Hello there, it’s “live”… see www.example.com/a,b" and said "Tidied 1 title".
  - The first click missed because the side panel had scrolled while I typed.
  - Undo restored the original, and after a reload the saved titles were unchanged.
- Web only; the API suite wasn't rerun.

## Case buttons keep names and acronyms (v1.274.19)
- **How:** `changeCase` now works word by word on the original text instead of lower-casing it all first. A word is kept when it mixes lower and upper case with a capital after its first letter, or is a 2–3 letter all-capital word. This doesn't apply when the whole text is in capitals.
- **Checked:**
  - Unit tests extended (370 web tests pass).
  - In the editor on "Silence check", I typed "WELCOME to DataYade, the YouTube API on TV" into a title. Abc. gave "Welcome to DataYade, the YouTube API on TV", and Abc Def left it as it was.
  - Undo restored the original, and after a reload the saved titles were unchanged.
- Web only; the API suite wasn't rerun.

## Change the case of titles (v1.274.18)
- **How:**
  - `changeCase` and `caseTitles` in lib/timeline.
  - Sentence case capitalises after a full stop, ! or ? and at each line start, and keeps a lone "i" as "I".
  - Title Case uses a word pattern that keeps apostrophes inside words ("It's"). It lower-cases a short list of joining words unless they start a line or sentence.
  - The buttons sit under the title's text box and apply to every selected title when more than one is selected.
- **Checked:**
  - Two new unit tests (370 web tests pass).
  - In the editor on "Silence check", I selected "Today we are talking about Local First Software." with a real click. ABC, Abc Def and Abc. each gave the expected text.
  - Three undos restored it, and after a reload all four saved titles were unchanged.
- Web only; the API suite wasn't rerun.

## Find & replace in chapter markers (v1.274.17)
- **How:**
  - `countInMarkers` and `replaceInMarkers` in lib/timeline reuse `titleSearch`, so case and whole-word options apply. The replacement is literal, and a label that would end up empty is kept.
  - Replace all chains titles, then markers, into one commit.
  - The marker label input (uncontrolled) is keyed on its time and label, so it remounts when the label changes elsewhere. Before this it kept showing the old text after an undo.
- **Checked:**
  - New unit test (368 web tests pass).
  - In the editor on "Gradient check", ticking the box showed "1 marker" and a real Replace all said "Replaced in 1 marker". The ruler and the marker list then showed the new label, and Undo restored "Demo" in the list.
  - One attempt lost the first typed letter (the keystroke landed before the Find box had focus), so it searched "emo". That replace was also correct, and it was undone.
  - After a reload the saved markers were Before / Setup / Demo / After again.
- Web only; the API suite wasn't rerun.

## Select every matching title (v1.274.16)
- **How:** the button sets the selection to the first match plus the rest as extra selected clips (the editor's existing multi-selection), and moves the playhead to the first.
- **Checked:** in the editor on "Silence check", Ctrl+F and "welcome" showed "Select all 2". A real click said "Selected 2 matching titles", and both "Welcome" titles on T1 and T2 showed selection borders (solid and dashed, seen in a zoomed screenshot). Nothing was edited.
- Web only; no new unit test (it reuses `titleMatches`). The API suite wasn't rerun.

## Matching titles outlined on the timeline (v1.274.15)
- **How:** a memoised set of `titleMatches` ids, recomputed when the timeline or the search changes. Matching clips get a yellow outline with an offset, so it doesn't hide the selection border, and a `data-find-hit` attribute.
- **Checked:** in the editor on "Silence check", Ctrl+F and typing "talking" outlined exactly the two "Today we are talking…" titles on T1 and T2 (seen in a zoomed screenshot), not the "Welcome" ones. Esc removed every outline. Nothing was edited.
- Web only; no new unit test (it reuses the tested `titleMatches`). The API suite wasn't rerun.

## Ctrl+F for find & replace (v1.274.14)
- **How:**
  - The editor's key handler opens the panel on Ctrl/Cmd+F (not while typing in another box) and selects the Find box through a ref.
  - The Find box handles Enter (`stepMatch` forward), Shift+Enter (back) and Escape (close) itself.
  - The shortcut is in `SHORTCUT_GROUPS`.
- **Checked:**
  - The shortcuts test (no duplicate keys) passes.
  - In the editor on "Silence check", with real keys: Ctrl+F opened the panel with the cursor in the Find box. Typing "welcome" showed "2 matches in 2 titles". Enter went to "Title 1 of 2", then "Title 2 of 2", with the cursor still in the box. Esc closed the panel.
  - The Keys list shows the new row. Nothing was edited.
- Web only; the API suite wasn't rerun.

## Replace this one (v1.274.13)
- **How:** `replaceInTitles` takes an `only` clip id. The button replaces within the selected title, then selects the next match after it in timeline order (or the first left), and moves the playhead there.
- **Checked:**
  - Web test: only the chosen title changes; every match within it is replaced; an unknown id changes nothing.
  - In the editor on "Silence check", "talking" → "chatting":
    - With a real click, ▶ selected title 1 of 2.
    - "Replace this one" said "1 more to go", and the count dropped to "1 match in 1 title" with the other title selected.
    - A second press said "that was the last one".
    - The saved project then read "chatting" in both titles; two undos brought "talking" back in the saved project.
- Web only; the API suite wasn't rerun.

## Step through find matches (v1.274.12)
- **How:** `titleMatches` lists the matching titles on unlocked tracks by start time, then track order. `stepMatch` picks the next or previous one, wrapping round, starting from the first or last when the selection isn't a match. The find panel moved to the top of the side panel, so it stays put when a title gets selected.
- **Checked:**
  - Web test: the order (same start, track order), stepping both ways, wrapping, an empty list, and case-sensitive matching.
  - In the editor on "Silence check" ("talking" is in a title on T1 and on T2, both at 2.52 s), with real clicks: ▶ selected "Title 1 of 2" and moved the playhead to 0:02.53 with the title in the clip panel. ▶ went to 2 of 2, then wrapped to 1 of 2, and ◀ went back to 2 of 2.
  - A first try showed the panel being pushed off screen by the clip settings; moving it to the top fixed that. Nothing was edited.
- Web only; the API suite wasn't rerun.

## Find & replace in titles (v1.274.11)
- **How:**
  - `titleSearch` builds a literal pattern: brackets and dots are plain text. Whole words uses Unicode letter and digit boundaries.
  - `countInTitles` gives the live count. `replaceInTitles` keeps `$1` in the replacement literal, skips locked tracks, and skips a title the replacement would leave empty.
- **Checked:**
  - Web test: a case-insensitive count; case plus whole words; brackets as plain text; a literal "$1"; an emptied title kept; a locked track untouched; an empty search.
  - In the editor on "Silence check", with real clicks and typing:
    - "sunday" → "Monday" showed "2 matches in 2 titles" (T1 and T2), and "Match case" made it "No matches".
    - Replace all said "Replaced in 2 titles", and the preview read "Welcome to the Monday show."
    - One undo brought the count back, and the saved titles still say "Sunday".
- Web only; the API suite wasn't rerun.

## Markers at every clip start (v1.274.10)
- **How:** `markersFromClips(tl, trackId, label)` adds a marker at each clip start on the track, in time order. It skips starts within 0.05 s of an existing marker, keeps to the 200-marker cap, and cuts labels to 60 characters. The editor names each marker from the clip's file without its extension, or from a title's first line.
- **Checked:**
  - Web test: two of three clip starts added with their (trimmed) names; an existing marker 0.02 s from a start kept, label and all; a second run adds nothing; an unknown track.
  - In the editor on "Silence check" (no markers; T1 holds two titles): picking T1 added "Welcome to the Sunday show." at 0:00 and "Today we are talking about Local First Software." at 0:02.52. Picking it again said "Every clip start on T1 already has a marker". One undo cleared them, and the saved project has no markers, as before.
- Web only; the API suite wasn't rerun.

## Webinar chat as a spreadsheet (v1.274.9)
- **How:**
  - GET `/workspaces/{ws}/webinars/{id}/chat-transcript` (editor role) returns a CSV with these columns: message, sent_at, from, name, text, reply_to, reactions, removed. It covers every message by id, not paged like the live chat.
  - Viewers' names come from their registration (the chat itself shows first names only).
  - It applies the word filter and the shared formula guard.
  - The webinar list gains `chats`, and the dashboard shows the button when it's above 0.
- **Checked:**
  - API test: a filtered word masked; two reactions counted; a removed "@everyone" message kept, marked and defused; the host's reply pointing at its message; the `chats` count; 401 without sign-in.
  - In the browser: a scratch live webinar with a viewer message and the host's reply. "Chat (CSV)" gave both rows, "Ann Lee" in full and the reply_to filled in. The file was caught in the page rather than saved, and the webinar was deleted afterwards.
- Full API suite: 528 passed.

## Audience questions as a spreadsheet (v1.274.8)
- **How:**
  - GET `/workspaces/{ws}/webinars/{id}/questions?format=csv` (editor role) returns asked_at, name, question, status and upvotes, oldest first, hidden questions included.
  - It applies the webinar's word filter and the shared formula guard.
  - The webinar list gains `questions`, and the dashboard shows the button when it's above 0.
- **Checked:**
  - API test: a filtered word masked; a hidden "=SUM(1)" question defused; an upvote counted; full names; the `questions` count; 401 without sign-in.
  - In the browser: a scratch live webinar with two questions (one answered and upvoted). The card's "Questions (CSV)" gave `questions-<slug>.csv` with both rows, oldest first. The file was caught in the page rather than saved, and the webinar was deleted afterwards.
- Full API suite: 527 passed.

## Poll results as a spreadsheet (v1.274.7)
- **How:**
  - GET `/workspaces/{ws}/webinars/{id}/poll-results` (editor role) returns a CSV with these columns: poll, question, kind, status, voters, answer, votes, share_of_voters, right_answer, got_it_right.
  - Drafts are left out, and polls are oldest first. Text cells starting with = + - @ get a leading `'`.
  - The webinar list gains `polls`, the number of polls put to the audience; the dashboard shows the button when it's above 0.
- **Fix found by the new test:** the formula guard treated an empty cell as dangerous and wrote `'`. The guard is now shared by both CSVs.
- **Checked:**
  - API test: a quiz with 3 voters and a defused "=MP3" answer, plus a multi-answer poll; the draft left out; the `polls` count; 401 without sign-in.
  - In the browser: a scratch live webinar with a closed quiz (Ann right, Bo wrong). Its card was the only one showing "Poll results (CSV)". The button's file was `poll-results-<slug>.csv` with rows "H.264, 1, 50%, yes, 1" and "MP3, 1, 50%, no". The file was caught in the page rather than saved, and the webinar was deleted afterwards.
- Full API suite: 525 passed, 1 failed. The failure was `test_notifications::test_exports_and_transcripts_notify_the_person_who_started_them`: the background job runner picked up its "running" export mid-test and sent a 4th notification. It passed alone (6/6) and doesn't touch webinars; it's a timing flake, like `test_job_recovery`'s.

## Shift markers from the playhead (v1.274.6)
- **How:** `shiftMarkersFrom(tl, from, by)` moves the markers at or after `from` (a marker on the playhead counts). An earlier shift is cut to stop 0.051 s after the last marker before them, or at 0; a later one stops at 3600 s.
- **Checked:**
  - Web test: a later shift including the marker on the playhead; an earlier one cut short by the marker before; the first marker stopping at 0; nothing after the playhead.
  - In the editor on "Gradient check" (markers at 0.5, 2, 3.6 and 6 s), with the playhead put on "Demo" by a real click:
    - 1 s ▶ moved Demo and After to 4.6 and 7 s ("Shifted 2 markers 1.00 s later").
    - Five presses of ◀ 1 s left them at 2.6 and 3 s: each press only takes the markers then at or after the playhead.
    - Five undos brought back the saved markers exactly.
- Web only; the API suite wasn't rerun.

## Clear markers (v1.274.5)
- **How:** `clearMarkers(tl, range?)` keeps the markers outside the range (both ends included, either order) or none, and returns how many went.
- **Checked:**
  - Web test: a range with its ends included; a range given backwards; clearing everything; an empty range is no change.
  - In the editor on "Gradient check" (markers at 0.5, 2, 3.6 and 6 s):
    - With In–Out set by the I and O keys to 1.52–3.77 s, "Clear in range" removed "Setup" and "Demo" ("Removed 2 markers in the In–Out range"), and undo brought them back.
    - With the range cleared, the button read "Clear all". It removed the list and every ruler marker, and undo brought them back.
    - The saved markers matched the original.
- Web only; the API suite wasn't rerun.

## Move markers (v1.274.4)
- **How:**
  - `moveMarker` (0–3600 s, to the millisecond). It refuses a spot within 0.05 s of another marker and keeps the list in time order.
  - On the ruler, a press that moves less than 4 px is a click (jump to the marker). A bigger drag moves the marker, snapped to 1/30 s, as one undo step.
- **Checked:**
  - Web test: a move that keeps the label and re-sorts the list; refused onto another marker; no change in place; clamped at 0; a bad index.
  - In the editor on "Gradient check" (markers at 0.5, 2, 3.6 and 6 s):
    - A real drag of "Setup" 61 px to the right saved it at 3.033 s.
    - A click on "After" still jumped to it, and ⤓ on "Before" there said "Another marker is already at the playhead".
    - With the playhead at 0.72 s, ⤓ moved "Before" there ("Marker moved to 0:00.72").
    - Two undos brought back the saved markers exactly.
- Web only; the API suite wasn't rerun.

## Tick volume points on the timeline (v1.274.3)
- **How:** `onVolDown` toggles the point in the panel's ticked list when Shift, Ctrl or Cmd is held, and doesn't start a drag. Ticked points on the selected clip are drawn orange with a ring.
- **Checked:** in the editor on "Silence check", real Shift+clicks on the 3rd and 4th points of the audio clip ticked their boxes ("2 of 6 points ticked") and drew orange rings on both. Shift+clicking the 3rd again unticked it. The saved points were unchanged (ticking doesn't edit the project).
- Web only; no new unit test (it's UI state). The API suite wasn't rerun.

## Move ticked volume points together (v1.274.2)
- **How:** `shiftVolKeys` finds how far the ticked points can go (each between its nearest unticked neighbours, 0.01 s apart, and inside the clip), cuts the move to that, and returns the distance moved.
- **Checked:**
  - Web test: a free move; a move cut short by the next point; the clip's end; and no move before the start.
  - In the editor on "Silence check": ticking the points at 1.57 and 3.13 s and pressing 0.5 s ▶ moved them to 1.86 and 3.42 s ("Moved 2 points 0.29 s later", stopped by the point at 3.43 s). Further presses said "They can't move further that way". One undo put them back, and the saved project matched the original.
- Web only; the API suite wasn't rerun.

## Change several volume points at once (v1.274.1)
- **How:** `deleteVolKeys` and `setVolKeysGain` (a level or a step, kept within 0–400%; one point left over is dropped, as with a single delete). The ticked points are panel state, cleared when the selection changes or a point is deleted.
- **Checked:**
  - Web test: set, nudge both ways with the limits, delete, and the last point dropped.
  - In the editor on "Silence check" (audio clip with 6 points at 100, 100, 30, 30, 100, 100%): ticking points 2 and 3 showed "2 of 6 points ticked". Set to 10% made them 0.1 and +10% made them 0.2, with the others unchanged. "Delete 2" left 4 points and cleared the ticks. Three undos brought back the original six, and the saved project matched.
- Web only; the API suite wasn't rerun.

## Review history (v1.274.0)
- **How:** each review step's audit entry now carries `project`, `note` and `revision`. `review-history` reads those entries for the workspace, filters to the project and returns the newest 50 with the actor's name. The dashboard's `ReviewHistory` component lists them with `stepLine`.
- **Checked:**
  - API test: no steps at first. Then ask with a note, ask for changes, edit, ask again and approve come back newest first with the right people, notes and revisions; a step on another project isn't included. Viewers can read it.
  - Web test: `stepLine`.
  - In the browser, on the scratch project "Tint check" (ask "colour pass done", approve "looks good", ask again): "Review history" listed the three steps, newest first, with dates and notes. The review was then withdrawn so the project is back to no status.
- Full API suite: 525 passed.

## Quiz leaders on the dashboard (v1.273.2)
- **How:** `out()` counts the closed polls that have right answers. The dashboard card shows "Quiz leaders" when that count isn't 0, and the button loads `quiz-scores` into a small list using `boardPlaces`.
- **Checked:**
  - API test: the list reports 2 after two quizzes close.
  - In the browser: after the server restart the test account was signed in again. On an ended scratch webinar where Ann and Cy answered a quiz right and Bo didn't, the card's "Quiz leaders" showed "1 closed quiz · 2 scored" with "1. Ann Lee 1 of 1" and "1. Cy Ho 1 of 1" (a shared first place). The scratch webinar was deleted.
- Full API suite: 524 passed.

## Quiz scores (v1.273.1)
- **How:**
  - `_scores` counts each registration's exact right answers over closed quizzes. The public polls reply adds `score`, and `quiz-scores` gives the top 10 (ties go to whoever registered first) with full names for the host's side.
  - On the web side, `scoreLine` and `boardPlaces` drive the event page line and the panel's leaderboard, which loads once a quiz has closed.
- **Checked:**
  - API test: 1 of 1 after the first quiz. An open quiz doesn't count yet; once closed, Bo has 1 of 2. The board is Ann 2, Bo 1, and asking without signing in gives 401.
  - Web test: the score line and places shared on ties.
  - In the browser, on a scratch live webinar with two quizzes: I answered one right and one wrong on the event page (a second registrant answered through the API). After both closed, the page showed "Quiz score: 1 of 2 right", plus each quiz's result. The leaderboard reply was 2 quizzes, 2 players, Ann Lee 1 and Bo Wu 1. The scratch webinar was deleted.
  - Not opened: the studio panel's leaderboard, which needs a live server.
- Full API suite: 524 passed.

## Quiz polls (v1.273.0)
- **How:**
  - `webinar_polls.correct` (migration 0052).
  - `_p_out` gives the host `correct` and `right` at all times, and gives viewers `correct` and `got_it` only once the poll is closed. A single-answer poll takes one right answer.
  - On the web side, `toggleCorrect` and `quizIndexes` handle the host form (blank answer boxes are left out); the event page marks the right answer and says how the viewer did; `pollBanner` adds ✓ for a closed quiz.
- **Checked:**
  - API test: two right answers on a single-answer poll and an out-of-range answer are refused. The answer is hidden from viewers while open; once closed, got_it is true for the right voter and false for the other, and right is 1. A multi quiz is stored sorted, and `correct: []` turns it back into a poll.
  - Web test: the helpers and the banner, which doesn't give the answer away while open.
  - In the browser, on a scratch live webinar's event page: the quiz showed "Open · quiz" and "the right answer shows when the host closes it". I voted MP3; after the host closed it, H.264 was marked "right answer" in green and the page said "Not this time: the answer was H.264." The host reply had right 0 of 1. The scratch webinar was deleted.
  - Not opened: the studio host panel, which needs a live server.
- Full API suite: 524 passed.

## Cancelled registrations are counted (v1.272.2)
- **How:** `webinars.cancelled` (migration 0051) goes up by one in the cancel endpoint. The workspace webinar list returns it, and the dashboard's webinar line shows it when it isn't 0.
- **Checked:**
  - API test: 0 at first, then 1 after a cancellation while registrations stay right; not in the public event reply.
  - In the browser: on a scratch webinar with two registrations, "Cancel my registration" on the event page (the pane's confirm dialog was answered yes by a page script) left 1 registered and 1 cancelled. The dashboard line read "Dec 25, 2026, 8:00 PM · Chat test studio · 1 registered · 1 cancelled". The scratch webinar was deleted.
- Full API suite: 523 passed.

## The word filter covers audience questions (v1.272.1)
- **How:** `_q_out` runs `mask_words` with the webinar's `chat_words` in the viewers' list, the answer to asking, and the host's list. The stored text is unchanged.
- **Checked:**
  - API test: an earlier question is masked once the word is added; a phrase is masked across spacing; the host's list is masked too; with the filter emptied, the question reads as asked.
  - In the browser, on a scratch live webinar with "darn" blocked: asking "Why is the darn export slow?" on the event page showed "Why is the **** export slow?", and the host's list had the same. The dashboard button read "Word filter (1)". The scratch webinar was deleted.
- Full API suite: 523 passed.

## Reactions on webinar chat messages (v1.272.0)
- **How:**
  - `webinar_chat.reactions` holds each emoji with who reacted (migration 0050). Sending the same emoji again takes it off.
  - Chat polls only fetch new messages, so every chat list also returns `reactions` for the newest 200 messages that have any; `withLikes` puts them onto the messages on the page.
  - The shared `ChatReactions` component is used on the event page and in the studio host chat panel. Hidden messages can't take reactions from viewers.
- **Checked:**
  - API test: counts and "mine" for two viewers and the host; a repeat takes it off; an unknown emoji gives 422 and an unknown message 404. A later poll with no new messages still carries the counts. A hidden message drops out and refuses reactions, and an ended event refuses them (409).
  - Web test: `withLikes` and `setLikes`.
  - In the browser, on a scratch live webinar:
    - The event page showed the host's message with ❤️ 1; ☺+ → 👍 added "👍 1, yours" (server counts 👍 1, ❤️ 1).
    - A 🎉 added by the host through the API appeared within one poll, with no new message.
    - Tapping my 👍 chip took it off.
    - The scratch webinar was deleted afterwards.
- Full API suite: 522 passed.

## Exports can need approval (v1.271.0)
- **How:**
  - `workspaces.require_approval` (migration 0049), set through PATCH settings by owners and admins.
  - The render endpoint refuses (409) unless `review_status` is approved and `review_revision` equals the current revision, before any other export check.
  - On the dashboard: the checkbox under Auto-transcribe, and the card note driven by `approvedNow` (lib/review).
- **Checked:**
  - API test: editors can't change the setting. A new project is refused, as is one in review. Once approved it goes on to the usual checks; after an edit it's refused with the "edited after" message, and with the setting off it's allowed again.
  - Web test: `approvedNow`.
  - In the browser: ticking the box saved require_approval true, and all 19 project cards showed the lock note. In the editor, Export MP4 on Silence check showed "This workspace exports approved projects only. Ask for review and export once it's approved." and no export started. The setting was then switched off.
- Full API suite: 520 passed, 1 failed. The failure was `test_job_recovery::test_restart_requeues_once_then_fails` (recovered 1 job, expected at least 2). It passed alone and again with the 31 test files that run before it (244 passed), so it's taken as a timing flake unrelated to this change, which doesn't touch job recovery.

## Plan a webinar from the calendar (v1.270.1)
- **How:**
  - `dayAt(day, "HH:MM")` gives the local time on that day, or null if it has passed or is invalid; `defaultTime(day)` gives 10:00, or the next whole hour today.
  - The calendar loads the studios for editors, shows a + on days from today on, and posts the same webinar the Webinars section makes.
  - `onChange` bumps the Webinars list's key so it reloads, after a move too.
- **Checked:**
  - Web test: times on a day, earlier today refused, later today allowed, bad dates and times refused, and the default times.
  - In the browser: + on Wed 30 Dec opened the form with 10:00 AM, 60 min and Episode 4. Typing a title and pressing Schedule saved a scheduled webinar for 2026-12-30 15:00 UTC (10:00 AM here); its chip showed on the 30th, the message appeared and the Webinars list behind it had the new row. 23 Dec had no +, today did. The scratch webinar was then deleted.

## Move a webinar on the calendar (v1.270.0)
- **How:** `moveToDay(event, day)` in lib/calendar gives the same local time on the new day, or null for anything that can't move: not a scheduled webinar, the same day, the past, or a day that doesn't exist. Scheduled webinar chips are draggable for editors and day cells take the drop. A confirmation bar then sends PATCH `starts_at`, which already resets the reminders, and the calendar reloads.
- **Checked:**
  - Web test: the time kept, later today allowed, and same day, past, live, broadcast and impossible dates refused.
  - In the browser: a scratch webinar on Sat 26 Dec at 3:30 PM was dropped on Mon 28 Dec (simulated drag events). The bar read "…to Mon, Dec 28, 3:30 PM?"; Move saved 2026-12-28 20:30 UTC (3:30 PM here), and the chip and the message moved to the 28th. A drop on the 21st was refused with a message. The scratch webinar was then deleted.
  - Not checked: no API change, so the API suite wasn't rerun.

## Replies in webinar chat (v1.269.1)
- **How:**
  - `webinar_chat.reply_to` (migration 0048). A post may name an earlier message of the same webinar that isn't hidden.
  - Every message list loads the quoted messages in one query (`_quotes`) and adds `reply_to` {id, name, host, first 80 characters, word filter applied}, or {id, gone} for viewers when the original is hidden. The host still sees it.
  - On the web, `quoteLine` makes the one-line quote (cut at 60 characters). The event page and the host panel have Reply buttons and a "Replying to" bar.
- **Checked:**
  - API test: host replying to a viewer with the quote cut to 80, a viewer replying back, the list carrying both, a missing message and another webinar's message refused, a hidden original showing as gone to viewers but not the host, and no replies to it.
  - Web test: the quote line.
  - In the browser: on a live scratch webinar, the viewer's page showed the host's message with a Reply button. Clicking it showed "Replying to Fill Check (host): Welcome! …"; the reply was sent and shown under "↪ Fill Check (host): Welcome! Questions about exporting shorts?", and the server had reply_to with id 1. The scratch webinar was then deleted.
  - Not checked: the studio panel's Reply button, since there's no live server.

## Webinar chat word filter (v1.269.0)
- **How:**
  - `webinars.chat_words` (migration 0047). `clean_words` follows the studio chat's rules: trimmed, lower-case, 40 characters, no repeats, 100 at most.
  - `mask_words` runs on every message as it is sent out (viewer list, a viewer's own message, the host's list and replies, moderation). It matches whole words or phrases with any spacing, in any letter case, and keeps the length.
  - The dashboard's webinar row has a "Chat word filter (N)" button that opens a box of comma-separated words.
- **Checked:**
  - API test: tidying, an earlier message masked once a word is added, whole words only ("classic" stays), a phrase across spacing, the host's view, kept when other fields change, the limits, and emptying the list restoring the text.
  - In the browser: on a live scratch webinar with one viewer message, I typed "Darn, cheap pills" in the dashboard's filter box and saved. The button showed "(2)", and the viewer's event page showed "This **** stream is great, buy ***********". The scratch webinar was then deleted.

## Polls with more than one answer (v1.268.0)
- **How:**
  - `webinar_polls.multi` (migration 0046). A multi poll stores each viewer's answers as a sorted list, and the tally counts every pick while `total` stays the number of voters.
  - A single-answer poll accepts `option` as before, or a one-item `options`. Several answers on it are refused, as are an empty set and answers that don't exist.
  - On the web, `pollPercents` (shares of voters for multi), `togglePick` and `myPicks` drive the event page; the studio panel has the checkbox, a "pick any" label and voter counts.
- **Checked:**
  - API test: creating a multi poll, refusing empty and missing answers, a set of answers [0, 2] tallied with 1 voter, a single answer on it, replacing the set, and a single-answer poll refusing two answers.
  - Web tests: percentages, banner text, toggling (never down to none).
  - In the browser: on a scratch webinar's event page, a registered viewer saw "Open · pick any". Tapping Cuts then Audio marked both at 100% with 1 voter; tapping Cuts again left only Audio, and the server had [2] with counts [0, 0, 1]. The scratch webinar was then deleted.
  - Not checked: the studio's poll panel wasn't opened in the browser, since there's no live server here.

## Folders inside folders (v1.267.0)
- **How:**
  - A folder is still one text field, now a path with " / " between levels. `clean_folder` (and the web `cleanFolder`) tidies each level, drops empty ones and keeps 4 levels at most, so no database change was needed.
  - Renaming goes through `moved_folder`: whatever is in the folder or below it moves, and only whole level names match ("Ra" isn't "Raw"). Renaming a project folder still leaves the projects' edit times alone.
  - On the web, `folderList(items, parent)` gives the folders directly inside `parent` with counts that include subfolders; `inFolder` includes subfolders, and `FolderChips` draws a row for each level of the chosen folder. The dashboard's project folders were a copy of that code and now use the component.
- **Checked:**
  - API tests: tidying, 4 levels, renaming with subfolders for media and projects (and Recently edited unchanged), lifting up a level, whole-name matching.
  - Web tests: lists per level, counts, inFolder, validFolder for a folder that only holds a subfolder, the path helpers.
  - In the browser: with Tint check in "Checks" and Gradient check in "Checks / Colour", the top row showed "Checks 2 ›". Choosing it showed both projects and a row "In Checks: Colour 1"; choosing Colour showed only Gradient check. Renaming Checks to "Scratch" on the page filed them as "Scratch" and "Scratch / Colour", and the page followed. Both were then taken out of folders again.

## Template previews (v1.266.0)
- **How:** `lib/templatePreview.previewOf(doc)` turns a timeline document into a sketch:
  - the shape, and up to 4 titles showing at the earliest title's start, with first line, place, size and colour;
  - up to 6 track rows of clip bars across the whole length;
  - the markers.
  `components/TemplatePreview` draws it. A document that isn't a timeline shows nothing. The starters list now carries each starter's timeline; the templates already came with theirs.
- **Checked:**
  - Web tests: the sketch of a vertical short and refusing non-timelines.
  - API test: the starters list carries the documents.
  - In the browser: picking "Vertical short" showed a 1080×1920 preview with "Your hook goes here". The 3 template cards showed 1920×1080 previews with "Welcome to the Sunday show." and "Video title", with their clip strips.

## Your caption style keeps the shadow's angle (v1.265.1)
- **How:** the saved line is now `c3`, which adds an 18th part: the angle, empty unless set. c1 and c2 lines still read, and an angle past 359 or not a number makes the line unreadable, as with any other bad part.
- **Checked:**
  - A web test: the round trip with angle 200, an old c2 line, and refusing 400.
  - In the browser: the Tint check title at 200° saved the style "…|up-left|1|200". On Silence check, "Add captions to timeline" with My style made a caption track T3 whose captions had shadow_angle 200. Undo removed it, and the test account's caption style was reset.

## A title's shadow can fall at any angle (v1.265.0)
- **How:** `TextSpec.shadow_unit()` (web `shadowUnit`) gives the step per px of distance: shadow_dir's step, or at an angle a step of length √2 in that direction. Every place that read the direction uses it: drawtext's shadowx/y, the soft shadow layer, the ASS \xshad/\yshad and the preview's text-shadow.
- **Checked:**
  - A real export test, with the shadow at 12, solid red: at 0° the red's middle sat 5.5 px right of the white letters and 0.4 px off level. At 90° it was 7.5 px below, 180° 7.7 px left and 270° 7.2 px above, sharp and soft alike; in a caption the opposite angles differ the same way. 45° equals down-right exactly, and the angle overrides shadow_dir.
  - A web test covers the steps and the preview CSS.
  - In the browser: on Tint check, the title's "Falls" set to "at any angle" showed the slider. At 0° the preview's text-shadow became "4.28px 0px", straight right, and the project saved shadow_angle 0. Choosing "up and left" again saved shadow_angle null and hid the slider.

## Choose which notifications you get (v1.264.0)
- **How:** `notify.GROUPS` names the kinds, and `group_of` puts image, voice and clean jobs under "ai". `notify.add` reads the person's `notify_off` and skips a kind they turned off, unless it ends in `.failed`. The bell's Settings view saves each change straight away.
- **Checked:**
  - An API test: with webinar and export turned off (the duplicate is dropped and the list sorted), a webinar sign-up and a finished export send nothing. A failed export, a transcript and a voice still arrive. Switching to "ai" alone silences pictures and lets exports through again. An unknown kind is refused.
  - The migration tests pass with 0045.
  - In the browser: on the dashboard, Bell → Settings listed the seven kinds, all ticked. Unticking "Finished exports" saved `["export"]` on the server, and ticking it again saved `[]`.

## Clickable links in chat (v1.263.2)
- **How:** `linkParts` splits a message into text and link pieces. Only http/https, or www. turned into https; the host must have a dot. Trailing sentence punctuation and unmatched closing brackets are cut off. The `Linkified` component renders the links with `target=_blank rel="noopener noreferrer nofollow ugc"`. It's used in the viewer's webinar chat, the host's audience chat panel and the studio chat (after the word filter).
- **Checked:**
  - Web tests: two addresses in one message, nothing lost; Wikipedia-style brackets; javascript:, data:, ftp:, localhost and empty text stay plain; shortening.
  - In the browser: the live chats need a running broadcast or LiveKit, which aren't running here, so the same component was put on a temporary page (removed afterwards). Both addresses in "Slides at https://example.com/deck?id=4 (see www.datayade.test/help). Thanks!" became links with the right href, target and rel. The www. one points to https://, "javascript:alert(1)" stayed text, and a 100-character address showed shortened with its full href.

## Renames and uploads in the activity history (v1.263.1)
- **How:**
  - `update_project` notes the old name before its compare-and-set and writes `project.renamed` (from / to) only when the name really changed.
  - `register_asset` writes `asset.uploaded` in the same commit as a new upload. Files a recording made, and duplicates of a file already in the library, add nothing.
- **Checked:**
  - An API test: a rename lists from "Draft" to "Launch video", and saving the same name again adds nothing. An uploaded PNG lists once; the same file uploaded again under another name is a duplicate and adds nothing. `kind=files` shows it.
  - A web test covers the two new wordings.
  - In the browser: Silence check was renamed and renamed back through the API, and a small PNG was uploaded. The Activity panel showed "uploaded the file “activity-check.png”" above both renames. The PNG was deleted afterwards.

## Filter and search the activity history (v1.263.0)
- **How:**
  - The server's `kind` maps to action prefixes (projects `project.`, files `asset.`/`assets.`/`transcript.`/`ai.`/`image.`, and so on). `actor` keeps one member's entries. Paging with `before` works inside a filter.
  - The web panel asks again when the kind or person changes. It searches the loaded entries with `activityMatches`, and the person menu keeps everyone seen so far.
- **Checked:**
  - An API test: a workspace with two admins. `kind=projects` gives only the 2 project entries, `studios` only the studio link, and `members` only workspace entries. `actor` gives only Gil's, and Gil's projects give only "Gil's cut". A made-up kind is refused.
  - Web tests cover the request path, the search (every word, case ignored, email included), the people list and the new wordings.
  - In the browser, on the feat-check workspace:
    - "Files" left only the two file deletions. Projects plus the search "trash" showed the 2 moves to the trash, with the note "2 of the 14 loaded entries match".
    - After the wording fix, "Files, transcripts and AI" listed 14 entries with no raw codes, reading "made an AI voiceover".

## An album / series name in exported files (v1.262.0)
- **How:** `album` goes from the render request into the job's params. The renderer adds `-metadata album=` next to the title, year and artist, cleaned and trimmed the same way. The web prefs gain `album`, synced with the account.
- **Checked:**
  - An API test: an MP3 export with album "Season 2" has that album tag, alongside its artist, title and cover.
  - Web tests: the prefs round-trip, and an album with a line break or a non-text value is cleaned.
  - In the browser: on Silence check, the album box set to "Sunday Sessions" was sent with "Export MP3". The finished "Silence check.mp3" carried the ID3 TALB frame "Sunday Sessions" (TIT2 "Silence check"), and the account's editor prefs kept the album after a reload. The box was cleared afterwards.

## A range button on each marker (v1.261.4)
- **How:** the ⇥ button calls `sectionAt` at the marker's own time.
- **Checked:**
  - A web test: markers at 0, 4 and 7 s on a 10 s timeline give the sections 0–4, 4–7 and 7–10.
  - In the browser: on Gradient check, marker 3's ⇥ (Demo, 3.6 s) set the range to 0:03.60 → 0:06.00 (2.4s), and the message said so.

## Shift+X sets the range to a chapter (v1.261.3)
- **How:** `sectionAt(tl, t, end)` finds the last marker at or before the playhead (or 0) and the next one after it (or the end). Markers at 0 or at the end don't split anything.
- **Checked:**
  - A web test covers before the first marker, between markers, on a marker, after the last one, no markers (the whole timeline) and an empty timeline (nothing).
  - In the browser: on Gradient check (markers at 0.5, 2, 3.6 and 6 s), Shift+X with the playhead near 2.5 s set the range to 0:02.00 → 0:03.60 (1.6s). Near 5.9 s, within a few frames of the 6 s marker, it set 0:06.00 → 0:06.93, the end.

## Dip several clips at once (v1.261.2)
- **How:** `dipVolumeMany(tl, ids, from, to, gain)` runs `dipVolume` on each selected clip and counts the ones that changed. Each clip dips at its own part of the same timeline stretch.
- **Checked:**
  - A web test: a voice clip from 0 s and music from 2 s both dip at timeline 4–6 s (the music at its own 2–4 s). A clip that starts later and a title are left alone, and the count is 2.
  - In the browser: on Silence check, with the video clip and the voice clip selected and In/Out at 1.57–3.13 s, the group "Dip the In–Out part" (30%) gave both clips the same points: 1.27 s at 100%, 1.57 and 3.13 s at 30%, 3.43 s at 100%. The video clip had none before.

## Dip a clip's sound between In and Out (v1.261.1)
- **How:** `dipVolume(tl, id, from, to, gain, ramp)` adds points at the clip's current level 0.3 s before and after the stretch and at the chosen level across it. Points already in that span are replaced, anchors at the clip's ends keep the rest of the level as it was, and everything is clipped to the clip.
- **Checked:**
  - A web test: a dip from 15 to 20 s on a clip starting at 10 s gives 0 / 4.7 / 5 / 10 / 10.3 / 20 s at 100 / 100 / 30 / 30 / 100 / 100%. A second dip keeps the first, one past the clip's end is cut to it, and one outside the clip changes nothing.
  - In the browser: on the voice clip in Silence check, In near 1.5 s and Out near 3 s, "Dip the In–Out part" (to 30%) saved six points: 0, 1.27, 1.57, 3.13, 3.43 and 5 s at 100, 100, 30, 30, 100 and 100%.

## Thumbnails can zoom in on part of the frame (v1.261.0)
- **How:** with `zoom` above 1, `make_still` first makes the plain frame. FFmpeg crops it to 1/zoom around the chosen point and scales it back up (lanczos). With a title, that picture becomes the only clip of a small timeline and the title is drawn over it as usual.
- **Checked:**
  - Test on real thumbnails of a red / green / blue picture. At 3× the left, middle and right of the frame were all red with `zoom_x` 0, all green at 0.5 and all blue at 1. Without zoom it is the whole frame as before.
  - A zoomed thumbnail with a title kept the title's white letters (280 px on its row) on its see-through box over the red. A zoom of 5 is refused.
  - In the browser: on Gradient check, the Thumbnail panel's Zoom slider at 4.0× showed the ↔ / ↕ sliders. "Create thumbnail" sent `zoom` 4 and `zoom_x` 0. The saved 1280×720 image was red across its left 5/8, then green: the frame's left quarter, where unzoomed only the first eighth is red.

## Your caption style keeps the shadow's softness, direction and strength (v1.260.4)
- **How:** the saved line is now `c2|…|softness|direction|strength`. A `c1` line from before is still read. Each new part is checked: softness 0–30, one of the six directions, strength 0.1–1.
- **Checked:**
  - Web tests: the round trip including an up-left 100% soft shadow. An old `c1` line still reads. A bad direction or a strength of 0 is refused.
  - In the browser: saving the Tint check title (shadow up-left, 100%) stored `c2|…|0|up-left|1`. Captions added with "My style" in Silence check had `shadow_dir` up-left and `shadow_opacity` 1.
  - The test account's caption settings were put back.

## A caption style of your own (v1.260.3)
- **How:**
  - `encodeCaptionStyle` writes the title's look as one short line (`c1|size|colour|position|box|…`), well under the account's 200-character limit for a preference. It is saved as `captionMine`, with `captionStyle` set to "mine".
  - `decodeCaptionStyle` checks every part (numbers in range, #rrggbb colours, a known position, a valid font key). Anything else is ignored.
  - "mine" is a valid caption style everywhere the editor reads preferences (`CAPTION_STYLE_KEYS`). The captions panel falls back to Classic when nothing valid is saved.
- **Checked:**
  - Web tests: the line round-trips. Bad versions, positions, colours, sizes and font keys are refused. The preference test lists the new key.
  - In the browser: "Save as my caption style" on the Tint check title saved `c1|72|#ffffff|bottom|1|0|#000000|8|…` to the account. In another project, the captions panel for a transcribed voice clip opened on "My style". "Add captions to timeline" made 2 captions at size 72 with box and shadow 8, where Classic gives 44.
  - The test account's caption settings were put back afterwards.

## Each silence can leave its own pause (v1.260.2)
- **How:** `leaveEach(ranges, leaves, leave, speed)` applies `leavePause` to each pause with its own amount, or the shared one. The silence panel keeps the per-pause choices by list position and clears them when the list is found again or the clip changes.
- **Checked:**
  - A web test: three pauses with the shared 0.4 s, cut all and 0.8 s give the expected ranges. A pause no longer than its amount is left alone, and speed applies.
  - In the browser: a scratch project "Silence check" from an earlier export with a 3 s pause, searched with "Tight" and the shared "cut completely". The row's choice offered as above / cut all / leave 0.2 / 0.4 / 0.8 s. "leave 0.8 s" turned "Remove 1 silence (3.0s)" into "(2.2s)", and "as above" turned it back.
  - The test account's silence settings were put back to Normal / cut completely.

## Chapter lists follow the In/Out range (v1.260.1)
- **How:** `chapterText(tl, range)` keeps only the markers in the range, takes the range's start off their times, and checks YouTube's rules against the range's length. The editor passes the In/Out range when both marks are set, and its message says "for the In/Out range".
- **Checked:**
  - A web test: markers at 5, 70, 100.6, 130 and 200 s with the range 60–180 s give "0:00 Start / 0:10 Setup / 0:40 Demo / 1:10 Q&A". A range with no markers says so. No range gives the whole list.
  - In the browser: markers at 0.5, 2, 3.6 and 6 s, In near 1.5 s and Out near 4.5 s. "Copy as chapters" gave "0:00 Setup / 0:02 Demo" with "Copied 2 chapters for the In/Out range" (plus YouTube's warnings for so short a part).

## Gradient titles at any angle (v1.260.0)
- **How:** `gradient_line` takes an angle and lays the line out as CSS does: through the block's middle in that direction, |w·sin| + |h·cos| long, so the corners sit on the end colours. FFmpeg's `gradients` source draws it, and the preview uses `linear-gradient(Ndeg, …)`.
- **Checked:**
  - Unit tests: 90° equals "across", 180° equals "down", 270° runs right to left, and 45° runs bottom-left to top-right at the CSS length. 360 is refused.
  - A real export at 270°: blue's middle at x 264 and red's at 382 on the same row, the reverse of "across". A web test covers the CSS.
  - In the browser: on a title, the gradient's "+", then "Any angle" (starting at 135°), then the slider at 270 saved `gradient_angle` 270. The preview filled the letters with `linear-gradient(270deg, …)`.

## Drop shadows can fall any way, at any strength (v1.259.0)
- **How:** `TextSpec.shadow_xy()` gives the offset in the chosen direction (the 3D sides' table). The export uses it in four places:
  - drawtext's own sharp shadow: `shadowx` / `shadowy` and the colour's `@opacity`.
  - The soft shadow's blurred copy.
  - libass captions: the style's BackColour alpha, `\xshad` / `\yshad` for a sharp shadow that isn't down-right, and the soft copy's position and alpha.
  - The preview's CSS text-shadow uses the same direction and alpha.
- **Checked:**
  - Test on real exports of red shadows under white text. Titles: the shadow's middle sits +5 / +4 px from the letters' by default and −4 / −4 px with up-left, sharp and soft. Highlighted captions: it moves by the same amount between the two settings, sharp and soft. Strength 1 draws red at 253 against the usual 189. Strength 0 is refused.
  - A web test covers the CSS.
  - In the browser: a new title with shadow 8, "Falls: up and left" and "Strength 100%" saved `shadow_dir` up-left and `shadow_opacity` 1. The preview drew a solid black shadow moved up and left.

## The fade at audio cuts can be longer (v1.258.2)
- **How:** the export's fade either side of a hard cut uses the project's `join_fade` in place of the fixed 12 ms (still capped at a quarter of the clip). The editor's "Cuts" menu offers 12, 50 and 150 ms.
- **Checked:**
  - Test on a real export of a tone cut between two places: 75 ms before and after the cut, the usual fade is back at full level (1.00). The 150 ms fade is half-way (0.56 and 0.49), with full level 200 ms away. Lengths outside 5–250 ms are refused. A web test covers the menu's choices.
  - In the browser: choosing "Cuts: gentle (150 ms)" saved `join_fade` 0.15 with the project, and it was still chosen after a reload.

## The fill-frame pan can start and stop smoothly (v1.258.1)
- **How:** with `focus_ease`, `cover_focus` passes the clip's progress through `CURVES["smooth"]` (smoothstep), and the editor's `coverFocus` uses the same curve.
- **Checked:**
  - Test on real thumbnails at 0.6 s of a 2 s pan: the red/green edge sits at 440 px steady and 640 px eased, against 438 and 634 worked out. A web test covers the preview.
  - In the browser: at 0.80 s of the 3 s clip, ticking "Smooth start and stop" moved the preview's focus from 26.7% to 17.5%, the smooth curve's value, and saved `focus_ease`.

## Fill frame can pan across the clip (v1.258.0)
- **How:** `renderer.cover_focus` turns the focus into crop expressions of the clip's own time: `a + (b - a) * clip(t / duration, 0, 1)`, quoted in the graph. It stays a plain number when there is no end point. The editor's `coverFocus` moves the preview's object-position the same way.
  - Thumbnails: a panning clip that started before the chosen moment can't be shifted to start there, so it is rendered from the start and seeked.
- **Checked:**
  - Test on real thumbnails of a red / green / blue picture, panning left to right over 2 s: red at 0.1 s, green at 1.0 s, blue at 1.9 s. An end point outside 0–1 is refused. A web test covers the preview maths.
  - In the browser: the clip panel's "Pan to another focus by the end" box and end sliders saved `focus_x_end` 1. The preview showed 4% at the start and 96% near the end, with the right-hand side of the picture in view.

## The speed ramp remembers its curve and "All tracks follow" (v1.257.1)
- **How:** two new preferences, `rampCurve` (linear / smooth / in / out) and `rampAll`, applied when the account's preferences arrive and saved with the others.
- **Checked:**
  - Tests: defaults (even, off), and bad values falling back.
  - In the browser: choosing "change early" and ticking "All tracks follow" saved both to the account, and both were back after a reload. The test account was then reset.
- **Docs:** five KNOWN_ISSUES entries (silence settings, media filter and sort, project sort, timeline follow, the Chapters switch) still said "remembered per browser". They now say they follow the account.

## Thumbnail outline and shadow in any colour (v1.257.0)
- **How:** `ThumbIn.edge_color` goes to `thumbnail.edged`, which puts it in the chosen look's outline or shadow colour (the box look ignores it). With Outline or Soft shadow chosen, a colour picker appears next to "Text look". Its value is the `thumbEdge` preference.
- **Checked:**
  - Test on a real thumbnail of a red picture: a green outline turns about 13% of the text area green with no black. The black outline gives no green and 14% black. A bad colour gives 422; the preference is checked too.
  - In the browser: yellow text with a red outline came out as chosen. The test account's choices were then put back to the defaults.

## The thumbnail maker remembers your choices (v1.256.1)
- **How:** eight new preferences (`thumbPos`, `thumbSide`, `thumbLook`, `thumbColor`, `thumbSubColor`, `thumbFont`, `thumbBold`, `thumbSize`), each checked like the others. The editor applies them when the account's preferences arrive and saves changes the same way.
  - Fonts: only an installed family is kept; a library or uploaded font belongs to one workspace.
  - Sizes: a size is applied only if it is on the editor's list.
- **Checked:**
  - Tests: the round trip and stored keys, and bad values falling back (a library font, a bad colour, unknown position, side or look).
  - In the browser: top / right / soft shadow / yellow / YouTube size saved to the account (25 settings) and were back after a reload. The test account was then put back to the defaults.

## Thumbnail text with an outline or a shadow (v1.256.0)
- **How:** `thumbnail.LOOKS` maps `box` (as before), `outline` (no box, 8 px black outline) and `shadow` (no box, 8 px black shadow, 6 px soft) onto each text line. A "Text look" select sits in the Thumbnail panel.
- **Checked:**
  - Test on real thumbnails, measured in the text area against the same frame with no text. The box darkens about 41% of it; the outline adds solid black edges (14% near-black); the shadow darkens about 5% beside the letters. A bad look gives 422.
  - A first shadow (6 px, 12 soft) darkened only 2%, too faint on a busy picture, so it was made stronger.
  - In the browser: "Black outline" and "Soft shadow" each made a thumbnail with "BIG NEWS" and no box.

## Thumbnail text on the left or right (v1.255.0)
- **How:** `ThumbIn.side` goes to `title_specs`, which gives each line `align=side` and `offset_x` ±0.44, so the text's edge sits `SIDE` (6%) in from that side, inside the usual 88% line width. A "Text side" select (Left / Centred / Right) sits next to "Text position".
- **Checked:**
  - Test on real thumbnails: the text box spans about 4–26% of the width for left, 74–95% for right, and 39–61% centred. A bad side gives 422.
  - In the browser: "Left" with "Text at top" made a portrait thumbnail with "BIG NEWS" and its subtitle lined up on the left.

## Overshoot a little or a lot (v1.254.0)
- **How:** `back_small` and `back_big` are "ease out back" curves like `back`, with constants 1.1653 and 2.59239 (worked out so they peak at 1.05 and 1.20). They're in renderer.CURVES and BACK, and in the editor's `curveAt`. The move-shape lists show "Overshoot a little", "Overshoot" and "Overshoot a lot".
- **Fixed:** `normalize` fills a keyframe's left-out opacity, scale, x and y (1, 1, 0, 0) as the server does. Keyframes written through the API with only `t` and `x` had crashed the editor's keyframe list (`toFixed` of undefined).
- **Checked:**
  - Tests: each curve's peak (5/10/20%) in Python and TypeScript. On real exports, the picture's left edge at 70% of the move is where the curve says (326 px small, 340 px big). An unknown curve is refused, and keyframe defaults are filled.
  - In the browser: the clip panel lists all three. Choosing "Overshoot a lot" saved `back_big`, and the preview at about 1.4 s showed the picture at 24.6% across, past its 20% target.

## Tint the blurred backdrop (v1.253.0)
- **How:** `renderer.backdrop_tint` adds `lutrgb` to the 1/8-size backdrop copy after blur and darkness: each channel becomes `val*(1-a) + colour*a`, the same as laying the colour over at opacity a. The preview lays a coloured layer at that opacity over the blurred copy, beneath the picture.
- **Editor:** "Backdrop tint" colour picker with "no tint", and a "Tint strength" slider once a colour is chosen.
- **Checked:**
  - Test on real exports: a 50% blue tint halves the backdrop's green and adds about 127 blue, while the picture keeps its colours. 0 strength changes nothing, and a bad colour is refused.
  - In the browser: on a portrait canvas the preview showed the blue-tinted backdrop. Choosing red in the panel saved `#ff0000` at 50%. The exported thumbnail's backdrop came out (189, 61, 62), with the picture's red bar unchanged.

## Thumbnail subtitles can have their own colour (v1.252.0)
- **How:** `ThumbIn.subtitle_color` (validated `#rrggbb` or empty) is passed through `make_still` → `with_title` → `title_specs`, which colours the subtitle line with it. Empty keeps the title's colour, as before.
- **Editor:** a "Subtitle" colour picker next to "Colour", shown when there is a subtitle, with a "same as title" link to clear it.
- **Checked:**
  - Test on a real thumbnail: yellow title and cyan subtitle are both drawn, the yellow above the cyan; a bad colour gives 422. Unit checks cover the empty and lone-subtitle cases.
  - In the browser: the editor made a thumbnail with a yellow "BIG NEWS" and a cyan "EPISODE TWELVE".

## The dashboard's choices follow your account too (v1.251.1)
- **How:** the dashboard runs `syncPrefsFromAccount` when it opens and sets the account pusher, as the editor does.
- **Fixed:** `parsePrefs` with no style list (the dashboard and the silence panel save that way) now keeps a plain-looking caption style key instead of resetting it to "classic".
- **Checked:**
  - Tests: the style is kept with no list, reset with a list that lacks it, and an odd value is still refused. Changing the silence level keeps "pop".
  - In the browser: sorting projects by name saved "name" to the account. With the browser copy set to "oldest", a reload showed "name" again. The account still had the editor's snap distance and caption style.

## Editor preferences follow your account (v1.251.0)
- **Server:** `users.editor_prefs` (JSON, migration 0044). `GET /auth/me/editor-prefs` returns it (`{}` when never saved), and `PUT` replaces it. A PUT must be a flat object of at most 40 values, each true/false, a finite number or text of at most 200 characters, with names of letters, digits or `_`. The editor checks each value when reading, as it does its local copy. The privacy export carries it like any other user column.
- **Editor:**
  - On opening, `syncPrefsFromAccount` runs before anything is applied or saved. If the account has preferences they win and replace the local copy; if not, the local copy is sent up.
  - After that, `savePrefs` also sends the whole set to the account, a second after the last change.
  - A failure keeps the browser copy.
- **Checked:**
  - Tests: per account, starts empty, a save replaces the set, signed-in only, nine kinds of bad input refused with nothing stored. Web: the account wins over the local copy, an empty account gets the local one, offline keeps the local one, and two quick changes make one send of the whole set.
  - In the browser: the account started empty and got 17 settings when the editor opened. Changing the snap distance to 16 px saved 16 to the account. With the browser copy set back to 4 px, a reload showed 16 px and stored 16 locally.

## Smoother speed ramps (v1.250.3)
- **How:** the Ramp steps list adds 40. `rampSpeed` now refuses a step count that isn't a whole number from 2 to 40, or a missing target speed.
  - Found in the browser check: before the rebuild, the list had no 40, so the scripted choice gave 0 steps. The ramp then made one piece at 4×, because 0.5 / 0 is Infinity, clamped to the top speed.
- **Checked:**
  - Tests: 40 pieces on a 20 s clip using the same source, refused on a 7 s clip, and refused for 0, NaN, 1, 2.5 and 80 steps.
  - In the browser: a 40-step ramp from 1× to 2× on a 10 s clip gave 40 pieces (1.0125× to 1.9875×) ending at 6.93 s. Its export finished in 9 s and is 6.93 s long.

## Markers in any colour (v1.250.2)
- **How:** the timeline and the server already took any `#rrggbb` colour, so only the editor changed. Each marker gets a colour picker, and the menu adds a "Custom" entry for a colour outside the five names (`markerColorName`).
- **Checked:**
  - Tests: a purple marker keeps `#8b5cf6` and is named "Custom", and named colours are found whatever the case.
  - In the browser: a stored purple marker showed "Custom" with a purple swatch. Picking teal for the other one saved `#14b8a6` and turned its flag on the ruler teal.

## How quiet a voice still ducks the music (v1.250.1)
- **How:** `Clip.duck_sense` is "high", "usual" (default) or "low". It sets the ducking compressor's threshold to 0.006, 0.02 (as before) or 0.06, and works with any depth.
- **Checked:**
  - Tests: a real WAV export with a soft 1 kHz "voice" at 0.04, just over the usual threshold. Usual dipped the 220 Hz music 2.1 dB, high 10.6 dB and low 0.0 dB.
  - In the browser: the "When" picker showed "A normal voice" and saved "high" when changed.

## How far music ducks (v1.250.0)
- **How:** `Clip.duck_depth` is "light", "full" (default) or "deep".
  - Full is the old compressor, unchanged.
  - Deep runs the compressor twice from the same voice, so the dip in dB doubles.
  - Light splits the clip, ducks two thirds and mixes a third back in un-ducked. With no voice they add back to the clip. Under a voice the dip is about half and never past 9.5 dB.
  - The preview builds the same three levels from its fixed stand-in (0.35): 0.57, 0.35 and 0.12. The panel shows the picker once "Lower under speech" is ticked.
- **Checked:**
  - Tests: a real WAV export with a 220 Hz "music" tone under a steady 1 kHz "voice" at 0.5. Full dipped 20.2 dB, deep 40.4 and light 8.0, measured on the tone alone. With no voice, none of them changed the music.
  - Along the way: FFmpeg's `sine` source is 1/8 amplitude before any volume. Probes that forgot this put the voice under the ducking threshold and showed almost no dip.
  - In the browser: the picker showed "Usual" for an existing ducked clip, and choosing Deep saved "deep".

## Darker blurred backdrop (v1.249.2)
- **How:** `Fx.bg_dim` (0–0.9, default 0). The export scales the backdrop's red, green and blue by `1 − bg_dim` after the blur, and the preview adds CSS `brightness(1 − bg_dim)`.
- **Checked:**
  - Tests: at 50% the backdrop's green went from 255 to 128, and the picture's own green stayed above 200.
  - In the browser: the slider read "50%", the backdrop's style became `blur(70px) brightness(0.5)`, and 0.5 was saved. The blur slider read "100".

## Adjustable backdrop blur (v1.249.1)
- **How:** `Fx.bg_blur` (0–100, default 40). The export blurs the 1/8-size backdrop copy with sigma `bg_blur / 8` (the old fixed sigma 5 was 40), and skips the blur at 0. The preview's CSS blur is `bg_blur × 0.7` px (40 gives the old 28 px). The panel shows the slider only with that fit.
- **Checked:**
  - Tests: on a square canvas, the backdrop's red past the red/green edge is 0 at strength 0, 69 at 40 and 105 at 100. The sharp picture is unchanged.
  - In the browser: the slider showed the saved 8, and moving it to 100 changed the backdrop from blur(5.6px) to blur(70px) and saved 100.

## Other tracks can follow a speed ramp (v1.249.0)
- **How:** `rampSpeed(..., others)` moves clips that start at or after the ramped clip's old end, on every other unlocked track, by the change in length. With a faster ramp it first checks each such track: if a clip there runs across the old end (or the moved clips would go before 0), the whole ramp is refused. The panel has an "All tracks follow" box (off by default, not remembered).
- **Checked:**
  - Tests: an audio clip after the end moves by the change in length, one before it stays, a locked track stays, a slower ramp pushes later, and a faster ramp is refused when a clip runs across the end.
  - In the browser: a 2× ramp on a 3 s clip ended at 2.079 s, and a title on another track moved from 3.5 s to 2.579 s.

## Speed ramps that change late or early (v1.248.0)
- **How:** `RampCurve` gains "in" (change late) and "out" (change early). `rampSpeed` takes each piece's share from `curveAt`, the keyframe curves, so smooth is the same smoothstep as before. The Ramp curve list has the two new choices.
- **Checked:**
  - Tests: late holds at 1.0003 for the first piece and ends above 2.7, early is past 2.7 by the sixth piece, both keep rising, and the source used stays the same.
  - In the browser: "Change late" from 1× to 2× on a clip made 10 pieces at 1.00, 1.00, 1.02, 1.04, 1.09, 1.17, 1.27, 1.42, 1.61 and 1.86.

## Boxed spoken-word captions keep their effects (v1.247.0)
- **How:** when a boxed caption has a glow, 3D sides or a soft shadow, each moment gets the box alone first, on the lowest layer: style `c{k}` with see-through letters, faded and turned like the caption. The glow, sides, soft shadow and caption are then drawn with a second, box-free style, `c{k}n` (the outline and the sharp shadow are as without a box). A plain boxed caption is still one event.
- **Still not done:** line spacing under a box (one box per line would differ from the preview's single box).
- **Checked:**
  - Tests: the events (box first in `c0` with clear letters, then glow and sides in `c0n`), and a real export where a grey box keeps its whole area and a cyan glow shows over it (1990 cyan pixels against 0 without a glow), with the spoken word still yellow.
  - In the browser: a navy-boxed caption with a pink glow and purple 3D sides matched its export frame. The panel note no longer appeared.

## Coloured, soft shadows (v1.246.0)
- **Timeline:** `shadow_color` (default black) and `shadow_blur` (0–30 px on 1080 high).
- **Export (titles):** a sharp shadow is drawtext's own, now in its colour at 75%. A soft one is its own layer: the letters in the colour at 75%, moved by the shadow, blurred (sigma = half the softness), laid just under the letters. The title's tile is padded for it.
- **Export (captions, libass):** the shadow colour goes in the style's BackColour. A soft shadow is one more copy on the 3D-sides layer, after the sides: moved, 75% (scaled by the fade), blurred like the glow.
- **Preview:** `textShadowCss` uses the colour at 75% (it was 80% black) and the softness as the CSS blur. The panel has Shadow colour and Softness under Shadow. Copy look and templates carry and reset them.
- **Checked:**
  - Tests: real exports (no quota) with a red shadow at 189 of 255 (75% would be 191). A soft one spreads wider (1330 pixels against 1001) and fainter. A caption's soft shadow is about the same as a title's, and a black one shows no red.
  - In the browser: a soft pink shadow on a title and on a caption matched the export frame. The panel showed the saved colour and softness.

## Spoken-word captions move sideways and turn (v1.245.0)
- **Export (libass):** each event is placed at `offset_x` across and turned with `\frz` (clockwise in the timeline, so negated). Every copy (glow, 3D sides, spaced lines) turns about the caption's own middle (`\org`), so they turn together. Angle keyframes cut the events at every frame between the first and last key. `angle_at` works the angle out in Python with the keyframes' move shapes.
- **Preview and editor:** `asCaption` keeps the angle and keyframes (it still drops sway and breathe). `textShiftX`, `dragTitle` and `nudgeTitle` no longer pin captions to the middle. The Sideways slider is enabled, and the turn handle and the turn panel show for captions too.
- **Checked:**
  - Tests: the events (place, `\frz` and `\org` on every copy, an event per frame while turning, with the curve). A real export of a caption turned 90° and moved a fifth right matched the same title drawn by drawtext: centre 448 against 447.5 px, size 14×83 against 13×82.
  - In the browser: a turning, moved caption with 3D sides matched its export frame. The handle, turn keyframes and enabled sideways slider showed, and a 90 px drag moved it 0.15 across.

## Keyframe move shapes (v1.244.0)
- **Timeline:** `curve` on Keyframe and SpinKey ("", in, out, back). `ease` still means smooth, so older projects don't change; `shape()` gives the effective one.
- **Export:** `CURVES` FFmpeg expressions in `_interp`: cubic in, cubic out, and ease-out-back for overshoot (the same constant as the title pop). An overshooting opacity is clipped to 0..1.
- **Preview:** `curveAt`/`shapeOf` give the same maths. The keyframe list and the title-turn list have a "Move" choice (Steady, Smooth, Speed up, Slow down, Overshoot); Smooth keeps writing `ease`.
- **Checked:**
  - Tests: each FFmpeg curve matches its Python twin. Real exports: a quarter of the way into a fade, "speed up" was red 250 and "slow down" 102. An overshooting slide's left edge reached 332 px (333 predicted) and settled at 320.
  - The web tests cover the curves, the fields written, the overshoot clamp and turns.
  - In the browser: an overshooting clip's export frame at 1.63 s matched the preview. The panel listed the five choices, and picking "Slow down" saved `curve: "out"`.

## Line spacing on spoken-word captions (v1.243.0)
- **How:** ASS has no line spacing, so a spaced multi-line caption (no box) has each line as its own event, trimmed and centred on its own place. Lines are one font size apart plus the spacing, about the old middle; one font size is libass's own line step, measured.
- **Unchanged:** a caption without spacing stays one event, as before. Boxed captions aren't split: one box per line would differ from the preview's single box, and would overlap where the spacing is negative.
- **Checked:**
  - Tests: the events (a line each, the highlight on the right line, 100 px apart at size 60 with spacing 40, no split with a box). In a real export, the lines move apart as much as a title's: +20 px for spacing 60 and −9 (title −10) for −30, at 360 high.
  - Two older checks in that test file looked for a colour code libass never writes, so they could never fail. They were fixed and pass.
  - In the browser: "Wide / lines" with spacing 120 matched its export frame. The panel note appeared with the box on ("leaves out the line spacing") and went away with it off.

## 3D spoken-word captions (v1.242.0)
- **Export:** each libass caption event gets one copy per 3D step on its own layer, between the glow and the caption (layers per clip: outer glow, glow, 3D sides, caption). Each copy is moved by that step (scaled with the caption's zoom) and drawn all in the step's shaded colour, with no shadow. Within the layer the farthest copy is written first, so it ends up underneath. A box covers the sides, so none are drawn with one.
- **Checked:**
  - Tests: the events (order, steps of 4, 3, 2, 1 px, colours, none with a box), and a real export compared with the same title drawn by drawtext: 1528 red side pixels against 1545, and the sides' centre within 3 px.
  - In the browser: "Deep words" with shaded 3D and a highlight matched its export frame.

## Glowing spoken-word captions (v1.241.0)
- **Export:** each libass caption event gets a copy underneath on its own layer. The copy is the whole line in the glow colour (the spoken word too), with no shadow, a border of 0.4·√glow and a blur of 0.5·glow. An outer colour adds another copy with twice the blur below that. Events are written lowest layer first, and the caption itself moved to layer 2. A box hides the glow, so none is drawn with one.
- **Tuning:** the sizes were measured against drawtext's glow on the same title at glow 10, 30 and 60. The total glow brightness was within about 20%; a linear border was right at one size and wrong at the others.
- **Checked:**
  - Tests: the ASS events (layers, colours, blur, none with a box), and a real export where the caption's cyan glow covers 1700 pixels against the title's 1606, with the spoken word still yellow on top.
  - In the browser: "Glowing words" with a highlight and a two-colour glow matched its export frame.

## Two-colour glow (v1.240.0)
- **Timeline:** `glow_outer` on titles (empty = none).
- **Export:** a second blurred layer in that colour, twice the glow's blur, under the glow. It is strengthened 4× rather than 2×, because spread that wide it was measured at only about 8 of 255.
- **Preview:** `textShadowCss` adds the halo as a shadow twice as wide, laid twice to match. The panel has "+ Outer colour" and a "Neon duo" look; the other neon looks clear it, and so do templates.
- **Checked:**
  - Tests: an export where the red outer halo lies further from the letters than the cyan glow (mean distance 64 against 54 px), and colour validation. The CSS and the looks are tested too; 317 web tests pass.
  - In the browser: "NEON DUO" in the preview matched its export frame, and the panel showed the outer colour control.

## Drag pictures and video on the preview (v1.239.0)
- **Web:**
  - `placeBox` gives where a clip's frame is from its keyframes.
  - `nudgeTitle` is split out of `dragTitles`, and `moveSet` moves a set of clips by (dx, dy): titles nudged, video and pictures shifted through `shiftPlace`.
  - On the page, `onPlaceDown` on the preview frame picks up the selected video or picture when the press lands inside its box and not on a title. It moves the selection, or the clip's group, with a tip showing how far, Shift locking one direction.
- **Checked:**
  - Tests: the box of a full-frame and of a picture-in-picture clip, a set moved together (title along, audio left, locked track left), and no change for no move. 317 web tests pass.
  - In the browser: with the small video selected, a drag on the empty part of the frame changed nothing (Undo stayed off). A drag inside it moved it by (−0.2, +0.2), to (0.05, 0.0), with its grouped caption, saved at (0.05, 0.25).

## Burst: words pop in (v1.238.0)
- **Timeline:** `in_style` takes "burst" (titles only).
- **Export:** `_rise` handles both "rise" and "burst" on the same word tiles and times. A bursting tile fades in over the first 30% of its time. It is scaled every frame (`scale` with `eval=frame`) by `burst_scale`, the same "ease out back" as the title zoom, and placed with `overlay` so the word's middle (`word_centres`) stays put. FFmpeg's `scale` with per-frame sizes was tried first: `pad` rejects changing sizes, `overlay` takes them.
- **Preview:** `riseWords` gives each word a scale too (`burstScale`). Word spans scale about their middle, and a boxed title's tiles scale about their word's middle.
- **Checked:**
  - Tests: an export where word 2 is 12 rows tall while growing, 22 past full size and 20 settled, about the same middle row, with word 3 not yet in and word 1 settled. The curve, the word middles, and the preview's times and curve against the export's. 316 web tests pass.
  - In the browser: "POP THESE WORDS" at 1.02 s, and a boxed "BOXED / BURST" at 4.40 s, matched export frames. The panel lists "✺ Burst (words pop in)".

## Groups move together on the preview (v1.237.0)
- **Web:** `dragTitles` moves the video-track clips in the set by the lead title's own move (after its snapping), through a new `shiftPlace`. It shifts every keyframe's x and y, or adds one at the clip's start when there are none, within ±2.
- **API:** only the `group` field's description changed.
- **Checked:**
  - Tests: a still picture gets a keyframe at the title's offset, a moving clip keeps its motion shifted, audio is untouched, and a drag that doesn't move adds nothing. The older drag test now expects the video to come along. 315 web tests pass.
  - In the browser: dragging "GROUP ME" up and left took the video behind it along. The saved project held the title at (−0.22, −0.24) and the video's keyframe at the same, with the music unchanged.

## Group any clips (v1.236.0)
- **Web:** `groupTitles` became `groupClips`, which takes any clip on an unlocked track. The panel button reads "Group N clips", and the messages and the shortcut list say clips. A preview drag of a mixed group moves its titles only (`dragTitles` skips other clips), and its tip counts titles.
- **API:** no change; a clip's `group` was already free text.
- **Checked:**
  - Test: a video, a music clip and a title grouped, a click on the title picks up all three, they move together, a locked track's clip is left out, and ungroup works. 314 web tests pass.
  - In the browser: three clips selected with Ctrl-clicks, Ctrl+G said "Grouped 3 clips", and a drag of the music alone moved all three to 1.533 s. The saved project held "+vid" on the music and the title. Alt-click picked the video alone, and Ungroup showed for the group.

## Shaded 3D titles (v1.235.0)
- **Timeline:** `extrude_shade` (0–1, default 0) on titles.
- **Colours:** `TextSpec.extrusion_colors()` (API) and `extrusionColors()` (web) give each side layer's colour, farthest first. The side colour is scaled towards black by `shade × layer / layers`. The web rounds halves to even, as Python does, so both give the same hex.
- **Export:** the renderer draws each side layer in its own colour, its outline too. **Preview:** `textShadowCss` uses the same colours. **Panel:** a "3D shade" slider (0–100%) shows when a title has depth. `restyleTrack` and templates carry the setting.
- **Checked:**
  - Tests: the same colours from both sides, the limits, and an export where unshaded sides stay bright red to the far end while shaded ones drop to 135 or less there. That export test has its own account, because the other effect tests already use the free plan's 10 exports. 313 web tests pass.
  - In the browser: a "DEEP 3D" title at 90% shade matched its exported frame. The slider moved the preview from one colour (0%) to 16 shades, down to rgb(25, 9, 3).
- **Docs:** corrected the stale known-issue lines about font uploads.

## Tab stays in the font details panel (v1.234.0)
- **Web:** the details panel's capture-phase key listener also handles Tab. From the last control, Tab wraps to the first, and from the first (or from outside), Shift+Tab wraps to the last. Only visible, enabled controls count.
- **Checked in the browser:** six Tabs then three Shift+Tabs visited Close, Add to favourites, Licence text, Source and back round, never the page behind.

## Font details panel behaves like a panel (v1.233.0)
- **Web:** `Details` in `components/FontLibrary.tsx`:
  - a dimmed backdrop that closes it on click, with a non-passive wheel listener so the list behind can't scroll;
  - `overscroll-contain` on the panel;
  - a capture-phase Esc listener on window, so Esc closes the details before the editor's picker sees it;
  - autofocus on the close button, and focus restored to the opener on close.
- **Checked in the browser:**
  - On the font library page: backdrop shown; the wheel over it moved nothing, while the same wheel scrolled the list 500 px with the details closed; Esc and a backdrop click each closed it.
  - In the editor's font picker: Esc closed only the details, with focus back on the Barlow card, and a second Esc closed the picker.

## Radial gradients on titles (v1.232.0)
- **Timeline:** `gradient_dir` takes "radial".
- **Export:** FFmpeg's `gradients` filter, `type=radial`. `renderer.gradient_radial` gives the block's middle and a point at half its diagonal, CSS's "circle farthest-corner". That point is kept inside the frame, the way with the most room, because FFmpeg mishandles one on or past the edge (measured: a point at x=W gave a radius of 15 px instead of 112).
- **Preview:** `radial-gradient(circle farthest-corner at 50% 50%, …)`. The panel has a fourth "Runs" button, ◎ "Out from the middle".
- **Checked:**
  - FFmpeg's radial geometry was measured first (the radius is the distance to the second point).
  - Tests: an export with red in the middle of the word and blue at both ends; the point at the half-diagonal and inside the frame; the CSS. 312 web tests pass.
  - In the browser, a three-colour radial title and a boxed two-line one matched export frames. The panel showed the radial button selected.
  - The API contract was regenerated.

## Boxes rise with their words (v1.231.0)
- **Editor:** while a boxed title rises, its box background is turned off and drawn as tiles instead.
  - `riseTiles` in `lib/timeline.ts` cuts them as the export's `rise_tiles`: per line, a band between the half-way points to the neighbouring lines; across it, one tile per word, cut half-way through the space after each word, the ends reaching the box's edges; a line with no words is one still tile.
  - `riseBox` measures the words in the box, builds the tiles in a holder React leaves empty, and gives each tile its word's lift and opacity. Each tile shows its slice of the same box background.
- **Checked:**
  - A web test of the tile rule. 312 web tests pass.
  - In the browser, a boxed two-line title matched export frames at 0.8 s ("WORDS" and its part of the box half in) and 1.5 s (the box split between "RISE" and "UP", with "UP"'s part still rising).

## Boxes fade in with their letters (v1.230.0)
- **Editor:** while a title fades letter by letter, its box span measures each line's letters (left, right, middle) and puts `letterMask` on itself. That is one `mask-image` band per line, as the export's `_letters` mask: a stop per letter at (j + 0.5)/n of the way across the line, carrying `letterFades`' value. Beyond the line, the box follows the first or last letter.
  - So the box and letters fade together, and the letters no longer fade on their own.
  - A gradient title's overlay takes the same mask.
- **Checked:**
  - A web test of the mask: stops, bands meeting half-way between lines with letters, an empty line skipped. 311 web tests pass.
  - In the browser, a boxed two-line title fading in at 0.8 s matched the export frame: the box comes in with "BOXED LETTE" and the second line hasn't started. A boxed gradient title near 3.8 s faded box and gradient together.

## Thumbnails taken mid-transition show the right frame (v1.229.0)
- **API:** `thumbnail.window_timeline` shifts the chosen moment to time 0 for speed, which restarts each clip's own clock. It now returns None (render from the start and seek, as for reverse and keyframes) when a clip on screen at that moment depends on its clock (`_clocked`):
  - coming in or going out right then;
  - a title with a loop, angle keyframes or spoken-word times.
  - Clips that start at or after the moment are shifted as before.
- **Checked:**
  - A test of the window rules (half wiped in, half slid out, a loop, angle keys, starting right there, settled, starting later). 16 thumbnail tests pass.
  - In the browser: a thumbnail at 0.73 s of a title wiping in over 1.6 s showed it half wiped in, as the editor did. Before the fix the title was missing.

## Thumbnails in your title fonts (v1.228.0)
- **API:** `POST /projects/{id}/thumbnail` takes `font` (validated as a title's font: installed family, `gf-` library or `up-` uploaded) and `bold`.
  - `thumbnail.title_specs` puts them on the title and subtitle, and wraps with `font_width(file)`: the font's own advance widths (`renderer.advances`), or the old estimate without a font.
- **Editor:** a "Thumbnail font" picker and a Bold button in the thumbnail form. It lists the installed families, plus library and uploaded fonts used by titles in the project.
- **Checked:**
  - Tests: both lines carry the font; every wrapped line fits by the font's measured widths (Arial Black and Impact); Arial Black measures wider than Impact; no font keeps the default; an Impact thumbnail differs from the default; unknown or malformed font names give 422. 15 thumbnail tests pass.
  - In the browser: Impact + Bold from the form made a thumbnail drawn in Impact.

## Soft wipe edges in the preview (v1.227.0)
- **Editor:** `clipWipe` in `lib/timeline.ts` returns CSS masks (`mask-image` gradients, applied with `maskCss`) instead of `clip-path` insets. The stops are the export's `_wipe_masks`:
  - a straight wipe fades from e−1.5% to e;
  - a colour band rises over 1.5% after e−30% and falls over the last 1.5% before e;
  - a circle's radius is measured from the centre to the farthest corner, as the export's `rmax`.
  - Used for titles, a title's gradient overlay, the colour band, and video clips.
- **Checked:**
  - Web tests for a wipe in and out, the band and what shows behind it, the circle, and `maskCss`. 310 web tests pass.
  - In the browser, the title carried the mask, a soft edge about 5 px wide on a 312 px title. A wipe at 0.8 s and a colour band near 2.8 s matched export frames by eye.
  - Also checked this round: the word-by-word rise's timing matches the export's, so the known issue logged in v1.226.0 was withdrawn.

## Gradient titles keep their gradient while words rise and letters fade (v1.226.0)
- **Editor:** while a gradient title rises or fades in pieces, the gradient overlay draws the same pieces, with the same motion and opacity.
  - Each piece is painted with a slice of the one gradient: `gradSlice` sizes the gradient to the whole block and shifts it by where the piece sits before any motion. The export also moves and fades pieces of the finished, gradient-filled title.
  - The plain letters under those pieces are see-through, so a half-faded piece shows the gradient dimmed rather than greyed by white letters below. The export draws no letters under a gradient either.
- **Checked:** in the browser, a two-line diagonal gradient title rising word by word and an across gradient fading letter by letter, compared with export frames at the same times. Colours matched mid-motion and when settled.
  - Rise timing was also compared word by word: at 0.83 s both draw the second word at 54% and the third at 4%, so the preview's times are the export's.

## Gradient titles keep their gradient while they wipe (v1.225.0)
- **Editor:** the gradient overlay over a title's letters is no longer hidden during a wipe; it takes the same `clipPath` (`clipWipe(...).show`) as the title.
- **Checked:** in the browser, three gradient titles mid-wipe (plain wipe right at 0.8 s, colour-band wipe on a boxed title at 2.8 s, circle at 4.8 s) were compared with frames of the export at the same times. The gradient, the cut edge and the white band matched.

## Group and ungroup titles (v1.224.0)
- **Timeline:** a group made by hand is marked in `Clip.group` with a leading "+" (`+<title id>`); a template's layers keep the bare id.
  - `groupHead`, `groupOf`, `groupTitles` and `ungroup` in `lib/timeline.ts`. `layersOf`, and so restyling, still match only the bare id, so a restyle never removes hand-grouped titles.
  - `pasteGroup` keeps the "+" when it points pasted titles at the pasted lead.
- **Editor:** "Group N titles" and "Ungroup" in the panel for several clips, Ctrl+G and Ctrl+Shift+G, and both in the shortcut list.
- **Checked:**
  - A web test: grouping, the "+" mark, two restyles leaving a hand-grouped title alone, joining a template's set, copying a group, ungrouping. 310 web tests pass.
  - In the browser: two titles grouped with Ctrl+G; a later click on one picked up both, with Ungroup shown; after Ungroup a click picked one; the saved project held `+c`.

## A template's layers stay one group (v1.223.0)
- **Editor:** `groupOf` in `lib/timeline.ts` gives a title and the layers whose `group` is its id (title first, unlocked tracks only). The preview's `onTitleDown` and the timeline's `onClipDown` select that set on a plain click and drag it as one.
  - A set picked up by that click isn't narrowed when the mouse comes up. The next click on a member narrows to it. A title already selected on its own stays so, so a third click edits its words.
  - Alt-click skips the group. The shortcut list says so.
- **Checked:**
  - A web test of `groupOf`: from the title or any layer; a plain title alone; a locked layer left out; a layer whose title was deleted stands alone. 309 web tests pass.
  - In the browser, on a Broadcast lower third:
    - one click on the role line selected 2 clips, the second narrowed to it, the third opened its words;
    - a fresh drag moved the title and role line by the same 119 px, leaving the caption alone;
    - on the timeline, a click selected both and Alt-click the role line alone.

## Template cards show the export's box (v1.222.0)
- **Editor:** the ink measuring moved into a shared hook, `useInk` in `lib/useInk.ts`, used by the editor's preview and the gallery's cards (`Preview` in `components/TextTemplates.tsx`). Cards draw their box with `boxBlockCss`, and a gradient on an inner block of its own, so the box isn't clipped to the letters.
- **Checked:** in the browser, every boxed card in Titles, Lower thirds and Subtitles drew a clean box (Boxed headline, Special report, Broadcast's navy and gold tabs, Frosted, Soft box, Pastel, Typed). 308 web tests pass.

## Title boxes the export's size (v1.221.0)
- **Editor:**
  - `measureInk` (canvas `measureText` in the title's font at 100px) gives the first line's ink above the baseline, the last line's below it, and the font's ascent and descent. The editor page caches it per font and words, and measures again when web fonts finish loading.
  - `exportBox` gives drawtext's box: padding (automatic: a quarter of the size) beyond the letters, and the ink height with the lines spaced by the font's height plus line spacing.
  - `boxBlockCss` makes the boxed words one inline block, padded at the sides by the export's padding, with the box painted as a centred band of the export's height. The band can be shorter than CSS's line boxes.
  - The gradient overlay uses the same block and padding.
- **Checked:**
  - Measured on 720p exports against the preview (x, y, width, height):

    | Title | Export | Before | After |
    |---|---|---|---|
    | "Box Size" | 491, 319, 297 × 81 | 488, 314, 303 × 89 | 492, 319, 296 × 83 |
    | "Georgia gy" | 502, 322, 276 × 75 | 499, 324, 283 × 71 | 501, 321, 278 × 78 |
    | Two lines | one box, 187 × 95 | two boxes | one box, 187 × 94 |

  - A boxed two-line gradient title's overlay sits on the same pixels as its letters.
  - Web test of the sizing; 308 web tests pass.

## Multi-line gradients in the preview (v1.220.0)
- **Editor:** the gradient overlay (`gradient-letters` in the editor page) is one inline block for titles without a box, so CSS lays one gradient over every line, as FFmpeg's `gradients` does over the block. Boxed titles keep the inline overlay, because the box's padding places their first and last lines.
- **Checked in the browser:** two-line titles running across, down and diagonally looked the same in the preview and the export. Measured with ranges, each line of the overlay sits on exactly the same pixels as the title's own letters. 307 web tests pass.

## Gradients across and diagonally (v1.219.0)
- **Timeline:** `TextSpec.gradient_dir` is `down` (the default), `across` or `diagonal`. It's in the editor's `TEXT_DEFAULTS`, and the server test that compares the two lists covers it.
- **Export:** `gradient_line` in `renderer.py` gives the start and end of FFmpeg's `gradients` over the text block: its width from the layout, its height from the lines. The diagonal follows CSS's "to bottom right" (through the middle, square to the bottom-left to top-right diagonal, 2wh/√(w²+h²) long).
- **Editor:** `gradientCss` uses `to bottom`, `to right` or `to bottom right`. The title panel shows three arrow buttons once a gradient has two colours.
- **Checked:**
  - `test_gradient_direction.py` (real exports, an account of its own because the free plan's 10 exports a month are shared within a test file): red left and blue right across; red top left and blue bottom right diagonally.
  - A unit test of `gradient_line` against CSS's geometry, and a web test of the CSS. 307 web and 464 server tests pass.
  - In the browser: ACROSS, DIAGONAL and DOWN looked the same in the preview and the export.

## Title defaults match the export (v1.218.0)
- **Editor:** `TEXT_DEFAULTS` in `lib/timeline.ts` lists every title setting whose server default (`TextSpec`) isn't empty. `normalize` fills them in when a project opens, where a setting is missing or null.
- **Checked:**
  - A web test: a bare title gets the box, size, place, colour and box solidness; settings that are there stay.
  - A server test reads `TEXT_DEFAULTS` from the editor's source and checks it names every non-empty `TextSpec` default with the same value, so the two can't drift apart.
  - 306 web tests pass.
  - In the browser: two captions saved without `box` now show on their box in the preview, as the export showed them.

## Try one template after another (v1.217.0)
- **Timeline:** clips have an optional `group` (server `Clip.group`, at most 64 characters): the id of the title a template layer came with.
  - `addLayers` sets it. `restyleWithLayers` removes the title's earlier layers (`layersOf`, unlocked tracks only) before adding the new ones.
  - `duplicateClip` and `pasteClip` drop it. `pasteGroup` points pasted layers at the pasted title when the title came too, and drops it otherwise.
- **Checked:**
  - Web tests: two restyles leave one set; a single copy of a layer survives a restyle; a group copy's layers follow the copied title. 305 web tests pass.
  - A server test: `group` is kept on save and limited in length.
  - In the browser: a title restyled with Executive, then Broadcast, ended with only Broadcast's "Senior Correspondent" line, and the saved project held its link to the title.

## Restyle a title with a whole template (v1.216.0)
- **Editor:** `restyleWithLayers` in `lib/textTemplates.ts` restyles one title (`applyTemplate`) and then adds the template's layers with `addLayers`, which `addFromTemplate` now shares. `layerLook` places a layer from the main title's final position, sideways place and lining up. `pickTemplate` selects the title and its new layers. Titles with word timings (subtitle lines) get the look only.
- **Checked:**
  - A web test: words, timing and turn are kept; each layer is on its own track, ends with the title and is placed from it; subtitle lines, templates without layers and locked tracks are left as they were. 304 web tests pass.
  - In the browser: a plain title restyled with "Executive" said "with 2 more layers to fill in". The role line and rule went onto two new text tracks, all three were selected, and the preview showed the lower third in place.

## Spoken-word captions come in and go out (v1.215.0)
- **Export:** `caption_motion` in `renderer.py` gives a caption's opacity, shift, size and blur at any moment, point for point with the editor's `clipMotion` and `blurAt` on `asCaption`.
  - `highlight_ass` cuts a caption's events into one per frame while it comes in or goes out. Each event gets its own `\pos`, `\1a`/`\3a`/`\4a` (scaled from each part's own see-through-ness, so a box keeps its own), `\fscx`/`\fscy` and `\blur`.
  - Frames where the caption is fully clear (flicker off, the first frame of a fade) are left out.
- **Editor:** `CAPTION_IN`/`CAPTION_OUT`, `isSpokenCaption` and `asCaption` in `timeline.ts`. The preview animates captions with them. The panel lists only those styles and hides turning for captions.
- **Checked:**
  - `test_highlight.py`: per-frame events, slide positions, box see-through-ness, flicker, zoom, blur, and no extra codes without motion.
  - A real export: a caption sliding up is lower and fainter 0.2 s in, and fainter going out.
  - A web test for `asCaption` (303 web tests pass); 32 caption and motion tests pass.
  - In the browser: a caption sliding up and fading, and another popping in and blurring out, looked the same in the preview and the export at 0.2, 1.0, 3.15 and 5.2 s.

## A template's layers stay together (v1.214.0)
- **Editor:** `pickTemplate` selects every layer it adds (`setMore`). In `onTitleDown`, a title that is one of several selected titles drags the whole group with `T.dragTitles`. The clicked title moves as a single title would (snapping included), and the others move by the same amount. A click without moving selects just that title.
- **Checked:**
  - A web test for `dragTitles`: the same move for each title, the spacing kept when the lead snaps to the middle line, and video clips and locked tracks left alone. 302 web tests pass.
  - In the browser: adding "Editorial" said "3 layers, selected together" and the panel said "3 clips selected". Dragging the title 100 px down moved all three by 0.3 of the height (the saved positions match exactly), while an identical older copy stayed put.

## Natural AI voices: Kokoro through sherpa-onnx (v1.213.0)
- **Engine:** `aiaudio.KokoroEngine` runs `data/tools/sherpa/bin/sherpa-onnx-offline-tts.exe`, one run per voiceover, with the sherpa-onnx Kokoro v1.0 voice pack in `data/models/kokoro` (`model.onnx`, `voices.bin`, `tokens.txt`, and the US and UK word lists).
  - `KOKORO` maps the 27 English voices to their speaker numbers, read from the model's own `id2speaker` list. Each voice has a description and "good for" uses. Speed is passed as `--kokoro-length-scale`.
  - The kokoro-onnx path (`scripts/setup-gpu.ps1`) is still used when the sherpa files aren't there.
- **Text:** `speechtext.prepare` turns the script into plain ASCII, writes numbers out as words, and splits or spells unknown words. A word still unknown gets sound symbols from its spelling (`sounds_like`), written to a per-job `more-words.txt` that is passed before the main word list. Without this, the program silently skips any word it doesn't know.
- **Web:** a "Good for" select (`VOICE_USES`, `voicesFor`) narrows the Accent and Voice lists and sets the pace. The chosen voice's description is shown under the controls.
- **Checked:**
  - `test_speechtext.py`: numbers, punctuation, splitting, names, the program's arguments and the voice list. A web test covers `voicesFor`.
  - One test line was made with all 27 voices and transcribed with Whisper base.en. Every word was right, except "you are" heard as "you're" for 3 voices.
  - Speed on this laptop: about 2.2 s of work per second of speech.
  - In the browser: chose Motivation, then Fenrir, then "Make and add". The voiceover (6.7 s) went into the project. Whisper heard every word, with "100%" spoken; the name Nkechi was heard as "and catchy" (a name Whisper doesn't know, but spoken).

## Text templates (v1.212.0)
- **Editor:** a "Templates" button opens `TextTemplates.tsx`, with 35 templates from `lib/textTemplates.ts` in six groups. A pick adds the template at the playhead (`addFromTemplate`; each layer goes on its own free text track, a little later than the last, and they all end together). With a title selected, a pick restyles that title or its whole track instead (`applyTemplate`; only the main layer is used, and words and timing are kept).
- **Title settings:** `letter_spacing`, `align`, `box_color`, `box_opacity` and `box_pad`, in `timeline.py` and `timeline.ts`, with the panel's "Line up", "Letter spacing" and box controls.
- **Export:** `TextLayout` in `renderer.py` measures spaced letters from the font itself. A spaced title is drawn letter by letter (drawtext has no spacing), with one `drawbox` behind the block. Alignment moves the block, and `text_align` lines up the lines. Highlighted captions get the box colour and spacing through libass.
- **Fixed:** the colour-wipe band is limited to the title's box, so it no longer stays on screen after the wipe.
- **Checked:**
  - Web: 300 tests pass. API: the full suite passes (450), plus a new spacing/alignment/box test that also covers boxes on moving titles (it failed before that fix).
  - In the browser, the gallery's six groups were checked by eye. Every template was exported in one 175 s test video, and one frame of each was checked. Lower thirds, rules, spaced capitals, boxes and glows all draw.

## Change a title's words on the preview (v1.211.0)
- **Editor:** `editing` state holds the title being changed. A click without moving on the already-selected title, or a double-click, calls `editTitle`. The title then shows a `title-editor` textarea in its place, in its own font, size, colour and turn, at full opacity and without blur so it can be read mid-animation. `finishEdit` commits `cleanTitleText(text)` once (plain line breaks, at most 500 characters, a blank title kept as one space). Ctrl+Enter, blur or selecting another clip keep the words; Escape cancels. Locked tracks don't open.
- **Checked:**
  - A web test for `cleanTitleText` (295 web tests pass).
  - In the browser, on "Transition test": a second click opened the words selected, and typing then Ctrl+Enter changed the title and the panel. A double-click then typing then clicking away kept the words. Escape threw away a change. The saved project held the right words, and the title was put back to "Fade in".

## Resize titles by their corners (v1.210.0)
- **Editor:** four `resize-handle` squares on the selected title's box (inside the turned box, so they turn with it). `onResizeDown` measures the pointer's distance from the title's centre, and `cornerSize` scales the size by the ratio of the new distance to the starting one, rounded and kept within 8 to 400. It is a draft while dragging and one change on release. No API change: `size` was already 8 to 400.
- **Checked:**
  - A web test for `cornerSize` (grow, shrink, the limits, a click on the centre).
  - In the browser, the "Transition test" title showed handles on its fitted box, and dragging a corner changed its size from 110 to 146, saved.

## Letters fading one by one; dragging titles anywhere (v1.208.0, typography phase 4c)
- **Letters:**
  - `in_style` and `out_style` "letters" (titles only).
  - Export: `_letters` builds one geq mask with a band per line. Across a line, the position is turned into a letter number (spread evenly over the line's width), and that letter's fade from `letter_time` sets the mask (quarter-size, enlarged, multiplied into the title's transparency).
  - Preview: `letterFades` gives the opacity of each character on the same times.
- **Dragging:** `dragPlace` returns a position and a nudge for any spot between 3% and 97% of the height. It keeps the anchor while the nudge fits ±50%, otherwise it moves to the nearest anchor (the centre stays the same), and it snaps within 1.5% of a line. `placeLabel` is the tip.
- **Checked:**
  - `test_canva_motion.py::test_letters_fade_one_by_one` checks an export: the left letters are in and the right ones not yet at 0.5 s, and the reverse going out.
  - Web tests for `letterFades` and `dragPlace` (including that the title's centre ends where it was dragged).
  - In the browser, the turning "Spinning" title (anchored at the top) was dragged to the bottom, and "Bounce" faded in letter by letter. The export matched the preview for both (`docs/guide/37`).

## Titles that blur into and out of focus (v1.207.0, typography phase 4c)
- **Model:** `in_style` and `out_style` "blur" (titles only).
- **Export:** `blur_sigma` gives the blur at any moment (0.25 x the font size x (1-u)², the same backwards going out). `blur_commands` sets it once a frame on the title's own `gblur@t<k>` through `sendcmd`. The title fades in or out with it.
- **Preview:** `blurAt` (em) feeds CSS `filter: blur()`, and `clipMotion` fades the title with it.
- **Checked:**
  - `test_canva_motion.py::test_blur_in_and_out` checks the curve and the commands, and in an export the title is fainter and more spread out at 0.3 s and 2.8 s than when sharp.
  - A web test checks the same curve.
  - In the browser, "Stomp!" in the Canva test project came into focus over 0.5 s, the same in the preview and the export (`docs/guide/36`).

## Titles that rise in word by word (v1.206.0, typography phase 4c)
- **Model:** `in_style` "rise" (titles only).
- **Export:** `rise_tiles` cuts the title's layer into one tile per word: each line's band is split half-way through the spaces, so the tiles cover the whole layer. `rise_times` gives each word its start and length. `_rise` lays every tile on a clear frame with its own alpha fade and an easing lift, then the usual fades, turning and slides follow. More than 60 tiles fall back to word by word.
- **Preview:** `riseWords` gives each word its lift (in em) and opacity on the same times. The title shows the words as inline blocks while rising.
- **Checked:**
  - `test_canva_motion.py::test_rise_word_by_word` checks the times, the tiles, and an export: the first word alone at 0.3 s, the second still lower at 0.8 s with the third not there, and all on one line when done.
  - A web test checks the same curve.
  - In the browser, "Line one / Line two" in the Canva test project matched between the preview and the export at 0.53 s (`docs/guide/35`).

## AI voice in many English accents (v1.205.0)
- **Engine:** `aiaudio.PiperEngine` runs `data/tools/piper/piper.exe` once per voiceover, with the script on stdin, `--speaker` for multi-speaker voice files and `--length_scale` for speed. `VoiceRouter` sends each voice to Kokoro or Piper and is ready when either is.
- **Catalogue:** `aiaudio._P` lists 54 Piper voices. Each has an accent, a gender, a model and a speaker. Accents come from the corpora's own speaker lists (VCTK `speaker-info.txt`, CMU ARCTIC, the L2-ARCTIC paper).
  - `VOICE_INFO` adds a licence and a non-commercial flag for every voice.
  - L2-ARCTIC voices are hidden unless `settings.voice_noncommercial`.
  - `GET …/ai-audio` returns accent, gender, licence and noncommercial for each voice. `POST …/voice` refuses a hidden voice.
  - The finished file's meta keeps that voice's licence.
- **Web:** `accentGroups` puts the voices in accent order. The AI voice window has an Accent select and a Voice select, plus the licence line.
- **Subtitles:** `transcribe.drop_silent` drops captions whose words mostly sit over near-silence. A word counts as silent under 0.12 times the median word loudness.
- **Placing media:** `placeMedia` adds a track of the right kind when the project has none.
- **Checked:**
  - `test_voice_accents.py` (6): the catalogue; speakers present in the voice files; the non-commercial switch; real Piper speech in four accents, with speed; an accent voiceover through the API; dropped silent captions.
  - Web tests for the accent order and the new track.
  - Whisper base.en on 23 accent voices: word error about 1.3% on average for native and regional accents, and 7% for second-language speakers.
  - In the browser: a South African voiceover, and an Indian one placed on a new audio track of the "Canva test" project (`docs/guide/34`).

## Canva-style transitions and text animation, turning titles (v1.204.0, typography phase 4b)
- **Model:**
  - `Clip.in_style` and `out_style` gain line/circle/colour wipes (all clips) and lines, stomp, bounce, tumble and flicker (titles only); `Clip.wipe_color`.
  - `TextSpec` gains `rotate` (−180..180), `spin` (angle keyframes `SpinKey` t/angle ±3600/ease) and `loop` (breathe, sway, float).
- **Export:**
  - Wipes are a moving mask (`geq`, worked out on a quarter-size frame and enlarged) multiplied into the clip's or title's transparency. The colour band is a second masked layer laid on top.
  - A turning title is drawn at the middle of its own layer, turned with `rotate` onto a square that fits any angle, and laid back with its centre where it belongs. Stomp, breathe and pop share one scale expression. Bounce, tumble and float add to the slide offsets. Neon flicker switches the title's overlay on and off.
- **Preview:** `clipWipe` gives CSS clip-paths, and `titleAngle`, `spinAt` and `flickerOn` follow the export. A wiping clip no longer counts as covering what's under it.
- **Checked:**
  - 13 export tests: `test_rotation.py`, `test_canva_motion.py` and `test_transitions.py`. They measure angles, the title staying in its place, a wipe's edge, a circle's radius, a colour band's position, stomp size, bounce height, tumble angle, flicker on/off, line-by-line, and breathing size.
  - Web tests for the same curves.
  - In the browser, the "Canva test" project matched between the preview and the export at six moments (`docs/guide/32`–`33`).

## Transitions and title animations (v1.202.0, typography phase 4a)
- **Clip settings:** `in_style` and `out_style` on every clip, using the existing `fade_in` / `fade_out` times. Typewriter and words are for titles only.
- **Video clips in the export:**
  - slides move the overlay (ease-out coming in, ease-in going out, a full frame width or height);
  - zoom scales the clip each frame (an ease-out-back pop from 60%, showing itself within the first 30%; out: to 130% while fading);
  - fades stay as they were.
- **Titles in the export:**
  - a moving title is drawn whole on a clear layer in its own time, then faded, scaled about its centre, slid, and laid over the picture;
  - typing is a mask with one band per line, white up to the width of the letters or words typed so far. Widths come from the font's own hmtx and cmap tables (`renderer.advances`), timed evenly over the fade-in.
- **v1.203.0:** titles slide a quarter of the frame (`renderer.TITLE_SLIDE`) and fade as they go. The clip panel's Transitions section sits at the top, and timeline clips show transition markers that open it (`docs/guide/31`).
- **Preview:** `clipMotion` and `typedChars` in `lib/timeline.ts` use the same maths. A sliding or zooming clip no longer counts as covering what's beneath it.
- **Checked:**
  - 7 export tests at 320×180: a slide-left 51% then 12.5% short at 0.2 s and 0.5 s, a slide-up out, a zoom; a title sliding up (34% of the height to go at 0.3 s) and fading out; a pop at 88% about its own centre; typewriter "H" then "HEL"; words "A", "A BB", then line two.
  - 1 web test.
  - In the browser:
    - a typewriter title at 0.69 s shows "Welcome t" in both the preview and the exported video (docs/guide/28–29);
    - a test project with every in-style (6 for video, 6 for titles) matched between the preview and the export at 0.4 s into each transition (docs/guide/30).

## Your own fonts (v1.201.0, typography phase 3c)
- **Upload:** `POST /fonts/workspaces/{ws}/uploads` (editor role) checks the file (`app/fontupload.py`) and stores it in `data/fonts/upload/<ws>/<family>/<sha16>.<ttf|otf>`.
  - WOFF is unpacked to its TrueType/OpenType file.
  - The family name, weight and italic come from the font's own name, OS/2 and head tables, so styles of one family join one id, `up-<ws8>-<family>`.
  - A new file for a style that's already there replaces it.
- **Listing and deleting:** `GET` and `DELETE` on the same address.
- **Privacy:**
  - The library search, the class counts, details, favourites and "used" never show another workspace's uploads.
  - Exports and stills draw an uploaded font only for its own workspace. A context variable is set by the render job and the thumbnail route; others get the default font.
  - Deleting a workspace removes its font files and anyone's favourites or use counts of them.
- **Editor:** the font picker and the /fonts screen (`?ws=` from the dashboard) have "Your fonts" with an upload control and Delete. Uploaded fonts are previewed and used like library fonts.
- **Checked:**
  - 5 API tests use the Arial files Windows ships: family building, WOFF, replacing a style; restricted embedding, WOFF2, junk, cut-off TTF and cut-off WOFF refused; privacy between workspaces; an export; delete.
  - In the browser, Special Elite was uploaded as WOFF, previewed, put on a title and exported. The frame shows the typewriter face (docs/guide/26–27).

## Gradient titles: chrome, gold, sunset (v1.200.0, typography phase 3b)
- **How the export draws it:** FFmpeg makes a gradient picture from the top to the bottom of the title's lines, then cuts it to the shape of the letters (a white-on-black copy of them). The letters underneath are drawn invisibly, so their outline, shadow and box still show but no plain-colour edge does.
- **How the preview draws it:** a copy of the title with the gradient clipped to its letters, laid over the shadowed letters (CSS shadows would otherwise cover it).
- **Checked:**
  - A test on a real export: red is above blue, with no plain letters left showing. Titles with 1 or 5 colours, or colour names instead of hex codes, are rejected.
  - In the browser, Gold was exported and the frame matches the preview (docs/guide/24–25).

## Title effects: 3D, glow and neon, line spacing (v1.199.0, typography phase 3a)
**3D extrusion:**
- Settings: depth, side colour, and six directions.
- The export draws up to 16 copies of the title, stepped evenly to the full depth in the side colour, under the letters (and under the box when there is one).
- The preview draws the same offsets as text shadows.

**Glow and neon:**
- The export draws the title in the glow colour on its own clear layer, blurred (blur size = half the glow radius), made a little stronger, and laid under the letters only while the title is on screen.
- The preview uses two soft text shadows of the same colour.
- Neon is a ready-made look: pale letters with a strong glow.

**Line spacing:** for titles with more than one line, in the export and the preview.

**Checked:**
- Tests on real exports: the sides are in their colour and lie in the chosen direction; the glow surrounds the letters, is wider at a bigger radius, and is absent before the title starts; line spacing moves the second line by exactly the amount set.
- In the browser, Retro 3D on Impact and Neon pink were exported, and both frames match the preview (docs/guide/20–23).

## Font library, phase 2: the screen and the editor's picker (v1.198.0)
**Font Library screen (`/fonts`, linked from the dashboard):**
- Search as you type (every word must match), with the classes grouped A–K and their counts. Effect classes are marked as looks DataYade will draw.
- Filters: kind, free for commercial use, variable, multilingual, favourites. Sorts: most used, recently used by you, A–Z, newest.
- Your own preview text and size, grid or list, 48 at a time with "Show more".
- Compare up to four fonts; the list keeps fonts from earlier searches.
- Details: every style drawn from its own file, the licence and its note, the copyright line, the licence and source links, languages and classes.

**Editor:** the font menu lists the title's library font by name and has "Browse the font library…" (also a link under it). The picker is the same screen with a Use button. Library fonts in titles are loaded for the preview with all their styles.

**Checked in the browser:**
- 2,048 fonts listed with live previews. The Horror class shows its 11 fonts, each drawn in itself.
- Compare and the details panel (Butcherman's licence and copyright) work.
- In the editor, "elegant script" found 38 fonts. Tangerine was chosen, made bold and exported, and the video frame matches the preview (docs/guide/17–19).

## Font library, phase 1: the catalogue (v1.197.0)
**What it is:** the start of the professional typography system. This phase is the catalogue and the API; the Font Library screen is phase 2.

**Source and licences:**
- Google Fonts' repository (github.com/google/fonts): 2,048 families with 3,796 styles, 600 of them variable fonts.
- All allow commercial use: OFL 2,001, Apache 2.0 42, UFL 5. Each family keeps its licence, copyright line and source address.
- Downloads approved by the owner: the index (8.5 MB of metadata, in data/fonts, not in git) and each family's files when first needed. No bulk download.

**Classes:**
- 159 classes in groups A–K, from the brief's 161 (two were duplicates). 140 are typeface classes, 19 are effects such as neon, chrome, glitch and 3D, which become drawing effects in phase 3.
- Fonts are sorted using Google's own style tags, categories, languages and variable axes, plus a few named families where Google has no tag (chalk, tagging).
- Google's tags are noisy in places (it tags Tillana as Halloween). Thresholds were raised after checking the results by eye, so horror, wedding, comic book, western and graffiti now hold the right kinds of font.

**API:** `/fonts/library` (search, filters, sorting, paging), `/fonts/library/{id}` (licence details), `/fonts/library/{id}/install`, `/fonts/favorites/{id}`, `/fonts/library/{id}/used`, `/fonts/taxonomy`, `/fontfiles/{id}/{file}` (font files for previews, open licences only, never system fonts).

**Checked:**
- Search on the real 2,048 families: 50–90 ms filtered, about 430 ms for an unfiltered page.
- 8 real families (Lobster, Creepster, Great Vibes, Press Start 2P, Cinzel Decorative, Special Elite, UnifrakturMaguntia, Bungee Shade) downloaded on first use and drew in the browser in 54–232 ms.
- A real 1080p export with a title in Creepster (docs/guide/13-library-font-export.jpg).

## Fonts for titles, export percentage, exports that survive a restart (v1.196.0)
**Title fonts:**
- The title panel has a font picker with 27 families that ship with Windows, grouped by kind:
  - classic serif: Times New Roman, Georgia, Palatino, Cambria, Constantia;
  - modern sans: Arial, Segoe UI, Calibri, Verdana, Tahoma, Trebuchet, Candara, Corbel, Franklin Gothic, Bahnschrift;
  - bold display: Impact, Arial Black;
  - handwriting: Segoe Script, Segoe Print, Ink Free, Gabriola, Comic Sans, MV Boli;
  - typewriter: Courier New, Consolas, Lucida Console, Cascadia Code.
- B and I buttons make a title bold and italic, using the family's real bold and italic files.
- The preview and the export use the same font, including word-highlighted captions. "Apply this look to all titles" copies the font too.
- Nothing is downloaded: the list (`GET /workspaces/{id}/fonts`) has only what's installed where exports are made.

**Export percentage:** the export bar reads, for example, "Exporting 37% · about 1 min left", then "Export done: 100%". It also shows "waiting: 2 exports ahead of yours" while queued.

**Exports and a restart:** a restart used to fail every export that was running or waiting. Now:
- waiting exports keep their place;
- a running export starts again from the beginning, once (a second interruption fails it);
- the worker starts straight away;
- the half-made file is thrown away, and the re-run writes to new file names, so an FFmpeg left over from the stopped server can't get in its way;
- the re-run isn't charged twice.

**Checked:**
- **API tests:** `test_fonts.py` and `test_job_recovery.py`.
- **Web tests:** `lib/fonts.test.ts`, `lib/exportProgress.test.ts`, and the restyle test.
- **Browser check, restart:** I stopped the API in the middle of a 90 s 1080p export started in the editor, then started it again. The editor's export finished on its own (90.0 s, 1920×1080, no decode errors), was charged once and left no files behind.
- **Browser check, fonts and percentage:**
  - a project with titles in Times New Roman, Segoe Script, bold Courier New and Impact showed each font in the preview;
  - switching one to Georgia italic in the panel changed it at once;
  - exporting showed 2% → 20% → 32% with the time left, then "Export done: 100%";
  - a frame of the exported video showed all four fonts as in the preview.
- The test projects and exports were deleted afterwards.

## Production test run (v1.195.0)
A production-level test of the whole app on this PC. Full results are in docs/PRODUCTION_TEST_REPORT.md.

**How it ran:**
- The API ran in production mode with its own database and folders, behind the production web build.
- Every automated suite passed: API, web logic, type check, desktop and the production build. `npm audit` found 0 advisories.
- `scripts/prod-check.py` (new) runs 35 checks against a running production API:
  - sign-up by emailed link, upload, a saved edit, an export checked frame by frame;
  - another account can't see or change anything (404);
  - forged, unsigned and garbage tokens are refused (401); wrong passwords are rate-limited; huge saves are refused;
  - refresh-token rotation and theft detection; sign-out;
  - 400 requests from 20 clients at once (0 errors, p95 256 ms) and 4 exports at once (all done).
- The browser walk-through on the production build passed: sign-up, the password rules, an upload with the file picker, the editor, an export, sign-out, and no Content Security Policy violations.

**Found and fixed:** the interactive API docs and full route map (`/docs`, `/redoc`, `/openapi.json`) were public in production. They are now development-only; the contract file is still generated from the app. Test: `test_api_docs_only_in_development`.

**Not covered:** HTTPS on a real domain, PostgreSQL, the studio across several machines, real email delivery, the AI models (GPU PC), and sustained load.

## Webinar reaction totals that last (v1.194.0)
Webinar reactions used to be kept only in the API's memory, so a restart lost the totals. Now:
- Each tap adds 1 to the webinar's total for that emoji in the database (one atomic update; who tapped is not kept). The totals survive restarts, and the studio's reaction strip shows them as before.
- The dashboard's attendance line for a webinar now ends with the reactions, e.g. "1 came live (avg <1 min) · 5 reactions (👏 3, 🎉 1, 🔥 1)". `stats.reactions` in the webinar list has them.
- Deleting a webinar deletes its totals. The floating reactions on viewers' pages still use the last few seconds kept in memory.

**Checked:**
- **API test:** taps counted, the in-memory taps cleared (as a restart would), the totals still there, the totals in the stats, and the totals removed with the webinar.
- **Browser check:** I made a webinar on my test account, put it live, registered a viewer, pressed Watch live now on the real event page and tapped 👏 three times, 🔥 and 🎉. After restarting the API, the dashboard showed "5 reactions (👏 3, 🎉 1, 🔥 1)". The webinar, its registration and its totals were deleted afterwards.

## Longer reversed clips (v1.193.0)
**Reverse** now works on clips with up to **10 minutes** of source (it was 10 seconds).
- **How:** up to 10 s is still reversed inside the export. Anything longer is first played backwards into a file on disk, 5 s at a time, so memory stays small whatever the length. Those pieces are joined last-first, and the export uses that file forwards. Picture and sound both go backwards, in step.
- **Thumbnails:** taken from a project with a long reversed clip use the same path.
- **Fix found during the check:** the editor crashed ("This page couldn't load") when a project's clips had been saved by another tool without a speed. It now fills in the same defaults the server uses when a project loads (speed 1, volume 1, in point 0).

**Checked:**
- **API test with the real FFmpeg:** a 14 s source of seven 2 s colours with a rising tone, reversed from 0.5 s to 13.5 s. All seven colours appear in reverse order, the tone falls at the right pitch at 3 points, the length is 13 s, and the new path was used. The 10-minute limit is enforced.
- **Web tests:** the 10-minute limit in the editor, and the defaults filled on load.
- **In the editor:** I ticked Reverse on a 30 s clip (from 10 s) of a real 5-minute studio recording and exported it (21 s on this laptop). Each sampled frame matched the source played backwards (average difference 0.5–6 out of 255, against 4–34 for forwards), and the file was 30 s long. The test project, its exports and the temporary pieces are gone.

## Broadcast history search and dates (v1.192.0)
The **Broadcasts** window (dashboard) has:
- **Search:** words matched in the studio's name, a destination's name or platform (e.g. "twitch"), who started it, and the error. Every word must match somewhere. It searches as you type.
- **From / to days:** whole days in this computer's time zone. A last day before the first is pointed out.
- **A totals line for what matches:** "8 broadcasts match, 3 h 10 min on air". This month's total above it stays for every studio.
- **Clear filters.**
- **Paging:** "Show older" pages through the filtered list.
- **API:** `q`, `start` and `end` on `GET /workspaces/{id}/broadcasts`, and a `matching` count and minutes when any filter is on.

**Checked:**
- **API test:** a studio name, a platform ("twitch") through the destinations, error words, several words together, an inclusive start and exclusive end, a range given in another time zone, a backwards range and a too-long search refused, and paging through a search.
- **In the browser on my test account's 13 real broadcasts:**
  - "chat" left the 8 from "Chat test studio" (3 h 10 min).
  - "live output" found the 2 that failed with "Live output service unreachable".
  - "receiver" matched all 13 by their destination.
  - Today's date gave 5, and tomorrow gave none.
  - The backwards range showed its warning, and Clear filters brought all 13 back.

## MP3 cover art and artist name (v1.191.0)
For podcasts: when MP3 is the export format, the editor shows two more controls next to Export:
- **Cover art:** an image from the media library. It is written into the MP3 as its front cover (podcast apps and music players show it), scaled to at most 1400 px wide, as a JPEG.
- **Artist / show:** written into the file's artist tag. The title is still the project name. The artist is remembered in this browser and also goes into MP4 and WAV exports.
- **API:** `cover_asset_id` and `artist` on `POST .../render`. A cover is refused (422) for MP4/WAV, for something that isn't an image, or for a file outside the workspace. If the image is deleted before the export runs, the export goes without a cover.

**Checked:**
- **API test with real FFmpeg:** a 2000 px PNG cover came out as a 1400 px JPEG marked as the attached picture, with the artist's line break turned into a space, the title kept, and the full 4 s of sound. A plain MP3 still has no picture. The three wrong covers are refused.
- **Bug found and fixed:** the first version limited the picture to one frame, which on this FFmpeg version cut the whole file to 0.02 s; the test caught it.
- **In the editor:** an MP3 export with the library's thumbnail as cover and "Feature Check Radio" as artist had the picture embedded (extracted and viewed), the artist and title tags, and 10 s of sound. The export was removed afterwards, and this browser's artist was cleared.

## Export loudness target (v1.190.0)
Exports can now be levelled to a loudness standard, so a show plays as loud as others on the platform:
- A **Loudness** choice next to Export in the editor: as mixed (no change, the default), **Podcast (-16 LUFS)**, **YouTube / social (-14 LUFS)**, or **TV broadcast (-23 LUFS)**. It works for MP4, MP3 and WAV.
- The choice is remembered in this browser.
- It levels the finished mix after any range cut, so only what is exported is measured. It keeps true peaks under -1.5 dBFS (podcast) or -1 dBFS.
- API: `loudness` on `POST .../render`, and `GET /workspaces/{id}/loudness-targets` lists the targets.

**Checked:**
- **API test with the real FFmpeg:** a 12 s quiet, wavering tone (about -40 LUFS as mixed) exported at the podcast and TV targets measured within 1.5 LU of -16 and -23, with the peak under the ceiling, at 48 kHz and the right length. An unknown target is refused.
- **In the editor:** a podcast MP3 export of a test project measured **-16.1 LUFS, true peak -1.8 dBFS**, and the choice was still selected after a reload.
- **Cleanup:** the test export was removed, and this browser's choice was put back to "as mixed".

## AI voiceover at the playhead (v1.189.0)
The editor has a **+ Voiceover** button (editors and up) next to **+ Text**:
- It opens the AI voice window with "Make and add at 0:12.33" (the playhead when you pressed it). If a title is selected, its words are the starting script.
- Once sent, the window closes and you keep editing; the button shows how many voiceovers are on the way. When one is ready it goes on a free audio track at that time (a new track if needed), selected, and into the media library tagged "ai-voice". Undo takes it off the timeline like any clip.
- If it fails, the editor says why ("AI voice failed: …"). The voice clean-up action now uses the same waiting code.

**Checked:** 2 new web tests (waiting for a job: ready, failed, still going; the starting script from a title). In the browser with the normal API, the window says AI voice isn't set up and the button is off. With a stand-in voice (a tone, for this check only), a voiceover asked for at 0:12.33 landed on track A1 at 0:12.33, and a selected title started the script as "Title". The test clip, title and voiceover were removed afterwards. **Not checked:** the real Kokoro voice (needs the GPU PC setup).

## AI features in "This computer" (v1.188.0)
The account page's **This computer** check now has an **AI features** list, so after running `scripts/setup-gpu.ps1` on the Predator you can see at a glance what works:
- **Graphics card for AI:** the NVIDIA card as PyTorch sees it (name, memory, CUDA version), or why not (PyTorch not installed, or it can't use the card).
- **AI pictures, AI voice, Voice clean-up:** "Ready" with the model name, or the same reason the feature's own window gives.
- **Speech to text on the GPU:** ready when Whisper runs on the NVIDIA card; otherwise says which model runs on the CPU. The Captions check also now says CPU or NVIDIA GPU instead of always "CPU".
- These are information only: they don't change the overall "ready / works, with warnings" verdict, since DataYade works without them.

**Checked:** 3 new API tests (stand-in engines and a stand-in GPU, and the real machine's report). In the browser on this PC, all five show "Not set up" with the right reasons, and Captions says "Ready (base.en, on the CPU)". **Not checked:** how it looks on the Predator with real parts installed.

## AI voice, voice clean-up and GPU speech to text (v1.187.0)
Built for the Predator, alongside AI pictures. Like the pictures, **none has run with the real models yet**: this PC doesn't have them, so the setup script's tests on the Predator are the first real run.

**What's built:**
- **AI voice** (dashboard, editors and up):
  - Write what should be said (up to 3,000 characters), pick one of 11 English voices (US and UK, female and male) and a speed.
  - The voiceover lands in the media library as an AAC audio file tagged "ai-voice", and a notification follows.
  - Model: Kokoro-82M through kokoro-onnx, on the CPU.
  - New monthly plan allowance `ai_voice_minutes`: Free 10, Creator 60, Professional 300, Business 1200, Enterprise 10000.
- **Clean up voice** (editor, the ✦ next to any file with sound):
  - DeepFilterNet 3 (the `deep-filter` program) removes background noise and room echo from speech, into a new copy.
  - A video keeps its picture unchanged with only the sound replaced. The original stays. Up to 2 hours.
  - The editor shows progress and adds the copy to the media list when it's done.
- **Speech to text on the GPU:** Whisper uses the NVIDIA GPU (8-bit weights, 16-bit maths, about 1 GB) when PyTorch can see it, and otherwise the CPU as before. It falls back to the CPU if the GPU model won't load. The setup script downloads `medium.en` (more accurate than `base.en`) and points `.env` at it. `DY_TRANSCRIBE_DEVICE` (auto, cpu or cuda) forces one or the other.
- **API:** `GET /workspaces/{id}/ai-audio`, `POST .../ai-audio/voice`, `POST .../ai-audio/clean`, `GET .../ai-audio/{job}`. Table `audio_jobs` (migration 0041). One job at a time, up to 5 waiting per workspace. The storage quota and the cost guard apply.
- **Setup:** `scripts/setup-gpu.ps1` now has five steps, each asking first: PyTorch, pictures, Whisper, voice, clean-up. It then tests each part it set up: a picture, a voiceover, a clean-up of that voiceover, and Whisper transcribing the voiceover and saying whether it used the GPU. [docs/GPU_PC_SETUP.md](docs/GPU_PC_SETUP.md) covers it all, including licences.

**How it was checked:**
- **Tests:** 7 API tests with stand-in engines and the real FFmpeg conversions: not set up, a voiceover saved, bad requests and the minute limit, a clean-up into a new copy with the original kept, other workspaces refused, the GPU choice for Whisper, and the real engines reporting what is missing. Plus 3 web tests. Totals: 385 API, 264 web.
- **In the browser** (my feat-check account):
  - With the normal API, the AI voice window said "Not set up on this computer. No voice model on this computer yet...", and the clean-up button said "The voice clean-up program isn't on this computer yet".
  - With stand-in engines (a tone in place of a voice, a straight copy in place of cleaning; for this check only), a voiceover went from "Making…" to a playable 3.9 s file in the window and the minutes used went up.
  - Clean-up of an audio file and of a video each added a "(voice cleaned)" copy to the editor's media list. The video kept its picture and length.
  - The stand-in results were removed afterwards.
- **Not checked:** the real Kokoro voice, DeepFilterNet's cleaning, and Whisper on a GPU, including speed and quality.

## AI pictures, ready for the GPU PC (v1.186.0)
You chose to run DataYade on the Acer Predator (RTX 2060, 6 GB) and to use a **Stable Diffusion 1.5** model. Everything for that is built and tested, but **it has not made a real picture yet**: this PC has no NVIDIA GPU, so that happens when the setup script runs on the Predator.

**What's built:**
- **AI pictures** on the dashboard (editors and up):
  - Describe the picture, plus optionally what to leave out.
  - Size: square, landscape or portrait (512 to 768 px). Steps from 10 to 40. A seed (blank for random).
  - Pictures made appear in the window as they finish. "Reuse" puts a picture's settings back in the form.
- **Results** go into the media library as PNGs, tagged "ai", with the prompt, seed and model kept. A notification follows when each is done or fails.
- **Limits:** the plan's monthly `ai_generations` (Free 5, Creator 30, ...). Pictures still being made count, failed ones don't. Up to 5 waiting per workspace. The storage quota applies. The cost guard can pause new pictures like other heavy work.
- **Engine:** `app/imagegen.py`, using diffusers with SD 1.5 in half precision and attention slicing to fit 6 GB.
  - One picture at a time. The model stays loaded between pictures.
  - The model's own safety checker stays on: a flagged picture fails with a message.
  - The server never downloads anything itself.
  - Without the model or a usable GPU, the window says why and the button is off.
- **API:** `GET/POST /workspaces/{id}/images`, `GET /workspaces/{id}/images/{job}`. Table `image_jobs` (migration 0040).
- **Setup on the Predator:** `scripts/setup-gpu.ps1` and [docs/GPU_PC_SETUP.md](docs/GPU_PC_SETUP.md), covering installing DataYade there, moving `.env` and `data`, then the GPU software.
  - The script checks the driver and Python version, and asks before each download: PyTorch with CUDA (about 2.5 GB), then the model (about 2.5 GB).
  - It ends by making two test pictures and printing how long each took.

**How it was checked:**
- **Tests:** 5 API tests with a stand-in engine (not set up, made and saved, bad requests, the monthly limit, safety-filter and crash failures, other workspaces refused, the real engine reporting what is missing) and 3 web tests. Totals: 379 API, 261 web.
- **In the browser** (my feat-check account):
  - With the real engine on this PC, the window said "Not set up on this computer. No image model on this computer yet..." and the button was off.
  - With the API started using a stand-in engine (colour gradients, for this check only), a landscape picture went from "Waiting…" to showing in the list, and the count went to 1 of 30.
  - The stand-in picture and its records were removed afterwards.
- **Not checked:** a real picture on a GPU, the speed, and memory use on 6 GB. The setup script's test on the Predator is that check.

## Broadcast notifications, and the bell in the editor and studio (v1.185.0)
- **When a broadcast stops on its own**, whoever started it gets a notification with the reason and a link back to the studio. That covers a stream that failed for good after its reconnect attempts, or one stopped because the month's broadcast minutes ran out. Reconnects themselves don't notify, and a stream refused right as it starts shows the error in the studio as before.
- **The bell is now in the editor's and the studio's top bars** (host only in the studio), not just the dashboard. There a notification opens in a new tab, so an edit or a live show is never navigated away from.

**How it was checked:**
- **Tests:** the existing reconnect test now checks that no notification is sent during reconnects and exactly one when it gives up (without the stream key). The out-of-minutes test checks one notification with the studio link, not repeated on the next check. 1 web test for the icons. Totals: 374 API, 258 web.
- **Live** (my feat-check account, studio "Clip check"):
  - Went live to the local RTMP receiver, then stopped the receiver container. The server reconnected 3 times, then marked the stream failed and stored one "broadcast.failed" notification linking to the studio.
  - The studio's bell went from 2 to 3 unread by itself, and the list fits on screen, aligned to the right.
  - In the editor, the bell showed 3 unread. Clicking the broadcast notice opened the studio link in a new tab and marked it read, and the editor stayed open.
  - The receiver was started again afterwards.

## Broadcast history: older broadcasts and filters (v1.184.0)
The dashboard's Broadcasts window used to stop at the 50 most recent. Now:
- **Show older** loads the next 50, until there are none left.
- A **studio** filter (when the workspace has more than one studio) and **Only the ones that failed**.
- A count of how many are shown. This month's total still covers every studio.

**API:** `GET /workspaces/{id}/broadcasts` takes `before` (the id of the last broadcast already shown), `studio` and `failed`. It returns `more` and the workspace's `studios`. Paging is ordered by start time, then id, so two broadcasts that started at the same moment are neither skipped nor repeated. A studio or broadcast from another workspace is refused.

**How it was checked:**
- **Tests:** 1 new API test (paging 2 at a time returns all 6 broadcasts exactly once, newest first, including two with the same start; studio and failed filters; refusals). The existing history test was updated. Totals: 374 API, 257 web.
- **In the dashboard** (my feat-check account, with 55 marked test broadcasts added to the 12 real ones): it showed 50, then "Show older" showed all 67, no repeats, and the button went away. "Clip check" showed its 4 broadcasts and "failed only" showed 9. The 55 test broadcasts were removed afterwards.

## Rundown steps that move on by themselves (v1.183.0)
A rundown step with a planned length can now be set to **move on by itself**: when its minutes are up, the next step runs without anyone pressing Next. This helps a solo host keep timed segments (a 30-second intro, a 5-minute sponsor slot) on time.

**How it works:**
- In the rundown editor, each step except the last has a "Move on by itself when the time is up" box. It's only available once the step has minutes.
- The live rundown marks those steps with ⏵, and the clock line shows "Next in 0:13" while one counts down.
- When the time is up, the host's or a co-host's screen first claims the move on the server (`POST /rundown/at` with `expect`, the step it thinks is current). Only then does it run the next step's commands. If two screens try at the same moment, one wins and the other is told the show already moved on (409), so the commands never run twice.
- Saved and loaded with studio templates.

**How it was checked:**
- **Tests:** 1 API test (setting saved, refused without a length or on the last step, the second of two simultaneous moves gets a 409, kept by templates) and 1 web test (the countdown to the move). Totals: 373 API, 257 web.
- **In a live studio** (my feat-check account, studio "Episode 3"): step 1 "banner Welcome to the show" was set to 15 s and to move on by itself, and step 2 was "banner Our first topic". After step 1 ran, the panel showed "Next in 0:13". At 15.04 s step 2 ran by itself; the server's stage showed the new banner and the rundown at step 2. The test rundown was cleared afterwards.

## Timers follow the server's clock (v1.182.0)
Countdowns, clips on the stream, the rundown clock and the countdown on webinar event pages no longer depend on anyone's computer clock. Before, a host whose clock was 2 minutes fast started a "1 minute" countdown that viewers saw as 3 minutes.

**How it works:**
- New public `GET /system/time` returns the server's time, with no caching.
- Every screen that shows the stage (host preview, guests, the recorder's stream page, webinar viewers) and the event page works out how far its own clock is off. It takes three samples and keeps the one with the quickest round trip. It checks again every 5 minutes and whenever the page is shown again (after sleep or another tab), since a laptop's clock can jump.
- The host writes countdown end times and clip start times on the server's clock, and every screen reads them the same way.
- The recorder's stream page reaches the API by its Docker address, which is now allowed in the page's `connect-src` security rule.

**How it was checked:**
- **Tests:** 1 API test and 2 web tests. Totals: 372 API, 256 web.
- **On a real local stream** (my feat-check account):
  - Live to the local RTMP receiver, I moved the studio tab's clock 2 minutes ahead and showed the page again, so it re-measured.
  - A 2-minute countdown started at 21:09:21 (real time). The host saw "2:00", and a frame grabbed from the stream 3 to 6 seconds later showed "1:57". Without the fix it would have been about "3:57".
- **Found along the way:** this computer's network address had changed (172.30.9.96 to 192.168.2.12), so no studio could connect. That's the known `DY_NODE_IP` issue. I updated `DY_NODE_IP` in the local `.env` and recreated the LiveKit, Egress and test-receiver containers. Egress and the receiver share LiveKit's network, so they have to be recreated with it, not just restarted.

## Rundown timings, notes and show clock (v1.181.0)
The rundown now keeps time. Each step can have a planned length and private notes, and while the show runs the panel shows the clock.

**Writing the rundown:** each step has a "min" field (planned length, ¼ minute to 4 hours) and a notes field ("Notes for you (not on the stream)"). The step list shows each length, for example "1. Opening 0:15".

**During the show:**
- **The clock line** shows "Step 0:22 / 0:15" (red once a step runs over), "Show 0:38 / 2:15", and how far "behind" (red) or "ahead" the show is once that's 5 seconds or more.
- **Behind or ahead** compares when the current step really started with the planned lengths before it, plus any overrun on the current step. Steps without a length count as zero.
- **Notes:** "Now: …" shows the current step's notes, and "Next: …" shows the next step's.
- **Running a step again** keeps its clock. "Top" resets the clock. Editing later steps doesn't touch the clock.

**How it works:**
- The rundown keeps `show_started` (when step 1 was first run) and `step_started` in server time.
- Every reply includes the server's `now`, so each screen corrects for its own clock. The host and co-hosts see the same times.
- Studio templates keep lengths and notes. Notes never reach the stream page.

**How it was checked:**
- **Tests:** 1 new API test and 2 new web tests. Totals: 371 API, 254 web.
  - In the full API run, 369 passed. Two video-effect render tests (`test_fx.py`) timed out with their renders still running at 78% and 99%, because the computer was heavily loaded: that run took 53 minutes instead of about 5. Rerun on their own, all 9 effect tests passed in 44 s. This change doesn't touch rendering.
- **In the studio** (my feat-check account, "Episode 4"):
  - I gave step 1 a length of 0.25 min and a note, and step 3 a length of 2 min and a note.
  - The list showed "1. Opening 0:15" and "3. Welcome 2:00", and "Next: Smile and say hello" before the start.
  - After Next, the clock read "Step 0:02 / 0:15 · Show 0:02 / 2:15" with "Now: Smile and say hello". At 22 s it read "Step 0:22 / 0:15" (over), "0:07 behind".
  - Running step 3 gave "Step 0:02 / 2:00 · Show 0:24 / 2:15 · 0:07 behind" and "Now: Thank the guest".
  - After a reload the clock carried on ("Show 0:38"), and Top removed it.

## New studio from a template (v1.180.0)
Follow-up to studio templates: a new studio can start with a template's scenes, rundown and custom layout straight from the dashboard.

**On the dashboard:** when the workspace has studio templates, the "Live studios" form has a "New studio starts from" list next to the name: "Empty studio" or, for example, "From 'Weekly show' (1 scene, 3 steps)". Create studio makes the studio already filled in.

**How it works:**
- `POST /workspaces/{id}/studios` takes an optional `template_id`. A missing template returns 404 before anything is created.
- The template is applied with the same code as Load in the studio: fresh ids, the rundown from the top, every scene checked for this studio. It is recorded in the audit log.
- New `GET /workspaces/{id}/studio-templates` lists the templates for editors and owners. Others see no list.

**How it was checked:**
- **Tests:** 1 new API test. Totals: 370 API, 252 web.
- **In the browser** (my feat-check account):
  - The first try picked the wrong list: the project form's template picker had the same accessible name, "Start from". The studio picker is now "New studio starts from".
  - Then "Episode 4" was created from "Weekly show". It opened with the 3 rundown steps (at step 1), the scene, and the Custom layout button, with the live stage on the default grid.

## Studio templates (v1.179.0)
A show can be reused: save one studio's scenes, rundown and custom layout as a workspace template, then load it into another studio (next week's episode, a second host's studio). Brand kits carry a look; templates carry the show.

**In the studio:** the Scenes panel has "Studio templates" (workspace editors and owners).
- **Save:** type a name and press Save. The same name updates the template.
- **Each template shows** its scene and step count and whether it has a custom layout, for example "Weekly show · 1 scene · 3 steps · custom layout". Hover to see the scene names.
- **Load** asks first, then replaces this studio's saved scenes, rundown and custom layout. What is on the stream now stays, and the director line says what was loaded.
- **✕** deletes the template.

**How it works:**
- The workspace has `studio_templates` (migration 0039).
- Saving keeps the scenes (already saved with nothing live: no banner, lower third, countdown or clip showing; nobody backstage), the rundown's names and commands (not where it had got to), and the custom layout's boxes.
- Loading gives fresh scene and step ids, starts the rundown at the top, and checks every scene again for this studio. Pictures or clips deleted since are dropped quietly, as with an old scene.
- Saving with nothing to save says so.
- The routes are under the studio and need the editor role.

**How it was checked:**
- **Tests:** 1 new API test. Totals: 369 API, 252 web.
- **In the browser** (my feat-check account):
  - In "Clip check", I saved the scene "Opening look" (custom layout plus the banner "Template check") and saved the template "Weekly show". It listed with 1 scene, 3 steps and a custom layout.
  - "Chat test studio" had no rundown and no custom layout. Loading the template gave it the 3 steps (back at step 1), the Custom button and the scene. The live stage stayed on "side".
  - Applying "Opening look" there brought the custom layout and the "Template check" banner.
  - The "1 scenes" wording was fixed to "1 scene" and checked again.

## Custom layouts (v1.178.0)
Hosts can now draw their own arrangement of people on screen, as well as using the five built-in layouts. This was the last listed item for the live-studio phase.

**In the studio:** the Layout section has "Design a layout…" (or "Edit custom…" once one exists).
- **Starting points:** Picture in picture, Screen and two, Interview, Three across.
- **Editing:** drag a box to move it, and drag its corner to resize. "keep boxes 16:9" is on by default. Each box shows a person or a shared screen. Boxes can be removed, brought to the front, or added, up to 9.
- "Use on stream" switches to it, and Undo works. A "Custom" button then sits next to the built-in layouts. Saved scenes keep their custom layout.
- The director understands "custom layout" and "switch to my layout". It refuses with a reason when no custom layout has been designed yet; in a rundown that's a show-time warning.

**How it works:**
- The stage has `custom`: up to 9 boxes `{x, y, w, h, kind}` in percent of the picture.
  - The server checks that each box is inside the picture and at least 5% each way, and rounds values to 2 places.
  - A "custom" layout with no boxes becomes a grid, so the picture is never empty.
- The shared layout code fills person boxes in order, featured person first. A screen box shows the first shared screen and stays empty without one. Later boxes are drawn on top. When the banner is up, the boxes shrink to make room for it.
- The preview, the stream page and the scene thumbnails all use this same code.

**How it was checked:**
- **Tests:** 1 new API test and 6 new web tests. Totals: 368 API, 252 web.
- **In the studio** (my feat-check account):
  - I started from "Picture in picture", removed the full-frame box, dragged the small box to the top-left, and resized it by a quarter. It read "0,0 50×50%".
  - "Use on stream" switched to custom. Live to the local RTMP receiver, a frame from the stream showed the host's tile filling exactly the top-left quarter.
  - The director's "grid" and "switch to custom layout" worked, and the broadcast was stopped afterwards.

## Pause and resume a recording (v1.177.0)
A cloud recording can now be paused (for a break, a technical problem or an off-the-record moment) and resumed. The library still gets one file.

**In the studio:** while recording, the Record panel has "❚❚ Pause" and "Stop".
- While paused, it shows "❚❚ Paused", the clock stands still, and the buttons are "● Resume" and "Stop". Stop while paused saves what was recorded.
- After a resume it shows "part 2", "part 3" and so on.

**How it works:**
- Egress can't pause, so Pause ends the current piece (nothing runs or is charged while paused). Resume starts a new Egress writing `{id}_1.mp4`, `{id}_2.mp4` and so on.
- On import, the pieces are joined with FFmpeg's concat without re-encoding (the same preset each time), and the piece files are removed.
- A piece that never appeared is skipped once the import wait has passed. A recording with no pieces at all fails, as before.
- The recording keeps `parts`, `paused_at` and `paused_s` (migration 0038). The cost dashboard leaves paused time out.
- The emergency stop also closes a paused recording and imports what it has.
- A failed resume (for example, the room is empty) says so and leaves the recording paused.

**How it was checked:**
- **Tests:** 2 new API tests and 1 web test. Totals: 367 API, 246 web.
  - The second piece is its own file, a second pause is refused, a new start is refused while paused, and listing doesn't import a paused recording.
  - Stop while paused joins two 1 s pieces into a ~2 s file and cleans up.
  - Recorded seconds equal the whole time minus the pause.
  - A failed resume stays paused, and the emergency stop imports a paused recording.
- **Through the real Egress** (my feat-check account):
  - With the banner at "PIECE ONE": Start, then about 6 s later Pause. The clock froze at 00:13 and stayed there for 6 s.
  - I changed the banner to "PAUSED GAP", waited 6 s, then set it to "PIECE TWO" and pressed Resume ("part 2"). About 6 s later I pressed Stop, and the recording was saved.
  - The library file is 17.2 s long. The recording took 34.7 s from start to stop, 10.7 s of it paused. One frame per second showed 9 of "PIECE ONE" then 8 of "PIECE TWO", and "PAUSED GAP" never appears.

## Rundown (v1.176.0)
The production director's "automation" half: write the show's steps ahead, then run them one by one during the show.

**In the studio:** the Scenes panel has a "Rundown" section.
- **Write one / Edit:** each step has a name (optional) and a line of director commands, for example "Opening: roll the intro" or "Welcome: lower third Ana, Host; banner Welcome!". Steps can be added (up to 40), moved up or down, and deleted.
- **Checked as you type**, with each step tried on the stage the steps before it leave:
  - Red: the command isn't understood. Saving is refused until it's fixed.
  - Grey ("Check at show time"): it depends on what's there during the show (a guest not in yet, a scene or intro not made yet). It can be saved.
- **During the show:** the list marks done steps ✓ and the next ▶. "Next ▶ <step>" runs the next one, and each step also has its own "run". "Top" goes back to the start without changing the stage. Every step goes through the same save as the buttons, so Undo works, and the director line says what happened ("1. Opening: Playing the intro").
- A step that can't run (for example "focus on Zed" when Zed isn't in) shows why and stays next.
- The place is saved per studio and shared: a co-host's Next moves everyone's marker, and a reload keeps it.

**How it works:**
- The studio has a new `rundown` JSON column (migration 0037).
- `GET`/`PUT /rundown` saves the steps. Spaces are tidied, ids are given, and there are at most 40 steps. Editing keeps the place when the steps already run didn't change, and starts over otherwise.
- `POST /rundown/at` sets the place.
- `checkSteps` in the web app runs the same command interpreter as the director line over the whole list.
- **Bug found while building:** saved scenes kept a playing clip, so applying a scene could replay it. Scenes now save with the clip off, and a test covers it.

**How it was checked:**
- **Tests:** 2 new API tests and 1 new web test. Totals: 365 API, 245 web.
- **In a live studio** (my feat-check test account):
  - Wrote four steps. The red step blocked saving and the grey warning showed; I deleted the red one and moved a step up.
  - Next ran "roll the intro" (the intro played). The next Next showed "Nobody called 'zed' is here" and stayed on that step. "run" on step 3 put up the lower third and the banner.
  - A reload kept all three as done, and "Top" went back to the start.

## Clips on the live stream (v1.175.0)
The intro and outro (or any trailer or jingle) can now play on the live stream, not only in edited videos. This was the gap noted after v1.174.0.

**In the studio:** the Scenes panel has a "Play on the stream" section:
- "Play intro" and "Play outro" buttons for the workspace's choices.
- Any video or audio file from the library (up to 10 minutes) can be picked and played.
- While a clip plays, the panel shows "▶ name · N s left" with a Stop button.
- A video covers the whole picture with its sound; an audio file plays over the stage.
- The stage comes back by itself when the clip ends.
- The director understands "play intro", "roll the outro" and "stop clip", and Undo works.

**How it works:**
- The stage has a new `clip` setting. The server checks the file belongs to this workspace, fills in its length and name, and signs a separate address `/overlay/media/{id}/{signature}` for the login-free stream page. Image and video signatures can't be swapped.
- The address supports Range requests, so a screen that joins mid-clip seeks to the right second. Every screen works out the position from the start time.
- **Bug found and fixed during the check:** the web page's security policy let the stream recorder load images from the API but not video or audio. The first live test came out black and silent. Its `media-src` now also allows the recorder's address.

**How it was checked:**
- **Tests:** 1 new API test covering the server's own signed address, the room hearing about it, no-login fetch, a 100-byte Range request returning exactly those bytes, forged and image signatures refused, audio allowed, images and other workspaces refused, and a start time required. Also 2 web tests (position from the clock, including a start slightly in the future; only signed addresses parsed) and the "roll the intro" / "stop clip" commands. Totals: 363 API, 244 web.
- **On a real stream:** on my test account (feat-check, a separate studio, so as not to disturb yours), I went live to the local RTMP receiver and played an 8 s magenta clip with a 1 kHz tone.
  - FFmpeg captured the stream: the picture was the clip's magenta (253, 39, 250), and the tone was clearly there (peak −18 dB after a high-pass filter).
  - After the clip, the stream showed the stage again.
  - "roll the intro" played the workspace intro, and "stop clip" stopped it.
- **Cleanup:** the test clips were removed, and the browser was signed back in to host-check.

## Intro and outro clips (v1.174.0)
Roadmap phase 4 (branding) gets intro and outro clips. A workspace picks one intro and one outro: any video or audio file up to 60 s from its library. Every project can then add both in one click.

**In the editor:**
- The media column has an "Intro & outro" box. Editors choose the two files there.
- "Add intro & outro to this project" puts the intro at 0:00 and moves everything else later, including the audio, markers and in/out marks. The outro goes after the end.
- It is one change, so a single Undo takes both back.
- Clicking again says they're already in place. Locked tracks and the 1-hour project limit are respected.
- Audio files go on the audio track (for podcasts).

**Server:**
- `GET`/`PUT /workspaces/{id}/bookends`: anyone in the workspace can read the choice; editors set it.
- The server checks that each file is this workspace's own video or audio and at most 60 s long. A file deleted later shows as "none".
- New `bookends` column on workspaces (migration 0036); the change is recorded in the activity history.

**How it was checked:**
- **Tests:** 1 new API test (choosing; the 60 s limit; an image, another workspace's file and a stranger refused; deleted shows none; clearing) and 2 web tests for the timeline change. Totals: 362 API, 242 web.
- **In the browser**, on my own test account (feat-check, not yours):
  - Set up a project with a 3 s red clip, plus a 1.5 s blue intro and a 1.5 s green outro, chosen in the editor's box.
  - "Add intro & outro" made the project 6.0 s, and a second click said they're already in place.
  - Exported the MP4 with the editor's button. The file is 6.00 s with sound, and is blue at 0.7 s, red at 3.0 s and green at 5.2 s.
  - The browser was signed back in to host-check afterwards.

## Typed production director (v1.173.0)
The first piece of roadmap phase 7 (production director) at $0: the studio's Scenes panel has a "Tell the director" box at the top. It runs on fixed rules, with no AI model, so it's free, instant and predictable.

**What you can type:**
- **Layouts:** "grid", "switch to speaker view", "side by side", "screen share".
- **People:** "focus on Alice", "solo Bob", "take Carol off stage", "bring Carol back", "everyone back".
  - Names match a full name, or a unique first-name or word prefix.
  - Two possible matches gives "could be Carol King or Carla Diaz"; nobody matching lists who is here.
- **Graphics:**
  - "lower third Jane Doe, CEO" (also with " - " or "|" between name and title)
  - "banner Q&A starts now", "hide banner"
  - "show qr https://… Scan to register"
  - "names off", "show logo"
  - "clean screen" hides the lower third, banner, QR code and countdown.
- **Countdown:** "5 minute countdown", or "countdown 90 seconds Back soon" (up to 180 minutes).
- **Scenes:** "scene Intro" applies a saved scene by name.
- **Several at once:** join commands with ";" or "then", up to 6. It's all or nothing: if any part isn't understood, nothing changes and the reply names that part.

**How it behaves:**
- **Undo** steps back up to 20 commands.
- **Auto-director:** featuring someone by command turns off "follow the speaker", like picking them in the menu does.
- **Saving:** commands go through the same stage save as the buttons, so the server still checks everything (QR links, lengths).
- **Help:** "What can I say?" lists examples you can click.

**How it was checked:**
- **Tests:** 4 new web tests in `lib/commands.test.ts`, covering every command type, unclear and unknown names, all-or-nothing chains, scenes by name, and polite or punctuated commands ("Please take Carol King off stage."). Totals: 361 API (no API change), 240 web.
- **In a live studio** (my test studio, own tab):
  - "solo host then lower third Host Check, Your host; banner Welcome to the show!" gave the solo layout, the lower third and the banner.
  - "grid; make it sparkle" changed nothing and named the unknown part.
  - "2 minute countdown Back soon" showed the countdown, and "clean screen" hid everything.
  - Three undos put the studio back exactly as it was (side-by-side layout, its poll banner).

## QR code for two-step sign-in setup (v1.172.0)
Setting up two-step sign-in used to mean typing a 32-character key into an authenticator app. Now the account page shows a QR code to scan, with the key and setup link still below it for anyone who can't scan.
- **How it's made:** the code is made on the server (segno) from the authenticator link and returned inside the signed-in setup reply, as a PNG data image. The secret never goes into a URL, a log or a cache, and the public `/qr` maker still refuses non-web links like this one.
- **Tests:** a new API test decodes the image with zxing-cpp and gets back exactly the `otpauth://` link, with the right key and issuer. The public maker refusing it is checked too. Totals: 361 API, 236 web.
- **In the browser:** on host-check's account page, "Set up" showed the QR code (loaded, white background) above the typed key. Cancel removed it, and two-step sign-in stayed off: setup does nothing until a code from the app confirms it. The browser pane has no QR reader, so the on-screen copy wasn't decoded, and no real authenticator app was used.

## Sign-up no longer reveals which emails have accounts (v1.171.0)
Sign-up used to answer "Email already registered", which let anyone check whether an address uses DataYade. The owner approved changing it now that real email works.

How it works now:
- **Same reply for every address:** "Check your email: we sent a link to finish signing up." The difference only reaches the inbox:
  - **A new address** gets a link (`/signup/<link>`) that creates the account, with its email already confirmed, and signs in. It works once and lasts 24 hours.
  - **A taken address** gets "Someone tried to sign up with your email… Nothing was changed", with sign-in and reset links. The existing account and password are untouched.
- **No account before the link:** this also closes "pre-registration": before, anyone could create an account on someone else's address first. A later link from the real owner wins, and all other pending links for the address stop working.
- **Same work on both paths:** the password is hashed either way, so replies take about as long. There are 5 sign-up emails per address per hour, the same limit whether or not it's taken.
- **API:** `POST /auth/register` now returns 202 `{status, message}`, and the new `POST /auth/register/complete {token}` returns the tokens (201, cookie for the web, refresh token for the native apps). There's a new `signup_requests` table (migration 0035), and deleting an account also clears pending sign-ups for its address.
- **Web:** the sign-up form shows the "check your email" message. A new page finishes the sign-up from the link. An invite's "where to go next" is carried over when the link opens in the same browser.

How it was checked:
- **Tests:** 5 new API tests: same reply and no account or cookie for a taken address; the owner's note; the link signs in once with a confirmed email; the newest link wins; expiry; the per-address limit; weak passwords refused before any email; a stranger can't claim an address. The 62 sign-ups across the other tests now go through the emailed link, like a person; tests that already had an unconfirmed-email step now set that state up directly. Totals: 360 API, 236 web.
- **In the browser,** with the API's email kept in the local outbox (no real email sent):
  - Signing up a new test address and the existing host-check address showed the identical message.
  - The outbox had a sign-up link for the first and a "someone tried" note for the second.
  - Opening the link landed on the dashboard signed in, with no "confirm your email" banner; opening it again said the link was invalid or used.
  - The test account was deleted afterwards, and the browser was signed back in to host-check.
- **Timing:** 4 replies each against the running server: 2.1–2.4 s for the taken address, 2.1–2.2 s for new ones.

## QR codes (v1.170.0)
The last missing piece of studio branding media (roadmap phase 4). With the owner's go-ahead, two packages were added from PyPI:
- `segno` 1.6.6 (76 KB, pure Python) makes the codes;
- `zxing-cpp` 3.2.2 (1.2 MB) reads them back, in tests only, to prove they scan.

What it does:
- **On the stream:** a new "QR code on screen" section in the studio's Scenes panel takes a link, a label (for example "Scan to register"), a corner and a size (Small to Extra large). A white card with the code and its label then appears in that corner of the stream. When a banner is showing, a bottom QR code moves up above it.
  - The stream page has no login, so it gets a server-signed image link for exactly that one link, like the logo. A changed link or a forged image address is refused.
- **Guest links:** after "Invite guest", a "QR code (join from a phone)" section shows the guest link as a QR code.
- **Webinars:** each webinar on the dashboard has a "QR code" button that shows the event page's code, with PNG and SVG (for print) downloads.
- **API:**
  - `GET /qr?d=<link>&format=png|svg` (signed in) makes a code;
  - `GET /qr/{signature}.png?d=<link>` is the stream image;
  - the stage has a new `qr` setting.
  - Only http(s) links up to 300 characters are accepted.

How it was checked:
- **Tests:** 2 API tests decode the exact PNG bytes the server sends with zxing-cpp. They cover:
  - the download endpoint, including a 290-character link;
  - the SVG has no script;
  - non-web links refused;
  - signed-out refused;
  - the stream image without login, and a forged link refused;
  - client-supplied image addresses ignored.
  
  Plus 2 web tests (the helpers, and stage parsing and placement above a banner). Totals: 355 API, 236 web. Contract regenerated (152 paths).
- **In the browser and on a real stream:** in my test studio (separate tab), I set the QR code to an event link with "Scan to register" and showed it, then went live to the local RTMP test receiver.
  - **Decoding:** FFmpeg grabbed a frame of the actual 720p stream, and zxing-cpp decoded the link from it.
  - **Layout bug:** the frame showed the label hidden behind a banner left on that studio. The code now moves above a banner. A second broadcast showed the label clear, and the code still decoded.
  - **Guest link:** the QR code loaded.
  - **Webinar:** a test webinar's QR code loaded, with both download buttons. The downloads weren't clicked, to avoid saving files to the PC; the endpoint is tested.
  - **Cleanup:** the QR code was hidden again and the test webinar deleted.

## Real email through Gmail (setup, no version change)
The owner set up a Gmail app password, and the local app now sends real email instead of writing it to `data/outbox`. The settings live only in the git-ignored `.env`: `DY_MAIL_BACKEND=smtp`, `DY_SMTP_HOST=smtp.gmail.com`, port 587, login, app password, and a sender matching the login.
- **Checked:**
  - Gmail accepted the login.
  - A test message from the account to itself was accepted with no refused recipients, and the owner confirmed it arrived.
- **Safety:** test runs force the local outbox and blank the mail server (`tests/conftest.py`), so they can never send real email.
- **Still to do for public use:**
  - Links in emails point to `http://localhost:3000` until the app is hosted.
  - Gmail allows about 500 messages a day and shows the personal address as the sender. A sending service on its own domain is better before inviting testers.
  - Emails to made-up test addresses now bounce back to that inbox.

## Title, description and hashtag ideas (v1.169.0)
Roadmap phase 8's last item: help with what to call a clip and what to write under it. The ideas are written from the transcript by rules (`app/postcopy.py`). No AI service is used and nothing leaves the computer.
- **In the editor's Captions panel:**
  - **For the whole recording:** "Write a title & description".
  - **For each highlight:** "Title & description ideas".
- **What each shows:**
  - **Titles:** up to 3 title ideas, best first, each with a Copy button. They are a "3 Quick Editing Tips"-style promise when the speaker makes one, the strongest question, and the opening hook sentence. Each is cleaned up (um/uh and "so," removed) and cut on a whole word to 70 characters.
  - **Description:** the first sentences with content, about 250 characters.
  - **Hashtags:** the topic words said most often, with plural and singular counted together and everyday words skipped. Vertical shorts add #shorts.
  - **Copy all:** puts the chosen title, the description and the hashtags in one block, ready to paste into an upload form.
- **API:**
  - each highlight from `GET .../transcript/highlights` now carries `copy` (titles, description, hashtags);
  - `GET .../transcript/copy?start=&end=` gives the same for the whole recording or a stretch.
- **Copying:** a shared `copyText` helper falls back to the classic select-and-copy method when the browser refuses the Clipboard API. The webinar "Copy link" button uses it too.
- **Tests stay local:** `.env` can now hold a real mail server, so the test setup blanks it out. Test runs can never send real email.

How it was checked:
- **Tests:** 3 new API tests (title ideas from a list promise and a question, fillers cleaned, length limits, description, hashtags merging plurals and skipping everyday words, long and empty input) and the highlights endpoint test extended (each highlight's ideas, the `/copy` endpoint for the whole recording, a range and an empty range, other workspaces refused). 1 web test (the copy block and #shorts). Totals: 353 API, 234 web. Contract regenerated (150 paths).
- **In the browser:** I made a 33 s spoken talk with Windows' built-in voice, uploaded it as the local test host, transcribed it locally and opened it in the editor in a separate tab.
  - **Titles:** "3 Quick Editing Tips", "Have you ever lost a whole edit because you forgot to save?", and the opening sentence. The description started "Today I want to talk about editing podcasts."
  - **Hashtags, first try:** "#editing #save #second #captions", which wasn't good enough. So ordinals and everyday words are now skipped, and plurals are merged.
  - **Hashtags, after the fix:** "#editing #podcast #captions" for the recording, and the highlight's ideas added #shorts.
  - **Copying:** "Copy all" first failed in the browser pane (Clipboard API refused). After the fallback it reported "copied".
  - **Cleanup:** the test project, file and transcript were deleted.

## Approval stage (v1.168.0)
Roadmap phase 8 asks for an approval stage before clips go out. A project can now be sent for review and approved, all from the dashboard.
- **Steps:**
  - An editor clicks **Ask for review** and can add a note. They can **Withdraw review** while it waits.
  - Owners and admins see **Approve** and **Ask for changes**. Asking for changes needs a note saying what should change.
- **Notifications:** a request notifies the owners and admins (not the person asking), and a decision notifies the person who asked, through the v1.166.0 bell. Each step is also in the workspace activity history.
- **Dashboard:**
  - **Badges:** each card shows "In review", "Changes asked" or "Approved ✓", with the note.
  - **Edited since approval:** an approval covers the revision approved. A later edit shows "Edited since approval" and offers a new request.
  - **Filter:** a "N waiting for review" button shows only projects waiting.
- **API:**
  - `POST /workspaces/{w}/projects/{id}/review` takes `request`, `withdraw`, `approve` or `changes`, plus an optional note.
  - Editors can request and withdraw; owners and admins decide.
  - Six columns were added to `projects` (migration 0034).
  - Like filing, a review step doesn't change "last edited".

How it was checked:
- **Tests:** 1 API test covering the whole flow:
  - **Roles:** viewers refused, editors can't approve, decisions need a waiting request;
  - **Notifications:** sent with the note and link, and not sent to yourself;
  - **Changes:** a note is required;
  - **Revisions:** asking again after an edit records the new revision; an edit after approval keeps "approved" with the older revision;
  - **Withdrawing:** only from "review";
  - **Other workspaces:** refused;
  - **Activity:** entries written.
  
  Plus 2 web tests (badges, actions by role and state). Totals: 350 API, 233 web. Contract regenerated (149 paths).
- **In the browser:** as the local test host, I created "Review check" in a separate tab.
  - **Requesting:** "Ask for review" with a note showed "In review" with the note, "1 waiting for review", and Approve / Ask for changes / Withdraw.
  - **Asking for changes:** the note field was required. With a note, the card showed "Changes asked" with the note.
  - **Approving:** I asked again and approved. The card showed "Approved ✓" and the waiting count went away.
  - **Editing afterwards:** renaming the project turned the badge into "Edited since approval" and brought back "Ask for review".
  - **Activity:** the history listed each step in order.
  - **Cleanup:** the project was deleted for good. The test account's other projects, studio and file (added by hand) were left alone.
- **Not seen live:** notifications to another person. The test workspace has one member, and you aren't notified about your own steps. The test above covers them.

## Project types (v1.167.0)
Roadmap phase 1's last open item. Projects always had a "kind" in the database, but nobody could choose it and nothing used it. Now a project is **Video** or **Audio**.
- **Creating:** a blank project gets a type picker (🎬 Video / 🎙️ Audio). A starter sets the type itself: "Podcast episode" makes an audio project, the others video.
- **Dashboard:**
  - each card shows its type;
  - type filter buttons with counts appear once the folder holds both kinds;
  - "Make audio" / "Make video" changes a project's type without touching its timeline, revision or "last edited" time.
- **Editor:** an audio project opens with MP3 as the export format, a video project with MP4. Either can still be changed.
- **API:**
  - `PUT /workspaces/{w}/projects/{id}/kind` (editors and up);
  - creating a project takes `kind` (`video` or `audio`), and a starter's kind wins;
  - `GET /starters` lists each starter's kind;
  - the unused "broadcast" and "design" values are no longer accepted. I checked that no stored project used them.

How it was checked:
- **Tests:** 1 API test (default video, audio on request, invalid type refused, the starter decides, changing the type leaves the revision and timeline alone, other workspaces refused) and 1 web test (labels, filter, counts, default export). Totals: 349 API, 231 web. Contract regenerated (148 paths).
- **In the browser:** as the local test host, I created a video and an audio project.
  - **Dashboard:** the cards read "🎬 Video" and "🎙️ Audio". The filter showed "All types 2 · Video 1 · Audio 1", and Audio showed only the audio project.
  - **Editor:** the audio project opened with "MP3 audio" selected.
  - **Changing the type:** "Make audio" changed the video project's type and left it at rev 1. With every project then audio, the filter hid itself.
  - **Cleanup:** both projects were deleted for good.

## In-app notifications (v1.166.0)
Roadmap phase 1 listed notifications as one of its last open items. There is now a bell at the top of the dashboard sidebar.
- **What sends one:**
  - the person who started it hears when an export finishes or fails (the notice opens the project in the editor);
  - the person who started it hears when a studio recording is saved to the library or fails;
  - the uploader hears when a transcript is ready or fails;
  - the webinar's creator hears about each new sign-up ("Cara registered for “Launch”" or "joined the waiting list"). A repeat sign-up sends nothing.
- **The bell:**
  - a count of unread notices (9+ past nine);
  - a list with an icon per kind (failures stand out), the time and the workspace;
  - clicking one marks it read, switches to its workspace and opens its link;
  - "Mark all read" clears the count.
  - It checks every 30 s while the page is visible.
- **Privacy and limits:**
  - Notices never include email addresses.
  - Only current members of the workspace get them, and leaving a workspace hides its notices.
  - They are kept for 30 days and at most 200 per person, and are deleted with the account or the workspace.
  - Adding one can never break the export, recording or sign-up it reports.
- **API and database:** `GET /notifications`, `POST /notifications/read`, and the new `notifications` table (migration 0033).

How it was checked:
- **Tests:** 4 API tests (sign-up notices and no repeat, reading one and all, other people can't see or mark them, signed-out refused, export done/failed/cancelled, transcript running/ready, members only, pruning, deletion with the account) and 1 web test (time wording, badge and icons). Totals: 348 API, 230 web. Contract regenerated (147 paths).
- **In the browser:** as the local test host, I scheduled a webinar and registered "Cara" through its public event page in a second tab. "Cara registered for “Bell check”" appeared under the bell.
  - **The first notice was already read** when I opened the bell, probably because it had been opened by hand in that tab.
  - **So I added a second sign-up and reloaded:** the bell showed "1 unread" with both notices listed, and "Mark all read" cleared the count.
  - **Cleanup:** the test webinar was deleted.
- **Not triggered live:** export, recording and transcript notices. They are covered by the tests through the same code they run.

## Dashboard calendar (v1.165.0)
Roadmap phase 9 also asks for a publishing calendar. This first step shows what's planned and what has happened in one month view. Publishing to platforms needs their accounts.
- **Dashboard:** a **Calendar** link opens a Monday-first month grid in the browser's time zone.
  - **On the grid:** webinars are shown as planned, live or past, and link to their event page. Broadcasts are shown for editors and up.
  - **Navigation:** previous/next month and Today buttons, with today highlighted.
  - **Coming up:** a list underneath shows the next five scheduled webinars.
- **Built on existing data:** it uses the webinar list and the v1.164.0 broadcast history, so the API didn't change.

How it was checked:
- **Tests:** 3 web tests (grid boundaries for a month starting mid-week and one starting on a Monday, events placed on their local day in time order, today, event conversion, the "coming up" order). 229 web tests pass. API unchanged at 344 tests.
- **In the browser:** I scheduled a webinar for tomorrow from the dashboard. The calendar put it on 23 December at 12:00 PM, listed it under "Coming up" and showed today's two test broadcasts on the 22nd. January 2027 correctly began its grid on Monday 28 December, and Today came back to December. The test webinar was deleted.
  - **Note:** one of those two broadcasts (12:03) wasn't started by the check. It came from a signed-in session in the same browser tab a few minutes after the v1.164.0 test.

## Broadcast history (v1.164.0)
Roadmap phase 9 asked for per-broadcast analytics. The first part that needs no platform accounts is a history of the workspace's broadcasts.
- **Dashboard:** a **Broadcasts** link (editors and up) lists the 50 most recent. Each row shows when it started and who started it, the studio and quality, the length, where it went, and how it went ("Ended", "Live now", "Stopped on an error: …", "reconnected 2 times"). A line above gives this month's count and time on air.
- **API:** `GET /workspaces/{w}/broadcasts` (editors and up) returns the history from the existing `broadcasts` table, so no migration was needed. Stream keys never appear, and a destination deleted later is listed as "a removed destination".

How it was checked:
- **Tests:** 1 API test (empty start, a 12-minute finished broadcast and a live one, removed destination, month totals, no key in the response, other workspaces refused) and 2 web tests (durations, outcome and destination wording). Totals: 344 API, 226 web. The API contract was regenerated (145 paths).
- **In the browser, with a real broadcast:** as the local test host, I added a custom RTMP destination pointing at the local MediaMTX receiver and went live from the studio. The receiver logged the incoming stream. I stopped after about 48 s.
  - **Broadcasts list:** "Host check studio · 720p · 48 s · Local test receiver · Ended", started by Host Check.
  - **Month line:** "1 broadcast, 48 s on air".

## Workspace activity history (v1.163.0)
Roadmap phase 1 listed a user-facing activity history as missing. Owners and admins can now see who did what in their workspace, and when.
- **Dashboard:** an **Activity** link (owners/admins) opens a list, newest first, 50 at a time with "Show older". It reads in plain words, for example "Host Check moved project “Launch” to the trash", "changed Mia's role from viewer to editor" or "made a co-host link in studio “Main”".
- **What's listed:** projects, files, members, studios, broadcasts, recordings, brand kits and webinars. Sign-ins and account changes stay out of it.
- **How:** audit entries now carry their workspace (`audit_log.workspace_id`, migration 0032). It's filled in automatically as each entry is saved, from the studio, file, destination or invite the entry already names, so the existing call sites didn't change.
- **New entries:** created, trashed, restored and permanently deleted projects, an emptied trash, and deleted files are now recorded too.
- **Privacy:** the API (`GET /workspaces/{w}/activity`) returns names (people, studios, projects) but not IDs, IP addresses or guest identities. Other workspaces and editors get 404/403.

How it was checked:
- **Tests:** 4 API tests (order and wording data, actor and member names, studio names instead of IDs, privacy between workspaces and roles, no sign-ins, paging without gaps, tagging from a studio) and 2 web tests (wording, who). Totals: 343 API, 224 web. The API contract was regenerated (144 paths).
- **First run:** the paging test failed because the "+" in the time offset turned into a space in the test's own URL. The test now encodes it, and the page encodes it with `encodeURIComponent`.
- **In the browser:** as the local test host, I created a project, trashed it and restored it from the dashboard. Activity showed those three lines, newest first, with the right name. After opening the studio, "Host Check opened studio “Host check studio”" appeared at the top. The test project was deleted.

## Admin changes need the password again (v1.162.0)
Until now, anyone holding an admin's session (a stolen token, or a laptop left unlocked) could change plans or press the emergency stop.
- **Rule:** admin *changes* now need a fresh confirmation. That covers editing a plan's limits, moving a workspace to another plan, the spending limit, "Check now" for alerts, and the emergency stop. Looking at the admin pages doesn't need it.
- **Confirming:** `POST /admin/confirm` checks the password, plus the 2FA code when 2FA is on. It is rate-limited to 10 tries per 10 minutes and written to the audit log. It returns a 10-minute confirmation, which the page sends as `X-Admin-Confirm`.
- **The confirmation is limited:** it is not a session, so it can't call the API by itself. It only works for the admin who made it, and a session token can't stand in for it.
- **Admin page:** a "Confirm it's you" dialog asks for the password (and code) the first time a change needs it, then retries the change. It shows the error if the password is wrong. Cancel leaves everything as it was ("Cancelled: the change was not made"). The confirmation is kept only in the page's memory.

How it was checked:
- **Tests:** 1 new API test (looking is free; changes need confirming; wrong password; non-admins; not a session; tied to its admin; session token refused; expiry; 10-try limit) and 1 web test. The existing admin and spending-guard tests now confirm first. Totals: 339 API, 222 web. The API contract was regenerated (143 paths).
- **In the browser:** the local test account was made an admin for the check and has since been revoked.
  - **First change:** "Check now" opened the dialog. A wrong password showed "That password is not right", and the right one (filled by the page itself) ran the check.
  - **Within 10 minutes:** moving the test workspace to Creator and back to Free didn't ask again.
  - **After a reload:** it asked again, and Cancel made no change.

## Trash warning emails (v1.161.0)
Projects in the trash are removed for good after 30 days. Until now that happened without any warning.
- **Email:** when 3 days or fewer are left, the workspace's owners and admins (the people who can restore) get one email per workspace. It lists each project with the days left and the date, and links to the dashboard's trash. Example subject: "1 project will soon be deleted for good". Editors and viewers aren't emailed.
- **Once only:** each trip to the trash is warned once (`projects.trash_warned_at`, migration 0031). Restoring or deleting again clears it, so a project trashed a second time gets a fresh warning.
- **Schedule:** the warnings go out with the daily purge, just after it removes expired projects.

How it was checked:
- **Tests:** 2 new API tests (the right projects and wording, once only, a fresh warning after restore and re-delete, "within a day", owners and admins but not editors). Totals: 338 API, 221 web.
- **In the browser and outbox:** signed in as the local test host, I created a project and moved it to the trash from the dashboard. I aged it to 28 days in the dev database and ran the warning job once.
  - **Email:** one email, "Trash warning check (deleted for good in 2 days, 24 Dec 2026)". A second run sent nothing.
  - **Fix:** the wording assumed several projects, so it now says "To keep it" / "delete it" for a single one.
  - **Dashboard:** the trash showed "2 days left", and Restore brought the project back. The project was then deleted for good.

## Audience reactions for the host (v1.160.0)
Viewers' emoji reactions used to float only on viewers' pages; the host had no idea how the room was reacting.
- **Studio:** the Audience chat panel now has a reaction strip, for example "👏 3 ❤️ 1 🔥 1". Reactions are listed in the same order as the viewers' buttons. Taps from the last few seconds are highlighted with "+n", so a burst stands out. It refreshes every 3 s.
- **API:** `GET /workspaces/{w}/webinars/{id}/reactions?after=` (editors) returns `totals`, the taps since `after`, and the sequence number. Totals are kept in the API's memory next to the recent taps; deleting a webinar clears both.

How it was checked:
- **Tests:** 1 API test (totals and recent counts, hosts only, cleared on delete) and 1 web test (`reactionStrip`). Totals: 336 API, 221 web. The API contract was regenerated (142 paths).
- **In the browser:** I scheduled a webinar from the dashboard, opened its doors, and entered the studio as the local test host. A scripted viewer tapped 👏👏👏🔥❤️. The strip went from "No reactions yet." to "👏 3 +3 ❤️ 1 +1 🔥 1 +1", then settled to "👏 3 ❤️ 1 🔥 1". The test webinar was deleted.

## Cancellation emails for webinars (v1.159.0)
Cancelling a webinar registration used to happen silently. Now an email confirms it.
- **Subject:** "Cancelled: <title>".
- **Body:** greets the person by first name and gives the event's time in their own zone. It says whether a registration or a waiting-list place was cancelled, that the personal link no longer works, and that their details, questions and votes were deleted.
- **Register again:** the email links to the event page so they can register again, unless the event has already ended. It never contains the old personal link. It also says what to do if someone else cancelled using their link.

How it was checked:
- **Tests:** 1 new API test (waiting-list and seated cancellations, no link in the email, no "register again" after the event ends). The waiting-list test was updated, since the promotion email now comes before the cancellation email. 335 API tests pass.
- **In the browser:** signed in as the local test host, I scheduled a webinar from the dashboard, registered on its page, then used "Cancel my registration". The page went back to the sign-up form, and the outbox held the email: "Hi Cara", "Wednesday 23 December 2026, 11:00 EST", and the event-page link. That check led to one small change: a blank line now separates the last two paragraphs. The test webinar was deleted.

## Host screens checked, banner fix (v1.158.0)
With a throwaway local account (approved by you, password generated and kept inside the browser), the host screens of the recent webinar features were finally checked in the browser. Two test viewers (scripted, no sign-in) registered, watched, asked, chatted and voted.
- **Dashboard:** the webinar line with its switches (registration open, reminder emails, replay email, replay choice) showed; "Open doors (go live)" worked; the attendance line read "2 watching now · 2 came live (avg 1 min)", and the registrations list showed "live 1 min" for each.
- **Studio:** Audience chat (viewer message shown, host reply posted, Hide → Show), Polls (draft → open, votes counted live 1 · 50% / 1 · 50%, Show on screen filled the banner) and Audience questions (Show on screen, Answered, Hide) all worked.
- **Bug found and fixed:** polls and audience questions both put text in the stream's one banner, and the poll panel refreshes its numbers every 5 s. A question shown while a poll was on screen was overwritten within 5 s, and both panels said "on screen". Now each panel remembers what it wrote and lets go once the banner shows something else (or is switched off); taking an item off screen only restores the earlier banner if that item still holds it. Re-checked: the question stayed up 11 s later, the poll let go, and "Off screen" brought the previous banner back.
- **Still not seen:** the dashboard's "waiting" count (needs a full event). The camera is blocked in the browser pane, so the picture itself wasn't checked.

How it was checked: 1 new web test (`bannerStillMine`); 220 web tests and the type check pass; no API change (334 API tests from the previous run). The test webinar was deleted; the test account stays for later host checks and will be deleted when the loop ends.

## Calendar links for webinars (v1.157.0)
"Add to calendar" used to download an .ics file only, which many people on web calendars don't know what to do with.
- **Event page:** "Add to calendar" now offers Google, Outlook.com, Microsoft 365, and "Other (.ics)" for Apple Calendar or desktop Outlook. The links open in a new tab with the title, start and end time, description and the event page filled in.
- **Email:** the registration confirmation includes a Google Calendar link.
- **Privacy:** every calendar link uses the public event page, never the personal link, because calendar entries get synced and shared.

How it was checked:
- **Tests:** 1 web test (Google and Outlook parameters, end time from the duration, no personal link) and 1 API test (the email's Google link has the right times and page and no secret). Totals: 334 API, 219 web.
- **In the browser:** on a test event page for 1 July 2027 at 16:00 UTC, 45 minutes long, the three links had 16:00–16:45 UTC, pointed at the event page and opened in a new tab. The calendar sites themselves weren't opened. The test webinar was deleted.

## Waveform cache fix on Windows (v1.156.0)
A full test run once failed with "Permission denied" on a waveform file.
- **Cause:** the background job writes a finished waveform to a temporary file and swaps it in. On Windows a file can't be replaced while someone has it open, and the waveform endpoint (which the editor asks repeatedly) could be reading the old file at that moment. The same could happen to a real user, leaving a waveform unbuilt until the next try.
- **Fix:** the swap now retries for up to a second when Windows refuses it. Reading the cache treats a file that's locked or half-written as "not ready yet" (the editor asks again) instead of an error.

How it was checked:
- **Tests:** 2 new API tests. One simulates the refusal and also holds the file open for real on this PC, and the swap lands once the reader lets go. The other checks that missing, half-written and complete cache files read correctly.
- **Repeats:** the waveform tests ran 5 times in a row, then the full suite. Totals: 333 API, 218 web.
- **No browser check:** nothing visible changed.

## Webinar reactions (v1.155.0)
Viewers can now cheer without typing.
- **Viewers:** under the live picture on the event page there's a row of six reactions (👏 ❤️ 😂 🎉 🔥 👍). A tap floats that emoji up over the picture right away. Everyone else's reactions float up too: the page asks every 2 s what's new since it last looked. Your own taps aren't drawn a second time when they come back, and a big burst is capped at 8 of each kind per refresh so it stays readable.
- **Server:** reactions are kept briefly in the API process's memory (the last 500 per webinar), since they only matter for a few seconds. They're accepted only while live and not from the waiting list, at most 10 per person per 10 s.

How it was checked:
- **Tests:** 1 new API test (closed before live and after the end; counts after a point; unknown emoji and wrong link refused; rate limit) and 1 web test (own taps left out, bursts capped). Totals: 331 API, 218 web.
- **In the browser:** I joined a live test webinar and tapped 👏 twice; both floated up over the picture. Another viewer then sent 4 🎉 and 2 🔥 through the API. Counting every emoji that floated on the page gave exactly 👏 2, 🎉 4, 🔥 2, so none were missing or doubled. The test webinar was deleted.

## Webinar audience chat (v1.154.0)
Viewers could ask the host questions but couldn't talk to each other. Now there's a live chat.
- **Viewers (event page):** while the webinar is live, registered viewers (not people on the waiting list) see a Chat box. Messages show first names only, their own as "You", and the host's highlighted with "(host)". The box refreshes every 3 s, stays scrolled to the newest message unless the viewer has scrolled up, and stays readable (closed) after the end. Up to 300 characters, at most 8 messages per person per 30 s.
- **Host (studio, "Audience chat" panel):** while the studio's webinar is live, read along, reply as yourself, and hide a message (or show it again). Hidden messages disappear from viewers' open pages at their next refresh.
- **Data:** messages are deleted with the webinar or workspace, and a viewer's own messages when they cancel their registration. They're included in the data export. Up to 5,000 per webinar.

How it was checked:
- **Tests:** 1 new API test (closed before live and after the end; first names only, no emails; "after" paging; host messages; hiding and the removed list; empty text, wrong link and rate limit refused; cancelling takes a viewer's messages; another workspace refused) and 1 web test (merging and removing messages). Totals: 330 API, 217 web.
- **In the browser:** on a live test webinar, I registered and sent a message, which showed as "You". A second viewer and the host then posted through the API; both appeared within a refresh, the host's marked and highlighted. Hiding the second viewer's spam made it disappear from the open page about 2 s later. The test webinar was deleted.
- **Not seen:** the studio panel (the browser is signed out).

## Webinar waiting list (v1.153.0)
A full webinar used to turn new sign-ups away.
- **Joining:** when every seat is taken, the event page offers "Join the waiting list". It holds as many people as there are seats; beyond that, sign-up is refused. People on it get a "You're on the waiting list" email with their link. Their page shows their place in line ("number 1 in line"); they get no live seat and no reminder emails while waiting.
- **Moving up:** when someone cancels, or the host raises the number of seats, the oldest waiting sign-ups move up, get a "You're in" email (time in their own zone), and their open page switches to registered within about 10 s.
- **Host:** the dashboard shows "N registered · M waiting". The registrations list and CSV mark who is waiting.

How it was checked:
- **Tests:** 1 new API test (place in line, no live seat while waiting, no reminders, moving up on cancel with the email and link); the capacity and cancel tests were updated. The webinar tests now reset the sign-up rate limit before each test, because the file signs up more people than one network may in an hour. Totals: 329 API, 216 web.
- **In the browser:** for a one-seat test event whose seat was taken, the page offered "Join the waiting list". Joining showed "number 1 in line". Cancelling the seat holder's registration moved the waiting person up: the "You're in" email was in the outbox, and the open page switched to "You're registered" about 5 s later. The test webinar was deleted.
- **Not seen:** the dashboard count (the browser is signed out).

## Cancelling a webinar registration; 404 for missing events (v1.152.0)
- **Cancel:** people who registered can now take it back. "Cancel my registration" on the event page (until the event ends) asks for confirmation, then deletes their registration with their name, email and link, their questions, their upvotes and their poll votes. Their place frees up, and the page goes back to the sign-up form. The confirmation email now says how to cancel.
- **404:** a link to an event that doesn't exist (mistyped, or deleted by the host) now gets a real 404 status with an "Event not found" page, instead of a 200 page that loaded and then said so. If the web server can't reach the API, the page loads as before.

How it was checked:
- **Tests:** 1 new API test (the email mentions cancelling; a wrong link is refused; after cancelling, the link is dead and the registration, question and poll vote are gone; a full event takes a new sign-up). Totals: 328 API, 216 web.
- **In the browser:** I registered for a one-seat test event, which made it "full". Clicking "Cancel my registration" asked for confirmation; after accepting, the page went back to the sign-up form, the browser had forgotten the link, the host's list was empty and the event was no longer full. /e/doesnotexist was served with status 404 and showed "Event not found". The test webinar was deleted.

## Webinar replay email (v1.151.0)
After a webinar, registrants had to come back to the event page on their own to find the replay.
- **What's sent:** once a webinar has ended and has a replay, the background job (the same one that sends reminders, every minute) emails each registrant once with their personal link. People who came live get "Replay: <title>" with thanks; the rest get "You missed it, but the replay of "<title>" is ready".
- **When:** only within 7 days of the end. The end time is now recorded when the status becomes ended, and cleared if the webinar is reopened. Each person is marked before the send, so a crash can't email them twice.
- **Switch:** a per-webinar "Replay email" switch on the dashboard (on by default).

How it was checked:
- **Tests:** 1 new API test (nothing before there's a replay; one email each with the right wording and link; nothing when switched off or more than 7 days after the end). Totals: 327 API, 216 web.
- **Live:** registered on a test event in the browser, then cleared that browser's remembered link. Ending the webinar with a replay video put the "You missed it" email in the outbox about 36 s later, exactly once. Its link opened the event page straight to the replay (10 s, 1920 px wide), and the secret was removed from the address bar. The test webinar was deleted.
- **Not seen:** the dashboard switch (the browser is signed out).
- **Unrelated flaky test:** one waveform test failed once in the full run on a Windows file lock and passed when re-run (noted in KNOWN_ISSUES).

## Webinar polls (v1.150.0)
Hosts can now ask their webinar audience multiple-choice questions.
- **Host (studio panel, next to Audience questions):** write a question with 2–6 answers; it's saved as a draft that viewers can't see, so polls can be prepared ahead. Then:
  - "Open to viewers", then "Close and show results" (or reopen);
  - "Show on screen", which puts "Poll: question · answer 50% · …" in the stream's banner and keeps the numbers up to date while shown, restoring the previous banner after;
  - Delete.
  The panel shows the votes for each answer as they come in.
- **Viewers (event page, registered):** open and closed polls appear above Questions. Viewers pick an answer while it's open and can change it. The results (bars and percentages that add up to 100) appear once they've voted, or for everyone once it's closed; then the answers lock.
- **Limits:** up to 50 polls per webinar; votes are limited to 20 a minute per person. Polls are deleted with the webinar or workspace and included in the data export.

How it was checked:
- **Tests:** 1 new API test (bad polls refused, drafts hidden, no results before voting, changing a vote, wrong link, closed polls refuse votes but show results, another workspace refused, delete) and 1 web test (percentages, banner text). Totals: 326 API, 216 web.
- **In the browser** (viewer side): on a test event with an open poll that another registrant had voted on, the poll showed three answers and no results. Voting "Audio" showed 2 votes at 50/50 with Audio ticked; switching to "Cuts" moved the vote. Closing the poll through the API turned it to "Closed" with the answers locked within one refresh.
- **Not seen:** the host panel (the browser is signed out). The test webinar was deleted.

## Webinar attendance stats (v1.149.0)
Hosts could see who registered and whether they watched, but not for how long, or how many people are watching now.
- **Watch time:** while someone watches live (or the replay is playing), the event page sends a small "still watching" report every 30 s, and a last one when they stop. The server adds the time since that person's previous report. A gap of more than 45 s (laptop asleep, came back later) adds nothing, and reports for something that isn't on (live after the end, a replay that doesn't exist) are ignored. Reports are limited to 6 a minute per person.
- **Host stats:** each webinar in the list now carries how many came live and their average minutes, how many watched the replay and their average, and, while live, how many are watching now (a live report in the last 75 s). The dashboard shows it as one line under the webinar and refreshes every 30 s while one is live; the registrations list and CSV gain live and replay minutes per person.
- **Database:** four new columns on registrations (migration 0026).

How it was checked:
- **Tests:** 1 new API test with a controlled clock: two viewers for 4 and 1 minutes, the long gap, leaving, the end, a replay played for 1.5 minutes, a wrong link, the rate limit. Two older tests were updated for the new fields. Totals: 325 API, 215 web.
- **Live, from the event page:** registered on a test webinar put live and watched for about a minute. The server had counted 1.0 minute and showed 1 watching now; clicking Leave dropped that to 0 at once.
- **Found and fixed:** the same check showed that returning after a break was credited up to 45 s of time away, so long gaps now count nothing.
- **Not seen:** the dashboard line itself (the browser is signed out); its numbers were read through the API. The test webinar was deleted.

## Link previews for webinar event pages (v1.148.0)
Pasting an event link into a chat or a social post showed only "DataYade Studio". Now the link carries the event.
- **Previews:** the event page has a small server part that fetches the public event info and sets:
  - the page title ("Title · Host");
  - a description: the time in UTC, or "Live now" / "Replay", then the description cut to 160 characters;
  - Open Graph and Twitter card tags.
- **Picture:** a 1200x630 image is drawn on the server with Next's built-in image generator (no new package): the host, the title, and the time or "LIVE NOW".
- **Search engines:** event pages are now marked noindex/nofollow, so unlisted events don't turn up in search results (previews don't depend on indexing).
- **Unchanged:** the page itself is the same as before, still running in the browser; it was moved into its own component. The app has a base address for absolute links (`NEXT_PUBLIC_APP_URL`, default http://localhost:3000).

How it was checked:
- **Tests:** 1 new web test (the date format, title and description, the cut, live and replay wording, the noindex setting). Totals: 324 API (no API changes), 215 web.
- **Fetched like a link previewer:** for a test webinar, fetching the page returned the right title, description, robots, og:* and twitter:* tags. The og:image address served a 1200x630 PNG showing the host, the title and "Thu 1 Jul 2027, 16:00 UTC".
- **In the browser:** the tab showed the event title and registration still appeared; a missing event still said "Event not found". The test webinar was deleted afterwards.

## Webinar emails in each reader's own time (v1.147.0)
Confirmation and reminder emails gave the start time in UTC, which most people have to convert.
- **What changed:** when someone registers, the event page now sends their browser's offset from UTC at the event's start time (daylight saving included) and the browser's short name for the zone ("EDT", "GMT+1"). Emails show the time in it, for example "Thursday 01 July 2027, 12:00 EDT". Without it (older registrations), the time stays in UTC.
- **Odd labels:** a zone name that doesn't look like one is replaced by "UTC±hh:mm", and offsets are limited to ±14 h.
- **No new download:** Windows' Python has no time-zone data without the `tzdata` package. Instead, the browser (which knows the rules) supplies the offset for that date.

How it was checked:
- **Tests:** 1 new API test (formatting with and without a zone, half-hour zones, a date that moves past midnight, an untrusted label, the confirmation and reminder emails, a bad offset refused) and 1 web test. Totals: 324 API, 214 web.
- **In the browser** (its zone is America/Toronto): the event page for a July event at 16:00 UTC showed "12:00 PM". Registering there sent a confirmation email reading "Thursday 01 July 2027, 12:00 EDT", so summer time was applied. The test webinar was deleted afterwards.

## Webinar reminder emails (v1.146.0)
People forget webinars they signed up for; now they're reminded.
- **Two reminders:** a background job (every minute, in the API process) emails each registrant once a day before ("Tomorrow: …", or "Later today: …" when less than 12 h is left) and once about 15 minutes before ("Starting soon: …", or "starts now" if the doors opened late).
  - Each email has the person's own watch link.
  - Someone who signed up in the last hour doesn't get the day-before email. Once the "soon" one went out, a "tomorrow" one never follows.
- **Personal links:** to send them, the link's secret is now also kept encrypted with the server key (lookups still use the hash). It is left out of data exports.
- **Moving the start** sends the reminders again for the new time. Ended webinars and ones with the dashboard's new "Reminder emails" switch off get none.
- **No double sends:** each send is marked in the database before the email goes out, so a crash can't send the same person a reminder twice.

How it was checked:
- **Tests:** 1 new API test, run against a simulated clock:
  - too early: nothing; the day before: one each, with the person's link; not again;
  - between the two: nothing; 10 minutes before: "Starting soon";
  - moving the start: again, "Later today", "starts now"; a late sign-up gets only the soon one, with the plain page link;
  - switched off or ended: nothing.
  - Totals: 323 API, 213 web.
- **Live:** with the API running, a webinar starting 12 minutes later got one registrant. About a minute later the "Starting soon" email was in the dev outbox; a minute after that there was still only one. Opening its link in the browser showed the event page already signed up, with the countdown. The test webinar was deleted afterwards.

## Webinar audience questions (v1.145.0)
Viewers couldn't take part in a webinar; now they can send questions to the host.
- **Event page:** a registered person sees a **Questions** box before and during the event. They can ask (500 characters), see everyone's questions with first names only (their own marked "You"), and upvote or take the upvote back. Open questions with the most votes come first, answered ones after, and hidden ones disappear. It refreshes every 5 s.
- **Studio (host side):** an **Audience questions** panel for the studio's live (or next scheduled) webinar shows full names, votes and status. Each question can be marked **Answered**, **Reopened** or **Hidden**, or shown on screen with **Show on screen**: the stage banner then reads "Ada asks: …", in the stream, on stage and in every viewer's live view. **Off screen** puts back the banner as it was.
- **Scenes panel:** it now follows stage changes made elsewhere (by this panel or a co-host) instead of overwriting them on its next edit.
- **Limits:** 5 questions per person per 10 minutes and 1000 per event. Nothing new can be asked after the event ends. Questions are deleted with the webinar or the workspace and are in the data export.

How it was checked:
- **Tests:** 1 new API test (asking, the whitespace clean-up, refusing bad links and empty or long text, vote toggling and order, first names only for viewers, hiding and answering, permissions, the burst limit, no questions after the end, looking up a studio's webinars, deletion with the webinar) and 1 web test (banner text). Totals: 322 API, 213 web.
- **In the browser,** with a test webinar set live and two made-up attendees:
  - The viewer's page showed the other person's question under their first name. Asking and upvoting worked and the order followed the votes.
  - In the viewer's live view, "Show on screen" (run as the host through the API, the same call the panel makes) showed "Second asks: Will the replay be shared afterwards?" in the banner within 2 s.
  - Marking it answered moved it down with an "answered" label, and taking it off screen restored the earlier banner.
- **Not seen:** the host's panel itself. The browser had lost its sign-in and I didn't type the account password, so the panel's display is covered by the type check only. The test webinar was deleted afterwards.

## Webinars: event page, registration, live watch, replay (v1.144.0)
Roadmap item 8. A studio can now host a public event that people sign up for, watch live and replay later.
- **Hosts (dashboard, "Webinars"):** schedule a webinar on a studio (title, start, length, description). Each one has:
  - an event page link (copy it);
  - **Open doors (go live)**, **End webinar** and **Reopen**;
  - a "Registration open" switch;
  - a **Replay** picker (any video or audio in the library);
  - the registrations list (name, email, when, watched live / watched the replay) and a CSV download (spreadsheet formulas are neutralised);
  - Delete.
- **Event page `/e/{slug}`** (no account; the slug is random): the host's workspace name, title, time in the visitor's own time zone, a countdown, **Add to calendar** (.ics) and the description.
  - **Register** takes a name and email. A personal link is emailed (only its hash is stored) and this browser remembers it. A link opened from the email moves into the browser and out of the address bar.
- **Live:** when the doors open, the page shows **Watch live now** within 10 s. The viewer gets a watch-only, hidden room token: they see and hear the same composed stage as the stream (layout, overlays, branding), can't publish or send chat, and never appear to the host or on stage.
  - Ending the webinar removes everyone still watching.
- **Replay:** once ended with a replay picked, registered people get a player. The file is served only with a valid personal link, and seeking works.
- **Privacy:** registrations are deleted with the webinar or the workspace, and are part of a member's data export (without link hashes).

How it was checked:
- **Tests:** 3 API tests (the whole lifecycle with token checks, capacity and closed registration, CSV, permissions, account deletion) and 4 web tests (countdown text, local time input, which link wins, calendar file). Totals: 321 API, 212 web.
- **In the browser** (host in the studio on the test pattern and test tone, a second tab as the attendee):
  - Scheduling from the dashboard worked; the event page showed the countdown; registering worked and the email (with the link) landed in the dev outbox.
  - Opening the doors brought up "Watch live now" on the attendee's page. The live stage showed the host's picture with sound playing, and the host's page didn't list the viewer.
  - The first viewer got only 320x180. Adaptive streaming judged the video by its scaled-down size, so viewers now always take the best layer (640x360 here, the source size).
  - Ending sent the viewer out and the page said it had ended. Picking a studio recording as the replay brought up a player (1280x720, seeking to 0:05 worked).
  - The test webinar and its registration were deleted afterwards.

## Highlight finder and one-click shorts (v1.143.0)
The second half of roadmap item 7 (repurposing): find the parts of a long recording worth posting on their own.
- **Find highlights**, in the editor's Captions panel for a transcribed clip (`app/highlights.py`, rules that run here, no AI service, nothing leaves the computer). It suggests up to 5 stretches of 15-60 s, best first, never overlapping, each with:
  - its time range and text;
  - the reasons it scored well: starts cleanly (not on "and", "so", "but"), ends on a full sentence, asks a question, promises a list ("three tips"), hook words ("mistake", "secret", "never"...), strong words, lively pace, no um or uh.
  - Stretches are built from sentences, using the word timings, so a long caption segment doesn't hide a good start. Stretches that score below zero aren't suggested.
- **Play here** moves the playhead to the highlight.
- **Make a vertical short** opens a new 1080x1920 project with just that part (picture cropped to fill) and captions in short word-timed lines broken to fit the width. **Make a clip** does the same in the source's own shape. Endpoints: `GET .../transcript/highlights` and `POST .../transcript/highlights/project`.
- **Preview fix:** the editor preview now sizes text like the export (per 1080 px of height). Before, on canvases that aren't 1080 high (vertical, 4K), the preview showed text smaller than it came out.

How it was checked:
- **Tests:** 6 API tests (scores and reasons, picking without overlap, sentence building from word timings, short caption lines trimmed to the clip, line wrapping, the endpoints with permissions and bad ranges). Totals: 318 API, 208 web.
- **Live, on a 42 s talk spoken by Windows' built-in voice** (a rambly start, three editing tips, a lunch aside, a question-led ending), transcribed locally:
  - It found one highlight, 0:09-0:41, starting exactly at "Here are three tips", with its reasons.
  - Play here moved the playhead to 0:09.88.
  - Make a vertical short opened a 9:16 project of 31.5 s with short captions. The first export showed the captions running off the sides (the export doesn't wrap text), so lines are now broken to fit; the second export's frame showed them fitting.
  - The test projects and files were deleted afterwards.

## Auto-director: follow the speaker (v1.142.0)
Roadmap item 7, rule-based first: the studio can cut to whoever is talking, like a live producer would.
- **Turning it on:** tick **Follow the speaker (auto-director)** under the Layout in the studio's Scenes panel (host or co-host). It switches the stream to the Speaker layout and from then on picks the featured person.
- **How it decides** (`lib/director.ts`, a small set of fixed rules, no AI model):
  - Someone new must speak for 1.5 s before the cut, and cuts are at least 4 s apart, so a cough or an "mm-hm" doesn't cut away.
  - Silence keeps the current shot, and only people on stage count.
  - If the featured person leaves the stage, the next speaker is taken straight away.
- **Manual control wins:** picking a featured person by hand turns the director off. The setting is remembered per studio on that computer.
- **Test tone:** a new microphone option, "Test tone (no microphone needed)", publishes a quiet steady tone, so a studio (and the director) can be tried without a microphone, like the video test pattern.

How it was checked:
- **Tests:** 5 web tests for the rules (first speaker at once, holding the floor and spacing cuts, a quick interjection not cutting, silence, people off stage, the featured person leaving). Totals: 312 API (unchanged), 208 web.
- **In the live studio**, with the host and a guest (second tab) both on test tones:
  - With only the guest sounding, turning the director on set the Speaker layout and featured the guest.
  - Muting the guest and unmuting the host cut to the host 2.1 s later, exactly once; the studio's saved stage had the host featured.
  - Picking the guest by hand turned the director off and kept the guest featured.
  - The studio was then set back to Side by side with the automatic featured person, and the test-tone choice undone.

## Local recording survives a reload (v1.141.0)
Finishes roadmap item 6. Before this, a reload or a closed tab threw away that person's whole local file.
- **The server saves abandoned uploads.** A check every 30 seconds saves a file that has stopped getting data, using everything that arrived, when:
  - the same person has started a new file in the take (they came back after a reload) and nothing has arrived for 90 seconds;
  - or the take has ended and nothing has arrived for 5 minutes (time for slow uploads to finish);
  - or nothing has arrived for 30 minutes.
- **The saved file is complete.** What arrived is a playable start of the WebM, and FFmpeg writes its length as usual.
- **No double saves.** The browser and the server claim a file before saving it, so it can't be saved twice; an old tab coming back is told the file is already saved.
- **Recording carries on after a reload.** Re-entering the studio while a take is on starts a new file as soon as the camera or microphone is up.
  - *Bug fixed:* someone joining while a take was already running got "you have no camera or microphone to record" and was never recorded, because the check ran before their camera had started. This affected anyone joining late, not just reloads.
- **Edit together** now puts all of a person's files on that person's one track, one after the other at their real times.
- **Bug fixed:** the disk sweep (which removes files no database record points at) didn't know about local recordings still arriving, and could have deleted the partial file of a recording longer than an hour. It now keeps them.

How it was checked:
- **Tests:** 2 new API tests:
  - a reload: left alone at first, saved once replaced and idle, an old tab can't add to a saved file, both pieces on one track at 0 s and 12 s;
  - an ended take: saved only after 5 minutes, an empty upload marked failed, the sweep keeping the file.
  - Totals: 312 API, 203 web.
- **In the live studio** (test pattern):
  - I started a take, recorded about 10 seconds, and reloaded the page. On re-entering, the new recorder hit the late-join bug above; after the fix, recording carried on straight away in a new file.
  - About 90 seconds later the server saved the first file (8 seconds: the piece being recorded at the moment of the reload was lost, as expected).
  - After stopping, Edit together showed one track with the 8-second clip at 0 s and the 48-second clip at 1:30, the real gap.
  - The test files and project were deleted.

## Edit a local take together (v1.140.0)
The follow-up to local recording: once a take is over and the files are in, the host's Local recording panel shows **Edit together →**.
- **What it opens:** one new editor project with every saved file of the take.
  - Each person is on their own video track, laid out in a grid that fills the frame: 2 people side by side, 3–4 in a 2×2 grid, and so on. The project is 1920×1080; one person alone keeps their own size.
  - Each clip starts at the moment that person started recording, so everyone is lined up.
  - Sound-only files go on an audio track.
  - Every clip can be trimmed, moved or rearranged like any other.
- **Who can use it:** workspace editors (co-hosts see the panel but not this button, as the project belongs to the workspace).
- **Bug fixed along the way:** when two people's files finished at the same moment, the host's file reached the library but was left without a link to its track. That broke "Edit together" for that person.
  - Adding the library file and linking it to the track are now one database write, so they can't get out of step. The same goes for a file that is already in the library.
  - Local files are now marked as local recordings from the start.

How it was checked:
- **Tests:** 3 new API tests (grid layout stays inside the frame for 1–9 people, a 2-person take opens as a lined-up 1920×1080 project, outsiders refused, the same file twice links to one library item). Totals: 310 API, 203 web.
- **In the live studio** (test pattern):
  - The host and a guest (second tab, invite link) recorded for 10 seconds; both files were saved and linked, and the API logged no errors.
  - **Edit together** opened the editor with both on their own tracks. The guest had started 1.3 s earlier, so the host's clip starts at 1.3 s.
  - At 5 s the preview shows them side by side, with their burned-in clocks 20 ms apart.
  - The test projects and files were deleted afterwards.

## Local per-participant recording (v1.139.0)
Roadmap item 6, a Riverside-style feature: each person is recorded on their own computer at full quality, so a bad connection lowers the live picture but not the recording.
- **Starting:** the host or a co-host clicks **Record everyone locally** in the studio's new Local recording panel. This opens a "take".
- **While a take is on:**
  - Every browser in the room records its own camera and microphone (WebM, about 5 Mbit/s video and 128 kbit/s sound) and uploads it in 4-second pieces as it goes.
  - Everyone sees a red "● Recording you locally" badge with how much has been sent.
  - The host's panel lists each person's upload.
- **Ending a file:** stopping the take, or a person leaving, ends their file. The rest is sent, and the file goes to the workspace's media library as "Studio - Name - local date.webm", with its duration written in by FFmpeg so the editor can use it.
- **Network trouble:** the uploader waits and retries (up to about 10 minutes) and never sends a piece twice. If an answer was lost, it asks the server what it already has and sends only the rest. Closing the tab with an upload pending asks first.
- **Guests need no account:** they prove who they are with the room pass they joined with. It's signed by the live server, names the room and the person, and only that person can write to their own file.
- **Limits:** bytes in flight count against the workspace's storage quota. Unfinished uploads are cleared after a day, and takes are deleted with the studio (migration 0021).

Not done yet: carrying on after a page reload, and lining up everyone's files on a timeline. See KNOWN_ISSUES.

How it was checked:
- **Tests:**
  - 3 API tests (`test_local_recording.py`): the take, ordered and resent chunks, other people refused, quota, the file in the library, room-pass rules including forged and expired passes, co-hosts, bad files, stale uploads cleaned.
  - 5 web tests (`lib/localrec.test.ts`): ordering, retries through network errors and a lost answer, resending only the missing part, giving up.
  - Totals: 307 API, 203 web.
- **In a live room** (test pattern):
  - The host recorded alone, and got a 17.9-second, 640×360 WebM in the library.
  - Then the host and a guest (in a second tab, through an invite link) were recorded together. The guest left partway through and their 13.7-second file was saved straight away; the host's 27-second file was saved when the take stopped.
  - A frame from the guest's file shows the guest's own picture.
  - The test files were deleted afterwards.

## Brand kits (v1.138.0)
Roadmap item 5 (StreamYard gap): a workspace's look, saved once and applied to any of its studios in one step.
- **Saving:** in the studio's **Brand kits** section, a host saves the current look under a name (up to 10 per workspace; saving under the same name updates the kit).
- **What a kit holds:** the background colour, name tags on or off, the logo (image, position, size), the background image, the overlay, and the lower-third and banner colours.
- **What it never holds:** the layout, who's on stage, texts, or anything showing right now (lower third, banner, countdown).
- **Applying:** a kit applies to any studio in the workspace and leaves that studio's layout, texts and what's showing alone. Images deleted since the kit was saved are dropped quietly. Co-hosts can apply kits but not save or delete them.
- **Storage:** kits are stored with the workspace (migration 0020), and saving and deleting are audit-logged.

How it was checked:
- **Tests:** 2 new API tests (`test_stage.py`):
  - saving, and what is and isn't kept;
  - applying in a second studio keeps its layout and lower-third text;
  - saving under the same name updates the kit, shared across studios;
  - a deleted image is dropped when applying;
  - outsiders refused, and deleting a kit;
  - co-hosts can apply but not save or delete.
  - Totals: 304 API, 198 web.
- **In the live studio:** I set the background to a test blue and saved it as "Check kit", then changed the colour back. Applying the kit made the background blue again, in both the colour control and the stream preview, and the studio's saved stage had it. The colour was then restored and the kit deleted.

## Studio branding media: background image, overlay, countdown (v1.137.0)
Roadmap item 4 (StreamYard gap), except QR codes, which need a library or an encoder and are left for later.
- **Background image:** an image from the workspace's library fills the picture behind everyone.
- **Overlay:** a full-frame image on top of the video, under the logo, lower third and banner. A PNG with transparency makes a frame.
- **Countdown:** a "Starting soon" card (the title can be edited) over the whole picture, with a timer.
  - Started with 1, 2, 5, 10 or 15 minute buttons; it says "Starting now" at zero and stays up until hidden.
  - Applying a scene keeps a running countdown, and saved scenes never include a running one.
- **Checks:** pictures are checked like the logo: this workspace's PNG, JPEG or WebP only, and drawn only from server-signed addresses (the stream page ignores anything else in the room's shared state). A picture deleted later is dropped quietly when a scene is applied.
- **Co-hosts** can start and hide the countdown; picking images stays with the host (it needs the media library).
- **Also fixed:** an ended stream no longer shows an old "Not reaching" warning from while it was on air.

How it was checked:
- **Tests:** 1 new API test (signed URLs, a forged URL ignored, bad inputs refused, scenes and the running countdown, a deleted image dropped) and 2 web tests (safe parsing of the new fields, countdown formatting). Totals: 302 API, 198 web.
- **In the live studio** (test pattern):
  - I set a background image and started a 1-minute countdown; the preview showed "Starting soon 0:57" and counted down.
  - A 21-second test recording, checked frame by frame, shows the countdown ("Starting soon 0:28") drawn by the stream page that Egress records.
  - Both were then hidden or removed again.

## Fix: Go live and recording errors in the studio (v1.136.0)
Reported from the studio: "Last stream failed: Live output service unreachable" and "Recording service unreachable".
- **Cause:** the live output and recording service (LiveKit Egress, plus the local test RTMP receiver) wasn't running. Only LiveKit and Redis had been started. I started it from the images already on this PC (`docker compose … --profile output up -d`; nothing downloaded).
- **Clearer errors:** when it isn't running, the errors now say so, with the command that starts it.
- **Bug found while retrying:** with two destinations checked, one with nothing listening (local test receiver B, port 1936), Egress reported that destination failed. DataYade then stopped and restarted the whole broadcast, cutting off the working destination as well, until it gave up after 4 tries.
  - **Now:** when some destinations fail and at least one still streams, the broadcast stays on air, and the panel says "Not reaching: <name>. Still live on the others…". Only when every destination drops does it reconnect as before.
  - Egress hides stream keys in its addresses, so destinations are matched by server address, then by the order they were sent in.
- **CPU limit:** Egress ended the stream with "CPU exhausted" while a recording was running at the same time. The panel now says the PC ran out of processing power and suggests one at a time or 720p, and doesn't make pointless reconnect attempts.

How it was checked:
- **Tests:** 2 new API tests (`test_broadcast.py`: one dead destination among two, including matching by address and by order, and the all-down case still reconnecting; a CPU stop explained and not restarted). Totals: 301 API, 196 web.
- **In the live studio** (test pattern):
  - Recording started, ran 5 minutes, and arrived in the media library (MP4, 298 s, about 107 MB).
  - Going live to the two local receivers stayed on air with "Not reaching: Local test receiver B", and receiver A received the stream (H.264 and AAC).
  - After about 30 s Egress stopped the stream for lack of CPU, which is what led to the second fix.

## Scene management (v1.135.0)
Roadmap item 3 (StreamYard gap): saved studio scenes can now be managed, not just saved and deleted.
- **Rename** (✎): spaces are tidied, and a name another scene already uses is refused.
- **Duplicate** (⧉): the copy is placed right after the original and named "<name> copy", then "copy 2", and so on, within the 40-character limit. It counts toward the 12-scene limit.
- **Reorder** (↑ ↓): the order decides the number keys 1–9. The API accepts only a complete list of the current scenes, so two people reordering at once can't lose or duplicate one; the second is asked to reload.
- **Saving under an existing name** now updates that scene where it is (same position, same number key) instead of moving it to the end, and is allowed at the 12-scene limit.
- **Co-hosts** can do all of this too, through the same co-host access as the rest of the stage.

How it was checked:
- **Tests:** 2 new API tests (`test_stage.py`): rename including clashes and case changes, duplicate placement and naming, reorder including incomplete or unknown lists, update-in-place, outsiders refused, and the scene limit for duplicate and update. Also 1 web test (`moved`). Totals: 299 API, 196 web.
- **In a live room** (LiveKit running locally, host with the test pattern):
  - I saved two scenes, duplicated one ("Intro copy" appeared right after "Intro"), moved one up, and renamed the copy to "Closing".
  - The list and its 1–4 keys followed each change.
  - The same visit showed the host's waiting-room panel and the Devices panel from the last two versions in a live room for the first time. The test pattern correctly isn't mirrored; mirroring applies only to a camera.
- **Local setup changed for this check:**
  - Docker Desktop was started, along with the LiveKit and Redis containers.
  - `DY_NODE_IP` in `.env` was updated from 172.30.11.254 to the PC's current Wi-Fi address, 172.30.9.96, because media couldn't connect with the old one (as KNOWN_ISSUES warns).

## Studio waiting room and co-hosts (v1.134.0)
Roadmap item 2 (StreamYard gap): hosts decide who comes in, and can share the running of a show.
- **Waiting room:** a per-studio switch in the room's sidebar, off by default.
  - **For the guest:** when it's on, a guest who opens their link sees "Waiting for the host to let you in…". They join as soon as they're let in, or are told when turned away. Waiting expires after 30 minutes.
  - **For the host:** the panel lists who's waiting, with **Let in** and **Turn away**.
  - **Records:** every decision is audit-logged. The waiting records (guest names) are deleted after a day.
- **Co-hosts:** the host makes a separate **co-host link**. A co-host:
  - skips the waiting room;
  - can let guests in or turn them away;
  - can remove guests, but not hosts or other co-hosts;
  - can run the stage: layout, who's on stage, lower thirds and banners, saving and switching scenes.
  - **Can't:** make links, start a recording or broadcast, or see the workspace's files.
  - **How it works:** co-hosts don't need an account. They carry a co-host key that lasts 3 hours, is tied to that studio and link, and is never accepted as a sign-in. Revoking the link ends their access.

How it was checked:
- **Tests:** 6 new API tests (`test_waiting_room.py`):
  - joining straight away when the switch is off;
  - wait, then let in (the guest gets a normal, non-admin guest pass);
  - turned away, a wrong secret, and expiry after 30 minutes;
  - a co-host skipping the waiting room, letting a guest in, changing the layout (the host sees the change), saving a scene, and removing a guest but not a co-host or host;
  - what co-hosts can't do (make links, see files);
  - co-host keys tied to one studio, refused as sign-in tokens, and ending when the link is revoked.
  - Also 3 web tests (`lib/lobby.test.ts`).
  - Totals: 297 API, 195 web.
- **In the browser (as a guest):** I turned on the test studio's waiting room and opened a link.
  - The guest saw the waiting screen. The host's lobby listed them, and after "let in" the guest reached the studio's pre-join screen within two seconds.
  - A second guest, turned away, saw "The host didn't let you in this time."
  - The waiting room was then switched off and the link revoked.
- **Not checked:** the host's waiting-room panel and the co-host's controls inside a live room, which needs the LiveKit server (Docker isn't running).

## Studio device controls (v1.133.0)
Roadmap item 1 (StreamYard gap): better control of the devices people use in the studio. Browser APIs only, nothing new downloaded.
- **Before joining (pre-broadcast check):**
  - camera and microphone choice, as before;
  - **Test microphone**, with a live level meter;
  - switches for noise suppression, echo cancellation and automatic volume (gain), all on by default;
  - a **Speaker** choice, shown only in browsers that can route sound (Chrome, Edge);
  - **Mirror my video**, which flips only your own view; everyone else and the recording see you the right way round.
- **In the room:** a level meter next to "Mute mic", and a **Devices** panel to change the speaker and mirroring without leaving.
- **Remembered:** the choices are saved in this browser. A saved device that's been unplugged falls back to the default instead of blocking the join, and the lists refresh when devices are plugged in or out.

How it was checked:
- **Tests:** 5 new web tests (`lib/devices.test.ts`): saving and loading, with bad values falling back; the microphone options; unplugged devices; the level meter maths; detecting speaker support. Totals: 192 web, 291 API.
- **In the browser:** all the controls showed on the pre-join screen. Turning off noise suppression stayed off after a reload, then the setting was cleared again. The browser pane blocks microphones, so "Test microphone" showed its refusal message ("Microphone unavailable: Permission denied"), as it should.
- **Not checked:** the live meter moving, a speaker switch, and the switches' effect on a real microphone. They need a real microphone and the LiveKit room, and Docker isn't running right now.

## Recording retention, opt-in per workspace (v1.132.0)
Cost control item 0d, which finishes roadmap item 0. Recordings are the largest files the platform keeps, so a workspace can now choose to delete old ones automatically. It's off unless the owner turns it on; nobody's media is deleted without that choice.
- **Setting:** on the dashboard, owners and admins see "Delete studio recordings after", with "Never (keep them)" (the default) or 7, 14, 30, 60, 90, 180 or 365 days. Saving is audit-logged. Workspace settings now update only the fields sent.
- **Cleanup:** the daily purge deletes studio recordings older than the chosen age, along with their files, previews and transcripts, and logs each deletion with the file names.
- **What's kept:**
  - any recording used in a project, including trashed projects, which can be restored;
  - uploads and exports, which are never touched by this;
  - recordings in workspaces that didn't opt in.
- **Not built yet:** a per-plan maximum retention, and a warning before deletion.

How it was checked: 3 new API tests in `test_recording_retention.py`. The setting is off by default, a partial update keeps the other settings, odd values are refused, and other users can't change it. With 30 days chosen, the purge deletes a 45-day-old unused recording (file, transcript, link from the recording row). It keeps a 45-day-old recording used in a trashed project, a 5-day-old one, an old upload, and another workspace's 400-day-old recording. Plus a check that project documents are searched at any depth. Full suites: 291 API (migration 0018 included), 187 web. In the browser, choosing 30 days on the dashboard showed the note and stayed set after a reload; it was then set back to "Never" for the test account.

## Desktop: native notifications when an export ends (v1.131.0)
The desktop app's first native feature. Exports take minutes, so when one finishes or fails the desktop app now shows a Windows notification ("Export finished: <project> is ready to download", or "Export failed" with the reason). A cancelled export gets none (you did it yourself), and neither does an export that had already ended when the page opened.
- **Bridge:** `apps/web/lib/native.ts` (`isDesktop`, `notify`, `exportNotice`). It's the only way screens reach native features, and on the web it does nothing.
- **Native side:** the commands are `desktop_info` and `notify`, which uses Tauri's notification plugin and caps the title and body lengths. Only the local web app (`http://localhost:3000`) may call them, and only these two, through declared command permissions (`capabilities/local-web.json`). No file-system or other plugin access is granted to the pages.
- **Web app policy:** it now allows the desktop command channel (`http://ipc.localhost`, which a browser can't reach).
- **Start-up fix:** the app now waits for a real HTTP answer (the API's health check, the web app's first page) instead of just an open port, so it doesn't show the window before the web app serves pages. In one run, WebView2's "This page couldn't load" appeared once and Reload fixed it.

How it was checked:
- Tests: 4 new Rust tests (length capping, the readiness check against a port that is open but not answering, reading the self-test outcome) and 3 web tests (`native.test.ts`: no-op on the web, calls the command in the desktop app, a refused command is reported rather than thrown, which export changes get a notice). Totals: 10 desktop, 187 web, 288 API.
- **On this PC:** a development-only self-test (`DATAYADE_SELFTEST=1`) runs the same call from the loaded page that the editor makes.
  - The first run reported "desktop_info not allowed". That's how the missing command permissions were found and fixed.
  - After the fix it reported "notify ok", and the Windows notification "DataYade self-test" appeared on screen.
- **Not checked:** an export finishing inside the desktop window. The editor uses the same `notify` call, but I didn't drive the window with clicks; an early attempt that did sent keystrokes to the wrong window, so that approach was dropped.

## Desktop app: development shell on Windows (v1.130.0)
The owner approved installing Rust and Tauri (Windows desktop first, mobile later). Installed: Rust via `winget install Rustlang.Rustup` (Rust 1.100.1, stable MSVC toolchain) and the Tauri 2 CLI in `apps/desktop`. The MSVC build tools, Windows SDK and WebView2 were already on this PC.
- **`apps/desktop`** (Tauri 2): a native DataYade window.
  - **Start-up:** a start-up page shows progress while the app starts the local API (Python, `127.0.0.1:8000`) and the web app (Next.js, port 3000) from this checkout. It waits until both answer, then opens the dashboard.
  - **Reuse:** a service already running is reused, not started twice.
  - **Exit:** on close, the app stops only the processes it started.
  - **Missing setup:** if the API's `.venv` is missing, the web packages aren't installed, or the web app isn't built, the start-up page says exactly what to run.
- **Why a shell first:** the web build has the API address built in, and packaging Python and Node into the installer is its own piece of work. Next: packaged sidecars, native commands (files, notifications, keychain sign-in), the updater, then an installer test on a clean machine.
- **Icons:** placeholders, generated locally with FFmpeg and `tauri icon`.

How it was checked:
- 6 Rust unit tests (`npm test` in `apps/desktop`): the start commands point into the checkout and the API listens on this computer only; missing setup is explained; a port that already answers is reused; waiting gives up with a reason; status text is escaped.
- Real runs on this Windows 11 PC:
  - **Nothing running:** the app started both services as its own child processes and showed the sign-in page. Signing in to the local test account inside the window loaded the dashboard (studios and media library from the API). Closing the window stopped the web app, the venv launcher and the API's Python, and freed both ports.
  - **Dev servers already running:** the app started nothing, showed DataYade, and on close left both servers running with the same process ids.
- Not tested: macOS (no Mac), an installer, a clean machine.

## Export queue priority by plan (v1.129.0)
Cost control item 0c (part two). Exports still run one at a time, which keeps the CPU load predictable, but the next one is no longer simply the oldest.
- **Queue order:** the worker always takes the queued export whose plan has the highest `queue_priority` (a new plan limit: Free 0, Creator 1, Professional 2, Business 3, Enterprise 4; admins can edit it on the admin page). Within the same priority, the oldest goes first. A running export is never interrupted.
- **Place in the queue:** the job status now includes `ahead`, the number of exports that will run first. While an export waits, the editor shows "Export: queued (N exports ahead of yours)".
- **Robustness:** the worker is a single background thread that also wakes every 5 seconds on its own, so nothing waits forever if a signal is missed. One failing job doesn't stop it, and it won't spin on a job that stays queued.
- Transcription is still first come, first served.

How it was checked: 2 new API tests in `test_queue.py`. One uses the real worker with FFmpeg stubbed: two older Free exports and a newer Business export run Business first, then the Free ones oldest first, and `ahead` matches. The other confirms the worker doesn't spin on a stuck job. Full suites: 288 API, 184 web. In the browser: a long 8-minute 1080p export was started through the API as the test account, then Export MP4 in the editor showed "Export: queued (1 export ahead of yours)". Cancelling the long export let the queued one run and finish. The admin plans table shows "Export queue priority" 0–4. The test account's temporary admin rights were removed afterwards.

## Spending alerts (v1.128.0)
Cost control item 0e: admins now hear about cost before the budget is hit, instead of having to open the dashboard.
- **When:** each time this month's expected cost crosses an alert threshold (default 50%, 80% and 100% of the budget; `DY_COST_ALERT_PERCENTS`), every admin gets one email. If several thresholds are crossed at once, one email names the highest. Each threshold goes out at most once a month and starts again the next month.
- **What the email says:** the expected cost, the share of the budget, whether the spending limit will pause (or has paused) heavy work, and a link to the admin page.
- **How often it checks:** every 15 minutes in the background (`DY_COST_ALERT_CHECK_MINUTES`), and right away with **Check now** in the admin Spending guard panel. The panel also lists the thresholds and the alerts sent this month. Each alert is written to the audit log.
- **No rates set:** with no cost rates (the local default, everything $0), nothing is measured and no alert is sent.
- **Delivery:** in dev, email goes to the local outbox folder (`data/outbox`). Real email needs SMTP settings (`DY_MAIL_BACKEND=smtp`); none are configured, and no mail account was created.

How it was checked: 1 new API test (`test_guard.py`: no rates means no alert; $9 of a $10 budget sends 50% and 80% as one email naming 90%; nothing sent on the second check; $12 sends 100% with "paused"; audit log entry; a new month starts again; non-admins are refused) and 1 web test. Full suites: 286 API, 184 web. In the browser, the API was started with example rates for that process only ($12 fixed of the $20 budget), and the test account was made admin for the check. "Check now" said "Alert sent for 50%", the panel listed it, and a second click said "no new threshold reached". The outbox email to the test account read "expected cost this month is 63% of the budget". Afterwards, the alert record was reset, the API was restarted without rates, and admin rights were removed.

## Export limits: longest export per plan and a time limit on running exports (v1.127.0)
Cost control item 0c (part one). Export work is the main CPU cost, so it now has two limits.
- **Longest export per plan:** a new plan limit, `max_export_minutes`: Free 30, Creator 120, Professional 240, Business 480, Enterprise 1440. Admins can edit it on the admin page ("Longest export", at least 1 minute). An export longer than the limit, or a range longer than it, is refused before any job is created. The message says how long the export is, what the plan allows, and to export a shorter range or ask for a larger plan.
- **Existing databases:** on start-up, a limit added to the defaults after a plan was seeded is filled in, and the values admins changed are kept. The dev database picked up the new limit this way.
- **Time limit on running exports:** an export still running after 6× its own length is stopped (never sooner than 10 minutes, never later than 4 hours; `DY_RENDER_TIME_FACTOR`, `DY_RENDER_TIME_FLOOR_S`, `DY_RENDER_TIME_CEILING_S`). It is marked failed with a clear message, and failed exports are not charged. This stops a stuck FFmpeg from holding the machine.
- Still to build in item 0c: job priorities.

How it was checked: 2 new API tests. `test_render.py`, with real FFmpeg renders: a 90-second project is refused at a 1-minute limit with no job created; a 30-second range is allowed and finishes; with a tiny time factor, a real render is stopped and marked failed with the message. `test_admin.py`: a missing limit is filled in on start-up and an admin's edit is kept. Plus 1 web test for the form check. Full suites: 285 API, 183 web. In the browser: the admin plans table shows "Longest export" for every plan. With the test account's Creator limit set to 0 for a moment in the database, Export MP4 in the editor showed "This export is 0.2 min long; your plan allows up to 0 min per export…". The limit was then restored to 120, and the account's temporary admin rights were removed.

## Per-unit costs and cost per workspace (v1.126.0)
Cost control item 0a: the admin cost dashboard now says what one unit costs this month and which workspaces drive the cost.
- **Per unit:**
  - Per registered user and per monthly active user: this month's expected total, fixed costs included, divided by the count. "Active" means signed in, refreshed a session, or used something metered this month.
  - Per export: export work only.
  - Per recording minute: recordings run an Egress like a live stream, so the live rate, plus the storage the recordings take.
  - Per minute live, per minute transcribed, per GB-month (the configured rates).
  - Per AI generation shows "not built yet". Where there is nothing to divide by it says "nothing yet" instead of $0.
- **Per workspace:** each workspace's usage-driven cost this month (export work, transcription, live and recording minutes, storage; fixed costs are not shared out), shown in a "most expensive workspaces" table and as a Cost column in the admin workspace list.
- Small amounts keep up to four decimals, so a rate of $0.015 shows as set instead of rounding to $0.01. Found in the browser check and fixed.

How it was checked: 2 new API tests (`test_unit_costs.py`: rates and activity give the expected per-unit figures and a workspace's cost matches its usage by hand; dividing by zero is safe) and 1 web test (`unitText`, `unitRows`). Full suites: 283 API, 183 web. In the browser, the API was started with example rates set only for that process (fixed $6, export $0.05/min, live $0.02/min, transcription $0.005/min, storage $0.015/GB-month), and the test account was made admin and then revoked. The figures matched by hand: $12.89 ÷ 4 accounts = $3.22 a user; 1.2 export minutes × $0.05 ÷ 18 exports ≈ $0.0032; the top workspace's 187.9 live minutes ≈ $3.77.

## Spending guard: spending limit and emergency stop (v1.125.0)
First cost control from the roadmap (item 0b): no single user, and no runaway month, can run up uncontrolled cost.
- **Spending limit** (on by default). Once this month's projected cost (the cost dashboard's figure at the configured rates) passes the budget, new heavy work is refused with a 503 that says why: exports, transcription (including automatic captions), live broadcasts and recordings. Work already running continues. Uploads, editing and playback are never paused. With no rates set (a local $0 machine) it never triggers. The projection is cached for 60 seconds, so checking it on every start stays cheap.
- **Emergency stop** (admin page, needs a reason). Ends every live broadcast, stops recordings (what was recorded is still imported), cancels queued and running exports and fails queued transcriptions. New heavy work is refused, with the admin's reason shown, until Resume. Every switch is audit-logged.
- State lives in a new `platform_state` table (migration 0017).

How it was checked: 3 new tests (`test_guard.py`): admin-only access and defaults; over budget blocks exports, transcription and automatic captions until the limit is switched off; the emergency stop cancels a queued export, ends a live broadcast, closes a recording (and imports it), fails a queued transcription, refuses a new export with the reason, and allows it again after Resume. Full API suite 281 passed. The migration test now reads the newest revision instead of a hard-coded one. In the browser (test account made admin for the check, then revoked): the panel shows "allowed" with no rates set; "Stop everything" stays disabled until a reason is typed; once stopped, Export MP4 in the editor shows "New exports are paused: an administrator has paused heavy work (…reason…)" and no job is created; after Resume the same export runs.

## Hardware compatibility check and desktop plan (v1.124.0)
The owner asked for installable Windows and macOS apps (Tauri 2). The app itself can't be built here yet: no Rust toolchain (a download), and signed releases need paid certificates and a Mac. Plan written in `docs/DESKTOP_ARCHITECTURE.md` (UI separate from native services, local and cloud processing modes, the 15 requirements one by one with their real state, security, distribution risks including the FFmpeg licence) and `docs/DESKTOP_INSTALLATION.md` (build needs, outputs, install, upgrade, uninstall, release testing, troubleshooting).

Built now, because the desktop app and the local web mode both need it:
- **Hardware compatibility check** (`app/hardware.py`, `GET /api/v1/system/capabilities`). Reports the processor, threads, memory, free disk where media lives, graphics adapters, the FFmpeg version, every hardware encoder in the FFmpeg build (each confirmed by a real one-frame encode), local captions and live-studio keys. Pass/warn/fail rules live in a pure function. Processing modes are reported honestly: this computer available, cloud processing not configured.
- **Who sees it:** in local mode, the signed-in user (they own the machine); on a hosted server, admins only.
- **"This computer" on the account page**, with "Check again". Found while checking it: encoder results were cached for the life of the server, so a new driver or FFmpeg would have gone unnoticed. "Check again" now clears those caches, and exports pick up the change too.
- **Export encoder chain** shares the same probe and now also tries AMD (`h264_amf`). Not tested on AMD hardware; the probe makes it safe, since an encoder is only used if a real test encode succeeds.

How it was checked: 6 new tests (`test_hardware.py`); the contract test caught the new route until the contract was regenerated (97 paths); full API suite 278 passed. In the browser on this PC (Windows 11, i7-8550U, 15.8 GB, Intel UHD 620): every check passes, exports use Intel Quick Sync (h264_qsv, hevc_qsv), NVENC and AMF are listed in the FFmpeg build but correctly found unusable, cloud processing is shown as not configured, and "Check again" re-runs the check (new timestamp).

## Mobile groundwork: native sign-in and a shared API contract (v1.123.0)
The owner asked for native Android and iOS apps (Expo, React Native) on the same backend. Plan written in `docs/MOBILE_ARCHITECTURE.md` (stack, shared code, permissions, background rules, poor networks, battery, accessibility, store purchase rules, feature-by-feature readiness) and `docs/MOBILE_DEPLOYMENT.md` (tools this machine lacks, setup, testing, Google Play and App Store steps). The app itself is not started: it needs new npm packages and Android/iOS tooling or an Expo account (owner).

Built now, because every native client needs it:
- **Native sign-in.** A request with `X-DY-Client: native` gets the refresh token in the body instead of a cookie, and sends it back in `X-DY-Refresh` for refresh and logout. Rotation, replay detection (the whole session family is revoked) and logout behave as for the web.
- A browser can't use native mode: any request carrying an `Origin` header is refused by a guard on every auth route, before anything is created. Found while testing: the first version checked too late, after register had already created the account. Fixed by moving the check into a route guard; the test now proves the same email can then register normally.
- **Shared API contract.** `python -m app.contract` writes the OpenAPI document (96 paths) to `packages/api-contract/openapi.json`; `tests/test_contract.py` fails whenever the API changes without regenerating it.

How it was checked: 7 new tests (`test_native_auth.py`, `test_contract.py`); full API suite 272 passed. In the real browser on the restarted API: the cookie refresh returns only the access token, a native-mode request from the page is refused (400), and the editor reloads signed in with its media and timeline.

## Local-first, free-tier-first deployment plan (docs only)
The owner set ten infrastructure rules (local editing and rendering, interchangeable AI providers, per-job GPUs, separate services, no video in the database, quotas, portability to Azure/AWS, a full local mode, nothing expensive on by default, no untested readiness claims). Written: `docs/LOCAL_DEVELOPMENT.md` (rewritten: every local service, setup, live studio, captions, tests, troubleshooting; checked against the code and the compose file), `docs/BETA_DEPLOYMENT.md` (10 testers, services on/off by default, acceptance run), `docs/PRODUCTION_MIGRATION.md` (adapter seams, Cloudflare/Azure/AWS mapping, migration steps, GPU rule), a root `README.md`, and a status table for the ten rules in `docs/CLOUD_ARCHITECTURE.md`. `DEPLOYMENT_GUIDE.md` now points to the stage documents. Not deployed; nothing is called cloud-ready.

## Cloud cost and scaling plan (docs only)
The owner added a cloud-cost requirement (beta for ~10 testers near $0, growth path to 1M registered users, cost dashboard and controls). Written: `docs/CLOUD_ARCHITECTURE.md` (12 separable services, beta vs growth, what must change in the code), `docs/CLOUD_COST_MODEL.md` (unit drivers, beta estimate about $6-16 a month, all prices marked as assumptions to verify), `docs/SCALING_STRATEGY.md`, `docs/DEPLOYMENT_GUIDE.md` (not deployed; account steps marked for the owner), `docs/RESOURCE_USAGE_MODEL.md` (every cost control with built / partial / to-build status).
- Decision: keep DataYade's own authentication and use Supabase for PostgreSQL only (built and tested auth, no vendor lock-in); revisit through an adapter if needed.
- Cost controls move to the front of the build order (DEVELOPMENT_ROADMAP item 0).

## Phase 0 documents for the master build prompt (docs only)
The owner sent a new master build prompt (17 modules, phases 0-10). Phase 0's documents were written against the code as it stands, not as a plan from scratch:
- `docs/PRD.md`, `docs/ARCHITECTURE.md` (as built, with deviations from the prompt's default stack and why), `docs/DATABASE_SCHEMA.md` (generated from the models: 20 tables and a relationship diagram), `docs/FEATURE_PARITY.md` (StreamYard checklist A, each row with status and availability), `docs/PRODUCT_DIFFERENTIATION.md` (checklist B, each with a workflow and acceptance criterion), `docs/DEVELOPMENT_ROADMAP.md` (phases 0-10 with state and the next build order), `docs/TECHNICAL_RISKS.md`, `docs/TESTING_STRATEGY.md`.
- Phases 1 and 5 meet their acceptance criteria; phase 2 mostly; 3 and 4 partly; 6 blocked on owner decisions (paid provider or GPU, model downloads); 7, 8 and 9 (webinars) not started.
- The build loop now follows the roadmap's order: studio device controls, waiting room and co-hosts, scene management, studio branding media, brand kits, local per-participant recording, then the AI director and repurposing.
- Correction found while auditing: guest mute exists only as a server helper (`livekit.mute_track`), not as a feature.

## Highlight the spoken word in full-line captions too (v1.122.0)
- **What it does:** "Highlight spoken word" now works with "Full lines" as well as word by word.
  - Full lines with a highlight are built from the transcript's timed words (as corrected): one caption per transcript line, split at 60 characters like plain full lines.
  - Each caption starts and ends with its own words, with the same hold and gap rules as word-by-word captions, and carries every word's timing.
  - Full lines without a highlight are made exactly as before.
- **How it works:** `lineCaptions` groups the aligned words by transcript line and character limit. It shares the window and timing code with `wordCaptions` (refactored into `inWindow` and `timeGroups`; behaviour unchanged, and all earlier caption tests pass).
- **Verified:**
  - 1 new editor test: lines and their splits, per-word timings, the hold after a pause, split pieces following on, the trimmed clip window, and reversed clips. 182 editor tests pass. No API change.
  - **In the browser:** the "Feature check" voice clip with Full lines and Pink added 2 captions ("Welcome to the Sunday show." and "Today we are talking about Local First Software."). Playback lit each word in pink, in order.
  - In the MP4 export, the long line showed the pink word moving from "we" through "Software." in step with the speech.

## Change a caption's highlight after adding it (v1.121.0)
- **What it does:**
  - A caption that has word timings shows "Highlight spoken word" in the title panel: Off, Yellow, Green, Cyan, Pink, or Other… with a colour picker.
  - "Apply this look to all N titles" now also copies the highlight colour (or Off) to every caption on the track. Each caption's word timings stay its own.
  - If a caption's text is edited to a different number of words, the panel explains why the highlight stopped, and that Undo restores it.
- **Verified:**
  - 1 new editor test: the explanation, restyling a track carries the colour and keeps the timings, a typed title stays plain, and Off spreads to the whole track. Editor tests: 181 pass.
  - **In the browser:**
    - The first caption showed Yellow; switching it to Cyan and applying to all made all 3 captions cyan.
    - Typing an extra word showed "The text has 4 words but the speech timing has 3…", and Undo brought back the words and cleared the note.
    - Playback lit every word in cyan.
    - A new MP4 export showed the cyan word moving through "Today we are talking about".
- **Not changed:** the API (it already accepted any `#rrggbb` highlight or none).

## Captions highlight the word being spoken (v1.120.0)
- **What it does:** word-by-word captions (now 1, 2, 3 or 5 words at a time) can colour the word being said, as it is said. In the Captions panel, "Highlight spoken word" offers Off / Yellow / Green / Cyan / Pink and is remembered. It works in the editor preview and in the exported video.
- **How it works:**
  - Each caption stores when each of its words is spoken, in its own time (from its in-point). Trimming or splitting a caption keeps the timing right without rewriting it.
  - The preview colours the current word (`highlightPieces`).
  - The export draws highlighted captions with libass (FFmpeg's `subtitles` filter, already in the installed build) from a generated ASS file. Each caption gets a style matching its drawtext look (size, colour, box, outline, shadow) and one event per stretch of time: one word coloured while it is said, the plain line between words.
  - Matching drawtext: the font's family name, cell height and capital height are read from the font file (no new package). Size is converted from em to libass's cell height, and lines are shifted up by (ascent − capital height) / 2. Boxes use libass style 4 (one box per line); style 3 boxed each colour run and the overlaps showed.
  - Captions without a highlight still use drawtext, unchanged. A caption whose text was edited to a different number of words falls back to plain text, in the preview and in the export.
  - Caption text is made safe for ASS: braces and backslashes are swapped for look-alike characters.
- **Verified:**
  - 7 new API tests, including a real FFmpeg export where the yellow moves from the first word to the second and nothing is yellow between words. Also: event timing, trims and clip edges, the style mapping, injection-safe text, and libass used only for highlighted captions with only the export font passed to it.
  - 3 new editor tests. Totals: 265 API tests, 180 editor tests.
  - Compared side by side over a grey picture: same width and position as drawtext (within 1 px at sizes 40, 64 and 120); the box is a few px taller.
  - **In the browser:** on the "Feature check" voice clip, 5 words at a time with Yellow added 3 captions. During playback the preview lit every word in order ("Welcome", "to", "the", "Sunday", "show.", …), with nothing lit between captions. The editor's MP4 export showed the same word-by-word yellow in its frames (2.0–3.4 s checked frame by frame).
- **Not built / limits:**
  - No highlight for full-line captions (added in v1.122.0).
  - No "already said" colour, scaling or bounce animation.
  - One highlight colour per caption track as added (made editable in v1.121.0).

## Investigated, not shipped: reconnecting just the failed destination
- **The idea:** when one of several destinations drops, remove and re-add only that output in the running Egress (LiveKit's UpdateStream), so the other platforms are not interrupted.
- **Why it was not shipped:** real tests with two local receivers showed it can't be done reliably with this version of LiveKit Egress.
  1. When one receiver goes away, even a restart that is back within about a second, Egress's rapid retries can stall the whole pipeline. The healthy receiver timed out ("i/o timeout") 10–20 s later, even with nothing touched.
  2. Removing the failed output during those retries made the whole Egress fail.
  3. An output re-added while its receiver was down was sometimes listed as "active, 0 retries" although nothing was sent. A check built on that report then removed the wrong output, and Egress ended the stream.
  4. Adding an output to a receiver that is down while the pipeline is healthy is harmless: Egress lists it as FAILED and the others keep going.
  - One run did reconnect only the restarted receiver while the other kept its connection, but a repeat of the same blip stalled both.
- **What happens instead (unchanged):** the whole stream is restarted, right away, then after 10 s, then 30 s (v1.119.0).
- **Not changed:** no code. The attempt (per-destination matching of Egress's hidden-key URLs, a missing-output check, tests) was reverted.

## Live reconnects wait between attempts, and silent output failures are caught (v1.119.0)
- **What it does:**
  - Reconnect attempts after a drop now wait longer each time: **right away, then 10 s, then 30 s**. A destination that is down for a short while (a platform hiccup, a router restart) gets a fair chance to come back. While waiting, the Go live panel shows "Reconnecting after a drop (attempt 2 of 3): next try in N s".
  - DataYade now also catches a stream that **looks on air but isn't**. Real testing showed that when a destination refuses the connection, Egress retries once, then keeps reporting the stream as ACTIVE while nothing reaches the platform, even after the destination comes back. Now any output that Egress had to retry, or that it marks FAILED, counts as a drop: that Egress is stopped and a fresh one started, with the waiting above.
  - The Go live panel no longer blanks out (and stops checking) when one status check fails, for example during a server restart. It keeps showing what it last knew.
- **How it works:**
  - The broadcast row has a `retry_at` (migration 0016). A drop claims the next attempt (conditional update) and sets when it is due. The studio's status poll or the background check starts it once due (claimed again, so only one starts it).
  - Stopping by hand cancels a waiting attempt. The status reply includes `retry_in` seconds.
  - `_output_broken` reads Egress's `stream_results` (status / retries).
- **Verified:**
  - 2 new API tests (one with a controllable clock): the first attempt is immediate and the second waits 10 s, with the countdown, "not yet" at 9 s, and the background check starting it when due; the third waits 30 s; stopping while waiting starts nothing later. Also: an output Egress had to retry, or marked failed, gets restarted, and the key is never in the reply.
  - Two existing reconnect tests now run with zero delays (they count attempts). Migration test head 0016. Full API suite: 258 pass.
  - **For real** with LiveKit + Egress + MediaMTX:
    1. Stopping the receiver for 90 s left the stream "On air" with nothing arriving, even after the receiver came back (ffprobe: no stream; Egress `stream_results`: ACTIVE, retries 1). This is the silent failure.
    2. With the fix, the next status check restarted it and the receiver had H.264 1280×720 + AAC again.
    3. Then the receiver was taken down for 15 s while the status was logged every 3 s: drop seen at 3 s, attempt 2 waiting 10 → 7 → 4 → 1 s, started at 16 s (receiver back at 15 s), live and stable for the next 70 s, ffprobe OK. The panel then showed "dropped and was reconnected (2 times)", and Stop ended it.
  - Test containers stopped afterwards.
- **Not built / limits:**
  - With several destinations, one failing destination restarts the stream to all of them (a gap for every platform).
  - An Egress retry that succeeds on its own is still treated as a drop (a brief, unneeded restart).
  - Not tried against real platforms.
  - The panel fix (keeping state through a failed check) compiles and builds but was not exercised in the browser.

## A dropped live stream reconnects by itself (v1.118.0)
- **What it does:** when a live stream drops (the platform closes the connection, a network blip, the output service restarts), DataYade starts it again to the same destinations, layout and quality, up to **3 times per broadcast**.
  - While it reconnects, the studio's Go live badge says "Reconnecting…" with "attempt n of 3".
  - Once back on air, it says the stream dropped and was reconnected n times, so the host knows viewers saw a gap.
  - After a fourth drop, or if the output service refuses the restart, the broadcast ends as failed, with a plain reason.
  - A stream that ends normally (the room emptied) is not restarted. Stopping by hand clears the note.
- **How it works:**
  - Egress's FAILED/ABORTED status (seen by the studio's status poll or the background check every few seconds) triggers `_reconnect` in `routers/broadcast.py`.
  - It claims the restart with a conditional update on the broadcast row, so the two checkers can't both restart the same drop.
  - It re-reads the sealed stream keys and starts Egress again. The key never appears in errors or the audit log.
  - Each attempt is audited (`broadcast.reconnect`, `broadcast.failed`). The broadcast row now stores its quality and a restart count (migration 0015). The broadcast-minutes limit still applies.
- **Verified:**
  - 3 new API tests (a 4th was updated):
    - three reconnects with the same room, destinations, layout and 1080p quality, then giving up on the 4th drop without leaking the key, with the audit trail;
    - a refused restart ends the stream;
    - the background check and the status poll together restart one drop once;
    - a normal end is not restarted;
    - a manual stop clears the note.
  - The migration test now expects head 0015. Full API suite: 256 pass (a first run caught that pinned head).
  - **For real** with the local stack (LiveKit + Egress + MediaMTX as the platform): from the studio, Go live to the local receiver (ffprobe: H.264 1280×720 + AAC). Then the receiver was restarted mid-stream. Egress logged "connection closed remotely", the panel went to "Reconnecting… (attempt 1 of 3)", then back On air with "dropped and was reconnected (1 time)", and ffprobe saw the stream again. Stopping ended it.
  - The test containers were stopped afterwards; a "Local test receiver" destination remains in the test account.
- **Not built / limits:**
  - Not tried against YouTube/Twitch, which may treat the reconnect as a new session.
  - Viewers see a gap of several seconds (Egress restarts headless Chrome).
  - There is no backoff between attempts beyond the check interval, so a destination that is down for long uses the 3 attempts quickly.

## Search the transcript word list (v1.117.0)
- **What it does:** "Cut single words…" now has a **Find a word or phrase** box.
  - Matches are tinted and counted (for example "1/3").
  - Enter (or ›) moves the playhead to the next match; Shift+Enter (or ‹) goes to the previous one.
  - **Mark all** marks every match for cutting, which is handy for a word said too often ("basically", "like"). Cut N words then removes them all in one step.
  - The list also scrolls itself to keep the word being heard in view.
- **How it works:**
  - `findWords` in `lib/captions.ts` compares words with case and punctuation ignored ("Show!" = "show"; apostrophes and accented letters kept). A phrase must be said word after word, and matches don't overlap.
  - Auto-scroll moves the list only when the heard word changes and is out of view.
- **Verified:**
  - 1 new editor test: single and repeated words, phrases, case and punctuation, apostrophes, empty and punctuation-only searches, no overlaps, accents. 177 editor tests, tsc/build clean; no API change.
  - In the browser on the Feature check voice clip:
    - "local first" found 1 phrase ("Local First"), and Enter moved the playhead there (1/1, "Local" highlighted); "the" found 1; "xyz" showed none.
    - "show" + Mark all marked "show." (unmarked again, nothing cut).
    - With the list squeezed to 60 px, double-clicking "Software." scrolled the list to keep it in view.
- **Not built / limits:** whole-word matching only (no partial words or spelling tolerance); words as heard, not as corrected.

## The transcript word list follows the playhead (v1.116.0)
- **What it does:** in "Cut single words…", the word being heard at the playhead is underlined and outlined, and the highlight moves along during playback. **Double-click a word** to move the playhead to it (the double-click does not mark it for cutting). Hovering a word shows its time on the timeline. Together with cutting, this makes it easy to find a word, hear it, and cut it.
- **How it works:**
  - `wordOnTimeline` places each spoken word on the timeline through the piece of the clip that plays it (start, in point, speed).
  - `wordAt` finds the word under the playhead; between words, none is highlighted.
  - The editor passes the playhead and a seek handler to the Captions panel; seeking stops playback, as the silence list does.
- **Verified:**
  - 1 new editor test: timeline placement with and without speed, a word starting where the last ends, nothing during a pause, end edges. 176 editor tests, tsc/build clean; no API change.
  - In the browser on the Feature check voice clip:
    - Double-clicking "talking" moved the playhead to 4.94 s, highlighted "talking" and marked nothing.
    - Double-clicking "Welcome" then pressing Play highlighted every word in order: "Welcome", "to", "the", "Sunday", "show.", none during the pause, then "we" … "Software.", then none.
    - Two titles added by a mistaken click during testing were undone.
- **Docs correction:** cut points were listed as "hard cuts (possible audio click)". The export already fades 12 ms either side of every join where the sound jumps. Only the preview can click, and KNOWN_ISSUES now says so.
- **Not built / limits:** the word list does not scroll itself to keep the highlighted word in view (it fits a few hundred words before scrolling); the highlight follows the words as heard, not corrected text.

## Cut single words from the transcript (v1.115.0)
- **What it does:** in the Captions panel's text view, **Cut single words…** lists every spoken word in the clip. Click words to mark them (Shift+click marks a run), then **Cut N words** removes just those words and closes the gaps, in one undo step. Before this, transcript editing could only cut whole captions.
  - The list covers every piece of the same file on the track, so after a cut has split the clip, the words of all pieces are still there and can be cut together.
  - With "cut the other unlocked tracks" ticked, the same moments go from the other tracks too.
- **How it works:**
  - `wordsInClip` picks the words whose middle is inside a clip's trimmed window.
  - `wordCutRanges` turns the marked words into source ranges. Each is padded 50 ms before and 100 ms after, but never into a word that is kept. Neighbouring marked words become one cut that also removes the pause between them. Ranges are clamped to the clip's window.
  - The editor applies each piece's ranges latest first, in a single commit.
- **Verified:**
  - 1 new editor test: touching neighbours get no padding, padding goes into pauses only, neighbouring picks merge, order and repeats are ignored, window clamping works, bad indexes are ignored, and the in-clip word filter works on a trimmed 2× clip.
  - 175 editor tests, tsc/build clean; no API change.
  - In the browser on the Feature check voice clip (2–7 s):
    - Clicking "the" and Shift+clicking "Sunday" cut 0.32 s (source 0.62–0.94). The clip split at 2.62, and the track now ended at 6.68.
    - After that, the list still showed the words of both pieces. Cutting "to" (first piece) and "about" (second piece) together removed 0.76 s in one step: three pieces, ending 5.92.
    - The clip was restored afterwards.
- **Not built / limits:**
  - Word edges come from the transcriber, so a word run together with the next can be clipped, or a breath left.
  - Hesitation sounds aren't listed (Remove filler words handles them).
  - The words shown are as heard, not as corrected in the caption text.
  - The cut's undo is in the editor history only (a reload clears it, as with any edit).

## Word-by-word captions follow your corrections (v1.114.0)
- **What it does:** word-by-word captions (1–3 words at a time) now use the caption text as you corrected it in the Captions panel, with fixed spellings, merged or added words, and captions you deleted left out. They are still timed to the speech, and the warning that corrections were ignored is gone.
- **How it works:** `alignWords` in `lib/captions.ts` takes each caption and the spoken words whose middle falls inside it:
  - Same number of words: one for one, so the corrected spelling keeps the heard word's exact timing.
  - A different number: the caption's words are spread through the spoken words' time in order.
  - No spoken words (a caption typed in by hand): spread evenly over the caption's own time.
  - Words outside every caption are dropped.
- **Verified:**
  - 1 new editor test: one-for-one spelling fixes keep exact times; a merged word spans both spoken words; a split adds a word inside the same time without overlaps; a hand-typed caption over silence; a deleted caption's words gone; the result feeds the 2-word grouping.
  - 174 editor tests, tsc/build clean; no API change.
  - In the browser on the Feature check voice clip, caption 1 was corrected to "…Sunday Show!" and caption 2 to "Today we're talking about local-first software.". That caption has a word ("Today") the word timings don't. With 2 words at a time:
    - "Welcome to" 2.00, "the Sunday" 2.62, "Show!" 2.94–3.65;
    - "Today we're" from 4.52 (where speech resumes), "talking about", "local-first software." ending 6.91.

    The caption text and the timeline were put back afterwards.
- **Not built / limits:** when word counts differ, words are placed by share of the speech, not by listening, so an added or merged word can be slightly early or late.

## Latecomers see recent studio chat (v1.113.0)
- **What it does:** someone who joins a studio after the chat has started now sees the last 50 messages instead of an empty chat. Deleted messages and messages from muted guests are not passed on. A host who reloads the page also gets the recent chat back.
- **How it works:** nothing is stored on the server.
  - The host's browser sends the history straight to the newcomer over the room's data channel. It goes on the host-only moderation topic as `{type: "history"}`, accepted only from a `host-` identity and checked line by line by `readLines`.
  - It is sent both when the person connects and when their chat panel asks (a `sync` request to the hosts once it is listening), so nothing is lost while the page is still starting. Duplicates are dropped by message id.
  - The host's browser keeps the last 50 lines in its 12-hour host memory, alongside mutes, slow mode and the other settings.
- **Verified:**
  - 2 new editor tests: history only from a host, at most 50, muted people left out, malformed lines dropped, merged in time order with no repeats; the host memory keeps the last 50 and forgets after 12 hours. The host-memory shape test was updated. 173 editor tests, tsc/build clean; no API change.
  - Live with two browser tabs on the local LiveKit:
    - The host posted 2 messages with nobody else in the room. A guest who joined afterwards saw both, with the host badge and times.
    - The guest posted; the host deleted one of their own messages.
    - The guest rejoined and saw exactly the 2 remaining messages.
    - The host reloaded and got both back (their own as "You"); the guest got no duplicates.
    - Host memory was cleared afterwards.
- **Not built / limits:**
  - Latecomers get history only while a host is in the room.
  - A guest who rejoins has a new identity, so their earlier messages show under their name rather than as "You".
  - Nothing is kept once the host's browser forgets it.

## Word-by-word captions (v1.112.0)
- **What it does:** the Captions panel has a new **Words per caption** choice: Full lines (as before), Word by word (1 word), 2 words at a time, or 3 words at a time. Each short caption appears as its first word is spoken. It stays until the next one starts; before a pause it stays only a quarter-second after its last word. This is the Shorts/Reels style, and it combines with any caption style, such as Shorts or Pop. The choice is remembered in this browser.
- **How it works:**
  - The new API route `GET …/transcript/words` returns the word timings already stored at transcription, with hesitation sounds left out, plus whether the captions were hand-edited. It needs viewer access.
  - `wordCaptions` in `lib/captions.ts` groups the words. A group ends at the word count, at the end of a sentence, or before a pause of 0.6 s or more.
  - Only words whose middle falls inside the clip's trimmed window are used. Times follow the clip's position and speed.
  - A caption is shown for at least 0.3 s, unless the next one starts sooner. Captions never overlap or run past the clip.
- **Verified:**
  - API transcript tests (14) now cover the words route: fillers removed, timings, the edited flag, and access refused to a stranger. Full API suite: 253 pass.
  - 1 new editor test checks grouping for 1, 2 and 3 words, sentence ends and pauses, the hold before a pause, no overlaps, a trimmed 2× clip, reversed clips, and very short words. The preference tests cover the new setting. 171 editor tests, tsc/build clean.
  - In the browser, the Feature check voice clip was transcribed (on this computer). With 2 words at a time, Add captions put 7 captions on a new track, each matching the word list from the API:
    - "Welcome to" 2.00–2.62, "the Sunday", then "show." held to 3.65 before the pause;
    - "we are" from 4.52 … "Software." ending 6.91;
    - words past the clip's end were left out.

    Undo removed the track; the setting was put back to Full lines.
- **Not built / limits:** word-by-word uses the words as transcribed, not caption-editor corrections (the panel warns when the transcript was edited). There is no highlighting of the current word inside a longer line.

## Transcript and silence cuts can keep every track in sync (v1.111.0)
- **What it does:** when the selected clip has sound and other unlocked tracks have clips, the clip panel shows a new option: **"Cuts below also cut the other unlocked tracks (keeps them in sync)"**. With it ticked, removing silences, fillers or transcript text from the clip cuts the same moments from every other unlocked track as well. The camera picture, music and titles then stay lined up with the edited voice instead of drifting.
  - Locked tracks are left exactly as they are, so a music bed can be kept whole.
  - The choice is remembered in this browser. It is off by default, so cuts behave as before.
- **How it works:**
  - `cutRangesEverywhere` in `lib/timeline.ts` turns the clip's source ranges into timeline ranges through its start, in point and speed, clipped to the clip, and merges overlaps.
  - It then applies the existing whole-timeline cut (`cutRange`, used by the I/O range delete), latest range first, so earlier ranges don't move.
- **Verified:** 1 new editor test covering:
  - an offset voice and a camera both losing the same 3 s, with the camera pieces at the right source points;
  - a locked track untouched;
  - a 2× speed clip mapping 2 s of source to 1 s;
  - ranges outside the clip doing nothing.

  The preference tests cover the new setting too. 170 editor tests, tsc/build clean; no API change. In the browser, on the Feature check project (voice 2–7 s on A1, music 0–10 s, two video clips 0–6 s), Find silences found one 0.6 s pause at 0:03.6:
  - With the option on, Remove cut 3.64–4.26 s from all four tracks: voice to 6.38, music to 9.38, videos to 5.38.
  - After undo, with the option off, only the voice changed. Undo put everything back, and the option was left off.
- **Not built / limits:** a cut lands wherever the voice's pauses are, so a cut on another track can fall mid-word in music or mid-motion in video (no crossfade); locked tracks don't follow, so they drift by design.

## The timeline scrolls up and down while dragging (v1.110.0)
- **What it does:** when a project has more tracks than fit, the timeline now scrolls **up or down** while a clip being moved, or a box selection (Shift-drag), is held near its top edge (just under the time ruler) or bottom edge. So a clip can be carried to a track that is out of view, and a box can reach tracks below. Scrolling left and right worked before and still does.
  - Playhead drags and trims scroll only sideways, as before.
- **How it works:**
  - `edgeStep` in `lib/timeline.ts` gives the scroll for each frame in both directions. Up and down use a 32 px zone at up to 12 px a frame; left and right are unchanged at 48 px and 24 px.
  - The drag's own move step runs again after each scroll, so the clip stays under the pointer.
  - Box selection now compares rows in timeline coordinates, so the box's starting corner stays put while the timeline scrolls under it.
- **Verified:** 1 new editor test covering:
  - still in the middle;
  - down at the bottom, up just under the ruler, nothing just below the top zone;
  - never up or down for the playhead;
  - corners scrolling both ways;
  - the left zone starting past the track labels.

  169 editor tests, tsc/build clean; no API change. In the browser, with the window shortened so the timeline showed 200 px of its 248 px of tracks:
  - Holding a voice-clip drag at the bottom edge scrolled to the end (48 px). Holding under the ruler scrolled back to 0.
  - A playhead drag held at the bottom didn't scroll.
  - A Shift box select from the top track down to the bottom edge scrolled and selected all 4 clips, including the one that started out of view.
  - The clip ended where it started, and the window size was reset afterwards. These drags used synthetic mouse events in the page, not the real mouse.
- **Not built / limits:** fixed zones and speeds; trims don't scroll up or down (they stay on their track anyway); not tried with a long list of tracks.

## Choose the editor's snap distance (v1.109.0)
- **What it does:** next to the editor's **Snap** button there is now a distance choice: **Tight (4 px)**, **Normal (8 px**, as before**)**, **Loose (16 px)** or **Very loose (24 px)**. It sets how close, on screen, a dragged clip (or media dropped from the panel) must come to the playhead, a clip edge or the start before it jumps there.
  - The choice is greyed out while Snap is off.
  - It is remembered in this browser with the other editor preferences.
- **How it works:** a new `snapPx` preference (one of `SNAP_DISTANCES`, anything else falls back to 8) in `lib/prefs.ts`. The editor's drag and drop maths uses it instead of the fixed 8 px.
- **Verified:** 1 new editor test (an offered distance is kept; 7 or "16" fall back to 8), and the existing preference tests now cover the new field. 168 editor tests, tsc/build clean; no API change. In the browser, the voice clip (starting at 2.00 s, 60 px a second) was dragged with a real mouse so its start landed 12 px after 0 s:
  - With Normal it stayed at 0.20 s.
  - After undo and switching to Loose, the same drag snapped it to 0.00 s.
  - After a reload the choice was still Loose. It was then set back to Normal and the move undone.
- **Not built / limits:** one distance for every kind of snap point; no per-point priority.

## Switch studio scenes with the number keys (v1.108.0)
- **What it does:** in the studio, the host can press **1–9** to switch to the first nine saved scenes, in their saved order. Each scene row shows its key number, and the list says "press 1–2 to switch".
  - Keys do nothing while typing in chat, a question, a name or any other text box, list or editable area, so digits stay text there.
  - Ctrl, Alt and Cmd combinations are left to the browser.
  - Holding a key down switches once.
- **How it works:** `sceneForKey` and `typingIn` in `lib/stage.ts` decide whether a key press picks a scene. The scenes panel listens for key presses on the page and applies the scene through the same request as clicking it.
- **Verified:** 1 new editor test covering:
  - the digits picked and only as many as there are scenes;
  - 0 and letters ignored;
  - each modifier and held-down repeats;
  - text boxes, including an input with no type, lists and editable areas;
  - a checkbox and a button not counting as typing.

  167 editor tests, tsc/build clean; no API change. In the browser with real key presses and two saved scenes (1 Panel/grid, 2 Talk/solo):
  - "2" switched the stage to solo.
  - "1" typed into the chat box went into the draft and left the stage alone.
  - "1" outside it switched back to grid.
- **Not built / limits:** fixed keys (no rebinding, no 10th scene by key); only while the studio page has focus (not a global hotkey); no animated transition between scenes.

## Saved studio scenes show a thumbnail (v1.107.0)
- **What it does:** each saved scene in the studio's Scenes panel now has a small drawing of its look next to its name: the scene's background colour, the people placed as its layout places them, and its logo position. Grid, Speaker, Side by side, Solo and Screen can now be told apart at a glance. Clicking the row still switches to the scene.
- **How it works:**
  - `sceneThumb` in `lib/stage.ts` uses the same layout maths as the live stage (`computeTiles`) to give the boxes, drawn as a small SVG.
  - It uses the people on stage now. With fewer than two, it uses three stand-ins (one sharing a screen), because a single person makes every layout look the same.
  - The logo is a pale box where the logo goes. The lower third and banner are drawn when a scene has them showing, but saved scenes always store them hidden (the server does that on purpose, as they are turned on live), so in practice they don't appear.
- **Verified:** 1 new editor test (stand-ins with an empty room or one person; the room's people otherwise; a stand-in sharing a screen; overlays only when shown, with their colours; the lower third above the banner; bottom-right logo; no logo without an image). 166 editor tests, tsc/build clean; no API change. In the browser, with the host alone in the room:
  - The scenes "Panel" (Grid) and "Talk" (Solo, dark-blue background) showed 3 boxes and 1 full-frame box, with their backgrounds. A zoomed screenshot confirmed they look different.
  - Clicking each switched the stage to solo, then grid.
- **Not built / limits:** a drawing, not a picture of the cameras; the stand-ins don't show names.

## The studio poll survives a host reload (v1.106.0)
- **What it does:** a host who reloads or rejoins mid-poll gets the poll back: the question, the answers, open or ended, every vote counted so far, and their own tick. The poll is shown to the room again. Guests who change their vote afterwards are still counted once.
- **How it works:**
  - The host memory (`lib/hostmemory.ts`, the host's own browser, 12 hours) now also keeps the poll and who voted for which answer, saved on each change.
  - Reading it back checks the poll's shape (2–6 text answers) and drops votes for answers that don't exist. The counts are worked out again from the votes rather than trusting stored totals.
- **Verified:** 1 new editor test (poll round trip; stored counts recomputed; bad votes dropped; a one-answer poll refused). 165 editor tests, tsc/build clean; no API change. Live, with the host and a guest tab:
  - The host asked "Pizza or tacos?". The guest voted Tacos and the host voted Pizza (50/50, 2 votes).
  - After a full host reload and re-entering, the host saw the same 50/50, 2 votes, with their Pizza tick.
  - The guest then switched to Pizza, which gave 100% · 2 and 2 votes, not 3.
  - The test entry was cleared afterwards.
- **Not built / limits:** same browser only; while the host is away votes can't be counted; who voted what is kept in the host's browser storage for up to 12 hours (still never shown to anyone).

## The studio host keeps chat settings and Q&A across a reload (v1.105.0)
- **What it does:** a host who reloads the studio page, or drops out and rejoins from the same browser, gets back what they had set up:
  - chat mutes, slow mode and blocked words;
  - the Q&A list, with answered marks and vote counts.

  On re-entering, the host's browser sends these to everyone in the room again, so guests who stayed see the same state. Before, all of it was lost when the host left.
- **How it works:**
  - `lib/hostmemory.ts` keeps one entry per room in the host's localStorage (`dy_host_<room>`), saved on every change.
  - It is forgotten 12 hours after the last change. Nothing goes to the server.
  - Reading it back checks every field: malformed entries are dropped, host identities can't be muted, slow mode is clamped, the word list is re-cleaned, and votes for questions that are gone are dropped.
  - Who upvoted what is kept too, so nobody can vote twice after a host reload.
- **Verified:** 2 new editor tests (round trip and expiry; malformed data dropped). 164 editor tests, tsc/build clean; no API change. Live, with the host and a guest tab:
  - The host set slow mode to 10 s, blocked "spam", upvoted the guest's question and muted the guest.
  - After a full reload and re-entering, the host panel showed slow mode 10 s, "Blocked words (1)", "Chat off for Guest Ada" and the question with 1 vote.
  - The guest was still muted with the slow-mode note. Their upvote then made it 2, so the host's restored vote counted once.
  - The test entry was then cleared.
- **Not built / limits:** same browser only (not another device or a co-host); while the host is away nothing is enforced for newcomers and questions can't be asked; polls are remembered from v1.106.0; guests' names and votes stay in the host's browser storage for up to 12 hours.

## Blocked words in studio chat (v1.104.0)
- **What it does:** the host's chat panel has a **Blocked words** button. The host types words or phrases separated by commas and saves.
  - Everyone in the room then sees those words as asterisks of the same length ("Total **** here"), including in messages already sent.
  - Matching ignores letter case and whole words only: blocking "spam" leaves "spammy" alone. A phrase matches with any spacing ("Buy  NOW").
  - The host's own messages are masked too, so everyone sees the same chat.
  - The button shows how many are blocked ("Blocked words (2)").
  - Someone who joins or rejoins gets the list from the host.
- **How it works:**
  - The list travels on the host-only moderation channel (`{type: "words", words}`; ignored unless sent by a `host-` identity).
  - It is cleaned with `cleanWords`: lower-cased, no duplicates, at most 100 entries of 40 characters each.
  - Each browser masks at display time with `maskWords`: a Unicode-aware whole-word match, with regex characters treated literally.
- **Verified:** 1 new editor test covering:
  - list cleaning and the 100 cap;
  - only a host can set the list;
  - whole words in any case, phrases with any spacing, "c++" taken literally, and accented letters.

  162 editor tests, tsc/build clean; no API change. Live, with the host tab and a guest tab:
  - A guest message sent before the list existed was masked for the host once "Spam, buy now" was saved.
  - The guest's "Buy  NOW, cheap!" showed as "********, cheap!", and the host's "host says spam" showed masked.
  - Guests had no Blocked words control.
  - A guest who rejoined had their new message masked straight away.
- **Not built / limits:** whole-word matching only (misspellings, "s p a m" and look-alike letters get through); no built-in list; masking hides words on screen rather than refusing to send; the list lives in the host's browser and ends when they leave.

## Chat slow mode in the studio (v1.103.0)
- **What it does:** the host's chat panel has a **Slow mode** choice: Off, 5, 10, 30 or 60 s.
  - When it is on, each guest can send one message per that many seconds. Their Send button counts down ("9s", "8s"…), and their typed message stays in the box until they can send it.
  - Guests see "Slow mode: one message every 10 s" above the chat.
  - Hosts are never slowed.
  - Someone who joins or rejoins gets the current setting from the host, as with chat mutes.
- **How it works:**
  - The setting travels on the host-only moderation channel (`dy.chatmod`, `{type: "slow", seconds}`; ignored unless sent by a `host-` identity; clamped to 0–300 s).
  - Every browser also drops a guest's message that arrives too soon after their previous one (`slowOk`, with 1 s allowed for network delay), so a modified client can't get around it for anyone else.
  - The countdown is `slowWait`. All of it is in `lib/chat.ts`.
- **Verified:** 1 new editor test covering:
  - only hosts can set slow mode;
  - clamping and bad values;
  - too soon, the network allowance, and hosts and "off" passing;
  - the countdown.

  161 editor tests, tsc/build clean; no API change. Live, with the host tab and a guest tab and the host at 10 s:
  - The guest saw the note. After sending, the button read "9s" (disabled), then "5s", then "Send" again at 10 s.
  - Pressing Enter while waiting sent nothing and kept the draft. The second message went through after the wait, and the host received both.
  - The host sent two messages 0.6 s apart without being slowed.
  - A guest who rejoined saw slow mode still on.
- **Not built / limits:** the receive-side check (a client that ignores the countdown) was tested in unit tests only, not live; the setting lives in the host's browser and ends when they leave; no word filter.

## The preview plays clips above 100% (v1.102.0)
- **What it does:** a clip turned up above 100% (volume up to 200%, and volume points up to 200% on top) now plays at that level in the editor preview, as in the export. Before, the preview stopped at 100%, because a media element's volume can't go higher.
- **How it works:**
  - A clip whose loudest moment goes above 100% is routed through Web Audio, with its volume applied by a gain at the end of the chain (capped at ×4 for safety). This is the same path Enhance audio uses.
  - `peakVolume` (volume × the highest volume point, times the preview ducking dip) decides whether a clip needs it. Clips at 100% or below stay on the element's own volume, as before.
  - The wanted level is remembered on the element, so a clip that is routed after its volume was set still starts at the full level.
- **Verified:** 1 new editor test (`peakVolume`: plain, boosted, volume points boosting and cutting). 160 editor tests, tsc/build clean; no API change. In the browser, the voice clip at 200% with Enhance off, playing:
  - The voice element showed `boost=on` at 1.00, with the end-of-chain gain at 2.00 throughout.
  - The music clip (100%, ducked to 0.35) wasn't routed and kept using its element volume.
- **Not built / limits:** checked by the gain values, not by listening or measuring the output level (the chain itself was shown carrying sound in v1.101.0); above ×4 the preview stops; boosting can clip loud sources in the preview, as it can in the export.

## Fix: fades on enhanced clips in the preview (v1.101.1)
- **Problem found:** I measured the open question from v1.101.0. The element's volume does apply under Web Audio: setting it to 0.25 dropped the level by about 16 dB on varying speech, against 12 dB expected. But the preview's levelling stage measured the sound *after* that volume. So on an enhanced clip it would have pushed fade-outs, volume points and ducking back up, by as much as +12 dB. The export does the opposite: `volume` (with fades and points) comes after `loudnorm`.
- **Fix:** on an enhanced clip, the element now stays at full volume. The clip's own volume (volume, fades, volume points, preview ducking) is applied by a gain after the levelling stage, the same order as the export. Turning Enhance on or off moves the volume between the two places. Clips without Enhance are unchanged.
- **Verified:** 159 editor tests, tsc/build clean. In the browser, the enhanced voice clip with volume 0.5 and a 2 s fade-out, playing:
  - The element stayed at 1.00.
  - The post-levelling gain went 0.50 → 0.49 → 0.35 → 0.18 → 0.05 through the fade.
  - The levelling gain stayed between 1.16 and 1.44 and didn't chase the fade.

## Hear "Enhance audio" in the preview (v1.101.0)
- **What it does:** clips with **Enhance audio** on (audio clips, and the sound of video clips) now sound enhanced in the editor preview, not only in the export:
  - rumble below 80 Hz is filtered out;
  - a gentle compressor evens out peaks;
  - a slow levelling gain steers the voice towards the export's −16 target, at most ±12 dB. It moves part of the way ten times a second and holds still in pauses, so background noise isn't pumped up.
  The export's **noise reduction** is still heard only in the export, and the checkbox labels now say "(noise reduction on export)".
- **How it works:**
  - Each preview audio and video element is routed through Web Audio (highpass → compressor → levelling gain) when its clip is enhanced, and straight through otherwise.
  - Preview media now always loads with `crossOrigin="anonymous"`, which the API's CORS settings allow, so the browser passes real sound rather than silence.
  - The levelling maths (`levelStep`, `rmsDb`) is in `lib/enhance.ts`.
- **Verified:** 3 new editor tests (sample level; a quiet voice is steered up and a loud one down, a part at a time; the ±12 dB limits, and pauses hold the gain). 159 editor tests, tsc/build clean; no API change. In the browser, a voice clip (mean −20.6 dB) with Enhance on, music muted, playing from 0:
  - The voice element showed `enhance=on`.
  - Its levelling gain rose from 1.00 to 1.16, 1.26 and 1.66 (about +4.4 dB) as the voice played. Real sound was reaching the chain: with silence the gain would stay at 1.00.
  - The music element, not enhanced, played as before.
- **Not built / limits:** no noise reduction in the preview; loudness is an RMS stand-in for LUFS, so preview and export loudness can differ by a few dB; I didn't listen to it (checked by measurement only). Fades and volume on enhanced clips: see v1.101.1.

## Remove the green-screen colour cast (v1.100.0)
- **What it does:** a new **Remove colour cast** slider (0–1) in the clip's green-screen settings.
  - A green screen reflects onto hair, skin and the subject's edges, leaving a green tint after keying. The slider pulls that tint back out of what is kept.
  - It works on a blue screen too: whichever of green or blue is stronger in the key colour is the one corrected.
  - It applies in the export and in the preview.
- **How it works:**
  - The export adds FFmpeg's `despill` filter after `chromakey`, with the green (or blue) correction set by the slider.
  - The preview uses the same formula: the screen channel is lowered by how far it rises above the average of the other two, times the strength.
  - Stored as `fx.key_despill` (0 = off, the default; validated 0–1).
- **Verified:** 1 new API test (`test_despill_removes_the_green_cast`, a real thumbnail render):
  - Without despill a pale subject is tinted green.
  - With despill 1 its green sits within 10 of the other channels, and the backdrop is still keyed.
  - The validation test now also refuses 1.5.
  1 new editor test (green and blue screens, half strength, skin tone untouched, keying and despill together). 253 API tests, 156 editor tests, tsc/build clean. In the browser, a pale (#c8f0c8) square on green:
  - The keyed preview read (200, 240, 199) at its centre.
  - After setting the slider to 1 and reloading (so the setting was saved and read back), it read (200, 200, 199), and the backdrop stayed transparent.
- **Not built / limits:** one strength only (FFmpeg's hue mix, expand and brightness options are left at their defaults); tested on synthetic colours, not real footage.

## Detect the green-screen colour (v1.99.0)
- **What it does:** next to Green and Blue in the clip's green-screen settings there is now **Detect**.
  - It reads the selected clip's frame at the playhead (or the picture, for an image) and finds the main colour around the edges of the frame, where the screen usually is.
  - It sets that as the key colour and says what it found ("Found #21a0a1 around the edges of the frame at the playhead.").
  - If the edges have no clear main colour (under 30% of edge pixels share one), it says so and leaves the colour alone.
  - This helps with real backdrops that aren't pure #00ff00: dull, teal or unevenly lit greens.
- **How it works:** the frame is read at up to 320 px wide from a separate, muted copy of the clip (it doesn't disturb playback). It looks at the outer 12% of each side, groups the colours (16 levels a channel) and averages the biggest group.
- **Also fixed:** the panel still said "The preview shows the clip unkeyed", which became wrong in v1.98.0. It now says the preview shows the key closely.
- **Verified:** 2 new editor tests (an uneven, dull green with a person in the middle gives the backdrop's colour, and keying with it removes the backdrop but keeps the person; a frame with no main edge colour, and an empty one, give nothing). 155 editor tests, tsc/build clean; no API change. In the browser, a red square on a teal (#20a0a0) backdrop, which the default green key leaves untouched:
  - I selected the clip and clicked Detect.
  - Within 0.8 s it reported #21a0a1 and set it as the key colour.
  - The preview then showed the teal removed (transparent corner pixel) and the red square kept.
- **Not built / limits:** looks only at the frame edges, so a backdrop that doesn't reach them needs the colour picked by hand; no eyedropper on the preview itself (spill removal came in v1.100.0); tested on synthetic backdrops only.

## Green screen in the preview (v1.98.0)
- **What it does:** a clip with **Remove colour** on (chroma key) now shows keyed in the editor preview, both paused and while playing, so you see the person over the background beneath, as in the export. Before, the preview showed the clip unkeyed. Changing the colour, similarity or blend updates the preview straight away.
- **How it works:**
  - The preview uses the same maths as the export's FFmpeg `chromakey` filter: distance from the key colour in the colour (U/V) plane, with similarity and blend.
  - Keyed clips are drawn through a canvas, at up to 640 px wide, and the original video stays hidden underneath for playback.
  - Keyed clips are loaded with `crossOrigin="anonymous"`, which the API's existing CORS settings allow, so the browser lets the preview read the pixels.
  - If reading the pixels is ever refused, the preview falls back to showing the clip unkeyed instead of a blank.
- **Verified:** 3 new editor tests (green removed and darker green too, while red, blue, white, grey and skin tone are kept; similarity and blend; colour parsing). 153 editor tests, tsc/build clean; no API change. In the browser, with a red square on pure green keyed with #00ff00 over a blue background clip:
  - The canvas pixels were transparent in the green corner and opaque red in the centre, both paused and while playing.
  - The screenshot showed the red square on blue.
- **Not built / limits:** per-pixel keying (the export averages a 3×3 neighbourhood), so soft edges can differ slightly; still no spill suppression, eyedropper or garbage mask; tested on synthetic green only; a keyed 4K clip is drawn at 640 px in the preview.

## The preview draws every visible video layer (v1.97.0)
- **What it does:** the editor preview now draws layers from the top down until it reaches one that covers the whole frame, up to 4. Before, it always drew exactly the top two. So, for example, a picture-in-picture over a half-transparent overlay over a background shows all three, as the export does. A plain full-frame clip on top still shows alone, so the browser doesn't decode videos nobody can see.
- **How it decides:** a clip covers the frame when, at that moment, it has:
  - no fade and full opacity;
  - no chroma key;
  - no shrink or move keyframe;
  - no quarter-turn and no crop.
  Letterboxed clips count as covering, because the exporter pads them with opaque black. When unsure, the rule assumes a clip doesn't cover, so it shows more layers rather than fewer.
- **Verified:** 1 new editor test (full-frame top hides the rest; picture-in-picture + half-transparent show all three; a fading clip shows the layer beneath only while fading; keyed, cropped and turned clips don't cover; letterboxed ones do; the 4-layer cap). 150 editor tests, tsc/build clean; no API change. In the browser, a timeline with a background on V1, a 50% overlay on V2, a picture-in-picture on V3 (2–6 s) and a full-frame clip on V4 (9–11 s), playing from 0:
  - At 1.0 s, 2 layers (the background, plus the overlay at 0.50).
  - At 3.2 s, 3 layers (background, overlay and the picture-in-picture). The old preview would have dropped the background.
  - At 8.5 s, 1 layer.
  - At 9.5 s, only the V4 clip.
- **Not built / limits:** beyond 4 layers the lowest are left out of the preview; only the drawn layers' sound plays (the export mixes every video clip's sound); the cover test ignores brightness/blur and how a "blur" fit looks, which don't change what is hidden.

## Muting also stops questions (v1.96.0)
- **What it does:** when the host turns a guest's chat off, the guest can no longer ask Q&A questions either.
  - Their question box is replaced by "The host has turned off your chat, so you can't ask questions right now. You can still upvote."
  - The host's browser also ignores questions from muted guests, so a modified client can't get round it.
  - Turning their chat back on restores the question box.
  - Upvoting still works for muted guests, and their earlier questions stay.
  - The chat's muted notice now mentions upvoting too.
- **How it works:** the mute list kept by the chat panel is shared with the Q&A panel through the studio room, on both the host's side and the guest's.
- **Verified:** 149 editor tests, tsc/build clean; no API change and no new test (the host-side filter reuses `showFrom`, already tested in `lib/chat.test.ts`). In the browser with a host tab and a guest tab:
  - Before the mute, the guest asked a question.
  - After the host muted them, the guest's question box was gone, the notice showed, and their upvote still counted (▲ 1).
  - After the host turned their chat back on, the box returned and a new question arrived.
- **Not built / limits:** the host-side drop of a muted guest's question wasn't triggered live (it needs a modified client); same lifetime as mutes (ends when the host leaves).

## Why you left the studio (v1.95.0)
- **What it does:** when someone drops out of the live studio without pressing Leave, the pre-join screen now says why, above "Pre-broadcast check". Before, they were silently put back there.
  - "The host removed you from the studio."
  - "The host closed the studio."
  - "You joined this studio from another tab or device, so this one was disconnected."
  - "The live server restarted. Join again in a moment."
  - Anything else: "The connection to the studio was lost. Check your network and join again."
- Pressing Leave shows nothing, and the notice clears on the next join. A dropped connection now also stops the test pattern.
- **Verified:** 1 new editor test (every reason, leaving on purpose, unknown reasons). 149 editor tests, tsc/build clean; no API change. In the browser with a host tab and a guest tab:
  - The guest pressed Leave and saw no notice, then rejoined.
  - The host clicked Remove: the guest was back on the pre-join screen within 2 s with "The host removed you from the studio."
- **Not built / limits:** the removed guest can still rejoin with the same link while it is valid (revoke the invite to stop that); only the removal and leaving cases were exercised live, and the other messages are checked by the test only.

## Studio Q&A (v1.94.0)
- **What it does:** a **Q&A** panel under the poll in the live studio.
  - Anyone in the room types a question and presses Ask.
  - Everyone can upvote a question (▲, once each; pressing again takes the vote back). Questions start with no votes, and the asker can upvote their own.
  - Open questions are listed most-upvoted first (older first on a tie), with an "N open" count. Answered ones move to the bottom, dimmed, and can't be upvoted.
  - The host can **Mark answered** (and **Reopen**) or **Remove** a question.
  - Someone who joins sees the current list straight away.
- **How it works:**
  - Questions and votes go to the host's browser over the room's data channel (topic `dy.qa`).
  - The host keeps the list, at most 100 questions (an answered one makes room first), and sends it to the room.
  - Only a list from a host identity is shown, so a guest can't rewrite it.
  - Only vote counts are sent, not who voted. Nothing is stored.
- **Verified:** 4 new editor tests (asking, upvote toggling, answered questions locked, the 100-question cap, ordering, message checks including a guest trying to send a list). 148 editor tests, tsc/build clean; no API change. In the browser, with a host tab and a guest tab through the local LiveKit server:
  - The guest asked three questions, which appeared on both sides with 0 votes, and had no host controls.
  - The guest's upvote moved "How long did the edit take?" to the top, with the button shown pressed.
  - The host removed the spam question and upvoted another.
  - "Mark answered" moved the answered question to the bottom on both sides ("1 open") and disabled its upvote for the guest.
- **Found during the check:** at first the asker's own vote counted automatically, but their upvote button didn't show it as pressed, so a click would have taken the vote back. Questions now start at 0.
- **Not built / limits:** questions need the host in the room to be collected and are lost when the host leaves; questions are not shown in recordings or streams.

## Studio chat moderation (v1.93.0)
- **What it does:** the host can moderate the studio chat.
  - **Delete** (shown on hover next to each message) removes a message for everyone in the room.
  - **Mute** (next to a guest's name) turns that guest's chat off. Their send box is replaced by "The host has turned off your chat…", while they can still read the chat and vote in polls. What they already said is hidden.
  - The host sees "Chat off for …" with a button per person to turn their chat back on.
  - A muted guest who leaves and rejoins stays muted: the host's browser sends the list to anyone who joins.
  - Hosts can't be muted, and guests see no moderation controls.
- **How it works:** moderation messages go over the room's data channel (topic `dy.chatmod`) and are obeyed only when they come from a host identity (`host-…`, set by the server in the room token), so a guest can't delete messages or mute anyone. Every browser also drops new chat from muted people, so the mute holds even against a modified client. Nothing is stored.
- **Verified:** 2 new editor tests (only the host can moderate, malformed and host-muting messages are dropped; delete and mute filtering). 144 editor tests, tsc/build clean; no API change. In the browser, with a host tab and a guest tab through the local LiveKit server:
  - The guest sent "hello everyone" and a spam line; the guest had no Delete buttons.
  - The host deleted the spam line, and it disappeared on the guest's side too.
  - The host muted the guest: the guest's send box became the notice, their message was hidden on both sides, and the host saw "Chat off for Guest Ada".
  - The guest left and rejoined and was muted again within a second.
  - The host turned their chat back on, and the guest's next message reached the host.
- **Not built / limits:** a mute lasts only while the host is in the room and isn't saved for the next session; deleting is room-wide only for people present (nothing is stored anyway); a muted guest's own earlier messages are hidden on their screen too; no word filter, slow mode or Q&A yet.

## Live studio polls (v1.92.0)
- **What it does:** a **Poll** panel under the studio chat.
  - The host clicks "Ask a question" and writes a question with 2–6 answers. Blank answers are dropped, and duplicates or a missing question are explained.
  - Everyone in the room, host included, votes with one click and can change their vote; the latest vote counts.
  - Each answer shows a bar with its percentage and count (rounded so the percentages add up to 100), plus the total number of votes.
  - The host can **End poll**, which freezes the results for everyone, and start a new one.
  - Someone who joins while a poll is up sees it straight away.
- **How it works:**
  - Messages go over the room's data channel (topic `dy.poll`), so there is no server code or storage.
  - Only the host's browser counts votes, and only totals are sent back, so votes are anonymous.
  - A poll is shown only if it comes from a host identity (`host-…`, set by the server in the room token), so a guest can't fake one.
  - Every message is checked before use; malformed ones and votes for another or a closed poll are ignored.
- **Verified:** 4 new editor tests (making a poll, one vote per person with changes, percentages, message checks including a guest trying to send a poll). 142 editor tests, tsc/build clean; no API change. In the browser, with two tabs through the local LiveKit server:
  - The host started "What should we cover next?" (Lighting / Audio / Editing) before the guest joined, and the guest saw it within a second of joining.
  - The guest voted Lighting and then changed to Audio, which counted as one vote.
  - The host's vote made it Audio 2 (100%).
  - "End poll" showed "2 votes · poll ended" on both sides and disabled the guest's buttons.
- **Not built / limits:** results aren't saved, and they aren't shown in recordings or streams; a poll needs the host in the room to count votes; one poll at a time; no Q&A yet (chat moderation came in v1.93.0).

## Preview mixes every audio track (v1.91.0)
- **What it does:** the editor preview plays the clip on **every** visible audio track at once (voice, music, sound effects), as the export does. Before, it played only the top audio track. Each track has its own player, so tracks don't cut each other off, and volume, fades, the volume envelope and mute all apply per clip as before. Clips set to **Duck** dip to 35% while anything else is audible (another audio clip that isn't ducked, or a video clip with sound), then come back up. That is a fixed stand-in for the export's compressor, which lowers music by about that much under ordinary speech. The hint under the player now says what the preview does.
- **Verified:** 1 new editor test (`previewAudio`: every visible track, hidden tracks left out, music ducked under a voice clip and under a video clip with sound, back to full after, a muted clip doesn't duck). 138 editor tests, tsc/build clean; no API change. In the browser, with voice on A1 (2–7 s) and ducked music on A2 (0–10 s), playing from the start:
  - At 1.2 s, only the music played, at full volume.
  - At 3.4 s, both played; the voice was at full volume and the music dipped to 0.35, still in sync.
  - At 8.4 s, after the voice ended, the music was back at full volume.
- **Not built / limits:** the preview still shows only the top two video layers and plays only their sound (the export mixes the sound of every video clip); the ducking dip is fixed, not driven by how loud the voice is.

## Cost dashboard (v1.90.0)
- **What it does:** the admin page opens with **Running costs**.
  - A line says what this month is expected to cost at the current pace against the monthly budget ($20 by default), with a bar that is green, yellow (over 80%), or red (over budget). Below it: the fixed, storage and activity parts.
  - It shows the number of accounts and workspaces, the media library size (and actual bytes in the media folder), and the database size.
  - A table covers the last 6 months across all workspaces: exports, export work (minutes from queue to finish, successful exports only), transcription minutes, live minutes, data uploaded, and cost.
- **Rates:** set in `.env` (`DY_COST_BUDGET_USD`, `DY_COST_FIXED_USD_MONTH`, `DY_COST_STORAGE_USD_GB_MONTH`, `DY_COST_RENDER_USD_MINUTE`, `DY_COST_TRANSCRIPTION_USD_MINUTE`, `DY_COST_BROADCAST_USD_MINUTE`; listed in `.env.example`). They are all 0 by default because the beta runs on one local machine. With no rates the page says so ("No cost rates are set…") instead of showing $0 as "on budget".
- **How it is worked out:** the expected amount for this month is fixed plus storage (library size × the GB-month rate) plus activity so far divided by the share of the month gone (at least one hour). Past months get the fixed cost plus their own activity; storage is counted only in the current month, because past storage isn't recorded.
- **API:** `GET /admin/costs?months=6` (admins only).
- **Verified:** 2 new API tests (month share, projection and its ok/near/over/no-rates states; the endpoint with monkeypatched rates, a finished and a failed export, admins only) and 1 editor test (money and budget wording). 252 API and 137 editor tests, tsc/build clean. In the browser:
  - With no rates, the page showed the "No cost rates are set" line and this month's real local activity (14 exports, 0.9 min of export work, 5.2 live minutes).
  - With sample rates ($6 fixed, $0.50 per export minute, $1 per live minute), it showed $16.10 expected at 56% of the month, "close to the budget", with a yellow bar. That matches 6 + (0.45 + 5.2) / 0.56.
  - The first load took a moment with empty tables, so a "Loading…" line was added.
- **Not built / limits:**
  - The rates are estimates you set, not real bills from a provider.
  - No automatic spend cap across the platform (each workspace's plan limits still cap it).
  - Export work counts wall time, including time waiting in the queue.
  - Usage is added up one workspace at a time.

## Admin page for plans (v1.89.0)
- **What it does:** a new **/admin** page, linked as "Admin" on the dashboard for admins only. It has two tables.
  - **Plans:** every plan with its limits (storage, exports a month, export resolution, transcription and live minutes, largest upload, AI generations) and how many workspaces are on it. **Edit** changes a plan's name and limits in place. Bad values are explained and nothing is saved ("Exports a month: enter a whole number"; export resolution at least 240), and the confirmation names what changed. Workspaces on the plan get the new limits at once.
  - **Workspaces:** every workspace (search by name or owner email) with its owner, members, storage and this month's exports, transcription and live minutes against its plan's limits; anything at its limit shows in red. A **plan** choice on each row moves the workspace to another plan, after a confirmation.
- **Who is an admin:** accounts with `is_admin`, set only from the command line on the server: `python -m app.admin grant EMAIL` (also `revoke` and `list`). There is deliberately no API to make someone an admin. `GET /auth/me` now says `is_admin`.
- **API:** `GET /admin/plans`, `PUT /admin/plans/{key}` (known limits only, 0–10,000,000), `GET /admin/workspaces?q=` (newest first, at most 500), `PUT /admin/workspaces/{id}/plan`. Everyone else gets 403 (401 if not signed in). Every change writes an audit-log entry with the before and after values.
- **Verified:** 3 new API tests (admins only, the CLI, the workspace list and plan change with the customer seeing the new limits at once, limit validation and the audit log) and 3 editor tests for the edit form. 250 API and 136 editor tests, tsc/build clean. In the browser, with the local test account made admin from the CLI:
  - The page listed the 5 plans and the 5 local workspaces with their usage; one at 10 / 10 exports showed in red.
  - Moving the test workspace to Creator showed its new limits (0 / 100 exports, 600 minutes) and wrote the audit entry (from free to creator).
  - Editing Business exports refused "-5" and saved "2 500" as 2,500.
  - Both changes were put back, and after `revoke` the page said it is for admins only.
- **Not built / limits:** no billing or prices; no per-workspace limit overrides (a workspace takes its plan's limits); admin actions don't need a second sign-in step; the workspace list stops at 500 and works out this month's usage one workspace at a time, which is fine for the beta but slow for thousands.

## Live studio chat (v1.88.0)
- **What it does:** everyone in a live studio, host and guests, has a **Chat** panel at the top of the side panel. Enter sends and Shift+Enter starts a new line. Messages show the sender's name, a "host" tag for the host, and the time; your own show as "You". Several messages in a row from one person within 2 minutes share one name line, and the list scrolls to the newest.
- **How it works:** messages go over the live room's own data channel (LiveKit text streams, topic `lk.chat`), so there is no new server code, storage or cost. Guest tokens already allowed data. Text is trimmed, long blank runs are shortened, a message is capped at 500 characters, and it is always shown as plain text, never HTML. The newest 200 messages stay on screen.
- **Verified:** 3 new editor tests (cleaning, ordering and duplicates, the 200 cap, times and grouping). 133 editor tests, tsc/build clean; no API change. In the browser, with two tabs through the local LiveKit server, a guest ("Guest Sam", joined from an invite link) and the host exchanged messages both ways. The guest's `<b>not bold</b>` showed as literal text on the host's side, and the host's reply showed with the HOST tag on the guest's side.
- **Setup found while checking:** the local LiveKit server needs Redis running (`--profile output`), and `DY_NODE_IP` in `.env` still had an old network address, so WebRTC failed ("could not establish pc connection") until it was set to the PC's current LAN address.
- **Not built / limits:** messages are not saved, so people only see what is sent while they are in the room, and they are not in recordings or streams. There is no moderation (deleting a message or muting someone's chat), no viewer chat from YouTube or Twitch, and no unread count.

## Starter templates (v1.87.0)
- **What it does:** the new-project form has a **Start from** choice: Blank project, or one of 4 built-in starters. Choosing one shows what it contains, and Create opens the new project straight in the editor.
  - **Vertical short:** 1080×1920, 30 s, a hook title and a "Follow for more" end card.
  - **YouTube video:** 1920×1080, a title card, a name lower third and a "Thanks for watching" end screen.
  - **Podcast episode:** 1920×1080 with host and guest audio tracks, a title card and a guest name.
  - **Square post:** 1080×1080, a headline and a caption line.
  Each starter has empty video and audio tracks, placeholder titles and section markers (which work as chapters), and no media.
- **API:** `GET /api/v1/starters` (signed-in users) lists them; `POST …/projects` takes `starter`. Starters live in `app/starters.py`, are checked as valid timelines when the server starts, and are stored with every clip field filled in.
- **Verified:** 3 new API tests: the list and shapes; a project from a starter gets its layout, and editing it does not change the starter; unknown keys are refused; and a starter project with no media exports (square, 1080×1080, 15 s). 247 API and 130 editor tests, tsc/build clean. In the browser, the vertical short and YouTube starters opened in the editor with the right frame shape, titles and markers. The first try showed "undefined×" on the title clips because the starter clips left out fields the editor reads (such as speed); storing them with every default fixed it, and a test now checks for it.
- **Not built / limits:** 4 fixed starters with no media and no preview pictures in the picker; workspaces cannot add their own starters (save a project as a template instead).

## Project templates (v1.86.0)
- **What it does:** any project can be **saved as a template** from its card on the dashboard. That keeps a separate copy (tracks, clips, titles, captions, markers, effects and the frame size) as a starting point. Templates get their own row above the projects. **Use template** makes a new, normal project from one and opens it in the editor. **Edit** opens the template itself, with a "Template" badge in the editor header, and Rename and Delete work as for projects (deleted templates go to the trash and come back as templates). Templates stay out of folders, search and sorting. Changing a project made from a template does not change the template, and changing the template does not change projects already made from it.
- **API:** `projects.is_template` (migration 0014). `POST …/projects/{id}/duplicate` takes `{"template": true}` to make a template; copying a template without it makes a project. Templates and projects made from them keep the original name, without "(copy)".
- **Verified:** 2 new API tests: save, use and independence, rename, trash and restore, and workspace isolation (another account cannot use a template). 1 new editor test for keeping templates apart from projects. 244 API and 130 editor tests, tsc/build clean. In the browser, "Save as template" showed the Templates row with a confirmation, and the original project stayed put. "Use template" opened a new project with the template's three clips and no badge, and the template opened with its "Template" badge.
- **Not built / limits:** no built-in starter templates; templates belong to one workspace; no placeholders to fill in (e.g. "replace this clip"); media is shared with the library, not copied.

## Thumbnail sizes (v1.85.0)
- **What it does:** the thumbnail maker has a **size** choice: the project's own shape (the default, shown with the size it will be, e.g. 1280×720), YouTube 1280×720, Full HD 1920×1080, Vertical 1080×1920 for Shorts and Reels, Square 1080×1080, or Portrait 1080×1350. A shape different from the project fits the frame in using each clip's Fit setting, so a 16:9 video in a vertical thumbnail is letterboxed unless its clips are set to fill. The server already supported these presets; the editor now offers them. The preview in the dialog is capped in height, so tall thumbnails no longer run over the timeline.
- **Verified:** 1 new editor test: every offered size is a server render preset of the same dimensions (read from renderer.py), plus the project-shape size for landscape, vertical, small and unknown choices. 129 editor tests, tsc/build clean; no API change. In the browser, Vertical made a 1080×1920 JPEG with the 16:9 frame letterboxed, and Square with the title "Square cut" made a 1080×1080 JPEG; both sizes were confirmed from the saved files' metadata. The first preview was too tall for the dialog, which the height cap fixed.
- **Not built / limits:** no custom sizes; Full HD and the 1080-wide sizes count against the plan's resolution limit like exports.

## Centred timeline follow (v1.84.0)
- **What it does:** the timeline's Follow button now cycles **page → centre → off**. Page is the previous behaviour, jumping a page when the playhead nears the edge. In **centre** mode the playhead stays in the middle of the visible lanes and the timeline scrolls under it during playback, shuttle and step keys; near the start and end it can't centre, so the timeline stops at its first and last scroll positions. The mode is remembered with the editor preferences (older saved preferences read as page or off, as before).
- **Verified:** 2 new editor tests: the centring maths at the middle, start and end and within a pixel, and the new preference defaulting to off and accepting only true/false. The existing preference tests were updated. 128 editor tests, tsc/build clean; no API change. In the browser at 240 px/s on the 14 s test timeline, the button read page → centre → off → page and saved the choice. In centre mode, stepping to 5, 8 and 12 s kept the playhead at the same screen position (scroll 691, 1411, 2371 px), while at 2 s the timeline stayed at 0.
- **Not built / limits:** the scroll follows the preview's frame updates (no extra smoothing animation); playback-length smoothness was not measured.

## Paste a chapter list as markers (v1.83.0)
- **What it does:** a **Paste chapters** button beside Marker opens a box under the clip panel. Paste or type a chapter list there, such as the "0:00 Intro" lines from an existing YouTube description. It reads one chapter per line with a m:ss or h:mm:ss time anywhere in the line ("0:00 Intro", "[1:05] - Setup", "Outro • 12:30"); the rest of the line, minus dashes, bullets and brackets, is the label (60 characters max). A live count shows how many chapters were found and how many lines had no usable time. **Add as markers** applies them in one change (one Undo): a chapter at the same moment as an existing marker gives it the label and keeps its colour; chapters past the end of the video or over the 200-marker limit are left out and counted in the message.
- **Verified:** 1 new editor test (the formats above, impossible times like 5:75 and lines without a time skipped, renaming keeps the colour, past-the-end counted, nothing to do returns the same timeline). 126 editor tests, tsc/build clean; no API change. In the browser, typing a heading line plus "0:00 Intro / [0:05] - Middle part / 0:10 Ending / 1:00 Too late" showed "4 chapters found, 1 line without a time". Add as markers produced markers Intro, Middle part and Ending at 0:00, 0:05 and 0:10, with the message "Added 3 markers, 1 left out…, 1 line without a time skipped". One Ctrl + Z removed all three and Ctrl + Y restored them.
- **Not built / limits:** times only to the second; no reading from the clipboard directly (paste into the box).

## Copy markers as a chapter list (v1.82.0)
- **What it does:** a **Copy as chapters** button in the editor's Markers list copies the markers as lines ready to paste into a YouTube description ("0:00 Start", "1:05 Intro", "1:02:05 Q&A"). It follows the same rules as the chapters written into exports: a "Start" chapter is added when the first marker isn't at 0:00, markers past the end are left out, markers in the same second count once, and unlabelled markers become "Chapter N". The message warns when YouTube would ignore the list (fewer than 3 chapters, or any shorter than 10 s). The list also appears in a selectable box under the markers. If the browser blocks the clipboard, the button falls back to the browser's older copy command, and failing that, says to copy from the box.
- **Verified:** 1 new editor test: Start added, labels trimmed, near-duplicates and out-of-range markers dropped, hour formatting, both warnings, no markers. 125 editor tests, tsc/build clean; no API change. In the browser, with markers added at 0:01 and 0:07 and the second labelled "Main part" by typing, a real click reported "Copied 3 chapters" with the 10-second note. The box held "0:00 Start / 0:01 Chapter 2 / 0:07 Main part", fully selected. The in-app browser blocks the modern clipboard (the first try failed), so the fallback was added and is what copied here; the modern clipboard path was not exercised in a browser that allows it.
- **Not built / limits:** the whole timeline only (not the I/O range). (Pasting chapters back in as markers arrived in v1.83.0.)

## Silence settings remembered (v1.81.0)
- **What it does:** the Silences panel's sensitivity (gentle / normal / tight) and pause to leave (none, 0.2, 0.4, 0.8 s) are saved with the editor's other preferences in this browser, and come back the next time the panel opens, in any project. Saved values are checked when read back: an unknown level or an amount the panel doesn't offer falls back to the default.
- **Verified:** 1 new editor test (defaults, valid values kept, invalid values repaired, round trip, saved levels match the panel's list); the existing preference tests were updated for the two new fields. 124 editor tests, tsc/build clean; no API change. In the browser, choosing Tight and Leave 0.8 s saved both to the editor preferences. After a reload the panel showed Tight and "Leave 0.8 s of each pause", with the other preferences unchanged.
- **Not built / limits:** per browser only (not per account).

## Leave a short pause when removing silences (v1.80.0)
- **What it does:** the Silences panel has a **pause to leave** choice: cut pauses completely, or leave 0.2, 0.4 or 0.8 s of each one, split evenly before and after the cut, so edits don't sound clipped. The amount is measured as played, so it accounts for clip speed. Pauses no longer than the amount are left alone. The Remove button's count and saved time reflect the choice.
- **Verified:** 1 new editor test (even split, short pauses skipped, speed applied, zero changes nothing). 123 editor tests, tsc/build clean; no API change. In the browser, on the two-gap speech sample with "Leave 0.4 s": the button read "Remove 2 silences (5.2s)", against 6.0 s for a full cut. The saved cuts were source 2.28–5.04 s and 7.28–9.74 s, 0.2 s inside each detected pause on both sides.
- **Not built / limits:** one amount for every pause. (Remembering the choice arrived in v1.81.0.)

## Review silences before removing them (v1.79.0)
- **What it does:** after **Find silences**, the Silences panel lists every pause found in the selected clip. Each row shows where the pause starts on the timeline and how long it lasts there (speed included), with a tick box (all ticked to start) and a time button that moves the playhead to 1 s before the pause so you can listen. **Untick all** / **Tick all** switch every row at once. The Remove button counts only the ticked pauses and the time they save. Unticked pauses stay in the clip, and Undo still brings everything back.
- **Verified:** 1 new editor test (pauses clipped to the part the clip plays, sorted, slivers and pauses outside the clip dropped, timeline position and length with speed). 122 editor tests, tsc/build clean; no API change. In the browser, on a 9.9 s speech sample with two gaps, the panel listed "0:02.1 3.2s" and "0:07.1 2.8s". Unticking the second changed the button to "Remove 1 silence (3.2s)". The time button put the playhead at 0:01.08. Removing then cut only the first pause: the saved clips were 0–2.08 s and a second piece starting at source 5.24 s that still holds the kept pause.
- **Not built / limits:** no preview of the result before cutting. (Shortening pauses arrived in v1.80.0.)

## Long thumbnail titles wrap and shrink (v1.78.0)
- **What it does:** long thumbnail titles wrap onto as many as 3 centred lines, and subtitles onto 2. If the text still doesn't fit, it gets smaller, down to a minimum size; past that, the last line ends with "…". Narrow (vertical) pictures wrap sooner. The title and subtitle are stacked as one block centred on the chosen top / middle / bottom line, nudged inwards if it would run off the picture. Short titles look as before. Line widths are estimated from typical letter widths of the server font (no font-measuring library is installed), rounded so that a line judged to fit really fits.
- **Also fixed:** on Windows, any multi-line text burned into a video or thumbnail was drawn with an empty line between lines. Text files were written with "\r\n" line breaks, which FFmpeg draws as an extra line. Multi-line text is now also centred line by line.
- **Verified:** 3 new API tests. They cover wrapping, shrinking, the "…" cut-off, over-long words being broken, vertical pictures, plain line breaks in the text file, and a real thumbnail whose long title covers several lines without reaching the side edges. All 13 thumbnail tests pass. 242 API tests in all: the full run passed before the line-break fix, and the thumbnail, text-style and effects tests were rerun after it. In the browser, the thumbnail maker with an 80-character title and a 54-character subtitle produced 3 centred title lines with 2 subtitle lines just below, all inside the picture and not overlapping. The first try showed the line-break bug, which is fixed above.
- **Not built / limits:** widths are estimated, not measured; one font; no manual line breaks or per-line sizes.

## Eased keyframes (v1.77.0)
- **What it does:** each keyframe except the last has an **Ease** box in the clip's Animation panel. When ticked, the move to the next keyframe starts and stops slowly (a smoothstep curve) instead of going at a constant speed; scale, position and opacity all follow it. The preview and the export use the same curve. The **Slide in** preset now glides to a stop. Projects without the flag behave exactly as before.
- **Verified:** 2 new API tests (239 in all, passing). One samples real rendered pixels: an eased opacity fade is about 16% done a quarter of the way in, against 25% for a linear one, and is at the same level at the midpoint. The other evaluates the FFmpeg expression against smoothstep. 1 new editor test: preview maths, the toggle, the preset. 121 editor tests, tsc/build clean. In the browser, after Zoom in, the Ease box shows on the first keyframe only and ticks on. With Slide in, the preview at 0.10 s sits at −97.2% (the eased value; linear would be −90%). The flag saves with the project.
- **Not built / limits:** one curve only (no ease-in-only/out-only, no bezier handles); the keyframe diamonds on the timeline don't show which moves are eased.
- **Also fixed:** on Windows, deleting an asset or an account could fail (500) when a background job (waveform, proxy, transcription) still had the media file open; the existing transcript-deletion test failed this way with or without this release. File deletion now retries for up to about 2 s, then leaves a still-locked file for the daily orphan sweep and carries on (3 new API tests).

## One undo per drop; drop files on the dashboard (v1.76.0)
- **What it does:** files dropped from the computer onto the timeline are now all uploaded first and then placed in a single change, so one Undo takes the whole drop back, and every placed clip is selected. If an upload fails part way, the files that did upload are still placed and the message says how many. The dashboard's media library also takes dropped files now ("drop files here to upload" beside its heading, editors and up), with the same type checks, 10-file cap and per-file progress. Placement logic moved into a tested `placeMedia` helper, which the + button and library drags use too.
- **Verified:** 1 new editor test (files placed one after another from the drop point, an audio clip in the way pushing the next one past it, an image going to the video track after the last placed file, nothing placed when no suitable track exists) — 120 editor tests, tsc/build clean; no API change. In the browser (synthetic drops): two WAVs and a text file dropped on the dashboard's media library uploaded the two ("Uploaded 2 files (skipped list.txt)"); in the editor two WAVs dropped on A1 were placed and both selected, one Ctrl + Z removed both, and Ctrl + Y brought both back.
- **Not built / limits:** a real desktop drag still untried; the dashboard has no drop target for the projects list.

## Drop files from the computer into the editor (v1.75.0)
- **What it does:** files dragged in from the computer can be dropped straight onto a timeline track: they upload (with "Uploading 1 of 2: name 45%" progress), then land one after another from the drop point on that track (or the first suitable unlocked track for their kind). Dropped on the editor's media panel instead, they only upload. Up to 10 files per drop; anything that is not a video, sound or image file is skipped and named in the message (a file with no type is judged by its extension). If an upload fails part way, the files already uploaded stay and the message says how many made it. Large files use the resumable upload as usual.
- **Verified:** 1 new editor test (type and extension checks, skipped names, the 10-file cap) — 119 editor tests, tsc/build clean; no API change. In the browser (synthetic file drops, since the test browser cannot drag from the desktop): two generated WAV files and a text file dropped on A1 at 1.0 s uploaded the two sounds ("Uploaded 2 files onto the timeline (skipped notes.txt)") and saved them on A1 at 1.0–3.0 s and 3.0–6.0 s; a PNG dropped on the media panel uploaded without touching the timeline (5 clips before and after); a text file dropped there was refused by name.
- **Not built / limits:** a real drag from the desktop was not tried (only synthetic drops). (One undo step per drop and dropping on the dashboard arrived in v1.76.0.)

## Drag media onto the timeline (v1.74.0)
- **What it does:** files in the editor's media panel can now be dragged onto the timeline. The file lands where it is dropped (with a guide line while dragging, snapping to the playhead, markers and clip edges when snapping is on) on the track under the pointer if it takes that kind of file and is unlocked, otherwise on the first unlocked suitable track (sound on audio tracks; videos and images on video tracks). The new clip is selected. The + button now also skips locked tracks and says when there is no suitable track instead of doing nothing. Media files can also be dragged onto a media folder button to file them, in the editor (editors and up) and on the dashboard.
- **Verified:** 1 new editor test (track choice: the track under the pointer, a locked track passing it on, sound dropped on a video or title track, no suitable track) — 118 editor tests, tsc/build clean; no API change. In the browser, with real mouse drags: thirds.mp4 dropped just past the last clip landed at exactly 0:14.00 (snapped to its end) on V1, was selected, and the timeline grew to 0:18; dropped on the audio track it went onto V1 at the drop point (4.52 s) and was saved; logo.png dragged onto the B-roll folder button in the editor's media panel was filed there ("Moved logo.png to B-roll").
- **Not built / limits:** mouse only (touch uses +); one library file per drag. (Dropping files from the computer arrived in v1.75.0.)

## Exports named and tagged after the project (v1.73.0)
- **What it does:** exported files are now named after the project instead of "render-1a2b3c4d": "Summer vlog.mp4", and a range export adds where it starts and ends ("Summer vlog 0m10s-0m12.5s.mp3"). Characters Windows or macOS refuse in file names are dropped, and a name with nothing usable left falls back to the old style. The file also carries the project name as its title tag (MP4, MP3 and WAV) and the year (MP4 and MP3), so players and podcast apps show a real title. The tags are written after the chapter list is attached, so chapters cannot overwrite them.
- **Verified:** 1 new API test (title clean-up; unsafe characters, range suffix, the empty-name fallback and the 120-character cap in file names; and real MP4, MP3 and WAV range exports of a project named "Café: Ep 1" downloaded as "Café Ep 1 0m1s-0m3s" with the title tag "Café: Ep 1", plus this year's date on MP4 and MP3) — 234 API tests; no web change. In the browser: Export MP4 from the editor put "Feature check.mp4" in the media panel, and the file's tags read title "Feature check", date 2026.
- **Not built / limits:** no artist, album or cover art; a project renamed later does not rename earlier exports.

## Copy clips between projects (v1.72.0)
- **What it does:** Ctrl + C in the editor now also keeps the copied clip or group in this browser, so Ctrl + V pastes it into another project of the same workspace, or into the same project open in another tab. Pasting places the clips on matching tracks (by track id, else the first unlocked track of that kind), as before. If the copy came from another workspace, or a copied clip's media file has since been deleted, the editor says so and pastes nothing. A damaged or unreadable saved copy is ignored, and if the browser cannot store it, the copy still works within the page.
- **Verified:** 2 new editor tests (single clip and group round-trip, a title needs no media, other workspace and deleted media refused, seven damaged forms ignored, a full storage reported) — 117 editor tests, tsc/build clean; no API change. In the browser: Ctrl + A, Ctrl + C on the 3-clip project stored the group ("Copied 3 clips"); Ctrl + V in a new empty project opened in another tab pasted all three, saved as revision 2 with the same media, starts and lengths; a copy marked as from another workspace and one naming a deleted file each showed their message.
- **Not built / limits:** not the system clipboard (no pasting into other apps); one clipboard per browser profile.

## Media folders (v1.71.0)
- **What it does:** media files can be filed in one-level folders, like projects. On the dashboard each file has a **Folder** button (pick an existing folder or type a new one; empty takes it out), and once a folder exists, folder buttons (All / No folder / each folder, with counts) filter the library and **Rename folder** renames or merges one for every file inside. The editor's media panel shows the same folder buttons to filter what you add to the timeline. The chosen media folder is remembered per workspace in this browser, shared by the dashboard and the editor and kept apart from the project folder choice. Search, kind filter and sort work inside the chosen folder, and "Show all media" also clears the folder. API: `PUT /assets/{id}/folder`, `POST /assets/folders/rename`, a `folder` field on files, and migration 0013. New shared `components/FolderChips.tsx`.
- **Verified:** 1 new API test (filing with space clean-up, rename and emptying a folder, a blank name refused, unknown file 404, another account refused) and 1 new editor test (media and project folder choices remembered separately) — 233 API tests, 115 editor tests. In the browser: no folder buttons at first; filing logo.png into "  Brand  kit " and still.png into "Brand kit" gave All 3 / No folder 1 / Brand kit 2 with a folder label on each row; choosing the folder showed the two images; renaming it to "Brand" kept both and was remembered; the editor's media panel then opened on Brand with the two images, and "No folder" showed thirds.mp4.
- **Not built / limits:** files are moved from the dashboard only (no drag-and-drop, no moving in the editor); no sub-folders; deleting a folder means renaming it to empty.

## Faster range exports (v1.70.0)
- **What it does:** exporting a range (Export range, I / O) now leaves out every clip and title that cannot be seen or heard in that range, instead of composing the whole timeline from 0 s and trimming. A clip that ends within 1 s before the range is kept, because the ducking compressor's release can still be heard in the range. What is kept is composed exactly as before, so the result does not change.
- **Verified:** 1 new API test: the FFmpeg command for a range opens only the clips it needs (1 of 6; 2 when a clip ends 0.4 s before the range; 2 across a clip boundary) and draws only the title inside the range; a real range export matches the old whole-timeline method in length and in the colour at three points. 232 API tests. Timing on this PC (libx264 veryfast, 720p30): the last 10 s of a 5-minute, 20-clip timeline took 4.5 s (old method 150.8 s); on a 10-minute, 40-clip timeline the new way took 4.6 s and the old way failed with an out-of-memory exit (a full export of that 40-clip timeline still succeeds, in 165 s). In the browser: a 0:10 → 0:12 range exported from the editor came out exactly 2.0 s long.
- **Not built / limits:** clips that overlap the range are still decoded from their in-point (no input seeking), so a range near the end of one long clip is not faster; a range that touches many clips is composed as before.

## Drag projects into folders; remembered folder (v1.69.0)
- **What it does:** once a workspace has folders, a project card can be dragged onto a folder button (or onto "No folder") to file it. The button lights up while a card is over it, and a line beside the buttons says "Moved “Teaser” to Acme". "All" does not accept drops, and dropping a project on the folder it is already in does nothing. Viewers cannot drag. The folder chosen on the dashboard is remembered per workspace in this browser, so it is still chosen after a reload; "All" is the default and is not stored.
- **Verified:** 1 new editor test (remembered per workspace, "No folder" remembered, "All" not stored, a damaged value ignored, blocked storage handled) — 114 editor tests, tsc/build clean; no API change. In the browser: cards were not draggable before any folder existed; a drag over the Acme button was accepted and lit it up, while "All" refused it; the drop filed "Teaser" (chips All 3 / No folder 1 / Acme 2) with the message shown; Acme was still chosen after a reload; and a real mouse drag of "Feature check" onto Acme filed it too (Acme 3).
- **Not built / limits:** mouse only (touch uses Move to folder); one project per drag; remembered in this browser only.

## Project folders (v1.68.0)
- **What it does:** projects can be filed in folders (one level). Each project card on the dashboard has **Move to folder**, which offers the folders that already exist or takes a new name; an empty name takes the project out of its folder. Once a folder exists, a row of folder buttons appears above the projects: All, No folder and each folder, with counts. Search and sort work inside the chosen folder. A project created while a folder is chosen goes into it, and a duplicate lands next to its original. **Rename folder** renames it for every project inside, and also merges it into another folder of the same name. Filing is not counted as editing: the project's revision and its place in "Recently edited" stay the same, so an editor open on it is not interrupted. API: `PUT /projects/{id}/folder`, `POST /projects/folders/rename`, a `folder` field on projects, and migration 0012.
- **Verified:** 2 new API tests (filing without touching the revision or order, an old-revision edit still saving afterwards, duplicate keeps the folder, rename and merge, emptying a folder, space clean-up, length and role checks) and 1 new editor test (folder list and counts, filters, a folder that emptied falls back to All); 231 API tests and 113 editor tests. In the browser: two new projects filed into "  Acme   client " (saved as "Acme client") showed the chips "All 3 / No folder 1 / Acme client 2" with the order unchanged; choosing the folder showed only those two; a project created there joined it; renaming the folder to "Acme" moved all three; "No folder" showed the remaining project.
- **Not built / limits:** no sub-folders. (Drag-to-file and a remembered folder arrived in v1.69.0; media folders in v1.71.0.)

## Storage quota can no longer be overbooked (v1.67.0)
- **What it does:** the storage quota check and the saving of a new file now happen together under a per-workspace lock, so uploads finishing at the same moment can no longer all squeeze into the last bit of space. A chunked (resumable) upload reserves its whole size when it starts, so other uploads cannot take that space while it is still arriving. On completion the reservation is handed over to the new file in the same database commit, and cancelling frees it. The check now runs after duplicate detection, so uploading a file the workspace already has never counts twice and is never refused for space. Refused files are deleted from disk. New module `app/quota.py` is shared by both upload paths.
- **Verified:** 4 new API tests: eight files registered at the same moment into a 1 MiB workspace with 300 KB each gave exactly 3 saved and 5 refused, with refused files removed from disk (with the lock disabled, all 8 were accepted, which confirms the test catches the race); a chunked upload in flight blocks a simple upload and a second chunked upload that would not fit, then completes and hands its space over; cancelling frees the reservation; an identical second upload into a nearly full workspace returns the existing file. 229 API tests. On the dev server: 8 parallel HTTP uploads of 300 KB into a 1 MB workspace gave 3 × 201 and 5 × 402 (900,132 bytes stored), and no refused upload left a file behind.
- **Not built / limits:** in-process lock (single API process); recordings, renders and thumbnails are only checked before they start.

## Drag titles on the preview (v1.66.0)
- **What it does:** a title showing in the preview can be dragged up or down with the mouse. It selects the title, shows a "Nudge Up 25%" tip while dragging, and sets the same nudge as the panel's slider, so the export matches. A plain click only selects the title. Each drag is one undo step. The title's centre stays inside the picture (3%–97%) and snaps back onto its top / middle / bottom line within 1.5%. Titles on locked tracks can be selected but not moved. The selected title gets a dashed outline in the preview.
- **Verified:** 1 new editor test (drag amounts, snapping, staying inside the picture at each position, rounding) — 112 editor tests, tsc/build clean; no API change. In the browser: a click on a new title selected it without moving it (88%); dragging up a quarter of the preview moved it to 63% with the tip showing "Nudge Up 25%" and the panel reading the same; dragging back to within 1% snapped it to "None" (88%); two Undos stepped 63% then 88%, Redo went back to 63%, and the 63% position was still there after a page reload.
- **Not built / limits:** vertical only; no snapping to other titles; touch dragging not tried.

## Nudge titles up or down (v1.65.0)
- **What it does:** the editor's title panel has a **Nudge** slider under Position that moves a title up or down from its top, middle or bottom line by up to 40% of the picture height (the label reads "Up 20%", "Down 5%" or "None", with a Reset button). The preview places the title exactly where the export draws it, and "Match style" now copies the nudge to the other titles on the track. It uses the text offset added for thumbnails in v1.64.0, so there is no API change.
- **Verified:** 1 new editor test (centre position for each line, clamping to the server's limit, rounding, labels, Match style copies it) — 111 editor tests, tsc/build clean; no API code changed. In the browser: a new title moved from 88% to 68% of the preview when nudged up 20%; Undo put it back at 88% and Redo at 68%; a thumbnail made at the playhead (rendered by FFmpeg like an export) had the title centred at 490 of 720 px (68%), matching the preview.
- **Not built / limits:** no sideways nudge. (Dragging titles on the preview arrived in v1.66.0.)

## Thumbnail subtitle, text position and colour (v1.64.0)
- **What it does:** the editor's Thumbnail panel now takes an optional smaller second line under the title, a choice of where the text goes (top, middle or bottom) and a text colour. With both lines, the title moves up and the subtitle sits just below it, each on its own dark box, without overlapping and without leaving the picture. A single line (title or subtitle) keeps the usual place and title size. The position and colour controls appear once there is text. Underneath, text clips gained an optional vertical offset (`offset_y`, a fraction of the picture height, default 0), so existing projects render exactly as before. API: `subtitle` (≤160 characters), `position` and `color` (validated hex) on the thumbnail request.
- **Verified:** 3 new API tests: the two lines' boxes never touch and stay on the picture at all three positions; a single line stays put; rendered JPEGs have the title and subtitle bands at the bottom (and at the top when asked, with nothing at the bottom); bad position, colour and over-long subtitle give 422; the offset reaches the FFmpeg graph, and no offset leaves it unchanged. 225 API tests, 110 editor tests, tsc/build clean. In the browser: "BIG NEWS" with "Episode twelve is out now", at the top, in yellow, gave a 1280x720 JPEG with both lines stacked at the top in yellow, each on its own box, and the frame below untouched.
- **Not built / limits:** no line wrapping, fixed font and sizes, one colour for both lines. (The editor's text panel exposes the offset since v1.65.0.)

## Waveforms built in the background (v1.63.0)
- **What it does:** a file's waveform is now built in the background as soon as it is uploaded or recorded, instead of on the first request (which could hold that request for seconds on a long file). `GET .../waveform` answers 202 `{"status": "pending"}` with `Retry-After: 1` while it is being built, and the editor asks again every 1.5 s until it arrives. Remove silences, which needs the numbers right away, still builds inline, but shares a per-file lock with the background build so the file is never decoded twice. A failed build answers 503 and can be retried after 60 s. Cache files are written whole (temp file, then rename), so a reader never sees half a file. The peak maths now uses numpy (already a dependency) instead of a Python loop, with identical output (checked against the old code, including the -32768 edge case and a short last chunk); it no longer competes with request threads for the interpreter lock.
- **Verified:** 4 new API tests (with a decoder held open by the test, the endpoint answers 202 at once and the build is queued only once; a Remove silences request waits for the running background build instead of decoding again; 503 after a failure, then success on retry; files without audio give 404). Two existing tests updated to wait for the background build. 222 API tests, 110 editor tests, tsc/build clean. On the dev server: a 30-minute, 165 MB WAV uploaded through the API answered the first waveform request with 202 in 0.01 s and had all 90,000 peaks 1.4 s later (decoding alone takes about 0.8 s). In the browser with the speech file's cached waveform deleted, the editor got 202, then 200 on the retry, and drew the clip's waveform.
- **Not built / limits:** one build at a time; no "waveform loading" placeholder on the clip.

## Preview copies: retry, recovery and recordings (v1.62.0)
- **What it does:** large videos (taller than 720p) get a light 540p preview copy for the editor. That copy now has a visible state. Both media lists show "Preview…" while it is being made and "Preview copy failed" with a **Retry** button (editors and up) when it could not be made. A failed encode is retried once automatically, and an encoder crash or timeout counts as a failed attempt instead of leaving it stuck. Copies that were queued when the server stopped, or older files that never got one, are re-queued at startup; a copy that finished just before a restart is picked up from disk. **Studio recordings now get a preview copy too** (before, only uploads did). The lists refresh while copies are being made. API: `POST /workspaces/{ws}/assets/{id}/proxy/retry` (audit-logged; 422 for small files, 409 when already pending or ready).
- **Verified:** 5 new API tests (retry once then failed; small files skipped; encoder crash means failed, not pending; manual retry with permissions, 409/422/404 and audit; startup recovery of pending, never-made and already-on-disk copies, with failed ones left alone; a 1280x800 recording gets a pending copy). 218 API tests; 1 new editor test (badge states, failed copies don't keep the list refreshing). 110 editor tests, tsc/build clean. In the browser with real FFmpeg and two seeded 1280x800 videos: the one left "pending" was re-made when the API restarted; the "failed" one showed "Preview copy failed · Retry", and clicking Retry turned it to pending and then ready within 7 s, with the proxy file on disk and one audit entry.
- **Not built / limits:** one encode at a time; no progress percentage; no way to turn proxies off per file.

## Usage history and who used what (v1.61.0)
- **What it does:** a "Usage history" link under the dashboard's usage bars opens a dialog with the last six months (current month marked "so far"): exports, transcription minutes, live minutes and media added (uploads, recordings and generated thumbnails). Owners and admins also see this month broken down by member, busiest first. Usage by someone who has since left shows as "Former member". Viewers see the monthly totals only. A live stream that crosses midnight on the 1st is split between the two months. API: `GET /workspaces/{ws}/usage/history?months=N` (1–12). The counting is shared with the usage bars (`app/usage.py`).
- **Verified:** 2 new API tests: month list across a year boundary; seeded usage over two months and two members with exact totals per month, a 30-minute stream split 20/10 across the 1st, usage older than 6 months excluded, "Former member", busiest-first order, viewer sees no member list, months capped at 12, and outsiders get 404. 1 new editor test (month labels, table cells, "<0.1"). 213 API tests, 109 editor tests, tsc/build clean. In the browser with seeded data: December (so far) showed 3 exports, 2.5 min transcription and 12 min live; November showed 1 export, 10 min, 30 min live and 25 MB added; a 70-day-old export landed in September; the member table listed both members with their own numbers; Escape closed the dialog.
- **Not built / limits:** no storage-over-time chart; the member breakdown covers the current month only; no CSV export.

## Server-side check of live streams (v1.60.0)
- **What it does:** the API server now checks every stream that is on air every 30 seconds (`DY_BROADCAST_CHECK_SECONDS`; 0 turns it off). A stream whose workspace has used up its monthly broadcast minutes is ended even when nobody has the studio open, and a stream that stopped by itself (platform dropped it, room emptied) is recorded as ended, so minutes stop counting. It reuses the same reconcile step as the studio's status poll. One bad row is logged and skipped without stopping the others; the timer stops cleanly when the server shuts down.
- **Verified:** 2 new API tests: three workspaces with streams on air, where the over-limit one is told to stop and ended with the limit message, the one that ended by itself is recorded with no error, and the one with minutes left keeps going; the timer runs repeatedly, stops when asked, and is off at 0. 211 API tests. The background timer is off in the test suite, which calls the check directly. Smoke run on the dev server with a 2 s interval and a seeded 500-minute stream: no errors logged, and the stream was correctly left live because no live output service was configured to stop it.
- **Not checked end to end:** ending a real stream needs the full local live stack (LiveKit + Egress + Redis), which was not running; covered by tests with a fake output service.
- **Not built / limits:** single-process timer (like the retention purge); no warning to the host before the minutes run out.

## Live broadcast minutes metered and limited (v1.59.0)
- **What it does:** live streaming now counts against the plan's monthly broadcast minutes. Minutes are worked out from each stream's start and end times (a stream still on air counts up to now; one that never reached the output service is free; a stream that started last month counts only from the 1st). "Go live" is refused with a clear message when less than a minute is left. A stream that runs out while on air is ended: the output service is told to stop, the studio shows "Stopped: this month's broadcast minutes are used up", and the audit log records it. If the output service cannot be reached, the stream is not marked ended while it may still be running; the next check tries again. The dashboard has a fourth bar ("Live · month"), the Go live panel shows "N of M live minutes left this month", and small amounts now show as "<0.1" instead of "0.0".
- **Verified:** 3 new API tests with a fake output service (counting incl. live, never-started, last-month and month-crossing streams; Go live refused at 4.5 of 5 minutes with nothing sent; a live stream ended at 5.2 of 5 minutes, kept live while the stop request fails, then ended once it succeeds) — 209 API tests; 1 new editor test plus the "<0.1" case — 108 editor tests; tsc/build clean. In the browser: a seeded 42-minute stream showed "Live · month 42 / 120 min" on the dashboard, and a 0.04 MB library shows "Storage <0.1 / 2048 MB".
- **Not checked in the browser:** the Go live panel's minutes-left line and the "Stopped" message. Entering the studio needs the full local live stack (LiveKit + Redis), which was not running, so those two lines are covered by unit and API tests only.
- **Not built / limits:** the on-air check runs only when the studio is open; no warning before the minutes run out mid-stream.

## Monthly usage: transcription minutes and exports (v1.58.0)
- **What it does:** the dashboard sidebar now shows three bars under the plan name: storage (in total), exports this month and transcription minutes this month, with the date the monthly counts reset. Bars turn amber at 80% and red when full. Each finished transcription now records its length in the usage ledger, and starting one that would go past the plan's monthly transcription minutes is refused with a clear message (how long the file is and how many minutes are left). Auto-captions quietly skip new uploads once the minutes are used up, rather than queueing work that would fail. Failed transcriptions are not counted. The export limit check and the usage page now share one counting module (`app/usage.py`).
- **Verified:** 5 new API tests (month boundaries incl. December, minutes counted and reported, last month not counted, a start over the limit is refused with nothing queued, auto-captions skipped at a 0-minute allowance, failed runs not counted) — 206 API tests; 2 new editor tests (meter text, percentages, colours, older servers without the new numbers, reset text) — 107 editor tests; tsc/build clean. In the browser with the real whisper engine: a new workspace showed Storage 0.5 / 2048 MB, Exports 0 / 10, Transcription 0 / 120 min and "Monthly counts reset on 1 Jan"; transcribing the 10.7 s test file moved it to 0.2 min; on a test plan with 0 minutes, Redo in the captions panel showed "Monthly transcription limit reached: this file needs 0.2 min and 0.0 of your 0 minutes are left this month" and kept the existing captions, and the bar turned red.
- **Not built / limits:** minutes are counted on completion, so parallel starts can overshoot (soft limit); broadcast minutes and AI generations are not metered; calendar months in UTC; no usage history or per-member view.

## Timeline scrolls while you drag near its edge (v1.57.0)
- **What it does:** when a drag is held near the timeline's left or right edge, the timeline keeps scrolling, faster the closer to (or past) the edge, and whatever is being dragged follows: moving or trimming clips (one clip or a group), Shift+drag box selection, and scrubbing the playhead. It stops as soon as the mouse is released. Positions are now worked out in timeline coordinates, so a clip stays exactly under the pointer while the view scrolls, and the box's starting corner stays where it was drawn.
- **Verified:** 1 new editor test (speed is 0 in the middle, grows across a 48 px zone, caps past the edge, narrow timelines keep a still middle): 105 editor tests, tsc/build clean; no API change. In the browser at 160 px/s (view about 6 s wide): a box started at 4.5 s and held at the right edge scrolled the view and selected the two clips that were off screen, and scrolling stopped on release; dragging the last clip to the edge and holding for a second moved it from 10 s to 23.06 s while the pointer itself moved 4.3 s, the clip stayed exactly under the pointer, and one Undo put it back at 10 s; holding a playhead scrub at the edge scrolled along with it.
- **Not built / limits:** no vertical auto-scroll; scrubbing can take the playhead past the end of the project into the empty space after it (as before, now reachable further).

## Edit volume points on the timeline (v1.56.0)
- **What it does:** on a selected clip, volume points can now be edited right on the timeline. **Drag a dot** to change its time (it cannot pass its neighbours) and level (height, on the same decibel scale as the drawing), with a live label such as "50% (-6.0 dB) · 2.98s"; near normal level it snaps to exactly 100%, and the bottom 5% is silence. **Double-click a dot** to remove it. **Double-click elsewhere on the clip** to add a point there at the level of the spot you clicked. A whole drag is one Undo step. Clips that are not selected (or are on a locked track) do not react, so levels are not changed by accident. The Keys list shows the new mouse actions.
- **Fixed:** adding a point with its own level to a clip without points also set the automatic first point (at 0 s) to that level, quietening the whole start of the clip. The first point now keeps the old level (the clip panel's "+ At playhead" was not affected, since it never passes a level).
- **Verified:** 2 new editor tests (height to gain with snapping, top and bottom; labels; drag kept between neighbours; the first-point fix): 104 editor tests, tsc/build clean; no API change. In the browser (spoken-audio clip): a double-click on an unselected clip did nothing; on the selected clip, a double-click at 3 s halfway up added a point at 2.98 s at 37% with the start kept at 100%; dragging it showed "100% (+0.0 dB)" at the normal line and "0% (silent)" at the bottom edge; one Undo restored the point; double-click removed it; the result survived a reload; the clip did not move during point drags.
- **Found during the check:** the first-point bug above, and the silent zone was too thin (1 px above the bottom gave 4%), now 5%.
- **Not built / limits:** no selecting several points at once; no snapping of points to the playhead or markers.

## Volume points drawn on the timeline (v1.55.0)
- **What it does:** a clip with volume points now shows them on the timeline as a yellow line with a dot at each point, over the waveform. The line follows the same maths as the export (straight between points, held flat before the first and after the last). Height is on a decibel scale: silence and anything below -30 dB at the bottom, normal level (0 dB) about 70% up, +12 dB (the maximum) at the top. The drawing ignores the mouse, so dragging and trimming the clip work as before.
- **Verified:** 1 new editor test (dB scale end points and order, no drawing without points, points sorted and held to both ends, a point past the end pulled in): 102 editor tests, tsc/build clean; no API change. In the browser (spoken-audio clip): with points at 0 s, 2 s (set to silent) and 6 s, the line dipped to the bottom at 2 s and came back by 6 s; dragging the clip still moved it 60 px and Undo put it back; after a reload the dots sat within 1 px of 0 s, 2 s and 6 s on the ruler.
- **Found and fixed during the check:** the first version drew the line 48 px too short, because an SVG does not stretch between left and right edges like a box does (it took its width from its proportions). It now has an explicit full width.
- **Not built / limits:** points cannot be added or dragged on the timeline itself (use the clip panel); the clip's overall Volume slider is not folded into the line.

## Chapters in MP3 exports (v1.54.0)
- **What it does:** markers now become chapters in **MP3** exports too (ID3v2.3 chapter frames, the kind podcast apps read), not only in MP4. The **Chapters** checkbox shows for MP4 and MP3 (its tooltip says which) and stays hidden for WAV, which has no chapter list. Range exports shift MP3 chapters the same way as MP4. MP3 files are now written with ID3v2.3 tags for wider player support.
- **Verified:** a quick FFmpeg experiment first (MP3 kept both chapters and their titles, WAV kept none). 2 new API tests: renderer-level (MP3 chapters with titles and times, switched off, range-shifted; WAV none) and through the export API (MP3 on by default, off when asked, WAV none). 202 API tests, 101 editor tests, tsc/build clean. In the browser: two markers added at 3 s and 7 s; the checkbox was hidden for WAV, shown and ticked for MP3; the MP3 exported from the editor read back with ffprobe as Start 0-3 s, Chapter 2 3-7 s, Chapter 3 7-14 s.
- **Found and fixed in the tests:** the export tests share one account, and three more exports pushed it past the monthly export limit (402). The MP3/WAV export checks now use their own account rather than raising a plan limit that other test files share.
- **Not built / limits:** not tried in real podcast apps; no cover art or other ID3 tags.

## Clearer empty media lists (v1.53.0)
- **Bug fixed:** with one file in the library and a remembered kind filter that excludes it (for example Audio with only a video), the list was empty *and* the search and filter controls were hidden (they only showed with two or more files), leaving no way back short of clearing browser storage. The controls now also show whenever a search or filter is active, in both the editor and the dashboard.
- **Empty list explains itself:** instead of "No media matches.", it says what hides the files, for example "No audio files.", "No images.", "No exports yet." or "No audio matches "intro"", followed by **Show all media (n)**, which clears the search, resets the filter to all and remembers that.
- **Viewers:** the editor's **#** (edit tags) button now shows only for owners, admins and editors (the server already refused viewers' changes).
- **Verified:** 1 new editor test (messages for each filter with and without a search, blank search): 101 editor tests, tsc/build clean; no API change. In the browser with one video file: with Audio saved as the filter, the editor showed the filter menu and "No audio files. Show all media (1)"; with a search, "No audio matches "intro""; the button brought the video back and saved the filter as all; the dashboard with Images saved showed "No images. Show all media (1)" and the button brought the video back. The owner saw the **#** button. The viewer case was not tried in the browser (it needs a second account invited as a viewer).

## Tag management and tagging from the editor (v1.52.0)
- **Rename or remove a tag everywhere:** on the dashboard, **Manage** next to the tags row lists each tag with how many files use it. **Rename** changes it on every file; renaming to a tag that already exists merges the two (no duplicates, order kept). **Remove** takes it off every file after a confirmation that says how many files are affected; the files themselves stay.
- **Tag from the editor:** each file in the editor's media list has a **#** button that opens the same tag box as the dashboard. Typing in it does not trigger editor shortcuts. The form is now one shared component (`components/TagEditor.tsx`).
- **API:** `POST /workspaces/{ws}/assets/tags/rename` with `{"old": "...", "new": "..."}` (empty `new` removes) returns `{"files": n, "tag": ...}`; editor role; the new name goes through the same checks as other tags; recorded in the audit log.
- **Verified:** 1 new API test (rename with merge and order, remove, unknown tag, bad and empty names refused, a stranger cannot change anything): 200 API tests, 100 editor tests, tsc/build clean. In the browser: tagged the video "b-roll, City" and the thumbnail "broll, poster" from the editor (the video's clips were unchanged while typing); on the dashboard, renaming "broll" to "B-Roll" reported "Renamed on 1 file." and the tags row went to "b-roll 2, city 1, poster 1"; removing "city" asked "Remove the tag "city" from 1 file? The files themselves stay.", reported "Removed from 1 file." and both files remained.
- **Not built / limits:** no folders; no undo for a tag rename or removal.

## Caption status in the media lists (v1.51.0)
- **What it does:** each file in the media lists (dashboard and editor) shows a small badge for its captions: **CC queued**, **CC 43%** while transcribing, **CC** when ready (hover: "12 captions ready"), **CC failed** in red. Both lists refresh every 3 s while any file's captions are being made, so auto-captions after an upload can be followed without reloading. Starting or redoing captions from the editor's captions panel updates the list too.
- **Also fixed:** the captions panel no longer asks for a transcript the media list says does not exist, so selecting a clip without captions no longer logs a 404 in the browser console.
- **API:** asset lists include `captions: {status, progress, count}` or `null` (one extra query per list, no per-file requests).
- **Verified:** 1 new API test (none, then queued/running, then ready with the right count, back to none after deleting; never across workspaces) and 1 new editor test (badge text, clamped percent, colours, plural titles, unknown states, pending check): 199 API tests, 100 editor tests, tsc/build clean. In the browser (spoken-audio project, local Whisper): selecting the clip made no transcript request (none existed); after Transcribe and a reload the editor list showed "CC" with "4 captions ready"; Redo showed "CC 0%" and then "CC" again; the dashboard showed the same badge on speech.wav.
- **Not built / limits:** no per-file opt-out of auto-captions; the dashboard only refreshes while something it already knows about is running (a new auto-caption job started from another tab appears on the next reload).

## Disk sweep and cache size cap (v1.50.0)
- **What it does:** the daily purge now also removes files that no database record points at any more, for example a render left behind by a crash, a cached thumbnail for media that is gone, or an upload file whose record vanished. It also keeps the rebuildable cache (thumbnails, waveforms) under `DY_CACHE_LIMIT_MB` (default 1024), removing the oldest first; they are rebuilt the next time they are needed. Files still in use are never touched: media files, unfinished chunked uploads, cache files for existing media, and the files of queued or running exports. Anything younger than `DY_SWEEP_MIN_AGE_MINUTES` (60) is skipped, so a file written just before its record is saved is safe. Proxies are not trimmed (rebuilding them is slow).
- **By hand:** `python -m app.sweep` lists what would go; `python -m app.sweep --apply` deletes it. The purge result now reports `swept_files` and `swept_bytes`.
- **Verified:** 3 new API tests on private folders: orphans go and in-use files stay (including a fresh orphan, an unfinished upload, a running job's output and work folder, a proxy, and the exports folder); a dry run deletes nothing and lists exactly the orphans; a second run finds nothing; the cap removes the oldest waveform first, never the proxy, and a trimmed thumbnail is rebuilt on request; the purge runs the sweep. 198 API tests pass. On the real dev data the dry run found nothing; a planted 3-hour-old orphan was listed, kept on the dry run, removed with `--apply`, and the 27 media and 34 cache files were untouched.
- **Docs:** stale known-issue lines (no Alembic, no refresh tokens or rate limiting, no 2FA, account deletion or email change) were corrected; all of those exist and are tested.
- **Not built / limits:** the recordings and models folders are not swept; the cap uses file time, not last use; there is no admin page showing disk use.

## Media tags (v1.49.0)
- **What it does:** each file in the media library can carry up to 20 tags (for example "b-roll", "intro shot", "logo"). On the dashboard, **Tags** next to a file opens a comma-separated box; the tags show as chips under the file and in a **Tags** row above the list with how many files use each. Clicking a chip shows only the files with that tag (it puts `#tag` in the search box; click again to clear). In both media lists the search now also looks in tags, and a word starting with `#` must match a whole tag. The editor sidebar shows the chips too and clicking one filters the list.
- **API:** `PUT /workspaces/{ws}/assets/{id}/tags` with `{"tags": [...]}` replaces the list (editor role). Tags are trimmed, lower-cased and de-duplicated; each is up to 32 letters, digits, spaces, `-` or `_`; anything else is refused with a clear message. Asset lists now include `tags`. Migration **0011** adds the column (existing files start with none).
- **Also fixed:** images in the editor's media list no longer show a meaningless "0.0s" length.
- **Verified:** 3 new API tests (normalising and rejecting tags; save, list, replace, clear, refuse a non-list; other workspaces and unknown files get 404/403) and 1 new editor test (tag search, `#tag`, counts, typed input): 195 API tests, 99 editor tests, tsc/build clean. In the browser: typing " B-Roll, Intro   Shot,, b-roll " saved as "b-roll, intro shot"; the tag row read "intro shot 2, b-roll 1, poster 1"; "bad;tag" showed the server's message; the b-roll chip left only the video; "intro" found both files; `#poster` found only the thumbnail; in the editor the chips showed and the poster chip filtered to the thumbnail.
- **Not built / limits:** no folders; tags can only be edited on the dashboard (the editor shows and filters by them); no rename-a-tag-everywhere.

## Group ducking (v1.48.0)
- **What it does:** with several clips selected, the group panel now has **Duck under voice**, which turns ducking on or off for every selected clip on an audio track at once (video clips and titles are left alone; the label says how many audio clips it affects). It is ticked only when all of them already duck. One Undo reverses it.
- **Verified:** 1 new editor test (only audio-track clips change, the video clip is untouched, unknown ids are ignored): 98 editor tests, tsc/build clean; no API change. In the browser (spoken-audio project, clip duplicated to make two): Ctrl+A showed "Duck under voice (2 audio clips, on export)" unticked; ticking it set both, each clip's own "Lower under speech" box then read ticked, and Undo cleared it.
- **Not built / limits:** volume points (keyframed volume) are still per clip; ducking depth and sensitivity are fixed.

## Follow switch, remembered export/follow choices, media sorting (v1.47.0)
- **Follow switch:** a **Follow: on/off** button next to Snap turns off the timeline's page-turn scrolling during playback (useful when you want to keep looking at one part while it plays).
- **Remembered choices:** the Follow switch, the per-export **Chapters** checkbox and the editor's media kind filter are now remembered in this browser with the other editor preferences.
- **Media sorting:** both media lists (editor sidebar and dashboard) have a **Sort media** menu: Newest first, Oldest first, Name A-Z (numbers read as numbers), Largest first, Longest first (images count as 0 s). Ties keep the upload order. The choice is remembered.
- **Verified:** 2 new editor tests (sort orders including stable ties; follow/chapters/media-sort preferences validated and round-tripped, allowed sort keys checked against the real labels): 97 editor tests, tsc/build clean; no API change. In the browser at maximum zoom with Follow off, 6.5 s of playback left the timeline at scroll 0 (it used to turn the page at about 4.5 s); with a thumbnail added, Newest first listed the thumbnail first and Longest first the 4 s video first; after a reload Follow was still off, Chapters still unticked and the sort still Longest first.
- **Not built / limits:** preferences are per browser, not per account.

## Per-export chapters switch (v1.46.0)
- **What it does:** when a project has markers and the export format is MP4, a **Chapters** checkbox appears next to the Export button (ticked by default). Untick it to export a file without a chapter list; the markers stay in the project. Hidden for MP3/WAV and for projects without markers.
- **API:** `POST /projects/{id}/render` accepts `chapters` (boolean, default true); the job keeps it and the renderer skips the chapter list when false.
- **Verified:** 1 new renderer test (the same markers give 2 chapters with the switch on and none with it off) and 1 new end-to-end API test (real render jobs: chapters by default, none with `chapters: false`, a range export keeps only the marker inside it, a non-boolean value is rejected): 192 API tests, 95 editor tests, tsc/build clean. In the browser: no checkbox without markers; after adding one it appeared ticked, disappeared for MP3, came back for MP4; unticked, the editor's MP4 export read back with ffprobe as 0 chapters in a 14 s file.
- **Not built / limits:** the choice is per editor visit (not remembered); MP4 only.

## Marker colours (v1.45.0)
- **What it does:** each marker has a colour (yellow, red, green, blue or purple), chosen from a menu next to its label in the marker list. The ruler flag and its label use that colour, so different kinds of notes (fix, keep, b-roll...) are easy to tell apart. New markers are yellow; relabelling or removing other markers keeps the colour.
- **API:** `Marker` gained `color` (`#rrggbb`, default yellow); anything else is rejected with 422. Projects saved before this simply show yellow.
- **Verified:** 1 new editor test (default, set, validation, bad stored value falls back, relabel and remove keep colours) and 1 new API test (colours saved as sent, the model defaults to yellow, `red`, `#12345`, `#gggggg` and `javascript:alert(1)` rejected): 190 API tests, 95 editor tests, tsc/build clean. In the browser: a new flag was yellow, choosing Red turned it red, and after Ctrl+S and a reload it was still red and the menu showed Red.
- **Not built / limits:** five fixed colours in the menu (the server accepts any `#rrggbb`); the colour is editor-only (chapters in the export ignore it).

## Markers become MP4 chapters, and clips snap to markers (v1.44.0)
- **Chapters:** when a project has markers, its **MP4 export now carries them as chapters** (players with chapter menus, and YouTube, read them). Each marker starts a chapter that runs to the next marker (the last to the end); the marker's label is the title (unlabelled ones are called "Chapter N"). If the first marker is not at 0:00 a chapter named "Start" is added so the list begins at 0:00. A **range export** keeps only the markers inside the range, shifted to the range start. Audio-only exports (MP3/WAV) and projects without markers are unchanged. Label text is escaped so characters like `=`, `;`, `#` or a line break cannot break the file.
- **Snapping:** clips (move, trim) now also **snap to markers**, with the same yellow guide and the N switch.
- **Verified:** 7 new API tests (chapter times and titles, opening chapter, near-duplicate markers merged, no markers or markers outside the part means no chapters, range shift, special characters; plus two real renders read back with `ffprobe`: a full export gave Start 0-2, Intro 2-4, Main point 4-6, and a project without markers gave none, a 3-6 s range gave Start 0 and "late" at 1 s) and 1 new editor test (snap to marker): 189 API tests, 94 editor tests, tsc/build clean. In the browser: two markers (3 s and 7 s), a dragged clip snapped to exactly 7.00 s with the guide, and the MP4 exported from the editor read back with ffprobe as Start 0-3, Chapter 2 3-7, Chapter 3 7-14 in a 14 s file.
- **Not built / limits:** MP4 only (no chapter data in MP3/WAV); chapters cannot be turned off per export; tested with FFmpeg 9.1 on Windows (the chapter input is a small text file in the job's work folder).

## Timeline markers (v1.43.0)
- **What it does:** **M** (or the **Marker** button) drops a marker at the playhead, or removes the one already there. Markers show as yellow flags on the ruler (click one to jump to it; hover shows time and label), and **,** / **.** jump to the previous / next marker. With nothing selected, the side panel lists the markers with a label box (up to 60 characters), a jump button and a remove button. Markers are saved with the project, are part of undo/redo, and exports ignore them. Up to 200 per project.
- **API:** the timeline document gained `markers: [{t, label}]` (t 0-3600 s, label up to 60 characters, at most 200); existing projects are unchanged (empty list).
- **Verified:** 1 new editor test (toggle near an existing marker removes it, time order, label length cap, bad index changes nothing, remove, next/previous jump skipping the current one, none to jump to, 200 cap, clamping, survives loading) and 1 new API test (markers saved and returned as sent; negative or too-large times, over-long labels, more than 200 and a missing time are rejected; a marker without a label is fine): 182 API tests, 93 editor tests, tsc/build clean. In the browser: M twice put flags at 0:01 and 0:02, a label typed into the list showed on the flag and in its tooltip, `.` and `,` jumped between them with a "No later marker" message at the end, Ctrl+S and a reload brought both back with the label, and add / undo / redo / toggle behaved correctly.
- **Not built / limits:** markers are not drawn on the preview or exported as chapters; no colours; no marker-snapping while dragging clips; the list only shows when no clip is selected.

## Keyboard shortcuts list and Empty trash (v1.42.0)
- **Shortcuts list:** press **?** in the editor (or click **Keys** in the toolbar) to see every keyboard shortcut in five groups (playback, range, editing, selection, clipboard and history); Esc, the Close button or clicking outside closes it. The long shortcut sentence in the empty side panel is replaced by a pointer to it. The list lives in `lib/shortcuts.ts`.
- **Empty trash:** the dashboard's Trash section shows **Empty trash** (when two or more projects are in it); it asks first, then removes them all for good. API: `DELETE /projects/trash` (admin role, returns `{"deleted": n}`, only this workspace's trash).
- **Verified:** 1 new editor test (every shortcut has keys and a description, none listed twice, `?` and Space documented) and 1 new API test (only trashed projects of this workspace are removed, other accounts refused, other workspace's trash untouched, emptying an empty trash is fine): 181 API tests, 92 editor tests, tsc/build clean. In the browser: the Keys button opened the list with all groups, Escape closed it, and a `?` key event toggled it on and off (the test tool's own "shift+slash" key press does not produce a "?" character, so that one was checked by dispatching the key event); on the dashboard, three trashed projects showed "Empty trash", a confirm, then an empty trash.
- **Not built / limits:** the list is a fixed description (if a shortcut changes in the editor, `lib/shortcuts.ts` must be edited too; no test ties them together); no way to rebind keys.

## Project trash (v1.41.0)
- **What it does:** **Delete** on the dashboard now moves a project to the **Trash** instead of erasing it. A Trash section lists deleted projects with the days left (30), **Restore** (brings it back with its timeline intact) and **Delete for good** (asks first, cannot be undone). Trashed projects disappear from the project list, cannot be opened, edited, copied, exported or thumbnailed, and are removed automatically by the daily purge after 30 days (`DY_RETENTION_TRASH_DAYS`). Media in the library is never affected. The privacy notice now says so. Deleting your whole account still erases everything at once.
- **API:** `DELETE /projects/{id}` is now a soft delete (still 204, admin role); new `GET /projects/trash` (editor role), `POST /projects/{id}/restore` and `DELETE /projects/{id}/permanent` (admin; only for projects already in the trash, otherwise 404). Migration **0010** adds `projects.deleted_at`.
- **Verified:** 5 new API tests (trash and restore keeping the timeline, trashed projects 404 on open/edit/duplicate/export/thumbnail, permanent delete only from the trash, other accounts and workspaces cannot see or restore, the purge removes only projects trashed over 30 days, the days-left countdown) plus the migration test updated to 0010: 180 API tests, tsc/build clean, 91 editor tests. In the browser: Delete asked to move to the trash, the project showed in Trash with "30 days left", Restore brought it back, and trash then Delete for good (with its confirm) removed it.
- **Not built / limits:** viewers cannot see the trash; no bulk empty-trash button; no email reminder before the 30 days end; the trash only covers projects (deleted media and studios are still immediate).

## Remembered dashboard sort and media filter (v1.40.0)
- **What it does:** the dashboard's **project sort** and **media kind filter** are now remembered in this browser (with the editor's snap, zoom and caption style, under the same local key). Unknown or corrupt saved values fall back to the defaults field by field, and saving one setting never resets another.
- **Verified:** 1 new editor test (dashboard choices validated; the allowed lists are checked against the real sort and filter keys so they cannot drift apart) plus the updated round-trip test: 91 editor tests, tsc/build clean; no API change. In the browser: choosing Name Z-A saved it, and after a full reload the menu still showed Name Z-A, the order matched, and the other saved settings were unchanged.
- **Not built / limits:** the search text is deliberately not remembered; settings are per browser, not per account.

## Media search and filter (v1.39.0)
- **What it does:** the media list in the editor sidebar and on the dashboard now has a **Search media** box and a **kind filter** (All media, Video, Audio, Images, Exports) once there are two or more files. Search is case-insensitive on the file name and every word typed must match; "Exports" shows the files this app's own exports produced. An empty result says "No media matches."
- **Verified:** 4 new editor tests in `lib/media.test.ts` (no filter returns everything as a new array, case-insensitive multi-word search, kind and export filters combined with search, key validation): 90 editor tests, tsc/build clean; no API change. In the browser: in the editor sidebar the controls appeared at two files, "thirds" found the video, the Images filter showed only the thumbnail, Audio showed "No media matches."; on the dashboard "thumb" found the image, Video showed only the video and Exports showed no match (nothing had been exported).
- **Not built / limits:** file names only (not transcripts or contents); no sort order or folders for media; the filter is not remembered between visits.

## Project search and sorting (v1.38.0)
- **What it does:** the dashboard now has a **Search projects** box and a **Sort** menu (Recently edited, Least recently edited, Name A-Z, Name Z-A) once a workspace has two or more projects. Search is case-insensitive and every word typed must be in the name; names sort with numbers read as numbers ("Vlog 2" before "Vlog 10"). A search with no match says so.
- **Verified:** 4 new editor tests in `lib/projects.test.ts` (server order kept / reversed, case-insensitive natural name sorts, multi-word search combined with sorting, no mutation of the caller's list, sort-key validation): 86 editor tests, tsc/build clean; no API change. In the browser (five projects): "vlog" showed the two Vlog projects, Name A-Z put "Summer Vlog 2" before "Summer Vlog 10", a nonsense search showed "No project matches", and Least recently edited reversed the order.
- **Not built / limits:** search covers project names only (not contents or media); no folders; the choice is not remembered between visits.

## Timeline follows the playhead (v1.37.0)
- **What it does:** when you zoom in, the timeline used to let the playhead run off the screen during playback. Now, whenever the playhead moves (Play, shuttle J/K/L, step keys, Home/End) and leaves the visible part of the timeline, the view "turns the page" so the playhead lands about 15% in from the left of the clip area. If you scroll away yourself while paused, nothing fights you (the view only moves when the time changes). It never scrolls past 0 or the end of the content.
- **Verified:** 1 new editor test (`followScroll`: no scroll while visible, page-turn on leaving right or left, right-edge margin, clamped at 0 and at the end, nothing to do when the content fits): 82 editor tests, tsc/build clean; no API change. In the browser at the maximum zoom (240 px/s, a 7279 px wide timeline in a 1075 px view): playing from 0 kept the playhead visible in all 14 samples over 7 s; the view stayed at 0 until the playhead reached the right edge at about 4.5 s, then jumped to 843.
- **Not built / limits:** no "Follow" on/off switch yet; a page-turn is a jump, not a smooth scroll; while the playhead is dragged on the ruler the view does not scroll beyond the visible area.

## Remembered editor preferences (v1.36.0)
- **What it does:** the editor now remembers, in this browser only, the **Snap on/off** switch, the **timeline zoom** and the **caption style** you last picked, so they are the same next visit. Nothing is sent to the server and nothing sensitive is stored (three small values under one local key). Corrupt, out-of-range or unknown saved values are repaired field by field; if the browser blocks storage the settings simply are not remembered.
- **Verified:** 3 new editor tests in `lib/prefs.test.ts` (defaults for missing/corrupt data, per-field repair and clamping, round trip stores only the three fields): 81 editor tests, tsc/build clean; no API change. In the browser: Snap switched off and zoom set to 150, saved value updated, and after a full reload the editor came back with "Snap: off" and zoom 150. (A first draft let the default values overwrite the saved ones on load; fixed before this check by only saving after the saved values were applied.)
- **Not built / limits:** the caption-style memory is covered by the helper tests but was not exercised in the browser (it needs a transcribed clip); preferences are per browser, not per account or device.

## Snap guide, snap switch and group-aware snapping (v1.35.0)
- **What it does:** snapping to the playhead, other clips' edges and 0:00 already existed; now a **yellow guide line** shows what the dragged edge snapped to, a **Snap: on/off** button (or the **N** key) turns snapping off for fine placement, and moving a group no longer snaps to the group's own members' old edges (before, a multi-clip drag could stick to its own clips).
- **Verified:** 1 new editor test (`snapPoint` reports the snapped-to point or none, a clip's own and a whole group's edges are ignored, a negative tolerance means off, `snap` unchanged): 78 editor tests, tsc/build clean; no API change. In the browser (scripted mouse events): dragging the third clip to about 9.03 s with snapping on showed the guide and landed on exactly 9.00 s (the previous clip's end); with snapping off there was no guide and it stayed at 9.02 s.
- **Not built / limits:** the snap distance is fixed at 8 px; the guide is not drawn for ripple or split; the switch is per editor page load (not saved).

## Box (rubber-band) selection (v1.34.0)
- **What it does:** **Shift+drag** on an empty part of a track draws a box and selects every clip it touches, across several tracks; the selection updates as you drag, in any direction. **Ctrl+Shift+drag** adds to the current selection. Locked tracks are skipped. A plain click or drag on empty space still moves the playhead as before. The group panel then works on the boxed clips.
- **Verified:** 1 new editor test (overlap rule, any drag direction, edge-touching is not overlap, locked and unlisted tracks skipped, ordered by start): 77 editor tests, tsc/build clean; no API change. In the browser (scripted mouse events with Shift held): a box over the first two of three clips selected exactly those two, a box reaching only the middle clip selected only it, and a plain click moved the playhead and cleared the selection.
- **Not built / limits:** the drag does not auto-scroll the timeline; starting a box on top of a clip still drags that clip (start from empty lane space); not tried with a real touch screen.

## Group fades and Enhance audio (v1.33.0)
- **What it does:** the group panel (several clips selected) now also has **Fade in**, **Fade out** and **Enhance audio**, applied to every selected media clip at once. A fade longer than a clip allows is shortened for that clip (a 2 s fade on a 1 s clip cannot overrun it). Each change is one Undo step.
- **Verified:** 1 new editor test (fades reach every media clip and are clamped per clip, enhance reaches every media clip): 76 editor tests, tsc/build clean; no API change. In the browser: Ctrl+A, then fade in 1.5 s, fade out 1 s and Enhance on in the group panel set all three clips; three Ctrl+Z reverted them.
- **Not built / limits:** the panel shows the main clip's values; ducking and volume points are still per clip. Dragging a slider records several Undo steps (one per step of the slider).

## Text outline and shadow (v1.32.0)
- **What it does:** titles and captions can have an **outline** (0-12, with its own colour) and a **drop shadow** (0-12), set in the title panel. Two new caption presets use them: **Outlined** (white, black outline, no box) and **Pop** (yellow, outline and shadow). "Apply this look to all titles on the track" copies outline, outline colour and shadow too. The editor preview draws them (a ring of shadows for the outline) and the export draws them with the real text engine, so Thumbnail and exports match.
- **API:** `TextSpec` gained `outline` (0-12 px on a 1080-high canvas), `outline_color` (#rrggbb) and `shadow` (0-12 px); all default to off, so existing projects are unchanged. Values are validated (they go into the filter graph).
- **Verified:** 3 new API tests with pixel checks on real renders (a red outline appears only when asked and the white letters stay; a thicker outline covers clearly more; a shadow adds dark pixels over a grey picture; limits and defaults), 1 new editor test (preview CSS ring/shadow, presets within limits, new captions use a preset, restyle copies the outline and shadow): 175 API tests, 75 editor tests, tsc/build clean. In the browser: a new title given an 8 px red outline and 6 px shadow showed correctly in the preview, and the Thumbnail (a real export frame) showed the same red-outlined title.
- **Not built / limits:** no blur on the shadow, no shadow colour or direction, no outline on the thumbnail's own title line (fixed style); the preview outline is an approximation of the exporter's.

## Group settings (v1.31.0)
- **What it does:** with several clips selected, the side panel now has **Volume**, **Mute**, **Speed** and **Picture fit** that apply to every selected media clip at once (titles are skipped), plus **Copy main clip's effects to the group**, which gives the other selected video clips the same brightness, contrast, fit, crop and green-screen settings as the first one. Each change is one Undo step. A speed change that would overlap on an audio track is skipped for that clip only.
- **Verified:** 1 new editor test (volume/mute reach every media clip and skip titles, speed halves each duration, effects reach video clips only, effects copy from the main clip, unknown source changes nothing): 74 editor tests, tsc/build clean; no API change. In the browser: Ctrl+A, then speed 2x, Fill frame, volume 50% and Mute in the group panel changed all three clips (each shrank to 2 s, all marked FX, mute on).
- **Not built / limits:** the panel shows the main clip's current values (not an average); no group brightness/contrast sliders (use Copy effects after setting one clip); fades, enhance and ducking are not in the group panel yet.

## Group split and split-all-tracks (v1.30.0)
- **What it does:** with several clips selected, **S** splits every selected clip that spans the playhead; **Shift+S** splits every clip on every unlocked track at the playhead (an all-tracks cut, handy for cutting picture, sound and titles together). Locked tracks are never touched, a playhead at a clip's edge splits nothing, and one Undo reverses the whole cut. A message says how many clips were split.
- **Verified:** 1 new editor test (only spanning clips split, a null selection means every track, edges and locked tracks left alone, no change returns the same timeline object): 73 editor tests, tsc/build clean; no API change. In the browser: Shift+S at 2 s cut the one clip spanning it (3 to 4 clips); Ctrl+A then S at 7 s cut only the clip spanning 7 s; two Ctrl+Z returned to 3 clips.
- **Not built / limits:** effects (speed, volume, fx) still apply to the main selected clip only, not the whole group.

## Group copy, paste and duplicate (v1.29.0)
- **What it does:** with several clips selected (Shift/Ctrl+click or Ctrl+A), **Ctrl+C / Ctrl+V** copies and pastes the whole group (the first clip lands at the playhead, the others keep their distances and their tracks) and **Duplicate** (toolbar or the group panel) puts a copy right after the group. The pasted copies become the selection, and one Undo removes them. If the paste cannot line up exactly (a destination track is locked, or an audio clip would land on another audio clip) nothing is pasted and the message says why.
- **Verified:** 2 new editor tests (spacing and tracks kept, audio offset kept, independent copy, refusal when audio would collide or the only track is locked, another unlocked track taking over, duplicate lands after the group's end): 72 editor tests, tsc/build clean; no API change. In the browser: Ctrl+A, Ctrl+C, End, Ctrl+V gave copies at 14, 19 and 24 s (5 s apart like the originals) and selected them; Duplicate put three more at 28, 33 and 38 s; two Ctrl+Z returned to the original three clips.
- **Not built / limits:** group split and effects still act on the main clip; the clipboard is per editor tab (not saved or shared between projects).

## Speed ramp: ease curve and finer steps (v1.28.0)
- **What it does:** next to **Ramp** there are two new choices: **Even change** or **Ease in and out** (starts and finishes gently, fastest change in the middle), and **10 steps** or **20 steps (smoother)**. Everything else is as in 1.24.0 (pieces are ordinary clips; one Undo reverses it).
- **Verified:** 1 new editor test (smooth speeds rise, start and end closer to the start and target speeds than the even ramp, are symmetric around the middle, 20 steps make 20 pieces using the same source): 70 editor tests, tsc/build clean; no API change. In the browser: 1x to 4x, smooth, 20 steps gave 20 pieces from 1.0055x to 3.9945x, the project went from 14.00 s to 11.99 s, and Ctrl+Z restored 14.00 s.
- **Not built / limits:** still stepped (20 pieces at most), not a truly continuous curve; the curve is a fixed smooth-step shape (no custom curve editor).

## Sound while shuttling forward (v1.27.0)
- **What it does:** L at 2x, 4x and 8x now plays the sound (sped up, pitch kept, by the browser) along with the picture, instead of moving the picture silently. Going backwards (J) stays silent: browsers cannot play audio in reverse.
- **Bug found and fixed:** pressing L (or Play) with the playhead exactly at 0:00 could stop immediately, because my "stop at the start" check also fired on the zero time step of the first frame; it now only applies when going backwards. This came from the shuttle code of 1.23.0.
- **Verified:** tsc, build and 69 editor tests; no API change. In the browser on a spoken-audio project: L from 0:00 now starts playing; at 1x the audio moved 1.0 s per second, at 2x it moved 2.02 s per second, unmuted and playing; J left the audio paused; K stopped it. No automated test covers the playback loop (it is timing-based, checked in the real page).
- **Not built / limits:** 8x is capped by what the browser allows (about 16x including clip speed); reverse has no sound.

## Saved In/Out marks (v1.26.0)
- **What it does:** the In/Out range you mark with I and O is now saved with the project (autosave and Save, like any edit) and comes back after a reload or on another device; X clears it and that is saved too. Duplicating a project copies its marks. Marks never affect what exports or renders, and moving them does not add Undo steps.
- **How:** two optional numbers, `mark_in` and `mark_out`, in the project document (0 to 3600 s; out-of-range is refused with 422). The editor keeps the marks separately from the undo history, so Undo never drags them back to an old value.
- **Verified:** 2 new API tests (marks round-trip through save/load, are copied by Duplicate, clear to null, a negative mark is refused; marks do not change the timeline's content or length), 1 editor test (reading saved marks ignores invalid values): 172 API tests, 69 editor tests, tsc/build clean. In the browser: marks 2 s to 7 s autosaved, a full reload showed the same range and overlay; X, autosave and reload showed none.
- **Not built / limits:** one range per project (no named markers or chapters); the marks are not part of Undo/Redo.

## Blurred background in the preview (v1.25.0)
- **What it does:** a clip set to *Whole picture over a blurred copy* now shows that look in the editor preview (a second, silent copy of the video or image sits behind, enlarged and blurred), so the preview matches the export instead of showing plain black bars. The backdrop follows the same playback position as the main picture and never adds sound.
- **Verified:** tsc and build clean, 68 editor tests; no API change. In the browser on a 9:16 project the bars filled with the enlarged blurred copy (green from the middle of the footage) around the sharp red-green-blue picture.
- **Not built / limits:** the preview blur strength is an approximation of the export's; the backdrop doubles the video decoding while previewing such a clip; no automated test covers the look (checked by eye in the browser).

## Speed ramp (v1.24.0)
- **What it does:** the clip panel has **Ramp to [speed] / Ramp**: it eases the clip's speed from its current speed to the chosen one. The clip is cut into 10 pieces that use equal amounts of the source, each a little faster (or slower) than the last; the pieces keep their own trims, fades and volume points, and later clips on the same track move to follow the new length. One Undo reverses the whole ramp. Not offered for images, reversed or frozen clips.
- **Why pieces:** every piece is an ordinary clip, so preview, trimming, captions, rendering and the audio joins all keep working unchanged. Joins inside a ramp are not de-clicked, because the source carries straight on (the de-click rule now looks at source continuity, not just equal speed).
- **Verified:** 2 new editor tests (rising speeds 1.05x to 1.95x, source positions continuous, pieces butt together, each uses 1 s of source, the clip shortens and the next clip moves up by exactly the time saved; ramping down, clamping to 4x, refusals for same speed, reversed, frozen, locked and unknown clips, no overlap on an audio track, volume points stay inside their piece) and 1 API test (speed-only join is not a cut). In the browser: Ramp 1x to 2x on a 4 s clip gave 10 clips from 1.05x to 1.95x, the timeline went from 14.00 s to 12.77 s, the export came out 12.8 s, and one Ctrl+Z restored the 3 original clips and 14.00 s. 170 API tests, 68 editor tests, tsc/build clean.
- **Not built / limits:** the ramp is stepped (10 steps), not a continuous curve; only a straight start-to-end ease (no custom curve editor); changing the speed afterwards applies to one piece, so redo the ramp from the original (Undo first); the ramp is linear in source order, not in time; only later clips on the same track follow (other tracks do not move).

## In/Out marks, range export and J/K/L shuttle (v1.23.0)
- **What it does:** **I** and **O** mark the start and end of a range at the playhead (**X** clears); the range shows on the timeline and in a bar under the preview with: **Play range** (plays it once, or loops it with the Loop box), **Export range** (renders only that part, MP4/MP3/WAV, from the Export format setting) and **Cut range** (deletes that part from every unlocked track and closes the gap; one Undo brings it back). **J / K / L** shuttle the playhead: L plays forward and each extra press doubles the speed up to 8x, J goes backwards the same way, K stops.
- **How the range export works:** the whole timeline is composed exactly as for a normal export and the output is cut to the range inside the filter graph, so reverse clips, animation and music ducking inside the range come out exactly as in a full export (the cost: it renders from the start and discards the part before the range). The API takes optional `start` and `end` on the render request; one without the other, an empty range, or a range past the end is refused (422); an end past the timeline is clamped.
- **Real bug found and fixed on the way:** every audio clip had an `atempo=1.0` filter, which on this FFmpeg 9.1 cut a clip that starts later in the timeline short (a 6 s timeline with sound only from 2 s came out with 2 s of sound in audio-only export). Normal-speed clips no longer get the filter; a regression test covers MP4 and WAV.
- **Verified:** 4 new API tests (range keeps the chosen part, checked by pixels; sound-only range, silent part and tone part, and the full export unchanged; clamping and refusals; the late-starting-clip regression), 3 new editor tests (markRange, cutRange incl. 2x speed and locked tracks, shuttle). In the browser: marks set from the ruler with I and O, overlay and label shown; Export range gave a 6.0 s file from the 14 s timeline; 4x shuttle moved the playhead about 3 s in a second and J moved it back at -1x; Cut range left clips at 0, 2.0 and 3.97 s (total 7.97 s) and Ctrl+Z restored all three.
- **Not built / limits:** marks are not saved with the project (they reset when you reload); shuttle above 1x and backwards moves the picture but plays no sound; Cut range leaves locked tracks untouched (so they can drift out of step); the range export of a late range still renders the early part first.

## Multi-select (v1.22.0)
- **What it does:** Shift/Ctrl+click adds or removes clips from a selection, Ctrl+A selects every clip on unlocked tracks, Esc clears. Dragging any selected clip moves the whole group by the same time (each clip stays on its own track); Delete removes them all (one undo step); clicking one clip without moving narrows the selection to it. The side panel shows the count and a Delete button.
- **Verified:** 3 new editor-logic tests (toggle, select-all skips locked tracks, group move shifts together and stops at 0, refuses locked tracks and audio collisions, group delete respects locks); in the browser on a 3-clip project: Shift+click made a 2-clip group, dragging moved both by the same amount and left the third, Esc cleared, Ctrl+A selected 3, Delete removed all 3, Ctrl+Z restored them in place.
- **Not built / limits:** group split, copy/paste, duplicate and effects (these act on the main selected clip); box/rubber-band selection; group moves do not change tracks; no snapping against the group's other edges.

## Caption style presets (v1.20.0)
- **What it does:** Before adding captions you choose a look: Classic, Bold, Yellow, Top, Shorts (big, centred) or Minimal (no box). A title's panel also has **Apply this look to all N titles on the track**, which copies one title's size, colour, position and box to the whole track (the words are untouched), so a whole caption track can be restyled in one click after the fact.
- **Verified:** 4 new editor-logic tests (every preset is valid for the exporter's limits and Classic equals the old default; new captions use the chosen style; restyle copies only to the same track, leaves other tracks, non-titles and locked tracks alone; caption timing follows trim/speed/reverse), which also gave the previously empty caption test file real coverage: 60 editor tests, 163 API tests, tsc/build clean. In the browser: transcribed a spoken clip locally, chose Shorts, 4 captions arrived large and centred; changed one to yellow/top/no box and applied to the track: the first caption (never edited) took the new look.
- **Not built / limits:** presets are fixed (no custom fonts, outlines, shadows, word-by-word highlight); no preset is remembered between sessions; the style applies to captions as they are added, so existing tracks are restyled with the button rather than by picking a preset.

## Blurred-background fit (v1.19.0)
- **What it does:** Picture fit has a third choice, **Whole picture over a blurred copy**: the full picture stays visible and centred, and the bars a different-shaped canvas would leave are filled with a blurred, enlarged copy of the same footage (the usual look for landscape clips on a vertical or square canvas). Works for video and image clips, with fades and keyframe animation.
- **How:** `fit: "blur"` in the clip effects. The exporter splits the picture, blurs a small copy (fast) and enlarges it smoothly to fill the canvas, then overlays the sharp picture. When the clip already matches the canvas shape the blurred copy is completely hidden.
- **Verified:** 3 new API tests with pixel checks (bars filled with the blurred picture's colours where they were black without it; the sharp picture complete, red-green-blue, nothing cropped; matching shape unchanged; animation plus fade still renders), 1 editor-logic test: 163 API tests, 56 editor tests, tsc/build clean. In the browser on a 9:16 project: option chosen, Thumbnail created: vertical image, full picture in the middle, bars filled with the blurred copy.
- **Not built / limits:** the editor preview shows the plain fit (the blur appears in export and Thumbnail; the panel says so); fixed blur strength; the blurred copy is not adjustable (darken, zoom); not combined meaningfully with chroma key.

## Fill frame (v1.18.0)
- **What it does:** each video or image clip can now **fill the frame** instead of being letterboxed: Effects panel -> Picture fit -> "Fill frame (crop the overflow)", with **Focus left-right / top-bottom** sliders choosing which part of the picture stays. The toolbar's **Fill all / Fit all** button does it for every unlocked video clip at once (the usual step after switching to a 9:16 or 1:1 canvas for shorts). The editor preview shows the crop live (and matches the export).
- **How:** `fit` (`contain` default or `cover`), `focus_x`, `focus_y` on the clip effects. Cover scales the picture until both sides are covered, then crops the chosen part. It happens after rotate/flip/crop/colour/key, so those combine as expected. Old projects are unaffected.
- **Bug fixed (found by this feature's browser check):** thumbnails always came out as 16:9, even for vertical or square projects. They now default to the project's own shape, scaled so the short side is at most 720 px (1080x1920 gives 720x1280, 1080x1350 gives 720x900); a size can still be forced with `preset`.
- **Verified:** 5 new API tests with pixel checks (contain has black bars and cover reaches the edges on a vertical canvas; focus-left shows the red third and focus-right the blue; square canvas; same-shape source is not cropped; flip is applied before the crop; validation), 1 thumbnail-shape test (four shapes), 1 editor-logic test: 160 API tests, 55 editor tests, tsc/build clean. In the browser: a 16:9 clip on a 9:16 canvas had huge bars; Fill all filled the stage with the green middle third; focus slid to the far left showed red; the thumbnail then matched (vertical, red).
- **Not built / limits:** the focus is a fixed point per clip (it does not follow a face or animate; use clip keyframes or split clips for a moving subject); no automatic subject detection; no blurred-background fill (the other common vertical style); zoom beyond fill is via the existing scale keyframes.

## Editor keyboard workflow (v1.17.0)
- **New keys** (listed in the clip panel's hint): **Ctrl+C / Ctrl+V** copy a selected clip and paste a separate copy at the playhead (same track if possible, else the first unlocked track of that kind; audio tracks push the copy after anything it would overlap; the pasted clip is selected); **Left / Right** step one frame (30 steps at 30 fps is exactly 1 s, no drift), **Shift+Left/Right** step 1 s; **Home / End** jump to the start / end; **[ and ]** trim the selected clip's start / end to the playhead (or the clip under it), and do nothing if the playhead is outside the clip, so they can never stretch a clip by accident. All can be undone. Keys are ignored while typing in a text box or using a slider.
- **Bug fixed:** trimming a clip's end (drag or `]`) squashed its volume envelope to the new end (a 1-to-0 fade trimmed to half length ended in silence instead of 50%). It now slices the envelope like split and trim-start do. Found while reading code for this feature; the volume-points feature (v1.14.0) shipped with it.
- **Layout:** the editor toolbar wraps as a whole instead of squeezing buttons onto two lines each in a narrow window.
- **Verified:** 4 new editor-logic tests (envelope after end-trim, copy/paste incl. independence of the copy, audio no-overlap, locked or wrong-kind tracks, frame stepping and clamping, trim-to-playhead edge cases): 54 editor tests, 154 API tests, tsc/build clean. In the browser with real key presses: copy then End then paste gave a 12 s timeline with the copy selected; Home then 3x Right showed 0:00.10, Shift+Right 0:01.10, 3x Left 0:01.00; `]` outside the clip did nothing, inside trimmed to 1.00 s and Ctrl+Z restored 6.00 s; `[` gave start 1.00, length 5.00, source-in 1.00; the edits autosaved and survived a reload.
- **Not built / limits:** the clipboard holds one clip and is lost on reload; no multi-select; copy/paste does not cross projects; no J/K/L shuttle, no in/out marks; paste uses the selected clip's track, not the track under the mouse.

## Project management (v1.16.0)
- **What it does:** each project card on the dashboard now has **Rename** (inline, Enter or Save; Esc cancels), **Duplicate** (a separate copy named "<name> (copy)" with the same timeline; the media stays shared in the library) and **Delete** (inline "Yes, delete / Keep" confirmation, no browser pop-ups; the media stays in the library).
- **API:** new `POST /workspaces/{id}/projects/{id}/duplicate` (editor role; optional `name`; the name is shortened if the original's is near the 160-character limit). Rename and delete already existed (delete needs the admin role, so other roles see the server's message).
- **Verified:** 3 new API tests (copy has the same timeline, a new id, revision 1 and edits independently both ways; custom name; long names; empty name refused; no login, other workspace's user, cross-workspace id and unknown id all refused; deleting the original keeps the copy): 154 API tests passed in three separate full runs, 50 editor tests, tsc/build clean. In the browser: duplicated a project, renamed the copy, deleted it through the inline confirmation; the original and the library file stayed. I also fixed a cosmetic wrap of the confirmation text in the narrow card.
- **Not built / limits:** no undo for delete; no folders, search or sorting; the copy keeps no link to the original; duplicate does not copy captions or render history (those belong to media items and jobs, not the project).

## Audio-only export (v1.15.0)
- **What it does:** next to the Export button there is now a format choice: **MP4 video** (as before), **MP3 audio** (192 kbps) or **WAV audio** (uncompressed 48 kHz stereo). The sound-only files are the timeline's final mix: clip volumes and volume points, fades, speed, enhance, ducking and the limiter all apply, and hidden tracks are left out. The result lands in the media library as an audio item with a download link, like a video export.
- **How:** `format` field on the render request (`mp4` default, `mp3`, `wav`); the exporter builds no picture at all for the audio formats (so it is fast and needs no font or resolution limit); the job stores the right extension, MIME type and `audio` media type.
- **Verified:** 4 new API tests with real files (MP3 has one audio stream and no video, ~4.0 s, contains the video clip's tone; WAV is pcm_s16le 48 kHz stereo and half clip volume is 6 dB lower; a timeline with a silent clip and a title exports as silent audio without a font, while the same timeline as MP4 still needs one; default stays MP4; unknown format refused): 151 API tests twice, 50 editor tests, tsc/build clean. In the browser: MP3 chosen, exported through the UI, downloaded: ID3 header, `audio/mpeg`, 48 kHz stereo, exactly 6.00 s, ~193 kbps.
- **Not built / limits:** no other formats (AAC/FLAC/OGG), no bitrate or sample-rate choice, no loudness-normalise-the-whole-file option, no chapter markers or ID3 tags (title, artist, cover art). An audio export counts against the same monthly export limit as a video export. A timeline with no audible clips exports silence rather than an error.

## Volume keyframes (v1.14.0)
- **What it does:** a clip's loudness can now change over time. In the clip panel, **Volume points -> + At playhead** adds a point holding the level at that moment; drag its slider to raise or lower the volume from there (0% = silent, up to 200%). Levels are linear between points and held before the first and after the last; they multiply the clip's Volume slider. Use it for music dips, swells and fades at any position (the existing Fade in/out still work on top).
- **How:** clips carry a `vol_keys` list (time, gain; max 50), validated server-side. The exporter turns it into a per-frame `volume` expression (same interpolation helper as the video keyframes) placed after speed and enhance; two points at the same instant are collapsed so nothing divides by zero. In the editor, split, trim, cut (filler/silence removal, transcript cuts) and speed changes all re-base the points and write exact levels at the new edges, so there is no jump at a cut. The preview follows the envelope (browser volume caps at 100%).
- **Verified:** 4 new API tests that measure exported audio (a ramp down to silence and back up lands at about -6 dB halfway; silence is silent; gain 2 adds 6 dB on top of volume 0.5; points stay in timeline seconds at 2x speed; no divide-by-zero; validation) and 3 editor-logic tests (evaluation, add/edit/delete, exact levels after split/trim/speed/cut): 147 API tests twice, 50 editor tests, tsc/build clean. In the browser: two points added through the panel, exported through the UI, and the file's loudness fell smoothly from full level to silence at 3.05 s (-24, -26, -29, -35, -47 dB, then silence), matching the line to within about 1 dB.
- **Not built / limits:** no on-timeline envelope drawing or dragging (points are edited in the panel); the waveform on the clip does not show the envelope; points are per clip (not per track); steps are per audio frame (about 20 ms), which is smooth for fades but not sample-accurate; preview cannot exceed 100%. Tested with a synthetic tone, not music or speech.

## Chroma key / green screen (v1.13.0)
- **What it does:** in a video clip's Effects panel, **Remove colour** makes one colour transparent so the tracks below show through (green by default; a colour picker and Green/Blue buttons). **Key strength** (how far from the colour still counts) and **Edge softness** control the result. The clip must be on a track above the background.
- **How:** three new effect fields (`key_color`, `key_similarity`, `key_blend`) validated in the timeline model (the colour must be `#rrggbb`, since it goes into the FFmpeg filter graph). The exporter applies FFmpeg's `chromakey`, keeps transparency through scaling, and makes letterbox padding transparent for keyed clips (otherwise black bars would hide the backdrop). Old projects are unaffected (key is off by default).
- **Verified:** 5 new API tests on real media (green removed and the white subject kept; a tight key keeps an off-shade strip while a wide one removes it; a different key colour leaves green alone; letterbox padding does not black out the backdrop; invalid colours rejected) and 1 editor-logic test: 143 API tests twice, 47 editor tests, tsc/build clean. In the browser: key turned on for a green-screen clip over a test-pattern backdrop; the thumbnail showed the backdrop through and kept the orange square and white bar.
- **Not built / limits:** the editor preview does NOT show the key (it plays the original clip); use the Thumbnail button for the exact result, or export. No spill suppression (green fringe on hair/edges), no eyedropper, no mask or garbage-matte tools, so uneven lighting or wrinkled screens will leave patches or eat into the subject. Tested on clean synthetic green, not real studio footage.

## Thumbnail maker (v1.12.0)
- **What it does:** the editor's **Thumbnail** button turns the frame at the playhead into a JPEG exactly as the video will look (all tracks, trims, speed, effects, titles), with an optional big title across the bottom. The image is saved to the media library (and shows a preview and a "Download JPG" link). 1280x720 by default (the usual video-thumbnail size); the API also accepts the other export sizes.
- **API:** `POST /workspaces/{id}/projects/{id}/thumbnail` `{at, title?, preset?}` -> `{id, width, height, size}`. Editor role, 20 per minute per user, plan size limit and storage quota apply. The same frame requested twice reuses the same library item.
- **How:** `app/thumbnail.py` cuts a 0.4 s window out of the timeline starting at the chosen moment (re-basing trims, speed and fades), renders it with the normal exporter and keeps the first frame. Reversed or keyframe-animated clips cannot be shifted exactly, so those use render-from-start-and-seek (slower, still correct). It does not count toward the monthly export limit.
- **Verified:** 6 new API tests on real media (frame colour at several moments and exactly at a cut, trimmed clip offset, reversed clip, title drawn, empty moment is a black frame, de-duplication, validation, access). 138 API tests twice, 46 editor tests, tsc/build clean. In the browser: playhead at 2.1 s, title typed, thumbnail created, previewed and saved to Media.
- **Not built / limits:** only the project's own picture plus one title line (no stickers, shapes, fonts or colours choice, no face/crop tools, no background removal), JPEG only, no export-size choice in the UI, no AI-generated thumbnails. A moment inside a very long reversed or keyframed clip is slower. I looked at one preview image in the browser, not a range of real footage.

## Resumable chunked uploads (v1.11.0)
- **API:** `POST /workspaces/{id}/uploads` (filename + size; checks role, per-upload limit, storage quota, max 5 unfinished per user) -> `PUT .../uploads/{id}?offset=N` (raw bytes, up to 16 MiB; client is told to send 4 MiB; wrong offset is refused with 409 "Expected offset N") -> `POST .../complete` (hashes the assembled file, checks the real file type, de-duplicates like a normal upload, creates the asset and triggers proxies/auto-captions) -> `DELETE` to cancel; `GET` returns how much arrived (this is what makes resuming work). The single-request upload is unchanged and shared its ingest code with this (`register_asset`).
- **Safety:** the first chunk is type-checked (a non-media file is refused immediately and nothing stays on disk); a refused or dropped chunk is truncated away so the file never contains half a chunk; only the user who started an upload can touch it; abandoned uploads are deleted after 24 h (on the next start and by the daily purge) and when the user or workspace is deleted. New table `upload_sessions` (migration 0009).
- **Web:** `lib/upload.ts` used by the editor and the dashboard. Files under 8 MB still go in one request; bigger ones are chunked with live percentage, automatic retry (5 tries, backing off) and resume: if it gives up it says "Upload interrupted at N%. Choose the same file again to continue", and choosing the same file continues from what the server has (remembered in the browser by name, size and modified time).
- **Verified:** 5 new API tests (end to end byte-identical, duplicates, resume, out-of-step chunks, bad type, oversize, quota, empty chunk, access control, cancel, per-user cap, expiry, purge, account deletion) = 132 API tests twice, 46 editor tests, tsc/build clean. In the browser through the editor's real file input: a 20 MB file with two injected network failures (the failing chunk was retried and succeeded) arrived byte-identical (same SHA-256); a 14 MB upload whose connection died for good at 57% said so, and choosing the same file again resumed at byte 8,388,608, sent only the 2 missing chunks, and the result was byte-identical. A raw-socket test confirmed a client that disconnects mid-chunk leaves 0 bytes behind and the retry starts clean.
- **Not built / limits:** progress is per chunk (4 MiB steps), not smooth within a chunk; no parallel chunks; the resume memory is per browser (a different browser or device starts over, and the old partial is cleaned up after 24 h); a changed file (different modified time) is treated as a new file; files are not virus-scanned (nor were they before); the unfinished part counts toward nothing until completed, so many parallel big uploads could briefly exceed the quota (the check happens at start and again against used storage only); tested with random-byte files shaped like MP4, not a 20-minute real video; the browser file-picker tool I use caps at 10 MB so the large files were built in the page.

## Auto-ducking (v1.10.0)
- **Per audio-track clip, applied at export:** a "Lower under speech" checkbox (`Clip.duck`, default off, only offered on audio tracks) makes that clip (music) dip while the other, non-ducked audio (the voice) is playing, using FFmpeg `sidechaincompress` (threshold 0.02, ratio 6, attack 20 ms, release 300 ms). Each ducked clip gets its own compressor fed from a shared mix of everything not ducked. If there is nothing to duck under, the clip simply plays normally (no broken graph). Local, free, nothing to download.
- **Verified:** automated tests for the graph (on/off, no voice, two music clips) = 127 API tests twice, 46 editor tests, tsc/build clean. Measured on real exports through the actual exporter using a 9 kHz "music" tone (so the voice does not contaminate the reading): -13.6 dB under continuous speech, about -7 dB under sparse speech, back to within about 2 dB during a 0.8 s pause, and exactly back to normal after the voice ends. The toggle was also set and exported once in the browser.
- **What went wrong on the way (kept for honesty):** my first measurement used a 440 Hz tone, which the voice also fills, and wrongly showed only -5 dB at every setting; the first compressor setting (ratio 10, 600 ms release) was also slow to recover in short pauses. Both were found by measuring and fixed before this was committed.
- **Honest limits:** the depth depends on how loud the voice is (threshold is fixed, no depth/sensitivity slider); only audio-track clips can be ducked and the "voice" is simply all other audio, so a second music track or sound effects also drive it; the preview shows it as a fixed dip since v1.91.0 (exact only in export); music louder than the voice can still be heard through the dip; measured on synthetic speech and tones only.

## Enhance audio (v1.9.0)
- **Per clip, applied at export:** a new "Enhance audio" checkbox in the clip panel (`Clip.enhance`, default off, old projects unaffected). The FFmpeg exporter runs `highpass 80 Hz` (rumble/hum below the voice), `afftdn` (steady background noise reduction) and `loudnorm` (about -16 LUFS, -1.5 dB true peak) on that clip before your own volume and fades, so volume/fades still behave as before. All local, nothing to download or pay for.
- **Verified:** an automated test that the filters are in the command only when asked and in the right order (126 API tests twice; 46 editor tests; tsc/build clean). Measured on real exports of a deliberately poor recording (quiet speech + steady hiss + 50 Hz hum): loudness -33.7 -> -18.1 LUFS with the peak at -4.2 dBFS (no clipping); speech-to-noise ratio 2.7 -> 6.6 dB (about +4 dB); the 50 Hz hum dropped about 6 dB relative to the speech. Toggle set in the browser and exported once through the UI; a first, unrealistic test file (noise as loud as speech) showed the loudness fix but almost no noise improvement, which is why the realistic file was built.
- **Honest limits:** the noise reduction is modest (about 4 dB on my test), not studio-grade, and cannot help with noise that varies, speech-like background, echo/room reverb or clipped recordings; loudness uses one-pass normalisation so the result lands near, not exactly on, -16 LUFS (-18 on the test); the **preview plays the original**, so you only hear the effect in the exported file; measured on synthetic speech and noise only, not real recordings; no per-clip strength control or on/off A/B in the editor; no ducking of music under speech.

## Remove filler words (v1.8.0)
- **Word-level timings:** transcription now stores every recognised word with its start/end (`Transcript.words`, migration 0008, kept separate from the editable captions so caption edits never disturb it). The engine is primed with a short prompt so Whisper keeps hesitation sounds instead of silently dropping them (without it, 1 of 4 test fillers was missed and another was badly timed). Captions are cleaned: stand-alone um/uh/er/hmm are stripped from the caption text (and a sentence that started with one gets its capital back), while the sounds stay in the word list so they can be cut. English only (the prompt is skipped for other languages).
- **Editor:** Captions panel has **Remove filler words (um, uh)**: it fetches `GET .../transcript/fillers`, keeps only those inside what the clip plays, and cuts them with the same `cutRanges` logic (one Undo). Each cut is padded (0.08 s before, 0.15 s after) because the model's word edges are tight, but never reaches into a neighbouring word; touching cuts merge. Old transcripts without word timings say so and ask for a Redo.
- **Verified:** helpers + endpoint tests (125 API tests, twice), 46 editor tests, tsc and build clean. Real engine on synthesized speech with four spoken fillers: all four detected with tight times, captions read clean. In the browser: "Removed 4 filler words (1.4s)" took 9.45 s to 8.05 s and the export is 8.07 s. A first export kept a faint tail of one "Um" that a filler-hunting transcription still heard, so I widened the padding; re-cutting the real audio with the final padding leaves no filler under either plain or filler-hunting transcription. (That final padding was verified by cutting the audio with FFmpeg using the same function, not by another full browser export.)
- **Not built / limits:** only hesitation sounds (um, uh, er, ah, hmm, mm); NOT "like", "you know", "I mean", "so" (they are real words, so removing them needs judgement); English only; accuracy was tested on synthesized speech, not real, noisy, accented or overlapping human speech; hard cuts with no audio crossfade; same single-track scope as other cuts; existing transcripts need a Redo to get word timings; no per-filler review before removal (Undo is the safety net); the filler prompt changes how Whisper transcribes (it may now keep hesitations it used to omit, which our cleaner strips from captions).

## Remove silences (v1.7.0)
- Editor clip panel has a **Silences** section: pick Gentle / Normal / Tight, **Find silences**, then **Remove N silences (X s)**. Detection is local and free: `GET /workspaces/{id}/assets/{id}/silences?threshold_db&min_seconds&pad_seconds` finds runs of quiet in the asset's cached waveform peaks (`mediatools.find_silences`, pure function). It keeps a short pad (0.12 s) of quiet next to speech so words aren't clipped, but trims the very start/end of a file fully. The result is cut with the same `cutRanges` logic as edit-by-transcript (only the part inside what the clip plays; speed, trims and fades handled; one Undo). Presets: Gentle -40 dB / 1.0 s, Normal -35 dB / 0.6 s, Tight -30 dB / 0.35 s. The waveform route was refactored to share the peak cache.
- **Verified:** 2 new API tests (pure detector incl. thresholds/edges/noise; endpoint incl. validation, access control, image 404, waveform still works) = 123 API tests twice; 46 editor tests, tsc and build clean. In the browser with a synthesized video (sentence, 2.5 s dead air, sentence, 2 s dead air): the detector found the same two gaps at all three presets, "Remove 2 silences (6.0s)" cut the timeline from 9.94 s to 3.94 s, the exported MP4 is 3.94 s, transcribing it returns both sentences as one continuous sentence, and re-scanning it finds no silences left.
- **Not built / limits:** detection is by loudness only, so steady background noise or music above the threshold counts as "not silent" (pick Tight, or accept); no preview or per-silence review before removing (Undo is the safety net); hard cuts with no audio crossfade; like transcript cuts it only moves the selected clip's track; no filler-word ("um", "uh") removal (needs word-level timings); a global kill switch is not needed (no cost, no downloads).

## Edit by transcript (v1.6.0)
- In the editor's Captions panel, "Show / edit / cut text" now has a checkbox per caption and a **Cut N selected from clip** button. It removes those moments from the selected clip and closes the gaps (like deleting text in Descript). Pure logic `cutRanges` in `lib/timeline.ts`: ranges are in source time, overlapping/unsorted/out-of-range ranges are merged and clamped, speed, trims, fades (first piece keeps fade-in, last keeps fade-out) and keyframes are handled, later clips on the same track shift left, slivers under 0.1 s are dropped, a fully cut clip is removed, and locked/reversed/frozen/title clips are left alone. One Undo restores it. "Add captions to timeline" now covers every piece of the clip, so captions still line up after cutting.
- **Verified:** 5 new editor-logic tests (46 total). In the browser: cutting the first caption turned an 8.33 s clip into 3.77 s starting at source 4.56 s; Undo restored 8.33 s; cutting the second caption left two pieces and a 6.33 s timeline; the exported MP4 is 6.33 s and transcribing it locally returns only the first sentence, so the cut speech is gone from the audio. 121 API tests, tsc and build clean.
- **Not built / limits:** the cut only changes the selected clip and the clips after it on the same track (other tracks, such as captions already added or separate audio, are not moved: cut first, then add captions); hard cuts with no audio crossfade (a click is possible); cuts follow caption boundaries, not individual words (no word-level transcript yet); no "remove silences" or "remove filler words" button; cutting requires an existing transcript.

## Password change UI (v1.5.1)
- Account page now has **Change password**: current + new + repeat (checked in the browser before sending), plus the authenticator/recovery code field when 2FA is on. It uses the existing endpoint, so all server rules apply (current password required, strength policy, 10/hour limit, code when 2FA on). On success this tab gets its fresh session token and stays signed in, every other device is signed out, the form clears and the sessions list refreshes.
- **Verified in the browser (throwaway account):** wrong current password, mismatched repeat and a weak password each showed their own clear message and changed nothing; a good change showed the success message, kept this tab signed in (refresh 200), left only one session listed, killed a second device's session (refresh 401), and the old password stopped working while the new one worked. 121 API tests, 41 editor tests, tsc and build clean (no backend change).
- **Not verified:** the 2FA code field on this particular form in the browser (the same conditional is used by the other forms I did check, and the server rule is covered by an automated test); no "password changed" notification email.

## Auto-captions on upload (v1.5.0)
- **Opt-in per workspace** (`Workspace.auto_captions`, default off because transcription is CPU heavy and uses people's speech): owners/admins flip a checkbox on the dashboard (`PATCH /workspaces/{id}/settings`, audited; editors get 403, strangers 404).
- **When on:** every new video/audio upload, and every recording as it lands in the library, is queued for transcription with nobody pressing a button. Skipped: images, files without audio, renders (your own exports), files already transcribed, duplicate uploads (deduped before queuing), files longer than the limit, and anything beyond 10 queued/running jobs per workspace (extras can still be transcribed by hand). Not retroactive. Queuing is best effort: if it fails the upload/recording still succeeds. Same single-worker queue as manual transcription.
- **Privacy notice** now lists captions (stored text, deleted with the file, recognition runs on this server).
- **Verified:** toggled on in the dashboard UI, uploaded a fresh spoken video, the transcript was ready 3 s later with correct text and timing, and the setting persisted and switched off again. 121 API tests (twice), 41 editor tests, tsc and build clean. (Test setup lesson: two test uploads with identical bytes are deduplicated, so a test must use different content.)
- **Not verified / not built:** auto-transcribing a real recording from the live studio (recordings have no audio in my test environment; the hook is covered by an automated test with a stand-in), a progress/"CC" badge in the media list (the editor only shows status when you select the clip), notifications when captions finish, per-file opt-out, auto-adding captions to the timeline (still a manual click), backlog/"transcribe everything" for existing files, a global kill switch UI (`DY_TRANSCRIBE_ENGINE=off` works).

## Two-step sign-in and email change (v1.4.0)
- **TOTP 2FA (authenticator app):** standard RFC 6238, standard library only (checked against the RFC's published test vectors). Setup needs the password, shows a setup key and an `otpauth://` link (no QR image: that needs a library download I did not ask for), and only turns on after a valid code. Login then returns a 5-minute `mfa_token` (a different token scope that cannot call the API) and no session until `/auth/login/2fa` succeeds. Codes are accepted for the previous/current/next 30 s step, a used step can never be reused, and 5 wrong codes lock the second step for 15 minutes (even for the right code). The secret is encrypted at rest; recovery codes (10, one-time) are stored only as hashes, and using one emails the owner. Turning 2FA off or regenerating codes needs password + code; old recovery codes die when regenerated.
- **Sensitive actions need a code too when 2FA is on:** delete account, delete team, change password, change email, disable 2FA. Changing the password invalidates a sign-in already waiting at the code prompt.
- **Email change:** `POST /account/email` (password, plus code if 2FA) sends a link to the NEW address and a masked notice to the old one; nothing changes until the link is opened (2 h, single use, a newer request kills the older link). The response is identical whether or not the address is taken, nothing is sent if it is taken, and confirmation re-checks availability (409 if someone registered it meanwhile). Confirming marks the new address verified, kills every other pending email link (including a password reset), signs out every device and notifies the old address. Rate-limited.
- **Web:** login shows a code step; Account page has Two-step verification (set up, recovery codes shown once with copy, turn off, new codes) and Change email; `/confirm-email/[token]` page; code fields appear on delete/change forms when 2FA is on. Data export excludes 2FA secrets and recovery hashes.
- **Verified in the browser** (throwaway account): set up 2FA from the Account page using the displayed key and a code I computed, 10 recovery codes shown; signed out; password alone ended at the code prompt with no session; a wrong code was refused; the right code signed in; changed email through the UI with password + code; both emails were produced; opening the link changed the address; the old address could no longer sign in, the new one reached the 2FA prompt, and replaying the link returned 400. 118 API tests (twice), 41 editor tests, tsc and build clean.
- **Not verified / not built:** a real phone authenticator app (I generated codes with the same algorithm), a QR code, real email delivery (dev writes to `data/outbox`; SMTP untested), WebAuthn/passkeys, SMS, "remember this device", admin-assisted recovery when both phone and recovery codes are lost (the account is then unrecoverable by design), forcing 2FA for team members, a password-change form on the Account page (the API supports it with the code rule, the UI does not yet), notification emails for a new-device sign-in.

## Captions / transcription (v1.3.0)
- **Engine:** local Whisper (`faster-whisper`, model `base.en`, int8 on CPU) behind a swappable `Engine` interface (`transcribe.py`); nothing is uploaded anywhere. Audio is decoded with FFmpeg (Python 3.15 has no PyAV, so faster-whisper was installed with `--no-deps`; `requirements-transcribe.txt` documents the steps and the `tokenizers<0.23` pin). One background worker, one job at a time, progress reported, restart-safe (unfinished jobs are re-queued). ~4x faster than real time on this laptop (11 s of speech in about 3 s). Limit 90 min of audio per file (`DY_TRANSCRIBE_MAX_MINUTES`).
- **API:** `POST/GET/PUT/DELETE /workspaces/{ws}/assets/{id}/transcript` (editor to start/edit, viewer to read), `/transcript.srt` and `/vtt` downloads (long segments split into two-line cues; WebVTT escaped). Edits are cleaned server-side (sorted, no overlaps, blanks and slivers dropped, capped lengths). Transcripts are deleted with their asset, included in the data export, and erased with the account/team.
- **Editor:** a Captions section in the clip inspector: Transcribe, progress bar, edit text, Save, SRT/VTT download, Redo, and "Add captions to timeline", which maps the transcript onto the clip's trim, position and speed (only speech in the kept part, long lines split at ~60 chars) and puts it on a new text track. The existing renderer burns text clips into exports.
- **Verified live (real speech made with Windows' voice):** upload → select clip → Transcribe from the UI (running → ready, 4 captions) → corrected "Anna" to "Ana" and saved → added 4 captions on track T1 (preview showed them) → exported MP4 and a frame at 7 s shows "Our guest Ana will explain why privacy matters." burned in → served SRT is correct. 106 API tests (twice), 41 editor tests, tsc and build clean.
- **Found and fixed during the work:** `av` has no wheel for Python 3.15 (decode via FFmpeg instead); `tokenizers` 1.0 broke faster-whisper (pinned to 0.22); caption times were coarse until word timestamps were enabled.
- **Not verified / not built:** real-world accuracy (only synthesized speech; base.en will mishear names, accents and noise: hence the edit step); languages other than English (needs the multilingual model, another ~150 MB download); speaker labels; word-by-word highlighting; caption styles/presets beyond the default; auto-transcribe on upload or recording; VAD silence skipping (onnxruntime has no 3.15 wheel); a real-engine automated test (the suite uses a fake engine, the real one was checked by hand); transcribing very long files (memory ~350 MB per 90 min).

## Recording and replay (v1.2.0)
- **How it works:** Egress records the same composed picture as the live stream (our scene page, so layouts, logo, lower third, banner and everyone's audio are included) to an MP4 in `data/recordings` (mounted at `/out` in the Egress container). When Egress finishes, the API moves the file into media storage, probes it and creates an Asset (`source=recording`, named "<studio> recording <date>.mp4"). "Edit it →" creates a project with the recording on the timeline and opens the editor.
- **Lifecycle:** starting → recording → processing → ingesting → ready | failed. Imports are claimed atomically (no double import), wait up to 60 s for the file to appear in the shared folder (`DY_RECORDING_IMPORT_WAIT_S`), survive the page being closed (background finaliser) and API restarts (recovery at startup). Failures are reported, never faked. Recording refuses to start when the workspace storage quota is full.
- **Consent:** everyone in the room sees a red "● REC" badge while any recording or broadcast is active (from LiveKit's own recording flag), and the pre-join screen says the studio can be recorded.
- **Privacy:** account/team deletion removes recording rows and any unfinished raw files; finished recordings are ordinary assets (deleted with the library). Old finished/failed recording rows are purged after 90 days.
- **Verified live:** two real recordings through Docker Egress; the second imported automatically ("processing" → "ingesting" → "ready"): 13.7 s H.264 1280×720 30 fps + AAC, a frame shows the host picture with logo, lower third and banner, raw file removed from the shared folder, "Edit it →" opened the editor with the clip on the timeline, and the video plays. 100 API tests (twice), 37 editor tests, tsc and build clean.
- **Bugs found live:** (1) the Egress mount pointed at `apps/api/data` while the API's data root is `DataYade/data`, so files were never found; (2) importing straight at "complete" can race a lagging Docker file share, so it now waits and retries.
- **Not verified / not built:** recording while also broadcasting (two headless Chromes; heavy on this laptop), audio levels/mixing of a real microphone, recordings of separate per-person tracks (isolated ISO recordings), 1080p, recording a long session (size/time), pause/resume, auto-record when going live, cloud storage, preview of the file before importing.

## Privacy and deletion (v1.1.0)
- **Export:** `GET /account/export[?media=true]` streams a zip (`data.json` + README, optionally the original media files) with the account and everything in the workspaces the person belongs to. Password hash, token hashes and stream keys are excluded. Rate-limited (5/h); the temp file is removed after sending.
- **Account deletion:** `POST /account/delete` (password + typed email). Erases the personal workspace and any team where the person is the only member (rows **and** files: originals, proxies, thumbnails, waveforms, renders), ends live rooms/broadcasts, deletes sessions, tokens and the person's activity log, leaves a data-free `account.deleted` record. In teams with other members the person leaves; their uploads stay with the team (re-assigned to a remaining owner) and leftover user ids in team records become `deleted`. Sole owner of a team that still has members is refused (409) until ownership is handed over. No grace period, no undo.
- **Team deletion:** owner only, password + typed team name, same erasure. `GET /account/deletion-check` tells the UI what will happen.
- **Retention:** daily background purge (`privacy.purge`): used/expired email tokens, expired/revoked sessions, invitations (30 d), audit log + usage (365 d), finished job records and their files (90 d), stale login throttles. All configurable via `DY_RETENTION_*`. User content is never purged automatically.
- **Profile:** name edit. **Web:** `/account` (profile, sessions, sign out everywhere, exports, team + account deletion with a plain-words summary) and `/privacy` (draft notice describing what the software really does, flagged as not legally reviewed).
- **Verified:** 8 new API tests (export contents/no secrets/no other users' data, deletion removes rows and files, failed confirmations delete nothing, old access token dies, team handover rules, owner-only team deletion, retention keeps content). In the browser: account page renders, delete button stays disabled until email matches, a throwaway account with an upload was deleted via the UI, the file and rows were gone, login and refresh then returned 401. 94 API tests (twice), 37 editor tests, tsc, build clean.
- **Found/fixed:** the export temp file leaked an open handle (blocked deletion on Windows).
- **Not verified / not done:** the browser download buttons were not clicked (the zip was only checked via API tests); LiveKit room closing on deletion is best-effort and untested against a real room; email change; data in database backups or the LiveKit/Egress/Redis containers; legal review, DPA/consent records, cookie banner (only one essential cookie is used); deleted-user ids in the activity logs of *other* people's records are not rewritten; abuse/legal-hold handling; the purge loop is single-process.

## Phase 3c — scenes and overlays (v1.0.0)
- **How it works:** instead of LiveKit's stock layouts, Egress now records *our own page* (`/egress-layout`, same renderer as the host's preview: `SceneStage`). The studio's "stage" (layout, backstage, logo, lower third, banner, colours) is saved per studio, validated server-side and pushed to the room's metadata, so changes reach the live stream within a second without restarting it.
- **Layouts:** grid, speaker (+ strip), side-by-side, solo, screen-share (+ strip; falls back to speaker if nobody shares). Tiles animate between layouts. Tiles make room for the banner.
- **Backstage:** per-person "on stream" switch. Backstage people are not drawn and their audio is not attached on the stream page, but they stay in the room with you.
- **Overlays:** logo from the media library (PNG/JPEG/WebP only, position + size), lower third (name/role/colour, show / hide / auto-hide 8 s), bottom banner. Name tags step aside while a lower third shows.
- **Saved scenes:** up to 12 named looks per studio, one-click recall (live backstage choices and overlay visibility are not part of a scene). **Screen sharing** button added to the studio room (hosts always, guests when their link allows it).
- **Logo delivery:** the stream page has no login, so logos are served by a signed capability URL for that one image (HMAC, image types only, never SVG).
- **Verified live (real stream to the local RTMP receiver, frames captured with ffmpeg):** custom page renders the room as a grid with name tags; changing to Speaker + logo + lower third + banner from the host panel changed the on-air picture; sending the guest backstage removed them from the stream; saving, switching and recalling a scene worked; after a layout fix the tiles no longer run under the banner.
- **Not verified:** screen-share scene with a real screen share (browser permission prompts can't be driven here, layout math is unit-tested), audio mixing on the stream (no microphones in this environment), a real YouTube/Twitch ingest, name-tag hiding on air (checked only by reading the code and type check; the host preview was not re-inspected after that last tweak), guests in different browsers/networks.
- Tests: 86 API (twice), 37 editor-logic (28 timeline + 9 stage layout), type check and production build clean. Test isolation fixed: tests no longer read the developer's `.env`.
- **Operational notes:** Egress must reach the web app and API: `DY_EGRESS_LAYOUT_URL` (dev: `http://host.docker.internal:3000/egress-layout`) and `NEXT_PUBLIC_EGRESS_API_URL` (dev default `http://host.docker.internal:8000/api/v1`); in dev the API has to listen on all interfaces (`--host 0.0.0.0`) for the container to fetch logos, which exposes the dev API to your local network while it runs. Use `next start` (production build) for the live check.
- **Not built:** animated/video overlays, countdown/clock/ticker, polls and chat on screen, picture-in-picture of media files, scene transitions beyond the built-in movement, per-tile crop/zoom, scheduled scene changes, hotkeys, multi-operator conflict handling (last write wins).

## Phase 1 hardening (v0.9.0)
- **Migrations:** Alembic baseline `0001` (the schema as of Phase 3) + `0002` (this work). App start runs `upgrade head`; a database made by the old `create_all` is adopted automatically (done on the real dev DB: data intact, backup kept in the temp folder). Tests check the migrations produce exactly the models' schema, downgrade/upgrade round-trips, and legacy adoption keeps data.
- **Sessions:** 15-min access token (kept in memory only, no localStorage) + 30-day rotating refresh token in an httpOnly SameSite=Lax cookie scoped to `/api/v1/auth`, stored hashed. Replaying a rotated token ends the whole session (theft detection; 10 s grace for two tabs racing), 90-day absolute cap, Origin check on cookie endpoints, logout / logout-all / session list. Password change or reset kills every session and every outstanding access token immediately.
- **Abuse protection:** per-IP rate limits (login/refresh/forgot/verify/accept, sign-up), per-email lockout after 5 failures for 15 min that behaves identically for unknown emails, uniform errors, password policy (min 10, common-password and name/email checks), `Cache-Control: no-store` on auth, API security headers (nosniff, frame deny, no-referrer, HSTS outside dev).
- **Email:** verification and password-reset flows with single-use hashed tokens (48 h / 1 h). Mail goes through one adapter: dev writes files to `data/outbox/` (no cost); SMTP is wired but untested against a real server. Unverified accounts can still edit; they cannot invite people, add stream destinations, go live or create guest links.
- **Teams:** invitations by email (7-day single-use token bound to the invited address, link also shown once to the admin for when email isn't set up), accept page, member list, role changes, remove/leave. Rules: only owners mint admins/owners, admins manage viewers/editors only, nobody changes their own role, last owner is protected, permission checks run before state checks.
- **Web:** forgot/reset/verify/invite pages, verification banner + resend, Team panel on the dashboard, silent session restore on page load, CSP + security headers in `next.config.mjs`.
- **Verified in the browser:** weak-password refusal, register → verification email → verified, session survives a full reload, no token in localStorage and the refresh cookie unreadable by scripts, logout truly ends the session, team creation → invite → sign-up → accept → workspace appears, password reset kills the other session and swaps the password, dashboard and editor (video, thumbnails) under the production CSP with zero violations.
- Tests: 75 API (twice), 28 editor, type check and production build clean.
- **Not done / honest limits:** SMTP not tested against a real mail server; registration still reveals whether an email exists (409), mitigated only by rate limits; lockout lets someone deliberately lock a victim's login for 15 min (trade-off for brute-force protection); rate limiter and lockout counters are per-process/DB, fine for one server only; no 2FA, no admin console, no account deletion/export (needed before real users for privacy law), no CAPTCHA; the live-studio page was not tested under the production CSP; CSP still allows inline scripts (Next.js hydration, no nonces yet).

## Phase 2e — effects, crop/rotate/flip, keyframes, reverse, freeze frame
- **Per-clip effects (video/image):** brightness, contrast, saturation, blur, rotate 0/90/180/270, flip H/V, crop (inset from each edge). Applied at source resolution before fitting to the canvas.
- **Keyframes:** opacity, scale, x, y with linear interpolation (ends held). Editor: presets (zoom in/out, slide in), "+ Keyframe at playhead" (captures the current animated look), editable list, diamonds on the clip. Keyframes stay glued to the picture through split, left-trim, speed change and right-trim.
- **Reverse** (video and audio; max 10 s of source because FFmpeg buffers frames in memory — enforced in editor and server) and **freeze frame** (splits at the playhead, holds that frame 2 s, pushes later clips right).
- **Preview** now stacks the top two clips, so crossfades, fades and opacity keys blend with what is beneath (previously faded over black); CSS approximates effects. Reverse/freeze preview seeks instead of playing natively.
- **Verified by pixel tests (real renders):** saturation 0 → grayscale, brightness raises luminance, blur cuts edge energy by >50 %, flip/rotate swap halves, crop keeps only the red half, scale 0.5 → red centre with black corners, x-keyframes slide the picture left→right, opacity keys interpolate (~50 % mid-way), reverse plays blue→red, freeze holds the red frame, plus 7 validation rejections. In the browser: effects + keyframes autosaved, reloaded, previewed, exported; export frame matched the preview.
- **Bug found and fixed:** effect-heavy timelines exceeded Windows' ~32 k-char command line (a 60-clip timeline failed to start). The filtergraph now goes through a file (`-/filter_complex`, auto-detected, falls back to `-filter_complex_script` for older FFmpeg); regression test builds a 200-clip graph >50 k chars and checks the command stays <20 k.
- Tests: 29 API (two consecutive runs), 28 editor-logic; `tsc`/`next build` clean.
- Limits: preview filters/crop/rotate are approximations (exact only in export); blur strength differs slightly between CSS and FFmpeg; keyframes animate whole-clip transform only (no per-property curves/easing, no keyframes on text or audio volume); no masks, chroma-key, LUTs or speed ramps; geq-based opacity animation is CPU-heavy on long 4K clips.

## Phase 3 spike — live studio on self-hosted LiveKit (v0.7.0, SPIKE — not a finished feature)
- **Infra:** `infra/docker-compose.yml` runs the official `livekit/livekit-server` image (153 MB, free, Apache-2.0) on this PC; keys in git-ignored `.env`. Start: `docker compose --env-file .env -f infra/docker-compose.yml up -d livekit`.
- **API:** studios (unguessable room ids), host tokens (room-admin), guest invite links (only a SHA-256 of the secret is stored; expiry, max uses, revoke, per-link camera/mic/screen permissions, atomic use-count, rate-limited, identical error for every invalid link), participant list/remove, audit log. 8 new tests (auth boundaries, permission matrix, no secret at rest, link-probing, rate limit).
- **Web:** dashboard "Live studios", host page `/studio/[ws]/[id]`, guest page `/join/[token]`, pre-broadcast device check, mute/camera toggles, connection-quality badge, grid, invite, remove.
- **Verified live (two browser tabs, real WebRTC through the Docker SFU):** host and guest each published video and received the other's at 640x360; host-removed guest was disconnected; host saw the guest's lower simulcast layer (320 px) as expected.
- **NOT verified (needs hardware/other devices):** real camera/microphone, audio quality, two physical devices over Wi-Fi, a guest outside this network (needs a public host/TURN), bandwidth/latency numbers, 10-guest load. Test pattern was used because this environment has no camera.
- **Not built yet:** RTMP/YouTube/Twitch output (LiveKit Egress), recording, layouts/scenes, overlays, chat, screen-share UI, backstage, role-based mute-by-host UI.
- Cost: $0 locally. Internet guests need a reachable server: a cheap VPS or LiveKit Cloud free tier would need your approval.

## Phase 3b — live output (RTMP) via LiveKit Egress (v0.8.0)
- **Infra (all free, local):** `--profile output` adds Redis, `livekit/egress` (headless Chrome renders the room) and MediaMTX (a local RTMP receiver that stands in for YouTube/Twitch, no account needed). Start: `docker compose --env-file .env -f infra/docker-compose.yml --profile output up -d`. Egress and the receiver share LiveKit's network namespace.
- **Needed for it to work:** the SFU must advertise an address that both the browser and the Egress container can reach. `127.0.0.1` fails for Egress (ICE never connects, "Start signal not received"). `DY_NODE_IP` in `.env` (currently this PC's Wi-Fi address) is passed as `--node-ip`; **update it when your network address changes.**
- **API:** per-workspace stream destinations (YouTube/Twitch/Facebook presets or custom RTMP). Stream keys are encrypted at rest (Fernet derived from `DY_SECRET_KEY`), only the last 4 characters are ever returned, and they are not written to audit logs or error responses. Start/stop/status per studio, one broadcast at a time, 720p/1080p, grid/speaker layouts, up to 3 destinations at once, status reconciled with Egress (a stream that dies shows as failed), outside dev private/loopback destination hosts are refused (SSRF guard). 10 new tests.
- **UI:** "Go live" panel in the host studio: destination picker + add form, layout/quality, on-air badge and timer, stop.
- **Verified for real:** from the browser UI, Go live produced an H.264 1280x720 30 fps + AAC RTMP stream on the local receiver (ffprobe), a captured frame showed the host's video with a live clock, Stop ended it (egress_complete) and the stream disappeared.
- **NOT verified:** an actual YouTube/Twitch/Facebook ingest (needs your account and stream key; do this yourself in a short private/unlisted test), multi-destination, 1080p, long-running stability, CPU load with several guests, audio content (no mic was used).
- **Not built:** scenes/layout editor, overlays/lower-thirds/logo, per-guest spotlight, recording to file, delay, chat, stream health stats from the platform, scheduled streams.
- Known cost note: Egress is CPU-heavy (software x264 + headless Chrome; ~1.5 GB RAM, ~1 CPU per 720p stream on this machine). A public deployment will need a larger server than the $20 beta budget if several streams run at once.

## Not built yet (summary; see docs/FEATURE_REGISTER.md for the full list with evidence)
Social sign-in, billing, cloud storage adapter, live compositing in the editor preview, a waiting room in the live studio, text to speech, AI video generation (blocked: no GPU), publishing to platforms, platform-wide spend caps, desktop (blocked: no Rust) and mobile apps.

## Environment blockers found
| Item | State | Needed for |
|---|---|---|
| FFmpeg | installed (full/GPL build) | — |
| Rust toolchain | not installed | Phase 7 (Tauri) |
| GPU | Intel UHD 620 only, 15.8 GB RAM | no local video-gen; slow local Whisper |
| Docker | installed (daemon not checked) | LiveKit / Postgres / Redis |
| Redis, Postgres | not installed | later phases (not needed yet) |

## Next
Feature work continues one item at a time (each tested, browser-checked, documented, committed and pushed). Items that need a download, a paid service or a new external account (social sign-in, text to speech models, publishing APIs, cloud GPU) wait for the owner's go-ahead.
