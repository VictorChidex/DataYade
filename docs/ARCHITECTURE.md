# Technical Architecture — DataYade

As built at v1.122.0. This replaces `SYSTEM_ARCHITECTURE.md`, which described the plan before building.

## Shape: a modular monolith, built to be split
```
 Browser (Next.js 16, React 19, TypeScript, Tailwind)
   │  REST /api/v1 (JSON, bearer access token + refresh cookie)
   │  LiveKit WebRTC (studio media, data channel for chat/polls/Q&A)
   ▼
 FastAPI app (apps/api) ── SQLAlchemy 2 ──► SQLite (dev) │ PostgreSQL-compatible SQL, Alembic migrations
   │        │
   │        ├─► Storage adapter ──► local filesystem (./data) │ S3-compatible later
   │        ├─► Job runner (in-process queue, one worker thread per kind)
   │        │      └─► FFmpeg / FFprobe subprocesses: render, proxies, waveforms, thumbnails
   │        │      └─► faster-whisper (transcription, CPU)
   │        └─► LiveKit server API (Twirp): rooms, tokens, Egress
   ▼
 Docker (infra/docker-compose.yml): LiveKit SFU, Redis (for LiveKit), Egress (Chrome + GStreamer → RTMP / files),
 MediaMTX (local RTMP test receiver)
```

## Backend modules (`apps/api/app`)
| Area | Files |
|---|---|
| Accounts, sessions, two-step sign-in, email | `routers/auth.py`, `routers/account.py`, `routers/mfa.py`, `security.py`, `mfa.py`, `mailer.py` |
| Workspaces, members, plans, admin | `routers/workspaces.py`, `routers/members.py`, `routers/admin.py`, `plans.py`, `quota.py`, `usage.py`, `costs.py` |
| Media library | `routers/media.py`, `routers/uploads.py` (resumable chunks), `sniff.py`, `storage.py`, `proxies.py`, `peaks.py`, `thumbnail.py` |
| Editor and rendering | `routers/projects.py`, `routers/render.py`, `timeline.py` (validated timeline document), `renderer.py` (timeline → FFmpeg filtergraph, libass for highlighted captions), `jobs.py` |
| Transcripts | `routers/transcripts.py`, `transcribe.py`, `captionfmt.py` |
| Live studio | `routers/studio.py`, `routers/stage.py`, `stage.py`, `livekit.py` |
| Broadcast and recording | `routers/broadcast.py` (destinations, Egress control, reconnect), `routers/recordings.py`, `recorder.py` |
| Privacy and housekeeping | `privacy.py`, `sweep.py` |

Modules talk through functions, not through each other's tables directly where it can be avoided. That is the seam for splitting services out later.

## Frontend (`apps/web`)
- **Pages:** `app/` (dashboard, editor, studio, join, account, admin, privacy, auth pages, the Egress layout page).
- **Components:** `components/` (studio, Go live, record, captions, silence and scenes panels).
- **Logic:** `lib/`, pure TypeScript with no React (timeline operations, captions, stage layout math, chat and polls protocols, prefs, media sorting). It is unit-tested with Node's test runner, and is the same logic the UI calls.
- **State:** React state plus an undo history for the editor. No global store library has been needed so far.

## Key design rules (in force)
- **The timeline is data.** One validated JSON document per project, saved with a revision number (optimistic concurrency, 409 on conflict). The browser preview and the FFmpeg renderer both read it.
- **Large media never in the database.** Rows hold metadata and a storage key; bytes live in the storage adapter. Media is read through signed, short-lived, media-only tokens.
- **Long work is asynchronous.** Renders, proxies, waveforms and transcription run as jobs with progress, outside the request. FFmpeg runs as a separate process.
- **API versioned** under `/api/v1`. Secrets come from `.env` (git-ignored) and never reach the frontend.
- **Server-side validation of anything rendered:** the stage (studio overlays) and text (titles, captions) are validated before they reach the stream page or a filtergraph. Text is passed to FFmpeg through files, not the filtergraph string.

## Deviations from the master prompt's default stack (with reasons)
| Prompt default | Built | Why | When to change |
|---|---|---|---|
| PostgreSQL | SQLite in dev, PostgreSQL-compatible SQL | Zero setup and $0 locally; migrations avoid SQLite-only features | At cloud deployment (Phase 10): point `DATABASE_URL` at Postgres, run the migrations |
| Redis + Celery/Dramatiq workers | In-process job queue (DB-backed job rows) | One user locally; no extra services to run | When more than one API process is needed: job rows already carry state, so a Redis-backed worker can take them over |
| WebSockets for app events | Polling for job/broadcast status; LiveKit data channel for studio events | Fewer moving parts; the studio already has a real-time channel | When notifications or co-editing need push |
| Zustand / TanStack Query | Plain React state, small `api()` helper | Not needed yet | If cross-page caching becomes a problem |
| Separate media-processing service | FFmpeg subprocesses managed by the API's job runner | Local, single machine | Move the job runner into its own process when deploying |

## Hard problems and approaches
| Problem | Approach / finding |
|---|---|
| Preview vs export parity | One timeline document. The preview approximates some effects (documented per feature in KNOWN_ISSUES.md). Exports are checked with real FFmpeg frames in tests. |
| One failing destination in a multistream | Tested: LiveKit Egress stalls every output when one destination drops. DataYade restarts the whole stream with backoff (right away, 10 s, 30 s). Reconnecting one output was tried and rejected (PROJECT_STATUS). |
| Caption word highlight in the export | drawtext can't colour one word, so highlighted captions go through libass (ASS file). Font metrics are read from the font file so libass matches drawtext's size and position within 1 px. |
| Guests on other networks | Needs a public LiveKit URL and TURN. Not tested; a cloud step. |
| AI generation without a GPU | Provider adapters plus a capability registry (planned). Nothing runs until the owner approves a provider or a model download. |
