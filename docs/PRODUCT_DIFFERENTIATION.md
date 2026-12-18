# Checklist B: Product Differentiation

What DataYade adds beyond StreamYard parity (see FEATURE_PARITY.md). Status and availability use the same terms. Reviewed at v1.122.0.

Each item has a user workflow and a measurable acceptance criterion. An item counts as done only when its criterion is met and recorded in PROJECT_STATUS.md.

| # | Capability | Status | Availability | User workflow | Acceptance criterion |
|---|---|---|---|---|---|
| B1 | Professional nonlinear editor | Verified | Functional | Import or record → arrange on video/audio/text tracks → trim, split, ripple, snap, keyframes, effects, transitions → export | Multitrack edit exported by FFmpeg matches the timeline: 180+ editor tests and render tests (`test_render.py`, `test_fx.py`, `test_range_export.py`) |
| B2 | Transcript-based editing | Verified | Functional | Transcribe → cut captions or single words, remove silences and fillers → the timeline follows | Cuts land on word edges (padded) across all tracks when asked; `test_transcripts.py`, `captions.test.ts` |
| B3 | Animated captions | Verified | Functional | Captions panel → full lines or 1–5 words → optional spoken-word highlight → export | Highlighted word changes in step with speech in a real export (`test_highlight.py::test_real_export_colours_the_word_being_said`) |
| B4 | Audio clean-up (enhance, ducking, de-click) | Verified | Functional | Clip panel → Enhance / Duck under voice | Export applies the chain only when asked (`test_render.py`) |
| B5 | Intelligent multi-format output | In development | Functional | One edit → 16:9, 9:16, 1:1, 4:5 with fill-frame or blurred fit | Done today: presets and fit modes. Missing: subject tracking (speaker-aware vertical reframing) |
| B6 | Unified media library | Verified | Functional | Uploads, recordings and exports in one library with tags, folders, search, duplicate detection | `test_api.py`, `test_asset_tags.py`, `media.test.ts` |
| B7 | Templates (project starters) | In development | Functional | Save a project as a template; start from built-in starters | `test_templates.py`, `test_starters.py`. Missing: studio scene templates, template editor, marketplace |
| B8 | AI production director | Not started | Not implemented | Studio → type "switch to two-person interview, show the guest's name" → see proposed stage change → approve (assistant mode) or let it apply (automation mode, only for allowed actions) | A natural-language command changes the stage correctly in ≥ 90% of a fixed test set of 30 commands. It never ends a broadcast, removes a participant or publishes. Every applied change can be undone. |
| B9 | Automatic content repurposing (AI Clips +) | Not started | Not implemented | Recording → "Find clips" → ranked moments with titles → review → each becomes a vertical captioned project | From a 20-minute recording: N candidate clips of the chosen length, each an editable project with captions. Nothing is published without approval. |
| B10 | AI voice (text to speech) | Not started | Not implemented (model download: ask first) | Type a script → choose a voice → add the narration to the timeline | Generated audio lands in the library and on a track, rendered locally with no paid service |
| B11 | Authorized voice cloning | Not started | Not implemented | Owner records a consent statement → voice is enrolled → used only in their workspace | No clone without a recorded, matched consent; revocation deletes the voice; every use is audit-logged |
| B12 | AI dubbing and translation | Blocked (owner: English only for now) | Not implemented | Transcript → translate → subtitles and/or dubbed track per language | Subtitles in 7 languages, timed to the original; RTL text displays correctly |
| B13 | AI video generation (text/image to video, B-roll, backgrounds) | Blocked | Needs API credentials or GPU | Describe a video → storyboard → generate scenes through a provider adapter → assemble → edit | At least one configured provider produces assets saved to the library. A capability registry shows each model's limits and cost. A provider failure falls back or explains. |
| B14 | AI motion graphics (titles, intros, lower thirds) | Not started | Not implemented | Pick or describe a style → animated title or intro made from templates and keyframes | Rendered by FFmpeg like any other title; editable afterwards |
| B15 | AI thumbnails | In development | Functional | Thumbnail maker from a frame plus title (`test_thumbnails.py`) | Missing: frame suggestion and title generation |
| B16 | Publishing with approval | Not started | Needs API credentials | Export → choose channels → captions and description → schedule → approve | Posts only after an explicit approval; failures are shown with retry |
| B17 | Cost-first operation | Verified | Functional | Admin cost dashboard, plan limits, usage metering | Projection against the budget (`test_costs.py`); everything runs locally with $0 of services |
| B18 | Privacy by design | Verified | Functional | Export my data, delete account or workspace, retention purge | `test_privacy.py` |

## Order of work (from DEVELOPMENT_ROADMAP.md)
B8 (AI director, rule-based first, no paid model), B9 (repurposing from transcripts), then B10 (with the owner's go-ahead for a model download). B12 and B13 wait for the owner's decisions recorded in DEVELOPMENT_ROADMAP.md.
