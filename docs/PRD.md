# Product Requirements Document — DataYade

Reviewed against the code at v1.122.0. This replaces the shorter `PRODUCT_REQUIREMENTS.md`.

## 1. Vision
One application from recording to distribution: a browser live studio with guests and multistreaming (StreamYard parity), a real multitrack editor, transcript-driven editing and captions, and AI production tools. The aim: everything StreamYard can do, plus editing, generation and repurposing in the same place.

## 2. Users
Creators and podcasters; churches and educators; agencies and businesses running shows, webinars and marketing videos; small production teams sharing a workspace.

## 3. Constraints (owner decisions, in force)
- **Cost first:** the beta runs for $0–$20 a month, local-first. No paid service, paid account or chargeable infrastructure without the owner's explicit go-ahead.
- **English only for now:** multilingual transcription, translation and dubbing are postponed ("we'll do multilingual later").
- **Ask first for:** downloads (models, tools), new accounts (platform developer accounts, OAuth apps, payment providers), and anything outward-facing beyond pushing the repository.
- **No fake functionality:** a feature is complete only when its acceptance criteria pass. See the status rules in FEATURE_PARITY.md.

## 4. Modules and scope
The 17 modules of the master build prompt, with what exists today. Detail and evidence are in FEATURE_PARITY.md (Checklist A) and PRODUCT_DIFFERENTIATION.md (Checklist B).

| # | Module | Today | Main gaps |
|---|---|---|---|
| 1 | Dashboard and workspace | Accounts, workspaces, teams and roles, projects (folders, trash, search, templates), usage, admin | Notifications, activity view for users, project types |
| 2 | Live studio | LiveKit studio, guest links, backstage, 5 layouts, scenes with hotkeys, chat, polls, Q&A, screen share | Device controls, waiting room, co-hosts, custom layouts, program/preview |
| 3 | Multistreaming | Custom RTMP, several at once, reconnect with backoff, metering | Platform OAuth adapters, scheduling, pre-recorded streams |
| 4 | Branding and graphics | Logo, background colour, lower third, banner | Brand kits, overlays, backgrounds, intro/outro, QR, countdown, music |
| 5 | Templates | Project templates and starters | Studio templates, template editor, marketplace |
| 6 | Recording | Cloud recording of the mixed show into the library and editor | Local per-participant recording, separate tracks, pause, 4K |
| 7 | Video editor | Full multitrack editor and FFmpeg export (see Checklist B1–B4) | GPU path for effects, LUTs, motion tracking |
| 8 | AI studio | Provider interface planned | Generation needs paid APIs or a GPU (blocked) |
| 9 | AI voice and audio | Transcription, silence and filler removal, enhance, ducking | Text to speech, voice cloning with consent |
| 10 | Dubbing and translation | — | Postponed by the owner |
| 11 | Repurposing | Building blocks (transcripts, vertical export, captions) | Highlight finder, clip generation, descriptions |
| 12 | AI production director | — | Command interpreter, approval workflow |
| 13 | Webinars | — | Registration, event pages, large-audience delivery |
| 14 | Audience engagement | Studio chat, polls, Q&A | Platform comments, on-stream highlights |
| 15 | Social publishing | — | Needs platform developer accounts |
| 16 | Analytics | Usage history, admin cost dashboard | Per-broadcast and per-content analytics |
| 17 | Media library | Uploads, tags, folders, search, duplicates, proxies, waveforms | Fonts as assets, project association view |

## 5. Key workflows and their acceptance criteria
1. **Account to project:** register → workspace → create project → upload media. *Verified* (API tests plus browser).
2. **Show:** host enters studio → invites a guest by link → both seen and heard → layout and scene changes → record. *Verified on one machine*; other networks need a public LiveKit and TURN.
3. **Broadcast:** add an RTMP destination → go live → the receiver gets H.264/AAC → drops reconnect. *Verified against a local MediaMTX receiver.*
4. **Edit and export:** recording → project → edit (cuts, titles, captions, audio) → MP4 export matches the timeline. *Verified.*
5. **Captions:** transcribe → correct → add captions (optional spoken-word highlight) → burned into the export. *Verified.*
6. **Repurpose:** long recording → candidate clips → vertical captioned projects → approve. *Not started* (B9).
7. **Director:** natural-language command → proposed stage change → approve → applied. *Not started* (B8).

## 6. Non-functional requirements
- **Security:** Argon2id passwords, rotating refresh tokens, TOTP two-step sign-in, role checks on every route, signed media and overlay URLs, encrypted stream keys, rate limits, upload sniffing, audit log. See SECURITY_PLAN.md.
- **Reliability:** resumable uploads, job progress and retry, live reconnect, migrations tested.
- **Performance:** proxies and waveforms built in the background; range export; media never loaded whole into browser memory.
- **Privacy:** data export and deletion, retention purge, recording notice.

## 7. Out of scope until the owner decides
Paid AI providers, platform developer accounts, a payment provider, cloud deployment, mobile and desktop shells, and non-English languages.
