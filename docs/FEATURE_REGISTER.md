# Feature Register

Status values: `not-started` · `partial` · `done` (implemented AND covered by automated tests, plus a browser check where there is UI) · `blocked`.
Evidence points at the tests (in `apps/api/tests/` and `apps/web/lib/*.test.ts`) and the PROJECT_STATUS.md section that records how it was checked.
Last reviewed against the code: v1.202.0 (432 API tests, 287 editor tests, 10 desktop tests).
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
| M11-04 | Search, filter, sort, tags | partial | name and tag search, kind filter, sort (`media.test.ts`), tags API with rename/remove everywhere (`test_asset_tags.py`); folders, which can hold folders since v1.267.0 (`test_folders.py`, `projects.test.ts`) |
| M11-05 | S3-compatible storage | partial | storage interface with the local implementation only |
| M11-06 | Chunked, resumable uploads | done | `test_uploads.py` |
| M11-07 | Thumbnails, waveforms, proxies | done | `test_render.py::test_thumbnail_and_waveform`, `test_proxy_generated_for_large_video` |

## Module 3: Editor
| ID | Feature | Status | Evidence / notes |
|---|---|---|---|
| M3-01 | Multitrack timeline (video/audio/text), trim, split, ripple, snapping | done | `timeline.test.ts`; PROJECT_STATUS 1.17-1.35 |
| M3-02 | Export MP4 / MP3 / WAV, presets, hardware encode, range export | done | `test_render.py`, `test_audio_export.py`, `test_range_export.py` |
| M3-02b | Export loudness target (podcast -16, YouTube/social -14, TV -23 LUFS; remembered per browser) | done | `test_exports_can_be_levelled_to_a_loudness_target` (real FFmpeg, measured with EBU R128), `lib/prefs.test.ts`; v1.190.0 editor check: a podcast MP3 export measured -16.1 LUFS, true peak -1.8 dBFS |
| M3-02c | MP3 cover art and artist / show name tags | done | `test_mp3_cover_art_and_artist` (real FFmpeg, checked with ffprobe), `lib/prefs.test.ts`; v1.191.0 editor check: the MP3 carried the chosen image as its cover, the artist and the project name as title |
| M3-03 | Transitions (crossfade, fades), smooth audio joins | done | `test_render.py`, `test_join_fades.py` |
| M3-04 | Effects: crop/rotate/flip, colour, keyframes, reverse, freeze, speed and speed ramps | done | `test_fx.py`, `timeline.test.ts` |
| M3-04b | Reverse clips up to 10 minutes long (pieces on disk above 10 s) | done | `test_long_reverse_goes_through_pieces_on_disk` (14 s, colours and a rising tone checked backwards), `timeline.test.ts`; v1.193.0 editor check: a 30 s reversed export of a real studio recording matched the source played backwards |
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
| M2-03c | Rundown: the show's steps written ahead, each a line of director commands, run in order with Next | done | `test_rundown.py` (ids, shared place, edits that keep or reset the place, limits, other accounts refused; saved scenes never replay a clip); `lib/commands.test.ts` (unknown commands block, show-time gaps warn, steps build on each other); v1.176.0, used in a live studio; v1.181.0 step lengths, notes and a show clock (`test_step_lengths_notes_and_the_show_clock`, `lib/rundown.test.ts`) |
| M2-03d | Custom layouts drawn by the host (boxes for people and a shared screen) | done | `test_custom_layout.py` (boxes checked and rounded, outside/too small/too many/unknown refused, no boxes falls back to grid, kept in scenes); `lib/customlayout.test.ts` (filling order, screen box, banner room, shared-state checks, drag and size maths, director); v1.178.0, seen on a real local stream |
| M2-03e | Studio templates: save a studio's scenes, rundown and custom layout for the workspace and load them into another studio | done | `test_studio_templates.py` (nothing-to-save refused, same name updates, load gives fresh ids, the rundown starts at the top, the live stage is untouched, live banners never carried, other workspaces refused, delete); v1.179.0, saved and loaded between two studios in the browser; v1.180.0 a new studio can start from one on the dashboard (`test_new_studio_from_a_template`: workspace list, missing template creates nothing, other workspaces refused) |
| M2-03f | Countdowns, clips, the rundown clock and the event-page countdown follow the server's clock | done | `test_server_time.py`; `lib/servertime.test.ts` (offset from a round trip, quickest sample wins); v1.182.0, on a real local stream with the host's clock 2 minutes fast |
| M2-03g | Rundown steps can move on by themselves when their minutes are up (one screen wins the move) | done | `test_steps_that_move_on_by_themselves`; `lib/rundown.test.ts` (autoMoveIn); v1.183.0, in a live studio: a 15 s step moved on at 15.04 s and changed the banner |
| M2-03h | Broadcast history: Show older (paging) and filters by studio and failed only | done | `test_broadcast_history_pages_and_filters` (every broadcast once, equal start times, other workspaces refused); v1.184.0, in the dashboard with 67 broadcasts |
| M2-03i | Broadcast history: search (studio, destination, platform, who, error) and a date range, with totals for what matches | done | `test_broadcast_history_search_and_time_range`, `lib/broadcasts.test.ts`; v1.192.0 browser check on 13 real broadcasts |
| M2-03i | Notifications when a broadcast stops on its own (failed or out of minutes); the bell in the editor and studio | done | `test_a_dropped_stream_reconnects_up_to_three_times`, `test_a_stream_is_ended_when_the_minutes_run_out_on_air`; `lib/notifications.test.ts`; v1.185.0, a real stream dropped (receiver stopped) and the studio bell showed it |
| M2-04 | Recording to the library | done | `test_recordings.py` (mixed audio and video only) |
| M2-04b | Pause and resume a cloud recording (one file in the library) | done | `test_recordings.py` (pieces in their own files and joined, pauses left out of length and cost, a failed resume stays paused, the emergency stop imports a paused recording); `lib/recording.test.ts`; v1.177.0, recorded through the real Egress |
| M2-05 | Chat, polls, Q&A, screen-share UI, waiting room | partial | screen-share buttons in the studio; host/guest chat over the room data channel (`lib/chat.test.ts`, checked live with two tabs, v1.88.0; slow mode v1.103.0; blocked words v1.104.0; host's settings and Q&A remembered across a reload, `lib/hostmemory.test.ts`, v1.105.0; the poll too, v1.106.0); live polls (`lib/polls.test.ts`, checked live, v1.92.0); host chat moderation: delete a message, turn a guest's chat off (`lib/chat.test.ts`, checked live, v1.93.0); Q&A with upvotes (`lib/qa.test.ts`, checked live, v1.94.0); no waiting room |; waiting room and co-host links (`test_waiting_room.py`, `lib/lobby.test.ts`, v1.134.0: the guest's waiting, admitted and turned-away screens checked in the browser; the host's waiting-room panel seen in a live room (v1.135.0); the co-host's view inside a live room not yet seen)
| M2-09 | Webinars | done | Schedule an event on a studio (dashboard). Public page /e/{slug}: countdown, add to calendar, register with name and email (personal link emailed). When the host opens the doors, registered people watch the composed stage live as hidden, watch-only room members; ending sends them out; afterwards the page plays a replay picked from the library. Registrations list and CSV (`test_webinars.py`, `lib/webinar.test.ts`, v1.144.0; checked live: register, email in the outbox, watch 640x360 stage with sound, host doesn't see the viewer, end, replay with seeking) |
| M2-21 | Calendar links for webinars | done | The event page offers Google, Outlook.com, Microsoft 365 and .ics; the confirmation email carries a Google Calendar link. All use the public event page, never the personal link (`lib/webinar.test.ts`, `test_confirmation_email_has_a_calendar_link_without_the_secret`, v1.157.0; links checked on a live event page: times, page address, new tab. The calendar sites themselves weren't opened) |
| M2-20 | Webinar reactions | done | While watching live, viewers tap one of six emoji under the picture; everyone's reactions float up over the stage (checked every 2 s, own taps shown at once and not twice, bursts capped at 8 per kind) (`test_reactions`, `lib/webinar.test.ts`, v1.155.0; checked live in the browser: 2 own claps plus another viewer's 4 🎉 and 2 🔥 floated exactly once each) |
| M2-20b | Webinar reaction totals kept in the database (survive restarts) and shown with the attendance | done | `test_host_sees_reaction_totals` (totals after the in-memory taps are cleared, in the stats, removed with the webinar), `lib/webinar.test.ts`; v1.194.0 browser check: 5 taps on a live event page, API restarted, the dashboard showed "5 reactions (👏 3, 🎉 1, 🔥 1)" |
| X-PT1 | Production test run and API docs hidden in production | done | `test_api_docs_only_in_development`; `scripts/prod-check.py` (35 checks against a production-mode API); browser walk-through on the production build; docs/PRODUCTION_TEST_REPORT.md |
| X-PT2 | Exports interrupted by a server restart run again (once); waiting exports keep their place | done | `test_job_recovery.py` (requeue once then fail, half-made files removed, a file still in use doesn't stop the restart, a re-run gets its own file names, a real re-run checked and charged once); v1.196.0 browser check: API stopped mid-export of a 90 s 1080p video, restarted, the editor's export finished by itself |
| M3-60 | Export progress as a percentage with time left | done | `lib/exportProgress.test.ts`; v1.196.0 browser check: "Exporting 2% · about 10 min left" → "20% · about 3 min left" → "Export done: 100%" |
| M3-61 | Title fonts: 27 families in 5 kinds, bold and italic | done | `test_fonts.py` (font list, style files, unknown font refused, real exports differ by font, bold thicker, italic moved, highlighted captions use the font), `lib/fonts.test.ts`; v1.196.0 browser check: four fonts in the preview and in a frame of the exported 1080p video |
| M3-62 | Font library catalogue: 2,048 open-licence families, 159 classes, licences, search, filters, favourites, fonts on demand | done (phase 1 of 7) | `test_fontlib.py` (METADATA.pb reading, classes, font file checks, search and filters, favourites and recently used, download on first use, offline reclassify, search over 1,500 families), `test_fonts.py` (nearest library style, export with a library font); v1.197.0 browser check: 8 real families loaded and drawn, a real export in Creepster |
| M3-63 | Font Library screen and the editor's library picker: search, class groups, filters, sorting, live previews, compare, favourites, licence details; library fonts in titles | done (phase 2 of 7) | `lib/fontLibrary.test.ts` (query, keys and names, class groups, licence/styles/languages lines, compare, style notes), `lib/fonts.test.ts`; v1.198.0 browser check: library listed with previews, Horror filter, compare, details, editor picker search, Tangerine bold in the preview and in the exported frame |
| M3-64 | Title effects: 3D extrusion (depth, side colour, 6 directions), glow and neon, line spacing, ready-made looks | done (phase 3a of 7) | `test_text_effects.py` (geometry and validation, sides measured in colour and direction, glow halo wider at a bigger radius and absent before the title starts, line spacing exact), `lib/timeline.test.ts` (extrusion steps, CSS order, looks, apply-to-all); v1.199.0 browser check: Retro 3D and Neon pink exported, frames match the preview |
| M3-65 | Gradient titles (2–4 colours, top to bottom), Chrome, Gold and Sunset looks | done (phase 3b of 7) | `test_text_effects.py` (red above blue in a real export, no plain letters left showing, colour checks), `lib/timeline.test.ts` (CSS, looks, apply-to-all); v1.200.0 browser check: Gold exported, the frame matches the preview |
| M3-66 | Upload your own fonts (TTF, OTF, WOFF): checked, grouped into families, private to the workspace, used in previews and exports | done (phase 3c of 7) | `test_font_upload.py` (families from styles, WOFF unpacking, restricted / WOFF2 / damaged refused, other workspaces can't see or export with it, export, delete), `lib/fontLibrary.test.ts` (file checks before upload); v1.201.0 browser check: a WOFF uploaded, previewed, used on a title and exported |
| M3-76 | Text templates gallery (35 styled templates in 6 groups, multi-layer lower thirds and titles, restyle one title or a whole subtitle track) | done | `textTemplates.test.ts`; export of every template checked frame by frame in the browser (v1.212.0) |
| X-11 | Two-step sign-in right after a password change; separate website build folder for test copies (DY_NEXT_DIST) | done | `test_mfa_email.py::test_two_step_sign_in_works_right_after_a_password_change` (failed before the fix); second test pass: 77/79 API checks (2 = live-only chat, then checked live) and the browser walk in PROJECT_STATUS (v1.277.1) |
| X-10 | Font list downloaded on start when empty; exact name matches first; a brief API outage doesn't sign you out | done | `test_fontlib.py` (auto download on/off/offline, list size, name ranking), `retry.test.ts`, `fontLibrary.test.ts`; seen on a fresh scratch install: 2,048 families, "Inter" first; dashboard stayed signed in across an API restart (v1.277.0) |
| X-09 | Internal plan with no quotas (admin-assigned; spend limit and emergency stop still apply) | done | API test incl. emergency stop on an Internal workspace; web meter tests (v1.276.0) |
| X-08 | Daily automatic backup on local start (newest 5 kept, disk-space check) | done | scratch-folder tests of make/skip/prune/full disk; real runs made then skipped a backup (v1.275.1) |
| X-07 | Local use: one-click production start, backup and restore | done | run for real: start, editor in the browser, crash cleanup, busy-port refusal; backup and restore into a scratch folder matched byte for byte (v1.275.0); LiveKit and SMTP branches not exercised |
| M3-190 | Join a title with the next one on its track | done | `timeline.test.ts`; checked in the editor (v1.274.25) |
| M3-189 | Split a long title in two at a natural break | done | `timeline.test.ts`; checked in the editor (v1.274.24) |
| M3-188 | Too-fast titles underlined on the timeline | done | checked in the editor (v1.274.23) |
| M3-187 | Make every too-fast title readable at once | done | `timeline.test.ts`; checked in the editor (v1.274.22) |
| M3-186 | Title reading speed warning and Make readable | done | `timeline.test.ts`; checked in the editor (v1.274.21) |
| M3-185 | Tidy title text (spaces, punctuation, quotes) | done | `timeline.test.ts`; checked in the editor (v1.274.20) |
| M3-184 | Case buttons keep names and short acronyms | done | `timeline.test.ts`; checked in the editor (v1.274.19) |
| M3-183 | Change the case of titles (upper / lower / sentence / title) | done | `timeline.test.ts`; checked in the editor (v1.274.18) |
| M3-182 | Find & replace also renames chapter markers | done | `timeline.test.ts`; checked in the editor (v1.274.17) |
| M3-181 | Select every title matching the search | done | checked in the editor (v1.274.16) |
| M3-180 | Outline titles matching the search on the timeline | done | checked in the editor (v1.274.15) |
| M3-179 | Ctrl+F opens find & replace; Enter / Esc in the Find box | done | `shortcuts.test.ts`; checked in the editor (v1.274.14) |
| M3-178 | Replace the matches in one title, then go to the next | done | `timeline.test.ts`; checked in the editor (v1.274.13) |
| M3-177 | Step through the titles matching a search | done | `timeline.test.ts`; checked in the editor (v1.274.12) |
| M3-176 | Find & replace in titles and subtitles | done | `timeline.test.ts`; checked in the editor (v1.274.11) |
| M3-175 | Add a marker at the start of every clip on a track | done | `timeline.test.ts`; checked in the editor (v1.274.10) |
| M3-174 | Download a webinar's chat as CSV | done | `test_chat_transcript_csv`; checked on the dashboard (v1.274.9) |
| M3-173 | Download a webinar's audience questions as CSV | done | `test_questions_csv`; checked on the dashboard (v1.274.8) |
| M3-172 | Download a webinar's poll and quiz results as CSV | done | `test_poll_results_csv`; checked on the dashboard (v1.274.7) |
| M3-171 | Shift every marker from the playhead earlier or later | done | `timeline.test.ts`; checked in the editor (v1.274.6) |
| M3-170 | Clear all markers, or those in the In–Out range | done | `timeline.test.ts`; checked in the editor (v1.274.5) |
| M3-169 | Move markers by dragging on the ruler or to the playhead | done | `timeline.test.ts`; checked in the editor (v1.274.4) |
| M3-168 | Shift+click volume points on the timeline to tick them | done | checked in the editor (v1.274.3) |
| M3-167 | Move ticked volume points earlier or later together | done | `timeline.test.ts`; checked in the editor (v1.274.2) |
| M3-166 | Tick several volume points to set, nudge or delete them together | done | `timeline.test.ts`; checked in the editor (v1.274.1) |
| M3-165 | Review history per project | done | `test_project_review.py`, `review.test.ts`; checked in the browser (v1.274.0) |
| M3-164 | Quiz leaders on the dashboard's webinar card | done | `test_webinars.py`; checked in the browser (v1.273.2) |
| M3-163 | Quiz scores for viewers and a leaderboard for the host | done | `test_webinars.py`, `webinar.test.ts`; viewer side checked in the browser (v1.273.1) |
| M3-162 | Quiz polls in webinars (right answers shown once closed) | done | `test_webinars.py`, `webinar.test.ts`; checked in the browser (v1.273.0) |
| M3-161 | Count of cancelled webinar registrations on the dashboard | done | `test_webinars.py`; checked in the browser (v1.272.2) |
| M3-160 | Webinar word filter covers audience questions | done | `test_webinars.py`; checked in the browser (v1.272.1) |
| M3-159 | Emoji reactions on webinar chat messages | done | `test_webinars.py`, `webinar.test.ts`; checked in the browser (v1.272.0) |
| M3-158 | Workspace setting: exports need approval | done | `test_project_review.py`, `review.test.ts`; checked in the browser (v1.271.0) |
| M3-157 | Plan a webinar from a calendar day | done | `calendar.test.ts`; checked in the browser (v1.270.1) |
| M3-156 | Move a webinar by dragging it on the calendar | done | `calendar.test.ts`; checked in the browser (v1.270.0) |
| M3-155 | Replies in webinar chat | done | `test_webinars.py`, `webinar.test.ts`; viewer side checked in the browser (v1.269.1) |
| M3-154 | Webinar chat word filter | done | `test_webinars.py`; checked in the browser (v1.269.0) |
| M3-153 | Webinar polls with more than one answer | done | `test_webinars.py`, `webinar.test.ts`; viewer side checked in the browser (v1.268.0) |
| M3-152 | Folders inside folders (projects and media) | done | `test_folders.py`, `projects.test.ts`; checked in the browser (v1.267.0) |
| M3-151 | Template and starter previews | done | `templatePreview.test.ts`, `test_starters.py`; checked in the browser (v1.266.0) |
| M3-150 | Caption style keeps the shadow angle | done | `captions.test.ts`; checked in the browser (v1.265.1) |
| M3-149 | Title shadow at any angle | done | `test_highlight.py`, `timeline.test.ts`; checked in the browser (v1.265.0) |
| M3-148 | Per-kind notification settings | done | `test_notifications.py`; checked in the browser (v1.264.0) |
| M3-147 | Clickable links in webinar and studio chat | done (component checked in the browser; not inside a live chat) | `linkify.test.ts` (v1.263.2) |
| M3-146 | Activity history lists renames and uploads | done | `test_activity.py`, `activity.test.ts`; checked in the browser (v1.263.1) |
| M3-145 | Activity history: filter by kind and person, search | done | `test_activity.py`, `activity.test.ts`; checked in the browser (v1.263.0) |
| M3-144 | Album / series tag in exports | done | `test_audio_export.py`, `prefs.test.ts`; checked in the browser (v1.262.0) |
| M3-143 | Range button on each marker | done | `timeline.test.ts`; checked in the browser (v1.261.4) |
| M3-142 | Shift+X: range to the section between markers | done | `timeline.test.ts`; checked in the browser (v1.261.3) |
| M3-141 | Dip several selected clips at once | done | `timeline.test.ts`; checked in the browser (v1.261.2) |
| M3-140 | Dip a clip's sound between In and Out | done | `timeline.test.ts`; checked in the browser (v1.261.1) |
| M3-139 | Thumbnail zoom into part of the frame | done | `test_fill_frame.py`; checked in the browser (v1.261.0) |
| M3-138 | Own caption style keeps shadow softness, direction and strength | done | `captions.test.ts`; checked in the browser (v1.260.4) |
| M3-137 | Own caption style saved from a title (account) | done | `captions.test.ts`, `prefs.test.ts`; checked in the browser (v1.260.3) |
| M3-136 | Per-pause amount to leave in Remove silences | done | `timeline.test.ts`; checked in the browser (v1.260.2) |
| M3-135 | Chapter list for the In/Out range | done | `timeline.test.ts`; checked in the browser (v1.260.1) |
| M3-134 | Gradient titles at any angle | done | `test_text_effects.py`, `test_gradient_direction.py`, `timeline.test.ts`; checked in the browser (v1.260.0) |
| M3-133 | Title / caption shadow direction and strength | done | `test_highlight.py`, `timeline.test.ts`; checked in the browser (v1.259.0) |
| M3-132 | Adjustable fade at audio cuts (12 / 50 / 150 ms) | done | `test_join_fades.py`, `timeline.test.ts`; checked in the browser (v1.258.2) |
| M3-131 | Fill-frame pan with a smooth start and stop | done | `test_fill_frame.py`, `timeline.test.ts`; checked in the browser (v1.258.1) |
| M3-130 | Fill frame pans to a second focus (Ken Burns) | done | `test_fill_frame.py`, `timeline.test.ts`; checked in the browser (v1.258.0) |
| M3-129 | Speed ramp curve and "All tracks follow" remembered on the account | done | `prefs.test.ts`; checked in the browser (v1.257.1) |
| M3-128 | Thumbnail outline / shadow colour | done | `test_thumbnails.py`, `prefs.test.ts`; checked in the browser (v1.257.0) |
| M3-127 | Thumbnail maker remembers its choices on the account | done | `prefs.test.ts`; checked in the browser (v1.256.1) |
| M3-126 | Thumbnail text look: box, outline or shadow | done | `test_thumbnails.py`; checked in the browser (v1.256.0) |
| M3-125 | Thumbnail text left / centred / right | done | `test_thumbnails.py`; checked in the browser (v1.255.0) |
| M3-124 | Overshoot in three sizes; keyframes with left-out settings no longer crash the editor | done | `test_fx.py`, `timeline.test.ts`; checked in the browser (v1.254.0) |
| M3-123 | Blurred backdrop colour tint | done | `test_fill_frame.py`; checked in the browser (v1.253.0) |
| M3-122 | Thumbnail subtitle in its own colour | done | `test_thumbnails.py`; checked in the browser (v1.252.0) |
| M3-121 | Dashboard choices follow the account; caption style no longer reset by other pages | done | `prefs.test.ts`; checked in the browser (v1.251.1) |
| M3-120 | Editor preferences follow the account | done | `test_editor_prefs.py`, `prefs.test.ts`; checked in the browser (v1.251.0) |
| M3-119 | 40-step speed ramps; impossible step counts refused | done | `timeline.test.ts`; checked in the browser and an export (v1.250.3) |
| M3-118 | Markers in any colour | done | `timeline.test.ts`; checked in the browser (v1.250.2) |
| M3-117 | Ducking sensitivity: soft, normal or loud voice | done | `test_render.py` (real WAV export); checked in the browser (v1.250.1) |
| M3-116 | Ducking depth: light, usual or deep | done | `test_render.py` (real WAV export), `timeline.test.ts`; checked in the browser (v1.250.0) |
| M3-115 | Darker blurred backdrop | done | `test_fill_frame.py`; checked in the browser (v1.249.2) |
| M3-114 | Adjustable backdrop blur for the blurred-copy fit | done | `test_fill_frame.py`; checked in the browser (v1.249.1) |
| M3-113 | Other tracks can follow a speed ramp | done | `timeline.test.ts`; checked in the browser (v1.249.0) |
| M3-112 | Speed ramps that change late or early | done | `timeline.test.ts`; checked in the browser (v1.248.0) |
| M3-111 | Boxed spoken-word captions keep glow, 3D sides and soft shadows in the export | done | `test_highlight.py`; checked in the browser against an export frame (v1.247.0) |
| M3-110 | Shadow colour and softness for titles and captions | done | `test_highlight.py`, `captions.test.ts`; checked in the browser against an export frame (v1.246.0) |
| M3-109 | Spoken-word captions move sideways and turn (angle and angle keyframes), in the preview and the export | done | `test_highlight.py`, `timeline.test.ts`; checked in the browser against an export frame (v1.245.0) |
| M3-108 | Keyframe move shapes: steady, smooth, speed up, slow down, overshoot (clips and title turns) | done | `test_fx.py`, `timeline.test.ts`; checked in the browser against an export frame (v1.244.0) |
| M3-107 | Line spacing on captions that highlight the spoken word, in the export | done | `test_highlight.py`; checked in the browser against an export frame (v1.243.0) |
| M3-106 | 3D sides (shaded) on captions that highlight the spoken word, in the export | done | `test_highlight.py`; checked in the browser against an export frame (v1.242.0) |
| M3-105 | Glow (and outer glow) on captions that highlight the spoken word, in the export | done | `test_highlight.py`; checked in the browser against an export frame (v1.241.0) |
| M3-104 | Two-colour glow on titles (an outer halo colour) and a Neon duo look | done | `test_text_effects.py`, `timeline.test.ts`; checked in the browser against an export frame (v1.240.0) |
| M3-103 | Drag a selected video or picture on the preview, with its group | done | `timeline.test.ts`; checked in the browser (v1.239.0) |
| M3-102 | Burst title entrance (words pop in one by one), in the preview and the export | done | `test_canva_motion.py`, `timeline.test.ts`; checked in the browser against export frames (v1.238.0) |
| M3-101 | A grouped title dragged on the preview moves the group's video and pictures too | done | `timeline.test.ts`; checked in the browser (v1.237.0) |
| M3-100 | Group video, audio and picture clips (with titles or alone) | done | `timeline.test.ts`; checked in the browser (v1.236.0) |
| M3-99 | Shaded 3D titles: sides darken towards the back, in the preview and the export | done | `test_text_effects.py`, `timeline.test.ts`; checked in the browser against an export frame (v1.235.0) |
| M3-98 | Tab and Shift+Tab stay inside the font details panel | done | checked in the browser (v1.234.0) |
| M3-97 | Font details panel: dimmed backdrop, no scrolling behind, Esc and click-outside close it first, focus returns | done | checked in the browser on the font page and in the editor's picker (v1.233.0) |
| M3-96 | Radial gradients on titles (out from the middle), in the preview and the export | done | `test_gradient_direction.py`, `timeline.test.ts`; checked in the browser against export frames (v1.232.0) |
| M3-95 | A boxed title rising word by word brings its box in piece by piece in the preview, cut as the export cuts it | done | `timeline.test.ts` (`riseTiles`); checked in the browser against export frames (v1.231.0) |
| M3-94 | A boxed title fading letter by letter fades its box with the letters in the preview, through the export's mask | done | `timeline.test.ts` (`letterMask`); checked in the browser against export frames (v1.230.0) |
| M3-93 | Thumbnails taken mid-transition (or of looping, turning, highlighted titles) show the frame as it really is | done | `test_thumbnails.py`; checked in the browser (v1.229.0) |
| M3-92 | Thumbnail titles in any title font, bold, wrapped with the font's real widths | done | `test_thumbnails.py`; checked in the browser (v1.228.0) |
| M3-91 | Wipes in the preview have the export's soft edge (CSS masks with the export's stops) | done | `timeline.test.ts`; checked in the browser against export frames (v1.227.0) |
| M3-90 | Gradient titles keep their gradient in the preview while words rise and letters fade, as in the export | done | checked in the browser against export frames (v1.226.0) |
| M3-89 | Gradient titles keep their gradient through a wipe in the preview, as in the export | done | checked in the browser against export frames (v1.225.0) |
| M3-88 | Group and ungroup titles by hand (Ctrl+G / Ctrl+Shift+G, panel buttons); restyles never remove hand-grouped titles | done | `textTemplates.test.ts`; checked in the browser and in the saved project (v1.224.0) |
| M3-87 | A template's layers stay one group: a click on any of them, in the preview or on the timeline, picks up the set; click again for one, Alt-click for one at once | done | `textTemplates.test.ts` (`groupOf`); checked in the browser (v1.223.0) |
| M3-86 | Template gallery cards draw boxes the export's way (shared `useInk`) | done | checked in the browser on every boxed card (v1.222.0) |
| M3-85 | Title boxes in the preview are the export's size (letters' measured ink plus padding, one box round several lines) | done | `timeline.test.ts` (`measureInk`, `exportBox`, `boxBlockCss`); measured in the browser against 720p exports (v1.221.0) |
| M3-84 | Gradients on titles of several lines spread over the whole block in the preview, as in the export (titles without a box) | done | checked in the browser against the export, overlay measured line by line (v1.220.0) |
| M3-83 | Gradient titles run down, across or diagonally, the same in the preview and the export | done | `test_gradient_direction.py` (real exports), `test_text_effects.py` (`gradient_line`), `timeline.test.ts`; checked in the browser (v1.219.0) |
| M3-82 | Titles saved without some settings open with the export's defaults, so the preview matches the export | done | `timeline.test.ts`, `test_canva_motion.py` (editor and server defaults compared); checked in the browser (v1.218.0) |
| M3-81 | Restyling a title again replaces the layers the earlier template gave it; template layers remember their title (`Clip.group`), through save, copy and paste | done | `textTemplates.test.ts`, `test_canva_motion.py`; checked in the browser (v1.217.0) |
| M3-80 | Restyling one title with a multi-layer template adds the template's other layers round it, selected with it | done | `textTemplates.test.ts` (`restyleWithLayers`); checked in the browser (v1.216.0) |
| M3-79 | Spoken-word captions come in and go out (fade, slide, pop, stomp, bounce, flicker, blur), in the preview and the export | done | `test_highlight.py` (ASS events, real export), `timeline.test.ts` (`asCaption`); checked in the browser against the export (v1.215.0) |
| M3-78 | A template's layers are selected together when added; dragging one of several selected titles on the preview moves them all, keeping their spacing | done | `timeline.test.ts` (`dragTitles`); checked in the browser (v1.214.0) |
| M3-77 | Letter spacing, left/centre/right alignment, box colour, solidness and padding for titles | done | `test_canva_motion.py::test_spacing_alignment_and_coloured_boxes`, `timeline.test.ts` (v1.212.0) |
| M3-75 | Change a title's words right on the preview (click the selected title again, or double-click; Ctrl+Enter or click away keeps, Escape cancels) | done | `lib/timeline.test.ts` (`cleanTitleText`); v1.211.0 browser check |
| M3-74 | Resize a title by dragging a corner of its box (font size 8 to 400, about its centre, turned titles too) | done | `lib/timeline.test.ts` (`cornerSize`); v1.210.0 browser check: handles shown, size changed and saved |
| M3-73 | Titles move sideways as well as up and down (drag in any direction, Sideways slider); the selected title's box fits its text; the preview keeps the picture's shape | done | `test_canva_motion.py::test_titles_move_sideways`, `lib/timeline.test.ts` (`dragTitle`); v1.209.0 browser check |
| M3-72 | Letters fade in or out one by one; any title (turned ones too) can be dragged anywhere from top to bottom, switching its anchor as needed | done (phase 4c of 7) | `test_canva_motion.py::test_letters_fade_one_by_one`, `lib/timeline.test.ts` (`letterFades`, `dragPlace`); v1.208.0 browser check: preview and export match |
| M3-71 | Titles blur into focus coming in and out of focus going out | done (phase 4c of 7) | `test_canva_motion.py::test_blur_in_and_out`, `lib/timeline.test.ts`; v1.207.0 browser check: preview and export match |
| M3-70 | Titles rise in word by word (Canva's Ascend): each word fades in and comes up from below, one after another | done (phase 4c of 7) | `test_canva_motion.py::test_rise_word_by_word`, `lib/timeline.test.ts`; v1.206.0 browser check: preview and export match mid-rise |
| M3-69 | AI voice in many English accents: Piper voices (American, Canadian, English regions, Scottish, Welsh, Irish, Northern Irish, Australian, New Zealand, South African, Indian) beside Kokoro, picked by accent, local only; non-commercial second-language voices hidden by default; silent made-up captions dropped; audio track made when missing | done | `test_voice_accents.py` (6), `lib/aiaudio.test.ts`, `lib/timeline.test.ts`; Whisper base.en measured on 23 accent voices; v1.205.0 browser check: South African and Indian voiceovers made and placed |
| M3-68 | Canva-style wipes (line, circle, colour) for clips and titles; title animations line by line, stomp, bounce, tumble, neon flicker; breathe/sway/float; turning titles with an angle, a drag handle and angle keyframes | done (phase 4b of 7) | `test_rotation.py` (3), `test_canva_motion.py` (3), `lib/timeline.test.ts`; v1.204.0 browser check: preview and export match at six moments of a test project; comparison in `docs/CANVA_COMPARISON.md` |
| M3-67 | Transitions for video clips and titles (fade, slides, zoom/pop) and title animations (typewriter, word by word) | done (phase 4a of 7) | `test_transitions.py` (7 export tests measuring positions, sizes and typed letters), `lib/timeline.test.ts` (same curves in the preview); v1.202.0 browser check: all 12 in-styles match between preview and export; v1.203.0: Transitions section at the top of the clip panel and timeline markers checked in the browser, shorter title slides |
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
| M6-03 | Text to speech (AI voice, Kokoro-82M: 27 natural US and UK voices through sherpa-onnx on the CPU, with descriptions and "Good for" uses; numbers and unknown names read properly, v1.213.0); voice cloning | partial | `test_aiaudio.py` (stand-in engine), `lib/aiaudio.test.ts`; v1.187.0 browser check with a stand-in engine; **not yet run with the real model** (the setup script's test voiceover on the GPU PC is the first run); voice cloning not started (open models are non-commercial) |
| M6-03b | AI voiceover at the playhead in the editor ("+ Voiceover"; a selected title's words start the script) | partial | `lib/aiaudio.test.ts` (waiting for the job, starting script); v1.189.0 editor check with a stand-in voice: the clip landed on an audio track at the playhead time; **not yet run with the real model** |
| M6-05 | AI voice clean-up (DeepFilterNet 3) into a new copy of an audio or video file | partial | `test_aiaudio.py` (stand-in engine, real FFmpeg); v1.187.0 editor check with a stand-in engine on an audio file and a video; **not yet run with the real program** |
| M6-06 | Speech to text on an NVIDIA GPU (Whisper medium.en) | partial | `test_whisper_uses_the_gpu_only_when_pytorch_sees_one`; **not yet run on a GPU** (the setup script transcribes its test voiceover) |
| M6-04 | Highlight finder and shorts | done | "Find highlights" in the editor's Captions panel suggests 15-60 s stretches that could stand alone (clean start and end, a hook, energy, few um/uh), each with its reasons. "Make a vertical short" / "Make a clip" opens a new project with just that part and short word-timed captions (`test_highlights.py`, v1.143.0; checked live on a 42 s spoken talk: found the 32 s tips section, exported a 1080x1920 MP4 whose captions fit). Rules, not an AI service |
| M4-01 | AI video generation | blocked | no capable GPU on this machine; cloud GPU would cost money (ask first) |
| M4-02 | AI pictures from a text prompt (Stable Diffusion 1.5 on a local NVIDIA GPU) | partial | `test_images.py` (5 tests, stand-in engine); `lib/images.test.ts`; v1.186.0 browser check of the whole flow with a stand-in engine; **not yet run on a GPU**: done once `scripts/setup-gpu.ps1` passes on the GPU PC |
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
| X-06 | Hardware compatibility check and processing modes | done | `test_hardware.py` (rules, real machine, access); "This computer" on the account page, checked in the browser on Windows 11 / Intel UHD 620 (v1.124.0); AMD encoder added to the export fallback chain (not tested on AMD hardware); not yet run on macOS; v1.188.0 adds an "AI features" list (graphics card as PyTorch sees it, AI pictures, AI voice, voice clean-up, speech to text on the GPU), tested with stand-ins and checked in the browser on this PC (all "Not set up"), not yet seen on the GPU PC |
| X-03 | Mobile app (Expo) | not-started | backend groundwork done: native sign-in and the shared API contract `packages/api-contract/openapi.json` kept in sync by `test_contract.py` (v1.123.0); plan in MOBILE_ARCHITECTURE.md; the app itself needs new packages and Android/iOS tooling (ask first) |
| X-04 | Database migrations (Alembic) | done | `test_migrations.py` (latest 0011) |
| X-05 | Disk sweep (orphaned files, cache size cap) | done | `test_sweep.py` |
