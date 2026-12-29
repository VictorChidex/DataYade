# Restore a DataYade backup made by backup.ps1. Stop DataYade first. Nothing is deleted: the current database and
# folders are moved to data\before-restore-<time>\ before the backup is unpacked.
#   .\scripts\restore.ps1 backups\dataYade-20261228-210000.zip
param([Parameter(Mandatory = $true)][string]$Backup)
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root "apps\api\.venv\Scripts\python.exe"
& $py -I (Join-Path $PSScriptRoot "backup.py") restore $Backup
