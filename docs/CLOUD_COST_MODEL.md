# Cloud Cost Model

**Every price below is an assumption to verify on the provider's own pricing page before spending anything.** Providers change prices and free tiers. The app never hard-codes prices: rates are settings (`DY_COST_*` in `.env`) read by the admin cost dashboard.

## Unit cost drivers (what costs money, not "users")
| Driver | Unit | Where it is metered today |
|---|---|---|
| Stored media | GB-month | library size and disk use (`costs.py`) |
| Delivery | GB served | not metered yet (needs delivery logs or R2/Stream analytics) |
| Live studio (SFU) | participant-minute, bandwidth | broadcast minutes only (`usage_events`) |
| Egress (broadcast/recording) | minute on air | broadcast minutes |
| Rendering | CPU-minute of export | render minutes (job queue to finish) |
| Transcription | audio minute | transcription minutes |
| AI generation | GPU-second or provider unit | not built |
| Fixed | month | `cost_fixed_usd_month` |

## Beta: about 10 testers (target $0–$20 a month)
| Item | Choice | Assumed cost (verify) |
|---|---|---|
| Frontend | Cloudflare Pages free tier | $0 |
| Database | Supabase free tier (pauses when idle on the free tier: check) | $0 |
| Storage | R2 free allowance, then per GB-month; no egress fees | $0 at beta volumes |
| API + LiveKit + workers | One small VPS (2–4 vCPU, 4–8 GB) | about $5–$15 |
| Domain | one domain | about $1 a month |
| AI generation | off; per job on a GPU only when approved | $0 (hard cap if turned on) |
| **Total** | | **about $6–$16 a month** |

Assumed beta usage: 10 testers × (2 h live, 10 exports, 60 min transcription, 5 GB stored) a month. On one VPS this is CPU-bound by Egress and rendering, not by the bill.

## Cost per unit (formulas the dashboard uses)
- Cost per registered user = month's total / registered users.
- Cost per monthly active user = month's total / users active this month.
- Cost per recording minute = (egress + storage of recordings) / recorded minutes.
- Cost per export = render minutes × render rate / exports.
- Cost per AI generation = provider charge (actual, from the provider's response or invoice) / generations.
- GPU cost = GPU-seconds × GPU rate (plus idle time before auto-stop).

## Growth stages (rough, to plan the next step, not a forecast)
| Stage | Registered | Typical monthly actives | Shape | Main costs |
|---|---|---|---|---|
| Beta | 10 | 10 | one VPS | VPS |
| 100 | 100 | 30–60 | one bigger VPS, LiveKit on its own box | VPS ×2, storage |
| 1,000 | 1,000 | 200–400 | API + workers separate, managed Postgres paid tier | storage, Egress CPU, database |
| 10,000 | 10,000 | 1,500–3,000 | autoscaled worker pools, LiveKit cluster or LiveKit Cloud | live minutes, rendering, storage |
| 100,000 | 100,000 | 10k–30k | multi-region LiveKit, CDN delivery, analytics store | live and delivery bandwidth, GPU |
| 1,000,000 | 1M | 50k–150k | regional deployments, partitioned database | bandwidth, GPU, storage; paid plans must cover them |

Concurrency is what costs money: at 1M registered, peak concurrent studios might be in the hundreds to low thousands. Plans and quotas (RESOURCE_USAGE_MODEL.md) keep each user's costs bounded at every stage.

## What this model doesn't know yet
Real usage. The numbers above are planning assumptions; they get replaced by beta measurements from the usage ledger before any price is set. No "unlimited" plan until unit costs are measured.
