# Cloud Architecture

Target architecture for deployment, starting with a ~10-tester beta and growing without a rewrite. What runs today is in ARCHITECTURE.md; local mode in LOCAL_DEVELOPMENT.md; the beta in BETA_DEPLOYMENT.md; later moves (including Azure and AWS) in PRODUCTION_MIGRATION.md. Nothing here has been deployed yet, and no paid service is used until the owner approves it.

## The twelve separable services
Each is behind an adapter or a network boundary, so it can be moved, replaced or scaled on its own.

| # | Service | Beta (≈10 testers) | Growth | Seam in the code today |
|---|---|---|---|---|
| 1 | Frontend | Cloudflare Pages (Next.js via its Workers/OpenNext adapter: verify the editor's client routes build there); Cloudflare Workers only for light functions such as webhook intake or signed-URL redirects | Same; CDN scales by itself | `apps/web`, talks to the API only through `NEXT_PUBLIC_API_URL` |
| 2 | Backend API | One small VPS, FastAPI behind Caddy (TLS) | Several stateless API containers behind a load balancer | `apps/api`; stateless except the in-process rate limiter and job queue (both replaced, see 11) |
| 3 | Database | Supabase PostgreSQL (free tier) | Supabase paid / managed Postgres with read replicas, then partitioning of usage and audit tables | SQLAlchemy + Alembic; `DATABASE_URL` |
| 4 | Authentication | DataYade's own auth (Argon2id, rotating refresh tokens, TOTP), data in Postgres | Same, or swap to Supabase Auth through an adapter if social sign-in at scale needs it | `security.py`, `routers/auth.py`. See the decision below |
| 5 | Real-time video | Self-hosted LiveKit on the VPS (or a second VPS) with TURN on 443 | LiveKit Cloud or a LiveKit cluster across regions (multi-node with Redis) | `livekit.py` (server API + tokens); URL and keys from settings |
| 6 | Recording | LiveKit Egress next to LiveKit; files go to storage | Egress pool scaled by queue length; local per-participant recordings upload straight to storage | `recorder.py`, `routers/recordings.py` |
| 7 | Video rendering | FFmpeg workers on the VPS (CPU); the owner's PC can also run a worker | Worker pool (CPU, then GPU encoders), autoscaled by queue depth, scale to zero when idle | `renderer.py` builds the FFmpeg command from the timeline; `jobs.py` runs it |
| 8 | Media storage | Cloudflare R2 (S3 API) | Same; lifecycle rules for temp and expired files | `storage.py` interface (local implementation now; S3 adapter to write) |
| 9 | AI generation | Not on by default. On request: on-demand GPU (RunPod or similar) per job, auto-stopped | Provider adapters with a capability registry and routing by cost/quality | Planned `ai/` adapters (PRODUCT_DIFFERENTIATION B13) |
| 10 | Video delivery | Signed URLs straight from R2 (no egress fees on R2: verify) | Cloudflare Stream (or HLS from R2 behind the CDN) for webinars and large audiences | Media tokens (`/media` signed, short-lived) |
| 11 | Background processing | Job rows in Postgres, one worker process | Redis queue (or Postgres `SKIP LOCKED`) with separate worker pools per job kind and priorities | `jobs.py` (job rows already carry kind, status, progress) |
| 12 | Analytics and cost | Usage ledger + admin cost dashboard in the API | Ledger events exported to an analytics store (e.g. ClickHouse or BigQuery) when tables get large | `usage_events`, `costs.py`, `usage.py` |

```
Browser ──► Cloudflare (Pages, CDN, DNS) ──► API (VPS: Caddy + FastAPI)
   │                                           │        ├──► Supabase Postgres
   │                                           │        ├──► Queue ──► Workers: FFmpeg render · transcription · proxies
   │                                           │        │                     └──► GPU jobs (on demand, auto-stop)
   │                                           │        └──► R2 (media, signed URLs)
   └── WebRTC ──► LiveKit + TURN ──► Egress ──► RTMP destinations / recordings to R2
```

## The ten infrastructure rules and where they stand
| # | Rule | Status |
|---|---|---|
| 1 | Editing and rendering work locally with no paid cloud | **Met and tested**: FFmpeg on the local machine (LOCAL_DEVELOPMENT.md) |
| 2 | AI providers interchangeable, never hard-coded | **Planned**: adapter layer with a capability registry; no provider is wired in today, so nothing is hard-coded |
| 3 | Cloud GPU only per requested job, shut down after | **Planned** with the AI adapters: start per job, hard time limit, idle timeout, usage recorded (PRODUCTION_MIGRATION.md) |
| 4 | Storage, processing, real-time and delivery as separate services | **Seams exist** (storage interface, job worker, LiveKit over its API, signed URLs); separated on machines only at deployment |
| 5 | Database never holds large video | **Met**: rows hold a storage key; bytes in storage |
| 6 | Quotas, job limits, storage limits, cost monitoring | **Partly met**: spending limit and emergency stop built (v1.125.0); render time limit, recording retention and alerts still to build (RESOURCE_USAGE_MODEL.md) |
| 7 | Migrate to Azure, AWS or others without a rewrite | **Planned**: service mapping in PRODUCTION_MIGRATION.md; Azure Blob would need a small extra storage adapter |
| 8 | Fully functional local mode with setup docs | **Met**: LOCAL_DEVELOPMENT.md |
| 9 | No expensive managed services on by default | **Met**: Stream, GPU and paid AI are off by default (BETA_DEPLOYMENT.md) |
| 10 | Never claim cloud- or production-ready untested | **In force**: nothing has been deployed; no document calls DataYade cloud-ready |

## Decisions and trade-offs
1. **Authentication stays in DataYade, not Supabase Auth (for now).** It is built and tested (tokens, two-step sign-in, sessions, audit). Moving would mean rewriting it and tying identity to one vendor. Supabase is used as Postgres only. If social sign-in or enterprise SSO needs Supabase Auth later, it goes behind an adapter.
2. **Next.js on Cloudflare Pages** needs Cloudflare's Next adapter; dynamic server features may not all be supported. The app is mostly client-rendered, so this should work but must be tried (DEPLOYMENT_GUIDE step 2). Fallback: a static export, or serving the web app from the VPS.
3. **One VPS for API + LiveKit + workers in the beta.** Cheapest; the split into separate machines is a configuration change, because each talks over a URL.
4. **Cloudflare Stream only where it pays off:** large-audience playback (webinars, replays). Studio guests use WebRTC, recordings and exports stay in R2.

## What has to change in the code before deployment
| Change | Why | Size |
|---|---|---|
| S3/R2 storage adapter | Media off the VPS disk | Medium: `storage.py` interface exists |
| Run against PostgreSQL in tests | Catch SQLite-only behaviour | Small |
| Job queue out of the API process (separate worker command) | API restarts don't stop renders; scale workers apart | Medium |
| Shared rate limiter (Redis or Postgres) | Several API instances | Small |
| Health checks, structured logs, error reporting | Operating it | Small |
| Config for public LiveKit URL, TURN, CORS, cookie domain | Real network | Small |
