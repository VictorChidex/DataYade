# Deployment Guide (local → cloud beta)

**Status: not deployed.** Steps 1–3 can be prepared in the code at no cost. Every step that creates an account, buys a domain or server, or turns on a paid service needs the owner's go-ahead first, and is marked **(owner)**.

## 0. Local (today)
```
scripts/dev.ps1                       # API on :8000, web on :3000
docker compose -f infra/docker-compose.yml up -d   # LiveKit, Redis, Egress, MediaMTX (optional)
```
See docs/LOCAL_DEVELOPMENT.md and PROJECT_STATUS.md for the full restart commands.

## 1. Code readiness (no cost, done in the repo)
- [ ] S3-compatible storage adapter (R2) behind `storage.py`, chosen by `DY_STORAGE=s3`.
- [ ] Test suite run against PostgreSQL (a local Postgres container).
- [ ] Separate worker command (`python -m app.worker`) so jobs leave the API process.
- [ ] Health endpoint, structured logs.
- [ ] Production settings checked at start-up: strong `DY_SECRET_KEY`, HTTPS origins, secure cookies, CORS list.

## 2. Accounts and services (owner)
| Service | What to create | Cost (verify) |
|---|---|---|
| Cloudflare | account, domain DNS, Pages project, R2 bucket + access key | free tiers; domain about $10/year |
| Supabase | project (Postgres only); copy the pooled connection string | free tier |
| VPS | 2–4 vCPU, 4–8 GB RAM, Ubuntu LTS, public IPv4 | about $5–$15/month |
| Email | SMTP sender for verification and reset emails | free tier of a transactional mail provider |

## 3. Server setup (VPS)
1. Install Docker; open ports 80/443 (Caddy), 7881/TCP and the UDP range for LiveKit, 3478/UDP + 443 for TURN.
2. Deploy with a compose file: `caddy` (TLS), `api`, `worker`, `livekit`, `redis`, `egress`.
3. Set `.env` on the server (never in git): `DATABASE_URL` (Supabase), `DY_STORAGE=s3` + R2 keys, `DY_SECRET_KEY`, LiveKit keys and public URL, SMTP, `DY_COST_*` rates and `DY_COST_BUDGET_USD`.
4. Run migrations: `alembic upgrade head`.
5. Create the first admin: `python -m app.admin grant EMAIL`.

## 4. Frontend (Cloudflare Pages)
1. Connect the repository; build `apps/web` with Cloudflare's Next.js adapter; set `NEXT_PUBLIC_API_URL`.
2. If the adapter rejects a route, fall back to serving the web app from the VPS behind Caddy.

## 5. Check before inviting testers
- Sign up, verify email, two-step sign-in.
- Upload, edit, export; files land in R2 and download through signed URLs.
- A studio with a guest on a different network (mobile hotspot) — tests TURN.
- Broadcast to a private test destination; stop; recording in the library.
- Cost dashboard shows the configured rates and budget; quotas block at the limit.
- Backups: Supabase backups on; restore tried once into a scratch project.

## 6. Rollback
Keep the previous container images; `docker compose up -d` with the previous tag. Migrations must be backward-compatible for one release (add columns before using them; drop later).
