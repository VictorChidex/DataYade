# Scaling Strategy

From 10 beta testers to 1 million registered users without a rewrite. "Registered" is not "concurrent": capacity is planned for concurrent studios, live minutes, render queue depth and stored bytes.

## Principles
1. **Stateless API.** No session state on the server (JWT access tokens, refresh tokens in the database). Any instance can serve any request once the rate limiter and the job queue are shared.
2. **Work goes through queues.** Rendering, transcription, proxies and AI jobs are job rows; separate worker pools per kind scale on queue depth and stop when idle.
3. **Media never passes through the API.** Upload and download go straight to object storage with signed URLs (the R2 adapter will issue presigned URLs; today the API streams local files).
4. **Every outside service behind an adapter:** storage, mailer, LiveKit, AI providers, payment (planned), so vendors can be swapped.
5. **Limits before scale.** Each plan caps what one workspace can use (RESOURCE_USAGE_MODEL.md), so growth in users never means unbounded cost.

## Stage by stage
| Stage | What to change | Trigger to move on |
|---|---|---|
| 10 (beta) | One VPS: Caddy, API, worker, LiveKit + TURN, Egress. Supabase Postgres, R2, Cloudflare Pages | VPS CPU > 70% at peak, or more than ~3 concurrent studios |
| 100 | LiveKit + Egress on their own VPS. Worker as a separate process. Postgres-backed queue with `SKIP LOCKED` | Render queue wait > 5 min at peak |
| 1,000 | 2+ API instances behind a load balancer; shared rate limiter (Redis); worker pool of 2–4; managed Postgres paid tier with backups and point-in-time recovery | Database CPU or connections near limits |
| 10,000 | Autoscaled workers (scale to zero); LiveKit multi-node with Redis or LiveKit Cloud; read replica for dashboards; usage and audit tables partitioned by month | Live minutes dominating cost; cross-region latency complaints |
| 100,000 | LiveKit in 2–3 regions, studios placed near the host; CDN delivery for replays and webinars (Cloudflare Stream or HLS); analytics events to a separate store | Single database write load |
| 1,000,000 | Regional deployments; split the busiest modules out (media, live, jobs) along the existing module boundaries; sharding by workspace if one Postgres is no longer enough | — |

## Bottlenecks and answers
| Bottleneck | Answer |
|---|---|
| Egress CPU (headless Chrome per stream) | Dedicated Egress nodes, scaled by active broadcasts; quality caps per plan |
| Rendering CPU | Worker pool scaled by queue; hardware encoders on GPU nodes; render cache keyed by timeline hash |
| WebRTC bandwidth | SFU near users; simulcast (LiveKit) so viewers get the layer they can take |
| Database growth | Usage, audit and job rows have retention settings already; partition by month; archive to cold storage |
| Storage growth | Plan quotas, retention for recordings, lifecycle rules for temp files, duplicate detection by SHA-256 |
| Large audiences | Separate presenters (WebRTC) from viewers (HLS/CDN) |
