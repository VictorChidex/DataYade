# Security Plan

No compliance (PIPEDA/GDPR/SOC2) is claimed; this lists engineering controls and items needing independent review.

| Control | Plan | Status |
|---|---|---|
| Password storage | Argon2id | implemented |
| Auth tokens | Short-lived JWT; secret from env, refuses default secret outside dev | implemented |
| Refresh/revocation, session list | refresh-token table | planned |
| AuthZ | Workspace-scoped RBAC checked in every router; tenant ID on every query | implemented (projects/media) |
| Uploads | Size cap (streamed), extension+magic-byte check, random storage keys (no user-supplied paths → no traversal), per-workspace quota | implemented |
| Malware scanning | ClamAV container optional for production | planned |
| Rate limiting | Per-IP/per-user limiter on auth endpoints | planned |
| Secrets | `.env` git-ignored; `.env.example` only; nothing secret in frontend bundles | implemented |
| Guest links | Signed, expiring, single-room, revocable tokens | planned (Phase 3) |
| Voice cloning | Consent record + verification phrase + ownership + revoke; disabled until built | planned |
| Audit log | Append-only table for auth/permission/spend events | partial |
| Data deletion/export | User-initiated workflows (PIPEDA access/erasure) | planned |
| Transport | TLS at the edge (Cloudflare/Caddy) | deployment-time |
| Dependency hygiene | `pip-audit`, `npm audit` in CI | planned |
