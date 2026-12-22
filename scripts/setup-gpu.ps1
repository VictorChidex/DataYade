# Sets up the AI features that use a PC's NVIDIA graphics card (tested target: RTX 2060, 6 GB).
# Run from the DataYade folder, after the normal setup (docs/GPU_PC_SETUP.md):   .\scripts\setup-gpu.ps1
# Each step asks first and can be skipped:
#   1. PyTorch with CUDA (about 2.5 GB) and diffusers into apps\api\.venv            (needed by 2 and 3)
#   2. AI pictures: Stable Diffusion 1.5, half precision (about 2.5 GB) -> data\models\sd15
#   3. Speech to text on the GPU: Whisper medium.en (about 1.5 GB) -> data\models\medium.en, set in .env
#   4. AI voice: kokoro-onnx and the Kokoro-82M model (about 340 MB) -> data\models\kokoro
#   5. Voice clean-up: the DeepFilterNet deep-filter program (about 20 MB) -> data\tools
# Then it runs a quick test of each part that was set up. Nothing else is installed or changed.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "apps\api\.venv\Scripts\python.exe"
$model = Join-Path $root "data\models\sd15"

function Confirm-Step($text) {
  $a = Read-Host "$text  Do this step? (y = yes, n = skip it)"
  return ($a -match '^(y|yes)$')
}
$done = @{}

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

if (Confirm-Step "Step 1: download and install PyTorch with CUDA (about 2.5 GB) and diffusers into apps\api\.venv.") {
& $py -m pip install --upgrade torch --index-url https://download.pytorch.org/whl/cu126
if ($LASTEXITCODE -ne 0) { exit 1 }
& $py -m pip install -r (Join-Path $root "apps\api\requirements-images.txt")
if ($LASTEXITCODE -ne 0) { exit 1 }
$cuda = & $py -c "import torch; print(torch.cuda.is_available() and torch.cuda.get_device_name(0) or 'NO GPU')"
Write-Host "PyTorch sees: $cuda"
if ($cuda -eq "NO GPU") { Write-Host "PyTorch can't use the graphics card. Update the NVIDIA driver and run this again."; exit 1 }
$done.torch = $true
}

if (Confirm-Step "Step 2 (AI pictures): download Stable Diffusion 1.5 (licence: CreativeML OpenRAIL-M, no harmful or illegal uses; about 2.5 GB) from Hugging Face into data\models\sd15.") {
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
$done.sd = $true
}

if (Confirm-Step "Step 3 (speech to text): install faster-whisper and download Whisper medium.en (MIT licence, about 1.5 GB) into data\models\medium.en, then point .env at it.") {
  & $py -m pip install faster-whisper
  if ($LASTEXITCODE -ne 0) { exit 1 }
  $env:DY_WH_DIR = Join-Path $root "data\models\medium.en"
  & $py -c "import os; from huggingface_hub import snapshot_download as d; d('Systran/faster-whisper-medium.en', local_dir=os.environ['DY_WH_DIR'], allow_patterns=['config.json','model.bin','tokenizer.json','vocabulary.*','preprocessor_config.json'])"
  if ($LASTEXITCODE -ne 0) { exit 1 }
  $envFile = Join-Path $root ".env"
  $lines = @(); if (Test-Path $envFile) { $lines = Get-Content $envFile | Where-Object { $_ -notmatch '^DY_TRANSCRIBE_MODEL_DIR=' } }
  $lines += "DY_TRANSCRIBE_MODEL_DIR=$($env:DY_WH_DIR)"
  [System.IO.File]::WriteAllLines($envFile, [string[]]$lines)   # UTF-8 without a byte-order mark (a BOM would hide the first setting)
  Write-Host "Set DY_TRANSCRIBE_MODEL_DIR in .env. Speech to text uses the GPU automatically when PyTorch sees it (DY_TRANSCRIBE_DEVICE=auto)."
  $done.whisper = $true
}

if (Confirm-Step "Step 4 (AI voice): install kokoro-onnx and download the Kokoro-82M voice model (Apache-2.0, about 340 MB) from GitHub into data\models\kokoro.") {
  & $py -m pip install kokoro-onnx
  if ($LASTEXITCODE -ne 0) { exit 1 }
  $kd = Join-Path $root "data\models\kokoro"; New-Item -ItemType Directory -Force $kd | Out-Null
  $base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
  foreach ($f in "kokoro-v1.0.onnx", "voices-v1.0.bin") { Invoke-WebRequest -Uri "$base/$f" -OutFile (Join-Path $kd $f) -UseBasicParsing }
  $done.voice = $true
}

if (Confirm-Step "Step 5 (voice clean-up): download the DeepFilterNet deep-filter program for Windows (MIT/Apache-2.0, about 20 MB) from GitHub into data\tools.") {
  $td = Join-Path $root "data\tools"; New-Item -ItemType Directory -Force $td | Out-Null
  $exe = "deep-filter-0.5.6-x86_64-pc-windows-msvc.exe"
  Invoke-WebRequest -Uri "https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/$exe" -OutFile (Join-Path $td $exe) -UseBasicParsing
  $done.clean = $true
}

Push-Location (Join-Path $root "apps\api")
if ($done.sd) {
Write-Host "== Test picture (the first one also loads the model from disk: allow a minute on a hard drive) =="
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
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
}
if ($done.voice) {
Write-Host "== Test voiceover =="
& $py -c @"
from pathlib import Path
from app.aiaudio import KokoroEngine
e = KokoroEngine(); print('status:', e.status())
import time; t = time.time()
secs = e.speak('Welcome to DataYade. This voice was made on this computer.', 'af_heart', 1.0, Path('../../data/voice-test.wav'))
print('%.1f s of speech in %.1f s; saved data/voice-test.wav' % (secs, time.time() - t))
"@
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
}
if ($done.clean -and (Test-Path ..\..\data\voice-test.wav)) {
Write-Host "== Test voice clean-up (on the test voiceover) =="
& $py -c @"
from pathlib import Path
from app.aiaudio import DeepFilterEngine
from app.audiojobs import _ffmpeg
out = Path('../../data/clean-test'); out.mkdir(exist_ok=True)
_ffmpeg('-i', '../../data/voice-test.wav', '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', str(out / 'in.wav'))   # the model works on 48 kHz
(out / 'done').mkdir(exist_ok=True)
print('cleaned:', DeepFilterEngine().clean(out / 'in.wav', out / 'done'))
"@
if ($LASTEXITCODE -ne 0) { Pop-Location; exit 1 }
}
if ($done.whisper) {
Write-Host "== Test speech to text =="
& $py -c @"
import os, time
from app.transcribe import WhisperEngine, decode_audio, pick_device
print('Whisper will run on:', pick_device())
if os.path.exists('../../data/voice-test.wav'):
    e = WhisperEngine(); t = time.time()
    segs, lang = e.transcribe(decode_audio('../../data/voice-test.wav'), 'en', lambda p: None)
    print('heard: %r in %.1f s on %s' % (' '.join(s['text'] for s in segs), time.time() - t, e.name))
"@
}
Pop-Location
Write-Host "Done. Restart the DataYade API so it picks up the new parts."
