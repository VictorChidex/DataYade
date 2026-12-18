# Cost Optimization & Model

> The current cost plan is in CLOUD_COST_MODEL.md and RESOURCE_USAGE_MODEL.md. This file keeps the original notes.

Pricing/free-tier numbers below are **assumptions to verify before committing** — providers change them.

## Stage 1 (dev + 10 beta users): target $0–$20/mo
| Item | Plan | Est. |
|---|---|---|
| Web hosting | Cloudflare Pages free | $0 |
| API/workers | Dev machine + Cloudflare Tunnel, or small VPS | $0–$6 |
| DB | SQLite local / Supabase free (pauses when idle) | $0 |
| Storage | Local disk / R2 free allowance | $0 |
| WebRTC | LiveKit OSS self-hosted (same box) | $0 |
| Rendering/transcription | Local CPU | $0 (electricity) |
| Cloud AI | Hard monthly cap, default $10, admin-configurable | ≤$10 |

**Main risk:** live streaming. A self-hosted SFU on a home connection serves few guests; RTMP fan-out to several platforms multiplies upload bandwidth. Beta quota: 2 h/user/month.

## Controls to build (X-01)
- `usage_events` ledger: (user, workspace, kind, provider, model, quantity, unit_cost, est/actual, job_id).
- Pre-job: estimate → credit check → duration/resolution limits → user confirmation for paid jobs.
- Failure ⇒ no charge (credit is *reserved*, then *committed* on success / *released* on failure).
- Global monthly spend cap with kill switch; per-provider caps.
- Dashboards: cost/user, cost/rendered minute, cost/broadcast, projected month.

## Scaling cost drivers (distinct, not "users")
Stored GB · egress GB · live minutes × viewers · render minutes · AI generation seconds · GPU seconds. Scenario models belong in `CLOUD_COST_MODEL.md` once real beta telemetry exists; modelling before measurement would be fiction.

## Storage policy
Quotas per plan; temp files TTL (default 24h); renders cached by timeline-hash; dedupe by SHA-256; never delete permanent media without explicit user action + warning.
