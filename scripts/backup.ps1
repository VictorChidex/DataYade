# Back up DataYade's database, media, fonts and recordings to backups\dataYade-<time>.zip (safe while it's running).
#   .\scripts\backup.ps1                 -> backups\
#   .\scripts\backup.ps1 D:\MyBackups    -> another folder or drive
param([string]$To = "")
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root "apps\api\.venv\Scripts\python.exe"
if ($To) { & $py -I (Join-Path $PSScriptRoot "backup.py") backup $To } else { & $py -I (Join-Path $PSScriptRoot "backup.py") backup }
