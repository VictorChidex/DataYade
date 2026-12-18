# Technical Risks

Reviewed at v1.122.0. Likelihood and impact are rough (H / M / L). Findings from real tests are marked **found**.

| # | Risk | L | I | Mitigation / status |
|---|---|---|---|---|
| R1 | **Guests on other networks can't connect** (NAT, firewalls). Everything live is tested on one machine. | H | H | Needs a public LiveKit with TURN (TLS on 443). Cloud step; budget a small VPS. Until then, documented as "localhost only". |
| R2 | **One failing destination stalls the whole multistream** (**found**: LiveKit Egress stalls every output when one RTMP target drops, and can report a re-added output as active while sending nothing). | H | M | The whole stream restarts with backoff (right away, 10 s, 30 s); silent failures are detected. Per-destination reconnect was tried and rejected. A relay (MediaMTX fan-out) per destination would isolate failures; it costs CPU. |
| R3 | **Egress is CPU-heavy** (headless Chrome + encoder per stream). | H | M | 720p default; one Egress per broadcast; metering of broadcast minutes; plan limits. |
| R4 | **Preview differs from the export** for some effects (approximations in the browser). | M | M | One timeline document; exports checked with real FFmpeg frames in tests; each approximation listed in KNOWN_ISSUES.md. |
| R5 | **FFmpeg licensing** (GPL builds with x264) if the app is ever redistributed. | M | H | Today FFmpeg is a user-installed tool, invoked as a process. Before a desktop installer: an LGPL build or hardware encoders, plus legal review. |
| R6 | **SQLite in dev vs PostgreSQL in production** behaving differently. | M | M | PostgreSQL-compatible SQL only; migrations tested (`test_migrations.py`). A real PostgreSQL run is still owed (Phase 10). |
| R7 | **In-process job queue** loses queued work on restart, and doesn't scale past one API process. | M | M | Job rows persist state; interrupted jobs are marked failed and can be retried. Move to a separate worker (Redis-backed) when deploying. |
| R8 | **Local recording sync**: browsers drift, chunks arrive late or never. | H | H | Not built yet. Plan: timestamps from a shared clock at start, chunked resumable uploads (already built), server-side alignment, and recovery tests before calling it done. |
| R9 | **AI generation costs** can grow fast and have no free tier at quality. | H | H | Nothing paid runs without the owner's go-ahead. Planned: per-job cost estimate before running, workspace caps, admin cost dashboard (built). |
| R10 | **Voice cloning abuse / impersonation.** | M | H | Not built. Plan: recorded consent statement matched to the voice, owner-only use, revocation that deletes the voice, audit log. |
| R11 | **Platform API approvals** (YouTube, Meta) take weeks and can be refused; limits change. | H | M | Adapters per platform; custom RTMP works without them. Accounts need the owner. |
| R12 | **Transcription speed** on this CPU (faster-whisper base.en) for long recordings. | M | L | Runs as a background job with progress; English only for now; larger models optional later. |
| R13 | **Large files in the browser** (memory). | M | M | Proxies and waveforms built server-side; media streamed, never loaded whole; resumable chunked uploads. |
| R14 | **Secrets leaking** (stream keys, API keys). | L | H | `.env` git-ignored; stream keys encrypted at rest; nothing secret reaches the frontend; signed short-lived media URLs. |
| R15 | **Scope**: the prompt describes many products' worth of work. | H | M | Phased roadmap; parity gaps first; status never overstated (FEATURE_PARITY.md). |
