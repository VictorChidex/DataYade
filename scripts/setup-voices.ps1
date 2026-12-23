# AI voice in many English accents, on this PC: the Piper voice program and voices trained on English speakers from
# many places (American, Canadian, English, Scottish, Welsh, Irish, Northern Irish, Indian, South African, Australian,
# New Zealand). No GPU needed: Piper runs on the CPU several times faster than real time. Nothing is sent anywhere
# when voices are made; this script only downloads files.
#
#   4. Kokoro (the most natural-sounding voices: 27 US and UK voices) through sherpa-onnx (Apache-2.0, about 34 MB)
#      and its Kokoro v1.0 voice pack (Apache-2.0, about 350 MB), from GitHub -> data\tools\sherpa, data\models\kokoro.
#      Each download's SHA-256 is checked. Kokoro is slower than Piper: about 2 s of work per second of speech on a laptop.
#
#   1. Piper for Windows (MIT, about 22 MB) from GitHub -> data\tools\piper
#   2. Eight voice files (about 560 MB) from Hugging Face (rhasspy/piper-voices) -> data\models\piper
#      Each file's MD5 is checked against Piper's published list.
#   3. Optional: L2-ARCTIC (about 77 MB): English spoken by people whose first language is Arabic, Mandarin, Hindi,
#      Korean, Spanish or Vietnamese. Its recordings are CC BY-NC 4.0 (non-commercial use only), so DataYade keeps
#      these voices hidden unless DY_VOICE_NONCOMMERCIAL=true is set.
#
# Licences of the recordings each voice learned from: VCTK CC BY 4.0; CMU ARCTIC free for any use; Alba CC BY 4.0;
# northern English male and southern English female (OpenSLR 83) CC BY-SA 4.0; Cori, John, Kristin public domain.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
function Confirm-Step($text) {
  $a = Read-Host "$text  Do this step? (y = yes, n = skip it)"
  return ($a -match '^(y|yes)$')
}
function Get-Checked($url, $out, $md5) {
  Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
  $h = (Get-FileHash -Algorithm MD5 $out).Hash.ToLower()
  if ($h -ne $md5) { Remove-Item $out; throw "$out did not download correctly (MD5 $h, expected $md5)" }
}

if (Confirm-Step "Step 1: download Piper for Windows (MIT, about 22 MB) from GitHub into data\tools\piper.") {
  $tools = Join-Path $root "data\tools"; New-Item -ItemType Directory -Force $tools | Out-Null
  $zip = Join-Path $env:TEMP "piper_windows_amd64.zip"
  Invoke-WebRequest -Uri "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip" -OutFile $zip -UseBasicParsing
  Expand-Archive -Force $zip $tools; Remove-Item $zip
}

$base = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0"
$voices = @(
  @("en_GB-vctk-medium", "en/en_GB/vctk/medium", "573025290fdc68812543b7438ace0c29", "68e82dee4c9a723e804f9fc0b14f1802"),
  @("en_US-arctic-medium", "en/en_US/arctic/medium", "497c47037c2e279faf467e0a06f965d2", "b7ed018d74f0d5ba7cd49051de43a461"),
  @("en_GB-alba-medium", "en/en_GB/alba/medium", "c07f313752bb3aba8061041666251654", "dbb6f2ede31082710665221417906e13"),
  @("en_GB-northern_english_male-medium", "en/en_GB/northern_english_male/medium", "4c9a9735bfb76ad67c8b31b23d6840a0", "0ce3f61a9604616ed475c921fdeedb1a"),
  @("en_GB-southern_english_female-low", "en/en_GB/southern_english_female/low", "596c7ed4d8488cf64e027765dce2dad1", "7548456e9f2bc4c16bf818be26618ea1"),
  @("en_GB-cori-medium", "en/en_GB/cori/medium", "f143307611eccea9d976235d0895f57c", "12b1dc45d8919f3475cf296d5f16a4c6"),
  @("en_US-john-medium", "en/en_US/john/medium", "70480857f21f2560f3a232722023b36d", "f2d04611b498e14d394385d1ec8a2d2d"),
  @("en_US-kristin-medium", "en/en_US/kristin/medium", "5fed42d2296baca042e2bf74785db725", "70bc97d350c796c64ea5e4d08241afac")
)
$l2 = @("en_US-l2arctic-medium", "en/en_US/l2arctic/medium", "a71d8acf9b01676931cd548f739382cd", "a0f29a10628f08dccd757aca57ccb163")
$md = Join-Path $root "data\models\piper"; New-Item -ItemType Directory -Force $md | Out-Null
$want = @()
if (Confirm-Step "Step 2: download 8 Piper voice files (about 560 MB) from Hugging Face into data\models\piper.") { $want += $voices }
if (Confirm-Step "Step 3 (optional): download L2-ARCTIC (about 77 MB; non-commercial use only, hidden unless DY_VOICE_NONCOMMERCIAL=true).") { $want += ,$l2 }
foreach ($v in $want) {
  $name, $dir, $m1, $m2 = $v
  $onnx = Join-Path $md "$name.onnx"
  if ((Test-Path $onnx) -and (Get-FileHash -Algorithm MD5 $onnx).Hash.ToLower() -eq $m1) { Write-Host "$name already here"; continue }
  Write-Host "Downloading $name ..."
  Get-Checked "$base/$dir/$name.onnx" $onnx $m1
  Get-Checked "$base/$dir/$name.onnx.json" "$onnx.json" $m2
}
# Step 4: Kokoro, the most natural-sounding voices (27 US and UK voices), run by sherpa-onnx's own program.
function Get-Sha($url, $out, $sha) {
  Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
  $h = (Get-FileHash -Algorithm SHA256 $out).Hash.ToLower()
  if ($h -ne $sha) { Remove-Item $out; throw "$out did not download correctly (SHA-256 $h, expected $sha)" }
}
if (Confirm-Step "Step 4: download Kokoro voices: sherpa-onnx for Windows (Apache-2.0, about 34 MB) and the Kokoro voice pack (Apache-2.0, about 350 MB), both from GitHub (k2-fsa/sherpa-onnx).") {
  $rel = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
  $tmp = Join-Path $env:TEMP "dy-kokoro"; New-Item -ItemType Directory -Force $tmp | Out-Null
  $sherpa = Join-Path $root "data\tools\sherpa"; $kokoro = Join-Path $root "data\models\kokoro"
  New-Item -ItemType Directory -Force $sherpa, $kokoro | Out-Null
  Write-Host "Downloading sherpa-onnx ..."
  Get-Sha "$rel/v2.0.4/sherpa-onnx-v2.0.4-win-x64-shared-MT-Release.tar.bz2" "$tmp\sherpa.tar.bz2" "111d4a471e049b65137bef589837f4fdcab4d4732cc4e4a7f2412f16063d41bc"
  tar -xjf "$tmp\sherpa.tar.bz2" -C $sherpa --strip-components=1
  Write-Host "Downloading the Kokoro voice pack (this takes a while) ..."
  Get-Sha "$rel/tts-models/kokoro-multi-lang-v1_0.tar.bz2" "$tmp\kokoro.tar.bz2" "60703707bc05ccd48d60e1eb723f38b07d6e474795a0b6a588d7220400e0f7a4"
  tar -xjf "$tmp\kokoro.tar.bz2" -C $kokoro --strip-components=1
  Remove-Item -Recurse $tmp
}
Write-Host "Done. Restart the DataYade API; the AI voice window lists the voices and accents it found."
