# Local Development

Prereqs: Python 3.12+ (3.15 works here), Node 22+.

```powershell
.\scripts\dev.ps1        # creates venv, installs deps, starts API :8000 + Web :3000
```
Manual: `cd apps\api; .venv\Scripts\python -m uvicorn app.main:app --reload` and `cd apps\web; npm run dev`.

Tests: `cd apps\api; .venv\Scripts\python -m pytest -q`
API docs: http://localhost:8000/docs · Data (SQLite + media) lives in `./data` (git-ignored).
Config: copy `.env.example` → `.env` (prefix `DY_`). Non-dev env refuses the default secret.
