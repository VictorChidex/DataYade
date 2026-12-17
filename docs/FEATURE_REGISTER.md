# Feature Register

Status values: `not-started` · `in-progress` · `done` (implemented AND tested) · `blocked`.
Each feature row carries: description/user story (implied by name), dependencies, approach, cost, acceptance, tests, status. Rows are kept terse; expand into a dedicated spec when a feature enters `in-progress`.

## Module 1 — Accounts & workspaces
| ID | Feature | Dependencies | Approach | Cost | Acceptance | Tests | Status |
|---|---|---|---|---|---|---|---|
| M1-01 | Register / login | FastAPI, argon2 | Argon2id hash, JWT access token | $0 | Can register, login, wrong pw rejected | pytest API | done |
| M1-02 | Personal workspace auto-created | DB | Created at registration, owner membership | $0 | Workspace exists after signup | pytest | done |
| M1-03 | Team workspaces + invitations | DB | Workspace + Membership + role | $0 | Create team ws; non-members get 403 | pytest | in-progress (create/list done; invites not-started) |
| M1-04 | RBAC (owner/admin/editor/viewer) | DB | Role check dependency | $0 | Viewer cannot create project | pytest | done |
| M1-05 | Email verification, password recovery | SMTP | Local: console mailer; prod: Resend/SES free tier | $0 | Token flow works | – | not-started |
| M1-06 | Social auth | OAuth | Google/GitHub via authlib | $0 | – | – | not-started |
| M1-07 | Session management / refresh / revoke | JWT, DB | Refresh tokens table | $0 | – | – | not-started |
| M1-08 | Usage limits / quotas (configurable) | DB | `plan` + `quota` tables, enforced at upload | $0 | Upload beyond quota → 413/402 | pytest | done (storage); others not-started |
| M1-09 | Subscription tiers (Free…Enterprise, config-driven) | DB | `plans` table seeded from config; no prices hardcoded | $0 | Admin can edit limits | – | in-progress (table + seed) |
| M1-10 | Audit log | DB | Append-only table | $0 | Auth events logged | pytest | in-progress |
| M1-11 | Admin UI for quotas | Web | – | $0 | – | – | not-started |

## Module 11 — Media library
| M11-01 | Upload with size limit + type validation | FastAPI | Stream to disk, magic-byte sniff | $0 | Bad type rejected, size capped | pytest | done |
| M11-02 | SHA-256 duplicate detection | DB | Hash at upload, per-workspace unique | $0 | Re-upload returns existing asset | pytest | done |
| M11-03 | Metadata probe (duration, codec) | FFmpeg/ffprobe | ffprobe subprocess | $0 | – | – | blocked (ffmpeg not installed) |
| M11-04 | Tags, folders, search | DB | – | $0 | – | – | not-started |
| M11-05 | S3-compatible storage adapter | boto3 | Storage interface; local impl first | $0 (R2 free tier) | – | – | in-progress (interface + local) |
| M11-06 | Chunked/resumable upload (tus) | – | – | $0 | – | – | not-started |

## Module 3 — Editor (all not-started; Phase 2/4)
Timeline model (JSON, versioned) → FFmpeg filtergraph renderer → browser preview via WebCodecs/canvas. Features: multitrack, trim/split/ripple, keyframes, transitions, effects, color, captions, waveform, export presets, HW encode (NVENC/QSV/VideoToolbox, detected at runtime).

## Module 2 — Live studio (all not-started; Phase 3)
LiveKit OSS (Docker) for WebRTC; compositor via LiveKit Egress/browser-composited canvas → RTMP fan-out (custom RTMP first; YouTube/Facebook/Twitch via official APIs after). Guests (signed links, waiting room), scenes, overlays, recording, chat/polls/Q&A.

## Modules 4, 6, 7, 8 — AI (all not-started; Phase 5)
Provider-adapter interface (`generate(job)->result`, `estimate_cost`, `cancel`). Local: faster-whisper (transcription), Piper/Kokoro (TTS), Demucs/RNNoise (isolation/denoise); video gen requires capable GPU — **this machine (Intel UHD 620, 16 GB RAM) cannot run local video-gen models**; cloud/on-demand GPU adapters only, with cost estimate + credit check before every job.

## Modules 5, 9 — Templates/graphics (not-started; Phase 6)
JSON template schema (`template.schema.json`) with slots (text/color/font/media), aspect-ratio variants, animations. Original templates only.

## Module 10 — Publishing (not-started; Phase 9)
Official APIs only. Custom RTMP first.

## Cross-cutting
| X-01 | Cost dashboard + spend caps | DB | `usage_events` ledger → aggregates | $0 | – | – | in-progress (ledger table) |
| X-02 | Desktop (Tauri 2) | Rust toolchain | – | $0 | – | – | blocked (Rust not installed) |
| X-03 | Mobile (Expo) | Node | – | $0 | – | – | not-started |
