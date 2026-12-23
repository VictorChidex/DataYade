# Running DataYade on the GPU PC (AI pictures, voice and speech)

AI pictures, AI voice, voice clean-up and faster speech to text run on the computer that runs the DataYade API: pictures and speech to text on its NVIDIA graphics card, voice and clean-up on its processor. Nothing is sent to an outside service and nothing is paid for. This guide moves DataYade to that PC: the Acer Predator Orion 3000 (Intel Core i7-10700, RTX 2060 with 6 GB, 32 GB RAM, hard drive, Windows 11).

## What to expect on this PC
| | |
|---|---|
| Model | Stable Diffusion 1.5 (`stable-diffusion-v1-5/stable-diffusion-v1-5`), half precision, about 2.5 GB |
| Sizes | 512 × 512, 768 × 512, 512 × 768 |
| Speed (typical for an RTX 2060; measured by the setup script's test) | about 5 to 10 s per 512 × 512 picture at 25 steps |
| First picture after starting the API | slower: the model loads from the hard drive (tens of seconds), then stays in memory |
| Licence | CreativeML OpenRAIL-M: commercial use allowed, but no harmful or illegal uses, and those rules pass on to your users |
| Safety | the model's own safety checker stays on; a flagged picture fails with a message instead of being saved |
| Limit | the plan's monthly `ai_generations` (Free 5, Creator 30, ...); failed pictures don't count |

## What the other AI parts need
| Part | Model / program | Size | Licence | Runs on |
|---|---|---|---|---|
| Speech to text | Whisper medium.en (faster-whisper) | about 1.5 GB | MIT | GPU when PyTorch sees it, else CPU; about 1 GB of graphics memory |
| AI voice | Kokoro-82M, 27 English voices: through sherpa-onnx (`scripts/setup-voices.ps1`, any PC) or kokoro-onnx (this script) | about 384 MB / 340 MB | Apache-2.0 | CPU: about 2 s per second of speech on a laptop |
| Voice clean-up | DeepFilterNet 3 (`deep-filter` program) | about 20 MB | MIT / Apache-2.0 | CPU, faster than real time |
| AI voice in many English accents | Piper (`piper.exe`) and 8 voice files; run `scripts/setup-voices.ps1` (no GPU needed) | about 580 MB | MIT (program); voices: VCTK CC BY 4.0, CMU ARCTIC free, others CC BY / CC BY-SA / public domain | CPU, several times faster than real time |

The kokoro-onnx package reads words aloud with the help of espeak-ng, which is GPL-licensed. That's fine for running DataYade yourself; check it before distributing DataYade as a product.

## 1. Install DataYade on the Predator
On the Predator, in PowerShell:
1. Install the tools (each one downloads from its publisher):
   - `winget install Git.Git`
   - `winget install Python.Python.3.12`. Use 3.12, not a newer Python: PyTorch has no CUDA builds for newer ones yet.
   - `winget install OpenJS.NodeJS.LTS`
   - `winget install Gyan.FFmpeg`
   - Docker Desktop, for the live studio
2. Install the latest NVIDIA driver (GeForce Experience, or nvidia.com/drivers), then restart.
3. Get the code: `git clone https://github.com/VictorChidex/DataYade.git` and `cd DataYade`.
4. Create the Python environment with 3.12:
   ```powershell
   py -3.12 -m venv apps\api\.venv
   apps\api\.venv\Scripts\python -m pip install -r apps\api\requirements.txt
   ```
5. Install the web packages: `cd apps\web; npm install; cd ..\..`
6. Settings:
   - **Copy `.env` from the old PC yourself** (USB stick or similar). It holds the email password and secret key, so never commit it or send it by chat or email.
   - Then change `DY_NODE_IP` in it to the Predator's own network address. `ipconfig` shows it as the "IPv4 Address".
7. Your existing projects and media (optional): copy the whole `data` folder from the old PC to the same place on the Predator **while DataYade is stopped on both**. Without it, the Predator starts empty.
8. Start the live services and the app as in [LOCAL_DEVELOPMENT.md](LOCAL_DEVELOPMENT.md):
   - `docker compose --env-file .env -f infra\docker-compose.yml --profile output up -d`
   - the API, then the web app

## 2. Add the GPU software and the models
```powershell
.\scripts\setup-gpu.ps1
```
The script checks the driver and the Python version, then asks before each of five steps. Answer "n" to skip one:
1. PyTorch with CUDA and diffusers (about 2.5 GB). Needed for pictures and for speech to text on the GPU.
2. AI pictures: Stable Diffusion 1.5 (about 2.5 GB).
3. Speech to text: Whisper medium.en (about 1.5 GB). The script points `.env` at it.
4. AI voice: kokoro-onnx and the Kokoro model (about 340 MB).
5. Voice clean-up: the `deep-filter` program (about 20 MB).

Then it tests each part it set up and prints the times:
- two test pictures (one saved to `data\gpu-test.png`);
- a test voiceover (`data\voice-test.wav`);
- a clean-up of that voiceover;
- Whisper transcribing the voiceover, which shows whether it ran on the GPU.

Then restart the API. On the account page, **This computer → AI features** shows what is ready.

## 3. Use it
Dashboard, then **AI pictures**:
- Describe the picture, and optionally what to leave out.
- Pick a size, steps (more steps means more detail but slower), and a seed. The same seed and prompt give the same picture.
- Finished pictures go to the media library, tagged "ai", with the prompt and seed kept.
- You get a notification when each one is done or fails. "Reuse" puts a picture's settings back in the form.

**AI voice** (dashboard): write what should be said (up to 3,000 characters), pick a voice and speed, and the voiceover goes into the media library as an audio file tagged "ai-voice". Counted against the plan's monthly AI voice minutes (Free 10, Creator 60).

In the editor, **+ Voiceover** does the same and puts the finished voiceover on the timeline at the playhead.

**Clean up voice** (editor, the ✦ next to a file with sound): makes a new copy with background noise and room echo removed. A video keeps its picture as it is, with only the sound replaced. The original is kept. Up to 2 hours at a time.

**Speech to text** works as before (Transcribe in the editor's Captions panel), with the bigger model and on the GPU.

## Troubleshooting
- **"No image model on this computer yet":** step 2 hasn't been run, or `DY_IMAGE_MODEL_DIR` points somewhere else.
- **"No NVIDIA GPU that PyTorch can use":** update the driver, then run the script again. To try it without a GPU (minutes per picture), set `DY_IMAGE_ALLOW_CPU=true`.
- **"The picture could not be made (OutOfMemoryError)":** another program is using the graphics card (a game, or video encoding). Close it, or use 512 × 512.
- **Speech to text still runs on the CPU:** PyTorch must see the GPU (step 1). To force one or the other, set `DY_TRANSCRIBE_DEVICE` to `cpu` or `cuda` in `.env`.
- **A hard drive is slow to load the model.** An SSD would make the first picture after a restart much faster. Later pictures aren't affected.
