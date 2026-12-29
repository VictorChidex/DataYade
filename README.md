# DataYade

A local-first video production platform: a browser live studio with guests and multistreaming, recording, a multitrack video editor with FFmpeg export, transcript editing and animated captions, with AI production tools on the roadmap.

- **Status and what works:** [PROJECT_STATUS.md](PROJECT_STATUS.md), [docs/FEATURE_REGISTER.md](docs/FEATURE_REGISTER.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md)
- **Run it locally** (no paid services): [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md): prerequisites, installation, configuration, database, starting the web app, API, workers and live services, tests, troubleshooting
- **Product:** [PRD](docs/PRD.md), [StreamYard parity](docs/FEATURE_PARITY.md), [differentiation](docs/PRODUCT_DIFFERENTIATION.md), [roadmap](docs/DEVELOPMENT_ROADMAP.md)
- **Engineering:** [architecture](docs/ARCHITECTURE.md), [database schema](docs/DATABASE_SCHEMA.md), [risks](docs/TECHNICAL_RISKS.md), [testing](docs/TESTING_STRATEGY.md), [security](docs/SECURITY_PLAN.md)
- **Desktop (Windows, development shell):** [desktop architecture](docs/DESKTOP_ARCHITECTURE.md), [build and run](docs/DESKTOP_INSTALLATION.md) (`apps/desktop`, Tauri 2)
- **Cloud (planned, not deployed):** [cloud architecture](docs/CLOUD_ARCHITECTURE.md), [cost model](docs/CLOUD_COST_MODEL.md), [resource usage and limits](docs/RESOURCE_USAGE_MODEL.md), [scaling](docs/SCALING_STRATEGY.md), [beta deployment](docs/BETA_DEPLOYMENT.md), [production migration](docs/PRODUCTION_MIGRATION.md)

Use it on this computer (Windows): see [using DataYade locally](docs/LOCAL_USE.md).
```powershell
copy .env.example .env
.\scripts\local.ps1       # production mode, checks what works, opens the browser; Ctrl+C stops it
.\scripts\backup.ps1      # database + media to backups\
```
For working on the code, `.\scripts\dev.ps1` runs development mode (slower, reloads on every change).
