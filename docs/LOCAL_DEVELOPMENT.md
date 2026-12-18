# Local Development

DataYade runs fully on one computer with no paid service and no cloud account. Editing, rendering, transcription, the live studio and test broadcasts all work locally. This is the mode the product is built and tested in.

## What runs where (local mode)
| Service | Local implementation | Needed for |
|---|---|---|
| Web app | Next.js on :3000 | everything |
| API | FastAPI on :8000 | everything |
| Database | SQLite file `data/dataYade.db` | everything |
| Media storage | folder `data/media` (plus `cache`, `renders`, `recordings`) | everything |
| Background jobs | in-process worker threads in the API | rendering, proxies, waveforms, transcription |
| Rendering | FFmpeg / FFprobe on this machine | export, thumbnails, proxies |
| Transcription | faster-whisper, English `base.en` model, CPU | captions, transcript editing (optional) |
| Email | written to `data/outbox/` instead of sent | verification, reset, invites |
| Live studio | LiveKit OSS in Docker on :7880 | studio, guests |
| Broadcast / recording | LiveKit Egress + Redis in Docker; MediaMTX as a local RTMP receiver | going live, recording (optional) |

## 1. Prerequisites
- Windows 11, macOS or Linux.
- Python 3.12 or newer (3.15 works on the reference machine).
- Node.js 22 or newer.
- FFmpeg and FFprobe on the PATH, or set `DY_FFMPEG_DIR` (Windows: `winget install Gyan.FFmpeg`).
- Optional, for the live studio: Docker Desktop.
- Optional, for captions: about 150 MB for the Whisper `base.en` model.

## 2. Install and configure
```powershell
copy .env.example .env          # then set DY_SECRET_KEY to a long random string
.\scripts\dev.ps1               # creates the Python venv, installs packages, starts API :8000 and web :3000
```
Manual start:
```powershell
cd apps\api;  .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
cd apps\web;  npm run dev
```
Open http://localhost:3000. API docs: http://localhost:8000/docs.

## 3. Database
Created and migrated on start-up (Alembic). To run migrations by hand: `cd apps\api; .venv\Scripts\alembic upgrade head`.
To use PostgreSQL locally instead: set `DY_DATABASE_URL=postgresql+psycopg://user:pass@localhost/dataYade` (PostgreSQL has not been run against the test suite yet; see TECHNICAL_RISKS R6).

## 4. Background workers
In local mode the job worker runs inside the API process: nothing extra to start. A separate worker process is planned for the cloud (CLOUD_ARCHITECTURE.md).

## 5. Captions (optional)
```powershell
cd apps\api
.venv\Scripts\pip install --no-deps faster-whisper
.venv\Scripts\pip install -r requirements-transcribe.txt
```
Then download the model as shown at the top of `apps/api/requirements-transcribe.txt`. Set `DY_TRANSCRIBE_ENGINE=off` to run without it.

## 6. Live studio (optional)
```powershell
docker compose -f infra\docker-compose.yml up -d                     # LiveKit only
docker compose -f infra\docker-compose.yml --profile output up -d    # + Redis, Egress, MediaMTX (going live, recording)
```
In `.env`: `DY_LIVEKIT_KEY` and `DY_LIVEKIT_SECRET` (any key name and a long random secret; Docker Compose passes them to LiveKit as `LIVEKIT_KEYS`), `DY_LIVEKIT_URL=ws://localhost:7880`, `DY_NODE_IP` = this PC's LAN address, and `DY_EGRESS_LAYOUT_URL=http://host.docker.internal:3000/egress-layout`.
Test destination: add a custom RTMP destination `rtmp://localhost:1935/live` with any stream key. MediaMTX (`rtmp-test`) shares LiveKit's network with Egress, so `localhost` here means that container network; watch it with `docker logs`.

## 7. Tests
```powershell
cd apps\api; .venv\Scripts\python -m pytest -q      # API, media and integration tests (about 3 minutes)
cd apps\web; node --test lib/*.test.ts               # editor and studio logic
cd apps\web; npx tsc --noEmit                        # type check
```
See TESTING_STRATEGY.md.

## 8. First admin
`cd apps\api; .venv\Scripts\python -m app.admin grant you@example.com` opens the admin pages (plans, costs).

## 9. Troubleshooting
| Symptom | Fix |
|---|---|
| Export fails: "ffmpeg not found" | Install FFmpeg or set `DY_FFMPEG_DIR` |
| Studio: camera works but guests never connect | `DY_NODE_IP` must be this PC's current LAN address; recreate the LiveKit container after changing it |
| Going live: destination never starts | Egress must reach `DY_EGRESS_LAYOUT_URL` from inside Docker (use `host.docker.internal`) |
| Recording never appears | `data/recordings` must be mounted into the egress container; raise `DY_RECORDING_IMPORT_WAIT_S` |
| No emails arrive | Local mode writes them to `data/outbox/` |
| Captions button missing or failing | Transcription extras or the model are not installed, or `DY_TRANSCRIBE_ENGINE=off` |
| Port 3000 or 8000 in use | Stop the other process, or change the port and `DY_CORS_ORIGINS` / `DY_APP_URL` |

## 10. Data and reset
Everything lives in `data/` (git-ignored). Stop the servers and delete `data/` to start fresh; the models in `data/models` can be kept.
