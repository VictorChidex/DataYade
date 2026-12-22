# Feature Register

Status values: `not-started` · `partial` · `done` (implemented AND covered by automated tests, plus a browser check where there is UI) · `blocked`.
Evidence points at the tests (in `apps/api/tests/` and `apps/web/lib/*.test.ts`) and the PROJECT_STATUS.md section that records how it was checked.
Last reviewed against the code: v1.180.0 (370 API tests, 252 editor tests, 10 desktop tests).
StreamYard parity and differentiation, with availability (functional, needs credentials, needs infrastructure): FEATURE_PARITY.md and PRODUCT_DIFFERENTIATION.md.

## Module 1: Accounts and workspaces
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M1-01 | Register / login (Argon2id, JWT) | done | `test_api.py::test_auth_flow`, password policy in `test_auth_hardening.py`; sign-up by emailed link that never reveals a taken address (`test_signup.py`, v1.171.0, checked in the browser) |
| M1-02 | Personal workspace created at sign-up | done | `test_api.py` |
| M1-03 | Team workspaces and invitations | done | `test_members.py` (invite accept, single use, expiry, escalation rules, last owner protected) |
| M1-04 | Roles (owner/admin/editor/viewer) | done | `test_api.py::test_quota_and_viewer_role`, `test_members.py` |
| M1-05 | Email verification, password reset, email change | done (dev mailer) | `test_auth_hardening.py`, `test_mfa_email.py`; real sending through Gmail SMTP (app password, STARTTLS on 587) checked on 22 Dec 2026: a test message was accepted and arrived in the owner's inbox |
| M1-06 | Social sign-in (Google/GitHub) | not-started | needs OAuth app registrations (account creation: ask first) |
| M1-07 | Sessions: refresh rotation, logout, logout everywhere | done | `test_auth_hardening.py` (rotation, replay detection, hashed storage); native apps keep the refresh token in the OS keychain (`test_native_auth.py`, v1.123.0) |
| M1-08 | Usage limits (storage quota, monthly exports) | done | `test_api.py::test_quota_and_viewer_role`, `test_render.py::test_failed_job_not_counted_and_validation` |
| M1-09 | Plans (config-driven tiers) | partial | `Plan` table and limits; admins edit limits and move workspaces between plans (v1.89.0); no billing |
| M1-10 | Audit log | done | written for auth, broadcast, privacy and transcript events; checked in several tests |
| M1-11 | Admin UI for plans/quotas | done | `/admin` page, `test_admin.py` (3 tests), `lib/admin.test.ts`; admins are set from the command line (`python -m app.admin grant EMAIL`) |
| M1-12 | Two-step sign-in (TOTP + recovery codes) | done | `test_mfa_email.py`; setup QR code (`test_qr.py` decodes it to the authenticator link and key, v1.172.0, seen on the account page) |
| M1-13 | Privacy: data export, account and workspace deletion, retention purge | done | `test_privacy.py`, `test_project_trash.py` |

## Module 11: Media library
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M11-01 | Upload with size limit and type sniffing | done | `test_api.py::test_upload_rules` |
| M11-02 | Duplicate detection (SHA-256 per workspace) | done | `test_api.py` |
| M11-03 | Metadata probe (duration, size, audio) | done | `test_render.py::test_probe_on_upload` |
| M11-04 | Search, filter, sort, tags | partial | name and tag search, kind filter, sort (`media.test.ts`), tags API with rename/remove everywhere (`test_asset_tags.py`); no folders |
| M11-05 | S3-compatible storage | partial | storage interface with the local implementation only |
| M11-06 | Chunked, resumable uploads | done | `test_uploads.py` |
| M11-07 | Thumbnails, waveforms, proxies | done | `test_render.py::test_thumbnail_and_waveform`, `test_proxy_generated_for_large_video` |

## Module 3: Editor
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M3-01 | Multitrack timeline (video/audio/text), trim, split, ripple, snapping | done | `timeline.test.ts`; PROJECT_STATUS 1.17-1.35 |
| M3-02 | Export MP4 / MP3 / WAV, presets, hardware encode, range export | done | `test_render.py`, `test_audio_export.py`, `test_range_export.py` |
| M3-03 | Transitions (crossfade, fades), smooth audio joins | done | `test_render.py`, `test_join_fades.py` |
| M3-04 | Effects: crop/rotate/flip, colour, keyframes, reverse, freeze, speed and speed ramps | done | `test_fx.py`, `timeline.test.ts` |
| M3-05 | Fill frame, blurred-background fit | done | `test_fill_frame.py` |
| M3-05b | Workspace intro and outro clips | done | `test_bookends.py` (choose, 60 s limit, images and other workspaces refused, deleted file shows none); `lib/bookends.test.ts` (2 tests: everything moves later, markers and marks too, not added twice, audio bookends, locked tracks, 1 hour limit); v1.174.0, exported and checked frame by frame |
| M3-06 | Green screen | done | `test_chromakey.py` (incl. despill, v1.100.0), preview keying and colour Detect `lib/chromakey.test.ts` (v1.98.0–v1.99.0; synthetic backdrops only) |
| M3-07 | Titles with outline and shadow | done | `test_text_style.py`, `test_render.py::test_text_clip_burned_in` |
| M3-08 | Audio: volume points, enhance, ducking | done | `test_volume_keys.py`, `test_render.py::test_enhance_audio_only_when_asked`, `test_ducking_graph`; preview enhance `lib/enhance.test.ts` (v1.101.0, approximate) |
| M3-09 | Multi-select, group edit, copy/paste, box select | done | `timeline.test.ts` |
| M3-10 | Markers and MP4/MP3 chapters | done | `test_chapters.py`, `test_range_export.py`, `timeline.test.ts` |
| M3-11 | Project management: duplicate, rename, trash and restore, search/sort | done | `test_projects_manage.py`, `test_project_trash.py`, `projects.test.ts` |
| M3-12 | Live compositing in the preview (all layers mixed) | partial | the preview mixes every audio track, with ducking approximated (v1.91.0, `previewAudio` test); video draws up to 4 layers, down to the first that covers the frame (v1.97.0, `previewLayers` test); only those layers' own sound plays |
| M3-13 | Colour grading LUTs, motion tracking | not-started | |

## Module 2: Live studio
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M2-01 | Self-hosted LiveKit room, host and guest links | partial (spike) | `test_studio.py`; media only tested on localhost |
| M2-02 | Output to custom RTMP | partial | `test_broadcast.py` against a fake Egress; v1.136.0: one failing destination no longer stops the others, and a stream Egress stops for lack of CPU is explained (both seen live against the local test receiver); never exercised against a real platform |
| M2-03 | Scenes, overlays, logo | done | `test_stage.py`; scene thumbnails `lib/stage.test.ts` (v1.107.0); scene hotkeys 1–9 (v1.108.0); rename, duplicate and reorder scenes (`test_stage.py`, v1.135.0, checked in a live room); background image, full-frame overlay and countdown (v1.137.0; countdown seen in a recorded stream); workspace brand kits (`test_stage.py`, v1.138.0, checked in a live room); QR code on the stream (`test_qr.py` decodes the served PNGs with zxing-cpp; v1.170.0, decoded from a frame of a real local 720p broadcast) |
| M2-03b | Play a video or audio clip on the stream (intro, outro, trailer) | done | `test_stage_clip.py` (signed address, Range seeking, forged/image signatures refused, audio, other workspaces refused); `lib/stage.test.ts` and `lib/commands.test.ts` ("roll the intro", "stop clip"); v1.175.0, seen and heard on a real local broadcast |
| M2-03c | Rundown: the show's steps written ahead, each a line of director commands, run in order with Next | done | `test_rundown.py` (ids, shared place, edits that keep or reset the place, limits, other accounts refused; saved scenes never replay a clip); `lib/commands.test.ts` (unknown commands block, show-time gaps warn, steps build on each other); v1.176.0, used in a live studio |
| M2-03d | Custom layouts drawn by the host (boxes for people and a shared screen) | done | `test_custom_layout.py` (boxes checked and rounded, outside/too small/too many/unknown refused, no boxes falls back to grid, kept in scenes); `lib/customlayout.test.ts` (filling order, screen box, banner room, shared-state checks, drag and size maths, director); v1.178.0, seen on a real local stream |
| M2-03e | Studio templates: save a studio's scenes, rundown and custom layout for the workspace and load them into another studio | done | `test_studio_templates.py` (nothing-to-save refused, same name updates, load gives fresh ids, the rundown starts at the top, the live stage is untouched, live banners never carried, other workspaces refused, delete); v1.179.0, saved and loaded between two studios in the browser; v1.180.0 a new studio can start from one on the dashboard (`test_new_studio_from_a_template`: workspace list, missing template creates nothing, other workspaces refused) |
| M2-04 | Recording to the library | done | `test_recordings.py` (mixed audio and video only) |
| M2-04b | Pause and resume a cloud recording (one file in the library) | done | `test_recordings.py` (pieces in their own files and joined, pauses left out of length and cost, a failed resume stays paused, the emergency stop imports a paused recording); `lib/recording.test.ts`; v1.177.0, recorded through the real Egress |
| M2-05 | Chat, polls, Q&A, screen-share UI, waiting room | partial | screen-share buttons in the studio; host/guest chat over the room data channel (`lib/chat.test.ts`, checked live with two tabs, v1.88.0; slow mode v1.103.0; blocked words v1.104.0; host's settings and Q&A remembered across a reload, `lib/hostmemory.test.ts`, v1.105.0; the poll too, v1.106.0); live polls (`lib/polls.test.ts`, checked live, v1.92.0); host chat moderation: delete a message, turn a guest's chat off (`lib/chat.test.ts`, checked live, v1.93.0); Q&A with upvotes (`lib/qa.test.ts`, checked live, v1.94.0); no waiting room |; waiting room and co-host links (`test_waiting_room.py`, `lib/lobby.test.ts`, v1.134.0: the guest's waiting, admitted and turned-away screens checked in the browser; the host's waiting-room panel seen in a live room (v1.135.0); the co-host's view inside a live room not yet seen)
| M2-09 | Webinars | done | Schedule an event on a studio (dashboard). Public page /e/{slug}: countdown, add to calendar, register with name and email (personal link emailed). When the host opens the doors, registered people watch the composed stage live as hidden, watch-only room members; ending sends them out; afterwards the page plays a replay picked from the library. Registrations list and CSV (`test_webinars.py`, `lib/webinar.test.ts`, v1.144.0; checked live: register, email in the outbox, watch 640x360 stage with sound, host doesn't see the viewer, end, replay with seeking) |
| M2-21 | Calendar links for webinars | done | The event page offers Google, Outlook.com, Microsoft 365 and .ics; the confirmation email carries a Google Calendar link. All use the public event page, never the personal link (`lib/webinar.test.ts`, `test_confirmation_email_has_a_calendar_link_without_the_secret`, v1.157.0; links checked on a live event page: times, page address, new tab. The calendar sites themselves weren't opened) |
| M2-20 | Webinar reactions | done | While watching live, viewers tap one of six emoji under the picture; everyone's reactions float up over the stage (checked every 2 s, own taps shown at once and not twice, bursts capped at 8 per kind) (`test_reactions`, `lib/webinar.test.ts`, v1.155.0; checked live in the browser: 2 own claps plus another viewer's 4 🎉 and 2 🔥 floated exactly once each) |
| M2-19 | Webinar audience chat | done | While a webinar is live, registered viewers (not the waiting list) chat on the event page with first names; the host reads along, replies as themselves and hides messages from an "Audience chat" panel in the studio; pages refresh every 3 s and drop hidden messages (`test_chat`, `lib/webinar.test.ts`, v1.154.0; viewer side checked in the browser with a second viewer and the host posting through the API: all three appeared, the host's highlighted, and a hidden message vanished from the open page in ~2 s. Studio panel checked in v1.158.0 with a signed-in host: the viewer's message showed, the host's reply posted, Hide worked) |
| M2-18 | Webinar waiting list | done | A full webinar takes sign-ups onto a waiting list (as many places as seats); waiting people see their place in line, get no live seat or reminders, and move up oldest-first, with a "You're in" email, when someone cancels or the host adds seats (`test_waiting_list`, v1.153.0; checked in the browser: joined a full one-seat event as number 1 in line, moved up when the seat was cancelled, email in the outbox and the open page switched to registered ~5 s later) |
| M2-17 | Cancel a webinar registration; 404 for missing events | done | "Cancel my registration" on the event page (and mentioned in the confirmation email) deletes the person's registration, questions, upvotes and poll votes and frees their place; links to events that don't exist now answer 404 with an "Event not found" page (`test_cancel_registration`, v1.152.0; checked in the browser on a one-seat event: full, cancelled, registration gone and the seat free; a missing event served 404) |
| M2-16 | Webinar replay email | done | Once a webinar has ended and has a replay, the background job emails each registrant once with their personal link: "Replay: …" with thanks to those who came live, "You missed it, but the replay … is ready" to the rest. Within 7 days of the end; a "Replay email" switch per webinar (`test_replay_ready_emails`, v1.151.0; checked live: the email reached the outbox ~36 s after the end and its link opened the replay in the browser) |
| M2-15 | Webinar polls | done | Hosts write polls (2–6 answers) in the studio as drafts, open them, close them, or put the question and percentages in the stream's banner (kept up to date while shown); registered viewers vote on the event page (one vote, changeable while open) and see the results after voting or once closed (`test_polls`, `lib/webinar.test.ts`, v1.150.0; viewer side checked in the browser: no results before voting, 50/50 after, changed vote, locked when closed. Studio panel checked in v1.158.0: draft, open, live 2-vote 50/50 count, banner. That check found polls and questions fighting over the banner, fixed in v1.158.0) |
| M2-14 | Webinar attendance stats | done | The event page reports every 30 s while someone watches live or the replay plays (and once when they stop); the server adds the time since the last report (gaps over 45 s count nothing). Hosts get per-webinar stats (came live, average live minutes, replay views and minutes, watching now) and per-person minutes in the list and CSV (`test_watch_time_and_attendance_stats`, v1.149.0; watched live from the event page: ~1 min counted, watching now 1, then 0 right after Leave. Dashboard line checked in v1.158.0: "2 watching now · 2 came live (avg 1 min)" and live 1 min per person in the list) |
| M2-13 | Link previews for event pages | done | Shared /e/{slug} links carry the webinar's title, host, time (UTC) or "Live now"/"Replay" and description as page title, Open Graph and Twitter tags, plus a generated 1200x630 picture (next/og, no new package); event pages ask search engines not to index them (`lib/webinar.test.ts`, v1.148.0; checked by fetching the page and picture as a link previewer would, and in the browser) |
| M2-12 | Webinar emails in the reader's time zone | done | The event page sends the registrant's UTC offset at the event's start (daylight saving included) and the browser's zone name; confirmation and reminder emails show the time in it ("Thursday 01 July 2027, 12:00 EDT"), UTC without it (`test_webinars.py`, `lib/webinar.test.ts`, v1.147.0; checked live in a Toronto-time browser: a July event at 16:00 UTC came out as 12:00 EDT, matching the page) |
| M2-11 | Webinar reminder emails | done | A background job emails each registrant a day before ("Tomorrow" / "Later today") and about 15 minutes before ("Starting soon"), each once per start time, with their personal link; moving the start sends them again; a host switch turns them off (`test_webinars.py`, v1.146.0; checked live: the job sent "Starting soon" a minute after a webinar 12 minutes out was made, once, and the link opened the page signed up) |
| M2-10 | Webinar audience questions | partial | Registered viewers ask and upvote on the event page (first names shown); the host's studio has an Audience questions panel to mark answered, hide, or show a question in the stream banner ("Ada asks: …"), restoring the banner after (`test_webinars.py`, `lib/webinar.test.ts`, v1.145.0; checked live: asking, upvoting, the banner reaching the viewer's live view and going back, answered status. The host panel itself wasn't seen in the browser: the browser's sign-in was lost and it was exercised through the same API calls) |
| M2-08 | Auto-director (rule-based) | done | "Follow the speaker" features whoever is talking once they've held the floor 1.5 s, at most one cut every 4 s; silence keeps the shot; choosing a person by hand turns it off (`lib/director.test.ts`, v1.142.0; checked live with two test tones: cut 2.1 s after the host started, once). Test tone microphone option for trying a studio without a microphone |
| M2-08b | Typed production director (rule-based) | done | `lib/commands.test.ts` (4 tests: layouts, people by name or unique prefix, graphics, countdown, QR, all-or-nothing chains, scenes by name, polite and punctuated commands); v1.173.0, checked in a live studio including undo back to the starting look |
| M2-07 | Local per-participant recording | partial | each browser records its own camera and microphone (WebM) and uploads it in chunks while the host's take is on; files land in the library with a duration written by FFmpeg (`test_local_recording.py`, `lib/localrec.test.ts`, v1.139.0; host and a guest recorded in a live room with the test pattern, the guest leaving midway still saved). "Edit together" opens a take as one project with everyone side by side, each starting when they started recording (v1.140.0; two people lined up within 20 ms in the editor). After a reload the server saves what had arrived and recording carries on in a new file; Edit together puts a person's pieces on one track (v1.141.0, a reload checked in a live room). Not yet: a real camera and microphone |
| M2-06 | Studio device controls | partial | camera, microphone and speaker choice, mic level meter, noise suppression / echo cancellation / automatic gain switches, mirrored self-view; remembered per browser (`lib/devices.test.ts`, v1.133.0). Controls checked in the browser pane, and the in-room Devices panel seen in a live room (v1.135.0); the live meter, speaker switching and the switches' effect on a real microphone not yet checked (the test browser blocks microphones) |

## Modules 4, 6, 7, 8: AI
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M6-01 | Transcription and captions (faster-whisper, English) | done | `test_transcripts.py`, `captions.test.ts`; multilingual postponed by the owner |
| M6-02 | Edit by transcript, remove silences, remove fillers | done | `test_transcripts.py` |
| M6-03 | Text to speech, voice cloning | not-started | needs a model download (ask first) |
| M6-04 | Highlight finder and shorts | done | "Find highlights" in the editor's Captions panel suggests 15-60 s stretches that could stand alone (clean start and end, a hook, energy, few um/uh), each with its reasons. "Make a vertical short" / "Make a clip" opens a new project with just that part and short word-timed captions (`test_highlights.py`, v1.143.0; checked live on a 42 s spoken talk: found the 32 s tips section, exported a 1080x1920 MP4 whose captions fit). Rules, not an AI service |
| M4-01 | AI video generation | blocked | no capable GPU on this machine; cloud GPU would cost money (ask first) |
| M7/M8 | Repurposing, AI director | not-started | |

## Modules 5, 9: Templates and graphics
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M9-01 | Thumbnail maker (frame plus title) | done | `test_thumbnails.py` |
| M5-01 | Template schema and library | partial | workspace project templates (save a project as a template, start projects from it): `test_templates.py`; 4 built-in starters (vertical short, YouTube, podcast, square): `test_starters.py`; no sharing across workspaces |

## Module 10: Publishing
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M10-01 | Publish to YouTube/TikTok via official APIs | not-started | needs developer accounts (ask first) |

## Cross-cutting
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| X-01 | Cost dashboard and spend caps | partial | per-control status in RESOURCE_USAGE_MODEL.md; spending limit and emergency stop built (`test_guard.py`, v1.125.0); per-unit costs and cost per workspace (`test_unit_costs.py`, v1.126.0); longest export per plan and a time limit on running exports (`test_render.py`, v1.127.0); spending alerts emailed to admins (`test_guard.py`, v1.128.0); export queue priority by plan (`test_queue.py`, v1.129.0); opt-in recording retention per workspace (`test_recording_retention.py`, v1.132.0); admin cost dashboard: activity by month, cost at configured rates, projection against the budget (`test_costs.py`, v1.90.0); per-workspace plan limits act as caps; no automatic platform-wide spend cap |
| X-02 | Desktop app (Tauri 2) | partial | development shell on Windows 11 (`apps/desktop`, 6 Rust tests, v1.130.0): native window, starts or reuses the local API and web app, stops what it started; native notification when an export ends (v1.131.0); to build: packaged Python/Node sidecars, more native commands (files, keychain), updater, installer; signing certificates and a Mac needed for releases. Plan: DESKTOP_ARCHITECTURE.md, DESKTOP_INSTALLATION.md. Nothing desktop-specific counts as done until tested on real Windows and macOS |
| X-06 | Hardware compatibility check and processing modes | done | `test_hardware.py` (rules, real machine, access); "This computer" on the account page, checked in the browser on Windows 11 / Intel UHD 620 (v1.124.0); AMD encoder added to the export fallback chain (not tested on AMD hardware); not yet run on macOS |
| X-03 | Mobile app (Expo) | not-started | backend groundwork done: native sign-in and the shared API contract `packages/api-contract/openapi.json` kept in sync by `test_contract.py` (v1.123.0); plan in MOBILE_ARCHITECTURE.md; the app itself needs new packages and Android/iOS tooling (ask first) |
| X-04 | Database migrations (Alembic) | done | `test_migrations.py` (latest 0011) |
| X-05 | Disk sweep (orphaned files, cache size cap) | done | `test_sweep.py` |
