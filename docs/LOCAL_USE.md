# Using DataYade on this computer

DataYade runs entirely on your PC: your account, projects and media stay in the `data` folder, and nothing is paid for.
Moving it online later is covered at the end.

## Start and stop

```powershell
.\scripts\local.ps1
```

- The script starts the API (port 8000) and the website (http://localhost:3000) in production mode, then opens the browser.
- It builds the website first only when the code has changed since the last build. `-Rebuild` forces a fresh build.
- It prints a short check of what works:
  - FFmpeg (exports);
  - speech to text;
  - AI voices;
  - whether emails are really sent;
  - the secret key;
  - Docker for the live studio.
- **Stop:** press Ctrl+C in its window, or close the window. Everything it started is stopped.
- **Logs:** they go to `data\logs` (`api.log`, `web.log`, `web-build.log`, `livekit.log`).
- **Busy ports:** if 8000 or 3000 is already in use (for example an earlier DataYade still running), the script says which program has the port and stops.

- **Daily backup:** before starting, it makes a backup in `backups\` if the last one is at least a day old, and keeps the newest 5. It skips the backup when the disk has less than twice the data's size free, and says so. `-NoBackup` turns this off.

Other options: `-NoStudio` doesn't touch Docker, and `-NoBrowser` doesn't open the browser.

`scripts\dev.ps1` is still there for working on the code. It runs development mode, which is slower and reloads on every change.

## What needs what

| Part | Needs |
|---|---|
| Editor, media library, exports, thumbnails | FFmpeg (installed with `winget install Gyan.FFmpeg`) |
| Transcripts and captions | the Whisper `base.en` model in `data\models` (downloaded on first use) |
| AI voice | `.\scripts\setup-voices.ps1` |
| Live studio, guests, streaming | Docker Desktop. If it isn't running, the script starts it and waits up to 2 minutes. It first removes a leftover `docker-secrets-engine\engine.sock` from an earlier crash, which otherwise makes Docker quit on every start, and if Docker crashes anyway it shows why. The script then starts the studio containers: LiveKit, plus egress and redis for recording and streaming, and a local test stream target. They keep running after you stop DataYade: `docker compose -f infra\docker-compose.yml --profile output stop` |
| Real emails (sign-up links, invites, reminders) | `DY_MAIL_BACKEND=smtp` and the `DY_SMTP_*` settings in `.env`. Otherwise emails are written to `data\outbox` |

## Back up and restore

```powershell
.\scripts\backup.ps1
```

- The backup writes `backups\dataYade-<date>-<time>.zip`. It's safe while DataYade is running, because the database is copied with SQLite's online backup.
- **What's in it:** the database plus `data\media`, `data\fonts` and `data\recordings`.
- **What's left out:**
  - models, tools, downloads and caches, which can be fetched or rebuilt;
  - `.env`, because it holds passwords. Keep your own copy of `.env` somewhere safe.
- **Another folder or drive:** `.\scripts\backup.ps1 D:\Backups`
- **Automatic backups:** `local.ps1` already makes one a day (see above). Old automatic backups are pruned to the newest 5, and only files named `dataYade-<date>-<time>.zip` are ever deleted.
- **A second copy on another drive:** add `DY_BACKUP_COPY_DIR=E:\DataYade backups` to `.env`, using your USB stick's or external drive's letter. Each start then also copies the newest backup there and keeps the newest 5 there. If the drive isn't plugged in, the start says so and carries on, and the next start with the drive connected catches up. A cloud-synced folder such as OneDrive works too, but its contents are uploaded to that service.

```powershell
.\scripts\restore.ps1 backups\dataYade-20261228-210000.zip
```

- Stop DataYade first; restore refuses while the API is running.
- Nothing is deleted. The current database and folders are moved to `data\before-restore-<time>\` before the backup is unpacked. Delete that folder yourself once you're happy.

## Before putting it online later

1. **Secret key.** DataYade currently uses its built-in development key.
   - Set your own long random `DY_SECRET_KEY` in `.env` before anyone else can reach the site.
   - Changing it later signs everyone out. It also makes secrets stored with the old key unreadable: two-step sign-in set-ups and saved stream keys must then be set up again.
2. **Production settings.**
   - `DY_ENV=production` turns on secure-only sign-in cookies, which need HTTPS.
   - Set `DY_APP_URL` and `DY_CORS_ORIGINS` to the real address.
3. **Storage and database.**
   - Media is on the local disk; the storage layer is ready for an S3-compatible service, but only the local one exists today.
   - SQLite is fine for one server.
4. **Email.** Use a sending service with its own domain rather than a personal Gmail.
5. **Costs.** Fill in the `DY_COST_*` settings so the admin cost dashboard and spending cap reflect the hosting bill.
