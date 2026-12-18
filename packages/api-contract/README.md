# API contract

`openapi.json` describes every DataYade API route and payload. The web app (`apps/web`) and the native apps (`apps/mobile`, planned) are built against this one description, so the backend is never duplicated per platform.

- Regenerate after changing the API: `cd apps/api && .venv/Scripts/python -m app.contract`
- `apps/api/tests/test_contract.py` fails while this file is out of date.
- Typed clients can be generated from it (for example with `openapi-typescript`); that tool isn't installed yet (it's a new package: ask first).

Native sign-in: send `X-DY-Client: native` on sign-in, refresh and logout. The refresh token then comes back in the body (`refresh_token`) instead of a cookie. Keep it in the OS keychain and send it back in `X-DY-Refresh`. Browsers can't use this mode: requests with an `Origin` header are refused.
