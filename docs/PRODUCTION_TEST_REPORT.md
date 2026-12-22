# Production test report

**Date:** 22 December 2026, at v1.194.0 (with the fix below as v1.195.0).
**Where:** this PC (Inspiron 7773, i7-8550U, no NVIDIA GPU).
**How:** the API in production mode (`DY_ENV=production`, a random `DY_SECRET_KEY`), with its own database and media folders, so no real data was touched. In front of it, the production web build (`next build` + `next start`).
**Email:** console mode, so sign-up links were read from the outbox and nothing was sent.

**Result:**
- **Passed:** 35 automated production checks, plus the browser walk-through.
- **Found:** one real issue (the API docs were public in production). It is fixed and retested.
- **Not done:** the items under "Not covered" below.

## 1. Automated suites
| Suite | Result |
|---|---|
| API (pytest, real SQLite, real FFmpeg) | 393 passed (392 before the fix's new test) |
| Web logic (`node --test lib/*.test.ts`) | 272 passed |
| Web type check (`tsc --noEmit`) | clean |
| Desktop app (`cargo test`, offline) | 10 passed |
| Web production build | compiled, 19 routes, no warnings |
| Dependency advisories (`npm audit`, web and desktop) | 0 vulnerabilities |

## 2. Production settings
| Check | Result |
|---|---|
| The API refuses to start in production with the built-in development secret key | Pass: "DY_SECRET_KEY must be set outside dev" |
| Security headers on the API (nosniff, X-Frame-Options DENY, Referrer-Policy, HSTS) | Pass |
| `Cache-Control: no-store` on sign-in and public event routes | Pass |
| CORS answers only the app's own address | Pass: no header for a foreign origin |
| Sign-in cookie: HttpOnly, Secure, SameSite=Lax, limited to `/api/v1/auth` | Pass |
| Web headers: Content Security Policy (no `unsafe-eval` in production), X-Frame-Options, Permissions-Policy, no `X-Powered-By` | Pass |
| **Interactive API docs and route map (`/docs`, `/redoc`, `/openapi.json`) hidden in production** | **Failed → fixed in v1.195.0** (now 404 outside dev; the contract file is still made from the app) |

## 3. User journey (`scripts/prod-check.py` and the browser)
| Step | Result |
|---|---|
| Sign up, then open the emailed link | Pass (script and browser) |
| Password rules on the real form | Pass: a password containing the email's name was refused with a clear message |
| A workspace is made on sign-up | Pass |
| Upload a video, and its length, size and sound are read | Pass (script: 3 s; browser: 8 s through the dashboard's file picker) |
| Save the edit; a stale save is refused (409) | Pass |
| Export, then check the downloaded file frame by frame | Pass: the red clip came out red, in 0.5–1.1 s; the browser export (8 s, 1080p) finished in under 5 s |
| AI features that aren't installed answer clearly | Pass: voice clean-up answered 503 "isn't on this computer yet" |
| Sign out, and the dashboard then sends you to sign in | Pass |
| Console errors in the browser | Only the expected ones (the refused password, the uninstalled clean-up); no Content Security Policy violations |

## 4. Security probes
| Probe | Result |
|---|---|
| A second account reads the first one's workspace, project, file, export job or usage | 404 each time |
| A second account changes the first one's project | 404 |
| The first account's file id is requested under the second account's own workspace | 404 |
| No token, a token with a changed user id, an unsigned (`alg: none`) token, a garbage token | 401 each time |
| 12 wrong passwords in a row | Rate-limited (429) from the 6th |
| SQL-looking search text, path tricks in a file id | Treated as text, or not served |
| A huge (~7 MB) project save | Refused with 422; the API stays healthy |
| Refresh cookie rotation | New token issued. The old one is accepted for 10 s (two tabs refreshing together), then reusing it is treated as theft: refused, and the session's newest token is ended too |
| Sign out everywhere | Refresh refused afterwards |

## 5. Light load (one laptop CPU, SQLite)
| Test | Result |
|---|---|
| 400 API requests from 20 clients at once | 0 errors; median 170 ms, p95 256 ms, slowest 318 ms; about 116 requests/s |
| 4 exports started at the same moment | All accepted and all finished, in 3 s total |

## Not covered (needs other hardware, accounts or approval)
- **HTTPS and a real domain:** needs a host and a certificate. Cookies, HSTS and CORS were checked as settings only.
- **PostgreSQL:** everything ran on SQLite (TECHNICAL_RISKS R6).
- **Many machines or a poor network for the live studio:** needs other machines (R1).
- **Real email delivery:** SMTP is set up in `.env` but was kept off for this test.
- **AI models (pictures, voice, clean-up, GPU captions):** these run only on the GPU PC; see GPU_PC_SETUP.md.
- **Browser test automation (Playwright) and a Python dependency audit (pip-audit):** each needs a download, so ask first.
- **Sustained or large load:** the numbers above are a sanity check, not a capacity figure.

To repeat the automated part, see the docstring in `scripts/prod-check.py`.
