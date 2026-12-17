# Technology Decisions & Licensing Review

| Area | Choice | Why | License | Notes / risk |
|---|---|---|---|---|
| API | FastAPI + Pydantic | Typed, fast, OpenAPI for free | MIT | – |
| ORM/migrations | SQLAlchemy 2 + Alembic | Spec; DB portability | MIT | Alembic wired in Phase 1b; tables auto-created in dev for now |
| DB | SQLite (dev) → Postgres (Supabase free / self-host) | Zero-setup local | Public domain / PostgreSQL | Avoid SQLite-only SQL |
| Passwords | Argon2id (argon2-cffi) | Current best practice | MIT | – |
| Tokens | JWT (PyJWT), short-lived | Stateless clients | MIT | Refresh-token revocation pending |
| Web | Next.js + React + TS + Tailwind | Spec | MIT | – |
| Desktop | Tauri 2 | Small binaries, native APIs | MIT/Apache-2 | Needs Rust + WebView2; screen-capture parity spike needed |
| Mobile | Expo / React Native | Spec | MIT | Live broadcasting on mobile uses LiveKit RN SDK |
| WebRTC | LiveKit OSS (+Egress) | Self-hostable SFU | Apache-2.0 | Egress needs Chrome+FFmpeg; CPU heavy |
| Media | FFmpeg | Industry standard | **LGPL/GPL depending on build** | Use LGPL build (no x264/x265 GPL) for redistributed desktop app, or dynamically invoke a user-installed binary; HW encoders (NVENC/QSV/VideoToolbox) avoid GPL x264. Legal review before shipping. H.264/AAC have patent pool implications for distribution. |
| Transcription | faster-whisper (CTranslate2) | CPU-capable, local | MIT; Whisper weights MIT | Slow on this CPU for long media; use `small`/`base` |
| TTS | Piper / Kokoro | Local, free | MIT / Apache-2 | Check each voice model's license |
| Denoise | RNNoise / Demucs | Local | BSD / MIT | – |
| Video gen | Adapters only (Replicate/fal/Runway/self-host Wan, LTX) | No local GPU | per-provider | **Check model licenses (non-commercial clauses)** |
| Queue | DB-backed → Redis (RQ/arq) | No infra at start | – | – |
| Storage | Local FS → S3 API (Cloudflare R2) | R2 has free tier, no egress fees | – | Verify current free-tier limits before relying on them |
| Hosting | Cloudflare Pages/Workers | Free tier | – | FastAPI doesn't run on Workers: host API on a VPS or local tunnel for beta |
| Payments | Provider interface; Stripe adapter later | Avoid lock-in | – | Not before Phase 9 |

## Decisions that deviate from / refine the spec
1. **API hosting:** spec lists Cloudflare Workers + FastAPI; Workers cannot run FastAPI (Python workers are limited). Beta plan: API + workers on the developer machine via tunnel, or a ~$5/mo VPS.
2. **Supabase:** we use it as hosted Postgres only (no Supabase Auth) to keep auth portable.
3. **Python 3.15** is installed here (very new); pinned deps installed fine. CI should pin 3.12/3.13 for wheel availability on other machines.
4. **pnpm** not installed; use npm workspaces to avoid extra tooling.
