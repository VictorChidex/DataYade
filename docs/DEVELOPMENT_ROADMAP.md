# Development Roadmap & Effort Estimate

Estimates are for a small senior team (≈4–6 engineers); a solo developer with an AI pair should multiply by ~3–5×. They are rough, not commitments.

| Phase | Scope | Team est. | Exit criteria |
|---|---|---|---|
| 0 | Discovery + docs | 1 wk | Docs reviewed ← **done (this commit)** |
| 1 | Monorepo, auth, workspaces, projects, media upload, quotas, dashboard | 3–4 wk | Local app runs, API tests green ← **in progress** |
| 2 | FFmpeg engine, import, playback, timeline foundation, export | 6–8 wk | Real media renders to MP4 |
| 3 | LiveKit studio, guests, scenes, RTMP, recording | 8–10 wk | Multi-device test passes |
| 4 | Advanced editor (keyframes, effects, captions, color) | 10–14 wk | Perf budget met on 1080p |
| 5 | AI studio, voice, transcription, repurposing, director | 10–12 wk | Cost controls verified |
| 6 | Templates + graphics | 6 wk | Template authoring + 20 originals |
| 7 | Desktop (Win/mac) | 6 wk | Signed installers (needs paid code-signing certs / Apple Developer — **requires your approval**) |
| 8 | Mobile (Android/iOS) | 8–10 wk | iOS builds need a Mac + Apple Developer account ($99/yr — **approval needed**) |
| 9 | Publishing + billing | 6 wk | OAuth app reviews (YouTube/Facebook) can take weeks |
| 10 | Hardening, load, beta | 6 wk | Security review, backups tested |

Total: roughly 70–85 engineer-weeks of calendar time for team-parallelized MVP across all surfaces; true feature parity with the named competitors is considerably more.

## Beta-gating
Ship a **narrow beta first** (accounts + library + editor + render + basic live RTMP) rather than waiting for all 11 modules.
