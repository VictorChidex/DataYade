# Beta Deployment (10 invited testers)

**Status: not deployed, not tested in the cloud.** Nothing here may be called cloud-ready until steps 5 and 6 have been run and recorded in PROJECT_STATUS.md. Steps that create an account, buy a server or domain, or turn on a paid service need the owner's go-ahead first and are marked **(owner)**.

## Target
| | |
|---|---|
| Testers | 10, by invitation (registration closed to others) |
| Recurring cost | as low as practical: estimate about $6–$16 a month, mostly one VPS (CLOUD_COST_MODEL.md; prices to verify) |
| GPU | none running permanently; AI generation off by default, on-demand GPU per job only if the owner turns it on |
| Paid managed services | none on by default |

## Services for the beta
| Service | Beta choice | Free-tier / cost note (verify) | Default |
|---|---|---|---|
| Frontend | Cloudflare Pages | free tier | on |
| Light serverless functions | Cloudflare Workers (only if needed: e.g. signed-URL redirects, webhook intake) | free tier | off until a use exists |
| Database | Supabase Free (PostgreSQL) | free tier; projects may pause when idle | on |
| Authentication | DataYade's own (data in Supabase Postgres) | — | on (see decision below) |
| Media storage | Cloudflare R2 | free allowance, no egress fees | on |
| API + job worker | FastAPI on one small VPS | about $5–$15/month | on |
| Background queue | Redis on the VPS (also needed by LiveKit Egress) | $0 (same VPS) | on |
| Real-time video | LiveKit OSS + TURN on the VPS | $0 software | on |
| Rendering | FFmpeg on the VPS (CPU) | $0 software | on |
| Transcription | faster-whisper `base.en` on the VPS (CPU) | $0 | on |
| Video delivery | signed URLs from R2 | $0 at beta volume | on |
| Cloudflare Stream | only for webinars/large audiences later | paid | **off** |
| Cloud GPU (RunPod or similar) | per-job, auto-shutdown | pay per second | **off** |
| Paid AI APIs | through provider adapters | pay per use | **off** |

**Authentication decision:** Supabase is the database; DataYade keeps its own sign-in (built and tested: Argon2id, rotating sessions, two-step sign-in, audit log). Switching to Supabase Auth would mean rewriting that and tying identity to one vendor. If Supabase Auth is wanted later (for example social sign-in), it goes behind an adapter.

## Before deploying (code, no cost)
1. S3-compatible storage adapter (R2), selected by setting.
2. Separate worker command so renders survive API restarts.
3. Test suite run against PostgreSQL.
4. Invite-only registration switch for the beta.
5. Health endpoint and structured logs.
6. Cost settings for the beta set in `.env`: budget, VPS fixed cost, storage rate.
7. The cost controls in RESOURCE_USAGE_MODEL.md marked "to build" for the beta: spending limit, emergency stop, render time limit, recording retention.

## Steps
1. **(owner)** Cloudflare account, domain, R2 bucket and access key; Supabase project; VPS (2–4 vCPU, 4–8 GB, Ubuntu LTS); SMTP sender.
2. VPS: Docker; firewall open for 80/443, LiveKit's TCP/UDP ports and TURN (3478/UDP, 443/TLS).
3. Compose on the VPS: `caddy` (TLS), `api`, `worker`, `redis`, `livekit`, `egress`. Secrets only in the server's `.env`.
4. `alembic upgrade head` against Supabase; create the first admin.
5. Frontend on Cloudflare Pages with `NEXT_PUBLIC_API_URL` set; if Cloudflare's Next.js adapter refuses a route, serve the web app from the VPS instead.
6. Acceptance run (record results in PROJECT_STATUS.md):
   - sign up by invitation, verify email, two-step sign-in;
   - upload, edit, export: files in R2, downloads through signed URLs;
   - studio with a guest on another network (phone hotspot) through TURN;
   - broadcast to a private test destination, stop, recording in the library;
   - quotas stop a tester at the limit; the cost dashboard shows the beta rates;
   - restore a Supabase backup once into a scratch project.

## Automatic cleanup (already built, runs in the beta as locally)
Temp and orphaned files swept; cache capped by size; trash, jobs, tokens, usage and audit records expire per retention settings; abandoned upload sessions purged.

## Rollback
Previous container image tags kept; migrations stay backward-compatible for one release.
