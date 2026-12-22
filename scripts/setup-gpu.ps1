# Sets up AI pictures on a Windows PC with an NVIDIA graphics card (tested target: RTX 2060, 6 GB).
# Run from the DataYade folder, after the normal setup (docs/LOCAL_DEVELOPMENT.md):   .\scripts\setup-gpu.ps1
# It downloads, with your go-ahead at each step:
#   1. PyTorch with CUDA (about 2.5 GB) and diffusers into apps\api\.venv
#   2. Stable Diffusion 1.5 (half-precision files, about 2.5 GB) into data\models\sd15
# Then it makes one test picture to prove it works. Nothing else is installed or changed.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "apps\api\.venv\Scripts\python.exe"
$model = Join-Path $root "data\models\sd15"

function Confirm-Step($text) {
  $a = Read-Host "$text  Continue? (y/n)"
  if ($a -notmatch '^(y|yes)$') { Write-Host "Stopped. Nothing more was changed."; exit 1 }
}

Write-Host "== Checking this PC =="
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $smi) { Write-Host "nvidia-smi not found: install the latest NVIDIA driver (GeForce Experience or nvidia.com/drivers), restart, and run this again."; exit 1 }
& nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
if (-not (Test-Path $py)) { Write-Host "apps\api\.venv not found: run .\scripts\dev.ps1 (or the steps in docs/LOCAL_DEVELOPMENT.md) first."; exit 1 }
$ver = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
Write-Host "Python in the DataYade venv: $ver"
if ([version]$ver -lt [version]"3.10" -or [version]$ver -gt [version]"3.13") {
  Write-Host "PyTorch publishes Windows CUDA builds for Python 3.10 to 3.13. Recreate apps\api\.venv with Python 3.12 (winget install Python.Python.3.12), then run this again."
  exit 1
}

Confirm-Step "Step 1: download and install PyTorch with CUDA (about 2.5 GB) and diffusers into apps\api\.venv."
& $py -m pip install --upgrade torch --index-url https://download.pytorch.org/whl/cu126
if ($LASTEXITCODE -ne 0) { exit 1 }
& $py -m pip install -r (Join-Path $root "apps\api\requirements-images.txt")
if ($LASTEXITCODE -ne 0) { exit 1 }
$cuda = & $py -c "import torch; print(torch.cuda.is_available() and torch.cuda.get_device_name(0) or 'NO GPU')"
Write-Host "PyTorch sees: $cuda"
if ($cuda -eq "NO GPU") { Write-Host "PyTorch can't use the graphics card. Update the NVIDIA driver and run this again."; exit 1 }

Confirm-Step "Step 2: download Stable Diffusion 1.5 (licence: CreativeML OpenRAIL-M, no harmful or illegal uses; about 2.5 GB) from Hugging Face into data\models\sd15."
$env:DY_SD_DIR = $model
& $py -c @"
import os
from huggingface_hub import snapshot_download
d = os.environ['DY_SD_DIR']
common = ['model_index.json', '*/*.json', '*/*.txt']
snapshot_download('stable-diffusion-v1-5/stable-diffusion-v1-5', local_dir=d, allow_patterns=common + ['*/*.fp16.safetensors'])
if not any(f.endswith('.safetensors') for f in os.listdir(os.path.join(d, 'unet'))):
    print('No half-precision files; downloading the full-precision ones (about 5 GB)')
    snapshot_download('stable-diffusion-v1-5/stable-diffusion-v1-5', local_dir=d, allow_patterns=common + ['*/*.safetensors'],
                      ignore_patterns=['*/*.fp16.safetensors', '*/*non_ema*'])
print('model in', d)
"@
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "== Test picture (the first one also loads the model from disk: allow a minute on a hard drive) =="
Push-Location (Join-Path $root "apps\api")
& $py -c @"
import time
from app.imagegen import DiffusersEngine
e = DiffusersEngine()
print('status:', e.status())
t = time.time(); png = e.generate('a lighthouse on a cliff at sunset, photo', '', 512, 512, 25, 1234)
print('first picture: %.1f s' % (time.time() - t))
t = time.time(); png = e.generate('a lighthouse on a cliff at sunset, photo', '', 512, 512, 25, 1235)
print('second picture: %.1f s' % (time.time() - t))
open('../../data/gpu-test.png', 'wb').write(png)
print('saved data/gpu-test.png')
"@
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { exit 1 }
Write-Host "Done. Restart the DataYade API; 'AI pictures' on the dashboard is now ready."
