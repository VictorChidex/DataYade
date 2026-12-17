# One-command local start: API (:8000) + Web (:3000). No Docker/cloud needed.
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root "apps\api\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
  python -m venv "$root\apps\api\.venv"
  & $py -m pip install -r "$root\apps\api\requirements.txt"
}
if (-not (Test-Path "$root\node_modules") -and -not (Test-Path "$root\apps\web\node_modules")) { npm install --prefix "$root\apps\web" }
$api = Start-Process $py -ArgumentList "-m","uvicorn","app.main:app","--reload","--port","8000" -WorkingDirectory "$root\apps\api" -PassThru
$web = Start-Process npm.cmd -ArgumentList "run","dev" -WorkingDirectory "$root\apps\web" -PassThru
Write-Host "API http://localhost:8000/docs   Web http://localhost:3000   (Ctrl+C to stop)"
try { Wait-Process -Id $api.Id, $web.Id } finally { Stop-Process -Id $api.Id, $web.Id -Force -ErrorAction SilentlyContinue }
