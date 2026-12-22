# Development Roadmap

Mapped onto the master build prompt's phases 0–10, with where each one stands at v1.122.0. Every phase ends with tests, a real check, updated docs (FEATURE_REGISTER.md, FEATURE_PARITY.md, PRODUCT_DIFFERENTIATION.md, PROJECT_STATUS.md, CHANGELOG.md, KNOWN_ISSUES.md), a commit and a push.

| Phase | Scope | State | What closes it |
|---|---|---|---|
| 0 | Discovery and planning documents | **Done**: PRD, FEATURE_PARITY, PRODUCT_DIFFERENTIATION, ARCHITECTURE, DATABASE_SCHEMA, this roadmap, TECHNICAL_RISKS, TESTING_STRATEGY | — |
| 1 | Foundation: auth, workspaces, projects, media library, storage, settings | **Done** (acceptance met: runs locally, sign-up, workspaces, projects) | All listed items done: activity history (v1.163.0), in-app notifications (v1.166.0), project types (v1.167.0) |
| 2 | Live studio | **Mostly done**: LiveKit studio, guest links, backstage, layouts, scenes, chat, polls, Q&A, screen share | Device controls (speaker, level meter, noise suppression, mirror), waiting room, co-hosts, scene duplicate/rename/reorder, custom layouts (done in v1.178.0). Guests across networks need a public server (cloud step) |
| 3 | Recording and multistreaming | **Partly done**: cloud recording, multistream RTMP with reconnect | Local per-participant recording with chunked upload and recovery, separate tracks, scheduled broadcasts (pause/resume of cloud recording done in v1.177.0). Platform OAuth adapters wait for developer accounts (owner decision) |
| 4 | Branding and templates | **Mostly done**: logo, lower third, banner, project templates, brand kits, background images, overlays, countdown, QR codes (v1.170.0), intro/outro clips (v1.174.0) | Brand kits, background images, overlays, intro/outro clips, countdown, QR codes, studio templates (scenes, rundown and custom layout reused across studios: done in v1.179.0), template editor |
| 5 | Professional video editor | **Done** (acceptance met: import a recording, edit, export without another tool) | Remaining extras: LUTs, motion tracking, GPU effects |
| 6 | AI studio | **Images: built for a local NVIDIA GPU** (v1.186.0, Stable Diffusion 1.5; not yet run on the GPU PC, see docs/GPU_PC_SETUP.md). AI voice, voice clean-up and GPU speech to text built (v1.187.0, not yet run with the real models). Video generation still blocked (6 GB is not enough). Transcription done | Provider layer with a capability registry and a clearly labelled "not configured" state can be built at $0; TTS waits for a model-download go-ahead |
| 7 | AI production director | **Started**: typed command director with undo (v1.173.0); rundown of steps run with Next (automation mode, v1.176.0); follow-the-speaker auto-director (v1.142.0) | Rule-based command interpreter over the stage (no paid model), assistant and automation modes, undo |
| 8 | Content repurposing | **Building blocks done** (transcripts, captions, vertical export) | Highlight finder and clip projects (done v1.143.0), approval stage (done v1.168.0), titles/descriptions (rule-based ideas done v1.169.0) |
| 9 | Webinars, analytics, collaboration | **Teams done**; webinars and analytics not started | Webinar registration and event pages (done v1.144.0+), per-broadcast analytics (broadcast history done v1.164.0; viewer counts need platform accounts), publishing calendar (webinars and broadcasts by month done v1.165.0; publishing to platforms needs accounts) |
| 10 | Hardening and cloud readiness | **Ongoing** (security hardening, migrations, sweep). Cloud plan written: CLOUD_ARCHITECTURE, CLOUD_COST_MODEL, SCALING_STRATEGY, DEPLOYMENT_GUIDE, RESOURCE_USAGE_MODEL | Postgres run, S3 storage adapter, containerised API, deployment docs, backup strategy |

## Order of the next work (the build loop follows this)
Chosen to close the largest StreamYard gaps first while costing $0 and needing no new accounts or downloads:

Cost controls come first (owner's cloud-cost requirement: no single user may run up uncontrolled cost before testers arrive), then the largest StreamYard gaps. All cost $0 and need no new accounts or downloads. Cost-control detail: RESOURCE_USAGE_MODEL.md.

0. **Cost controls:** (a) ~~per-unit costs on the admin dashboard~~ (done, v1.126.0); (b) ~~an admin spending limit that refuses new heavy jobs once the projection passes the budget, plus an emergency stop switch~~ (done, v1.125.0); (c) ~~maximum render duration per job~~ (done, v1.127.0) and ~~job priorities~~ (done, v1.129.0); (d) ~~configurable recording retention~~ (done, v1.132.0, opt-in per workspace); (e) ~~spending alerts to admins~~ (done, v1.128.0). Then, for the cloud: the R2 storage adapter, a separate worker process, a PostgreSQL test run (DEPLOYMENT_GUIDE.md step 1).
1. ~~**Studio device controls**~~ (done, v1.133.0; live-room check pending): speaker choice, mic level meter, noise suppression / echo cancellation / auto gain switches, camera mirror. Browser APIs only.
2. ~~**Waiting room and co-host role**~~ (done, v1.134.0; in-room panels not yet seen live): guests wait until admitted; a co-host can run the stage.
3. ~~**Scene management**~~ (done, v1.135.0): duplicate, rename, reorder scenes.
4. **Studio branding media** (background image, overlay and countdown done in v1.137.0; QR codes done in v1.170.0 with segno, scanned back from a live stream with zxing-cpp): background images, full-frame overlays, countdown, QR codes (QR needs a library or a small encoder: decide when there).
5. ~~**Brand kits**~~ (done, v1.138.0): saved colours, logo and lower-third styles applied to a studio in one step.
6. ~~**Local per-participant recording**~~ (done: v1.139.0 recording and chunked upload; v1.140.0 tracks lined up in one project; v1.141.0 recovery after a reload): MediaRecorder in each browser, chunks through the existing resumable upload, recovery after a reload, tracks aligned on the server.
7. **AI production director** (rule-based first: "Follow the speaker" done in v1.142.0), then **repurposing** (highlight finder from transcripts: done in v1.143.0, rule-based).
8. ~~**Webinars**~~ (done, v1.144.0: registration, event page, live watch, replay; audience questions added in v1.145.0; reminder emails added in v1.146.0; not yet: viewer chat, attendee analytics beyond who watched).

## Waiting on the owner
- Desktop app: Rust, Tauri and the MSVC build tools are installed (v1.130.0 shell); code-signing certificate (Windows) and Apple Developer Program + a Mac (macOS) for signed releases (DESKTOP_INSTALLATION.md).
- Mobile apps: new npm packages (Expo, LiveKit React Native and native modules), Android tooling (JDK, Android Studio) or an Expo account for cloud builds; Google Play and Apple Developer accounts for store releases (MOBILE_DEPLOYMENT.md).
- Platform developer accounts / OAuth apps (YouTube, Facebook, LinkedIn, Twitch) for destinations, comments and publishing.
- A paid AI generation provider, or a GPU, for text/image-to-video.
- Model downloads: a TTS model (Piper or Kokoro), a background-segmentation model for blur.
- Payment provider for billing.
- Cloud hosting (public LiveKit + TURN for guests on other networks).
- Multilingual work (postponed by the owner).
