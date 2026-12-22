# Testing Strategy

At v1.122.0: **265 API tests** (`apps/api/tests`, 40 files) and **182 editor/logic tests** (`apps/web/lib/*.test.ts`, 17 files), all passing. The latest results are recorded in PROJECT_STATUS.md for each feature.

## Rule
A feature is done only when its behaviour is tested, not when its screen renders. Every feature section in PROJECT_STATUS.md says how it was checked: automated tests, a browser check, a real FFmpeg export, or the real LiveKit stack.

## Layers
| Layer | Tool | What it covers | Examples |
|---|---|---|---|
| API and integration | pytest + FastAPI TestClient, real SQLite file per test run | Routes, permissions, quotas, validation, jobs | `test_api.py`, `test_members.py`, `test_broadcast.py` |
| Authentication and permissions | pytest | Password rules, token rotation and replay, TOTP, roles, last-owner protection | `test_auth_hardening.py`, `test_mfa_email.py`, `test_members.py` |
| Database | pytest | Migrations run from empty to head and match the models | `test_migrations.py` |
| Media processing | pytest with real FFmpeg | Rendered frames and audio checked by pixel and level, not just "file exists" | `test_render.py`, `test_highlight.py`, `test_chromakey.py`, `test_join_fades.py` |
| Upload recovery | pytest | Resumable chunks, out-of-order and repeated chunks, quota | `test_uploads.py` |
| Recording and broadcast | pytest against a fake Egress; real stack by hand | Start, stop, reconnect, backoff, metering | `test_recordings.py`, `test_broadcast.py`; real Egress → local MediaMTX receiver |
| Frontend logic | `node --test` on pure TypeScript in `lib/` | Timeline operations, captions, stage layout, chat/poll protocols | `timeline.test.ts`, `captions.test.ts`, `stage.test.ts`, `chat.test.ts` |
| End to end | Real browser (built app on :3000, API on :8000) with a throwaway test account | The feature's workflow, clicked through; exports checked frame by frame | Recorded per feature in PROJECT_STATUS.md |

## Commands
```
cd apps/api && .venv/Scripts/python -m pytest -q        # API (about 3 minutes)
cd apps/web && node --test lib/*.test.ts                # logic tests
cd apps/web && npx tsc --noEmit                         # type check
```

## Realistic workflows checked
| Workflow (from the master prompt) | Covered by |
|---|---|
| Create an account and a workspace | `test_api.py::test_auth_flow`, browser |
| Start a recording | `test_recordings.py`; real Egress run |
| Invite a guest | `test_studio.py`; two browser tabs on the real LiveKit |
| Record multiple participants | Mixed recording only; per-participant tracks not built |
| Export separate tracks | Not built |
| Import a recording into the editor, edit and export | `test_recordings.py` (project from recording), `test_render.py`, browser |
| Generate AI captions | `test_transcripts.py`, `test_highlight.py`, browser export |
| Generate short-form clips | Not built (vertical export and captions are tested) |
| Create a live broadcast, connect a test destination, verify status | `test_broadcast.py`; real run to local MediaMTX receivers |

## Gaps in testing
- No browser test automation in the repo (end-to-end checks are run by hand with the built-in browser and recorded in PROJECT_STATUS.md). Playwright would need a new dependency and a browser download: ask first.
- No multi-machine or bad-network tests for the studio (R1 in TECHNICAL_RISKS.md).
- No PostgreSQL test run yet (R6).
- Load: only a light sanity check (`scripts/prod-check.py`: 400 requests from 20 clients, 4 exports at once; see PRODUCTION_TEST_REPORT.md). No sustained or capacity test yet.
- A production-mode run of the whole journey, with isolation and sign-in probes: `scripts/prod-check.py` (last run 22 Dec 2026, all passing).
