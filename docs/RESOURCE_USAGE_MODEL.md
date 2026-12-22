# Resource Usage Model

How DataYade counts what each workspace uses, the limits that stop any one user from running up uncontrolled cost, and how that maps onto plans. Status per control is honest: **built** (tested), **partial** or **to build**.

## Metered resources (usage ledger: `usage_events`)
| Resource | Unit | Metered | Limit (plan key) |
|---|---|---|---|
| Storage | bytes stored | built (live from the library) | `storage_mb` — uploads can't overbook it (v1.67.0) |
| Upload size | bytes per file | built | `max_upload_mb` |
| Exports | count per month | built | `exports` |
| Export resolution | pixels high | built | `max_export_height` |
| Transcription | audio seconds per month | built | `transcription_minutes`; also `transcribe_max_minutes` per file and at most 10 auto-queued per workspace |
| Broadcast | seconds on air per month | built | `broadcast_minutes`, checked while live (v1.59.0–v1.60.0) |
| Recording | minutes recorded | partial (counted inside broadcast time when broadcasting) | to build: own limit |
| AI voice | seconds of voiceover per month | measured length of each finished voiceover (`voice` usage events); checked before starting with an estimate of 15 characters a second | `ai_voice_minutes` (Free 10, Creator 60, Professional 300, Business 1200) |
| AI generations | count per month | AI pictures: one per finished picture (`image.generate` usage events); queued and running pictures count against the allowance, failed ones don't | `ai_generations` |
| Render CPU time | seconds per job | built (platform total on the cost dashboard) | to build: per-job maximum |

Per-user accounting: every ledger row carries `workspace_id` and `user_id`; the usage history shows who used what (v1.61.0).

## Cost controls checklist (from the cloud-cost requirement)
| Control | Status | Where / plan |
|---|---|---|
| Usage quotas | built | plan limits above |
| Storage limits | built | `storage_mb` |
| Rate limiting | built (single process) | `ratelimit.py`; Redis-backed when scaled out |
| Automatic cleanup of temporary files | built | disk sweep, cache size cap (`sweep.py`, v1.50.0); upload sessions purged |
| Retention (jobs, usage, audit, tokens, trash) | built | `retention_*` settings |
| Configurable recording retention | built (v1.132.0), opt-in | each workspace owner or admin can choose to delete studio recordings after 7–365 days (default: keep). The daily purge deletes older ones, except any used in a project (trashed projects included); audit-logged. Not yet: a per-plan maximum, or a warning before deletion |
| Maximum job durations | built (v1.127.0) | each plan has a longest export (Free 30 min, Creator 120, Professional 240, Business 480, Enterprise 1440; admin-editable), refused before a job exists; a running export is stopped after 6× its own length (at least 10 min, at most 4 h; `DY_RENDER_TIME_*`) and marked failed, so it is not charged; transcription has a 1-hour process timeout |
| Background job prioritisation | built (v1.129.0) for exports | exports run in plan priority order (plan limit `queue_priority`: Free 0 … Enterprise 4, admin-editable), oldest first within a priority; a running export is never interrupted; the editor shows how many exports are ahead. Proxies run at low priority. Transcription is still first come, first served |
| Monthly spending alerts | built (v1.128.0) | every admin is emailed once a month as the projection crosses each threshold (default 50%, 80%, 100% of the budget; `DY_COST_ALERT_PERCENTS`), checked every 15 min (`DY_COST_ALERT_CHECK_MINUTES`) and by "Check now" on the admin page; audit-logged; no rates set = no alerts. Dev email goes to the local outbox folder; real sending needs SMTP settings |
| Administrative spending limits | built (v1.125.0) | on by default: once this month's projection passes the budget, new exports, transcriptions, broadcasts and recordings are refused (503 with the reason); running work continues; admins can switch it off (`guard.py`, `test_guard.py`) |
| Emergency resource shutdown | built (v1.125.0) | admin page "Emergency stop" with a required reason: ends live broadcasts, stops recordings (keeping what was recorded), cancels exports and queued transcriptions, refuses new heavy work until Resume; audit-logged. A transcription already running finishes |
| Cost per user / MAU / recording minute / export / AI generation | built (v1.126.0) | admin cost dashboard: per registered user and per monthly active user (this month's expected total, fixed costs included), per export (export work), per recording minute (live rate plus storage), per minute live and transcribed, per GB-month; AI generation shows "not built yet". Each workspace's usage-driven cost on the workspace list and a top-10 table (`test_unit_costs.py`) |
| GPU auto-shutdown, idle worker termination | to build with GPU workers | worker stops after N idle minutes; GPU pod stopped after each job |
| AI model routing by cost and quality | to build with AI adapters | capability registry with price per unit; pick the cheapest that meets the request |

## Plans (subscription-ready, no prices yet)
Plans are rows in the `plans` table with limits, editable by admins (v1.89.0): free, creator, professional, business, enterprise. No billing provider is connected (needs an account: owner). No plan says "unlimited": every limit is a number until real unit costs are measured.

To add later, in this order: per-plan AI credit balance (reserved on job start, committed on success, released on failure); purchasable add-ons (extra storage, extra render or AI credits) as ledger entries that raise a workspace's limits for a period.

## Internal cost per feature
| Feature | Cost formula (rates from settings) |
|---|---|
| Export | render CPU minutes × render rate + output GB × storage rate |
| Live broadcast | minutes × broadcast rate (SFU + Egress) |
| Recording | minutes × broadcast rate + GB × storage rate × retention months |
| Transcription | audio minutes × transcription rate |
| AI generation | provider charge (actual) or GPU-seconds × GPU rate |
| Storage | GB × storage rate per month |
