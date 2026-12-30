# Use DataYade on this computer: one command starts the API (:8000) and the website (:3000) in production mode
# (built once, fast pages), checks the pieces it needs, starts the live studio's LiveKit server if Docker is running,
# and opens the browser. Ctrl+C (or closing this window) stops everything it started.
#
#   .\scripts\local.ps1               start (builds the website first only when the code changed)
#   .\scripts\local.ps1 -Rebuild      force a fresh website build
#   .\scripts\local.ps1 -NoStudio     don't touch Docker / LiveKit (otherwise Docker Desktop is started if it isn't running)
#   .\scripts\local.ps1 -NoBrowser    don't open the browser
#   .\scripts\local.ps1 -NoBackup     skip the daily backup (otherwise: one a day in backups\, newest 5 kept;
#                                     DY_BACKUP_COPY_DIR in .env also copies each one there, e.g. a USB stick)
param([switch]$Rebuild, [switch]$NoStudio, [switch]$NoBrowser, [switch]$NoBackup)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$apiDir = Join-Path $root "apps\api"
$webDir = Join-Path $root "apps\web"
$py = Join-Path $apiDir ".venv\Scripts\python.exe"
$logs = Join-Path $root "data\logs"
New-Item -ItemType Directory -Force $logs | Out-Null

function Report([string]$state, [string]$what, [string]$detail = "") {
  $colour = @{ ok = "Green"; warn = "Yellow"; fail = "Red" }[$state]
  $line = "  [{0,-4}] {1}" -f $state, $what
  if ($detail) { $line += "  - $detail" }
  Write-Host $line -ForegroundColor $colour
}
function EnvValue([string]$name) {   # reads one setting from .env without printing anything else from it
  $f = Join-Path $root ".env"
  if (-not (Test-Path $f)) { return $null }
  $line = Get-Content $f | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -Last 1
  if ($line) { return ($line -replace "^\s*$name\s*=\s*", "").Trim().Trim('"') } else { return $null }
}

function DockerReady {   # "docker info" can hang while Docker is half up, so give it 10 s at most
  $j = Start-Job { docker info --format "{{.ServerVersion}}" 2>$null }
  $v = if (Wait-Job $j -Timeout 10) { Receive-Job $j } else { $null }
  Remove-Job $j -Force
  return [bool]$v
}
function StartDocker {   # returns "" when Docker is up, otherwise why not
  $exe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
  if (-not (Test-Path $exe)) { return "Docker Desktop isn't installed" }
  $since = Get-Date
  if (-not (Get-Process "com.docker.backend" -ErrorAction SilentlyContinue)) {
    # A crash can leave this socket behind, and Docker then quits on every start ("rename ... engine.sock.stale").
    # With Docker not running it is stale by definition, so it is safe to remove.
    $sock = Join-Path $env:LOCALAPPDATA "docker-secrets-engine\engine.sock"
    if (Test-Path -LiteralPath $sock) {
      Remove-Item -LiteralPath $sock -Force -ErrorAction SilentlyContinue
      Report ok "Removed a leftover Docker file from an earlier crash" "docker-secrets-engine\engine.sock"
    }
    # through Explorer, so Docker doesn't belong to this window and keeps running when it closes
    Start-Process explorer.exe -ArgumentList "`"$exe`""
  }
  Write-Host "  Starting Docker Desktop (up to 2 minutes)..." -ForegroundColor DarkGray
  for ($i = 0; $i -lt 24; $i++) { Start-Sleep 5; if (DockerReady) { return "" } }
  $log = Join-Path $env:LOCALAPPDATA "Docker\log\host\com.docker.backend.exe.log"
  if (Test-Path $log) {
    # a normal shutdown logs the same line with "<nil>"; only a real error after this start counts
    $err = Get-Content $log -Tail 400 | Where-Object { $_ -match "backend cancelling with error: (?!<nil>)" } | Select-Object -Last 1
    if ($err -and $err -match "^\[([^\]]+)\]" -and ([datetime]::Parse($Matches[1])).ToUniversalTime() -ge $since.ToUniversalTime().AddSeconds(-5)) {
      $why = ($err -replace "^.*backend cancelling with error: ", "") -replace "<HOME>", "~"
      return "Docker Desktop crashed while starting: $($why.Substring(0, [Math]::Min(160, $why.Length)))"
    }
  }
  return "Docker Desktop didn't become ready in 2 minutes; open it to see why"
}

Write-Host "DataYade - local start" -ForegroundColor Cyan

# 1. ports must be free (another DataYade, or anything else, may be using them)
foreach ($port in 8000, 3000) {
  $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) {
    $name = (Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    Report fail "Port $port is already in use" "by $name (process $($c.OwningProcess)); close it and run this again"
    exit 1
  }
}

# 2. dependencies (first run only)
if (-not (Test-Path $py)) {
  Write-Host "  Setting up the Python environment (first run, a few minutes)..."
  python -m venv (Join-Path $apiDir ".venv")
  & $py -m pip install -q -r (Join-Path $apiDir "requirements.txt")
}
if (-not (Test-Path (Join-Path $root "node_modules")) -and -not (Test-Path (Join-Path $webDir "node_modules"))) {
  Write-Host "  Installing website packages (first run)..."
  npm install --prefix $root
}

# 3. build the website when there is no build yet, or the code is newer than the build
$buildId = Join-Path $webDir ".next\BUILD_ID"
$needBuild = $Rebuild -or -not (Test-Path $buildId)
if (-not $needBuild) {
  $built = (Get-Item $buildId).LastWriteTime
  $newer = Get-ChildItem (Join-Path $webDir "app"), (Join-Path $webDir "lib"), (Join-Path $webDir "components") -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -gt $built } | Select-Object -First 1
  if ($newer) { $needBuild = $true }
}
if ($needBuild) {
  Write-Host "  Building the website (about a minute)..."
  Push-Location $webDir
  try { cmd /c "npx next build > ""$(Join-Path $logs 'web-build.log')"" 2>&1" } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { Report fail "Website build failed" "see data\logs\web-build.log"; exit 1 }
  Report ok "Website built"
} else { Report ok "Website build is up to date" }

# 4. checks: what works and what won't
$ff = $null
if ($env:DY_FFMPEG_DIR -and (Test-Path (Join-Path $env:DY_FFMPEG_DIR "ffmpeg.exe"))) { $ff = Join-Path $env:DY_FFMPEG_DIR "ffmpeg.exe" }
if (-not $ff) { $ff = (Get-Command ffmpeg -ErrorAction SilentlyContinue).Source }
if (-not $ff) { $ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName }
if ($ff) { Report ok "FFmpeg (exports, thumbnails, waveforms)" } else { Report fail "FFmpeg not found" "exports won't work: winget install Gyan.FFmpeg" }

$models = Join-Path $root "data\models"
if (Test-Path (Join-Path $models "base.en")) { Report ok "Speech to text (Whisper base.en)" } else { Report warn "Speech to text model not downloaded" "it downloads on first transcription" }
if ((Test-Path (Join-Path $models "kokoro")) -or (Test-Path (Join-Path $models "piper"))) { Report ok "AI voices" } else { Report warn "No AI voices installed" "run .\scripts\setup-voices.ps1" }

$mail = EnvValue "DY_MAIL_BACKEND"
if ($env:DY_MAIL_BACKEND) { $mail = $env:DY_MAIL_BACKEND }
if ($mail -eq "smtp" -and (EnvValue "DY_SMTP_HOST")) { Report ok "Email is sent for real (SMTP from .env)" }
else { Report warn "Emails are not sent" "they are written to data\outbox (set DY_MAIL_BACKEND=smtp in .env to send them)" }

if (-not (EnvValue "DY_SECRET_KEY")) {
  Report warn "Using the built-in secret key" "fine on this computer; set your own DY_SECRET_KEY before putting it online (see docs/LOCAL_USE.md)"
}

$studio = "skipped"
if (-not $NoStudio) {
  $why = if (DockerReady) { "" } else { StartDocker }
  if (-not $why) {
    cmd /c "docker compose --env-file ""$root\.env"" -f ""$root\infra\docker-compose.yml"" --profile output up -d --pull never > ""$logs\livekit.log"" 2>&1"
    if ($LASTEXITCODE -eq 0) { Report ok "Live studio is running" "LiveKit, plus recording and streaming (egress)"; $studio = "on" }
    else { Report warn "LiveKit didn't start" "see data\logs\livekit.log; the live studio won't connect" }
  } else { Report warn $why "the live studio needs Docker; everything else works" }
}

# 5. daily backup (before anything can write to the database): only when the last one is a day old
if (-not $NoBackup) {
  $copyTo = EnvValue "DY_BACKUP_COPY_DIR"      # optional second place for each backup (another drive, a USB stick)
  $bargs = @("-I", (Join-Path $PSScriptRoot "backup.py"), "auto")
  if ($copyTo) { $bargs += @("--copy-to", $copyTo) }
  $lines = (& $py @bargs 2>&1 | Out-String).Trim() -split "`r?`n" | ForEach-Object { $_.Trim() }
  $main = $lines | Where-Object { $_ -like "Auto backup *" } | Select-Object -Last 1
  if ($LASTEXITCODE -eq 0 -and $main -match "Auto backup (made|skipped: last|skipped: no)") { Report ok $main }
  else { Report warn "Auto backup didn't run" ($lines | Select-Object -Last 1) }
  $copy = $lines | Where-Object { $_ -like "Backup copy *" } | Select-Object -Last 1
  if ($copy) { if ($copy -match "Backup copy (copied|up to date)") { Report ok $copy } else { Report warn $copy } }
}

# 6. start the API and the website
Write-Host "  Starting..."
$apiProc = Start-Process $py -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000" -WorkingDirectory $apiDir -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput (Join-Path $logs "api.out.log") -RedirectStandardError (Join-Path $logs "api.log")
$webProc = Start-Process "cmd.exe" -ArgumentList "/c", "npx next start -p 3000" -WorkingDirectory $webDir -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput (Join-Path $logs "web.log") -RedirectStandardError (Join-Path $logs "web.err.log")

function WaitFor([string]$url, [int]$seconds) {
  for ($i = 0; $i -lt $seconds; $i++) {
    try { $null = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2; return $true }
    catch { if ($_.Exception.Response) { return $true } }   # any HTTP answer (even 404) means the server is up
    Start-Sleep 1
  }
  return $false
}
function StopAll {   # taskkill /T stops each process with everything it started (npx -> cmd -> node for the website)
  foreach ($p in $apiProc, $webProc) { if ($p) { cmd /c "taskkill /PID $($p.Id) /T /F >nul 2>&1" } }
}

$apiUp = WaitFor "http://127.0.0.1:8000/api/v1/health" 90   # 127.0.0.1, not localhost: the API listens on IPv4 only
$webUp = $apiUp -and (WaitFor "http://127.0.0.1:3000/" 90)
if (-not ($apiUp -and $webUp)) {
  Report fail ("The " + $(if ($apiUp) { "website" } else { "API" }) + " didn't start") "see data\logs\api.log and data\logs\web.err.log"
  StopAll; exit 1
}
Report ok "DataYade is running" "http://localhost:3000   (API http://localhost:8000/docs)"
if ($studio -eq "on") { Write-Host "  The LiveKit container keeps running after you stop; stop them with: docker compose -f infra\docker-compose.yml --profile output stop" -ForegroundColor DarkGray }
Write-Host "  Logs: data\logs    Press Ctrl+C to stop." -ForegroundColor DarkGray
if (-not $NoBrowser) { Start-Process "http://localhost:3000" }

try {
  while (-not $apiProc.HasExited -and -not $webProc.HasExited) { Start-Sleep 2 }
  Report fail "A server stopped unexpectedly" "see data\logs"
} finally {
  StopAll
  Write-Host "DataYade stopped." -ForegroundColor Cyan
}
