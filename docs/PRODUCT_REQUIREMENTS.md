# Product Requirements — "DataYade" (working name)

> Superseded by [PRD.md](PRD.md) (v1.122.0 review against the code). Kept for the original planning notes.

Source: the Master Product Development Prompt (11 modules, 5 client surfaces). This file is the condensed, decision-ready breakdown. Per-feature detail lives in `FEATURE_REGISTER.md`.

## Vision
A local-first, cloud-ready platform combining live broadcasting (StreamYard class), a multitrack editor, AI generation/voice/repurposing, templates, a media library and publishing — on web, Windows/macOS (Tauri 2), and Android/iOS (Expo).

## Product breakdown (modules → surfaces)

| # | Module | Web | Desktop | Mobile | Phase |
|---|---|---|---|---|---|
| 1 | Accounts, workspaces, RBAC, quotas | ● | ● | ● | 1 |
| 11 | Media library | ● | ● | ● | 1–2 |
| 3 | Nonlinear editor | ● | ● (local render) | basic | 2, 4 |
| 2 | Live studio | ● | ● | ● | 3 |
| 4 | AI video generation | ● | ● | ● | 5 |
| 6 | AI voice/audio | ● | ● | ● | 5 |
| 7 | Repurposing | ● | ● | – | 5 |
| 8 | AI production director | ● | ● | ● | 5 |
| 5, 9 | Templates, graphics, thumbnails | ● | ● | basic | 6 |
| 10 | Publishing | ● | ● | ● | 9 |
| – | Billing / tiers / credits | ● | ● | ● | 1 (data model), 9 (payments) |

## Guiding constraints
1. Target $0–$20/month for a 10-user beta; no paid accounts or chargeable infra without explicit owner approval.
2. Local-first: everything in the dev loop runs on one machine (SQLite → Postgres, filesystem → S3-compatible).
3. No fake features: a feature is `done` only when tested. See status taxonomy in `FEATURE_REGISTER.md`.
4. Modular monolith; extract services only with a documented reason.
5. Provider-independent AI/storage/billing/queue adapters.

## Non-goals (initial beta)
Kubernetes, permanent GPUs, multi-region, enterprise SSO, copying competitor assets/branding.

## Honest scope statement
The full spec is multi-year, multi-team scope. This repo is built incrementally; `PROJECT_STATUS.md` is the single source of truth for what actually works.
