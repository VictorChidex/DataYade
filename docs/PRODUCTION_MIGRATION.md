# Production Migration

How DataYade moves from the beta (one VPS plus free tiers) to production on Cloudflare, Azure, AWS or another provider without rewriting the application. **Not done or tested yet**; this is the plan and the seams that make it possible.

## Why no rewrite is needed
The application only talks to outside services through settings and adapters:

| Concern | Interface in the code | Chosen by |
|---|---|---|
| Database | SQLAlchemy + Alembic (PostgreSQL-compatible SQL) | `DY_DATABASE_URL` |
| Media storage | `storage.py` (`Storage`: save, open, path/URL, delete) | `DY_STORAGE` (local today; S3 adapter to write: S3 API covers R2, AWS S3, MinIO, Backblaze; Azure Blob needs its own small adapter) |
| Email | `mailer.py` (console / SMTP) | `DY_MAIL_BACKEND` |
| Real-time video | `livekit.py` (LiveKit server API) | `DY_LIVEKIT_*` |
| Rendering | FFmpeg command built from the timeline (`renderer.py`), run by a worker | worker deployment |
| AI providers | provider adapters with a capability registry (to build) | settings per provider, off by default |
| Background jobs | job rows + worker (`jobs.py`) | worker deployment; queue backend |

Everything is packaged as containers (API, worker, LiveKit, Egress, Redis), so any provider that runs containers can run DataYade.

## Service mapping
| DataYade service | Cloudflare + VPS (beta) | Microsoft Azure | AWS |
|---|---|---|---|
| Frontend | Cloudflare Pages | Azure Static Web Apps | S3 + CloudFront / Amplify Hosting |
| Light functions | Cloudflare Workers | Azure Functions | Lambda |
| API | container on VPS | Azure Container Apps / App Service | ECS Fargate / App Runner |
| Workers (render, transcription) | container on VPS | Container Apps jobs (scale to zero) | ECS/Fargate tasks or AWS Batch |
| Queue | Redis on VPS | Azure Cache for Redis / Service Bus | ElastiCache / SQS |
| Database | Supabase Postgres | Azure Database for PostgreSQL Flexible Server | RDS / Aurora PostgreSQL |
| Media storage | R2 | Blob Storage | S3 |
| Video delivery | R2 signed URLs; Cloudflare Stream later | Azure CDN / Front Door | CloudFront |
| Real-time video | LiveKit OSS on VPS | LiveKit on AKS or VMs (or LiveKit Cloud) | LiveKit on EKS or EC2 (or LiveKit Cloud) |
| GPU jobs | on-demand provider (RunPod or similar) | Azure ML / GPU VMs started per job | EC2 GPU / SageMaker started per job |
| Secrets | server `.env` | Key Vault | Secrets Manager |
| Logs and metrics | files + simple dashboard | Azure Monitor | CloudWatch |

## Migration steps (beta → production)
1. **Infrastructure as code:** describe the target (Terraform or the provider's own tool) so environments can be rebuilt.
2. **Database:** take a dump from Supabase, restore into the production PostgreSQL, run `alembic upgrade head`, switch `DY_DATABASE_URL`. Practise once on a copy first.
3. **Media:** copy objects bucket-to-bucket (rclone or the provider's transfer tool); keys stay the same, so database rows still point to the right files.
4. **API and workers:** deploy the same container images; scale API instances behind a load balancer; workers autoscale on queue depth and scale to zero when idle.
5. **Shared state:** rate limiter and queue move to Redis (or the provider's queue); no state left on API instances.
6. **LiveKit:** a cluster (or LiveKit Cloud) per region with TURN; Egress nodes scaled by active broadcasts.
7. **DNS cut-over** with a short TTL; keep the beta running read-only for a rollback window.
8. **Verify** with the same acceptance run as the beta (BETA_DEPLOYMENT.md step 6), plus load tests, backup restore and a security review. Only then call it production-ready.

## GPU rule (all providers)
GPU instances start for a requested job and stop when it ends, with a hard maximum run time and an idle timeout. No GPU runs permanently. Each job records its GPU-seconds and charge in the usage ledger.

## Growth to 1 million registered users
Stages and triggers are in SCALING_STRATEGY.md; costs in CLOUD_COST_MODEL.md.
