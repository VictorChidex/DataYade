# Running DataYade on the GPU PC (AI pictures)

AI pictures are made on the computer that runs the DataYade API, on its NVIDIA graphics card. Nothing is sent to an outside service and nothing is paid for. This guide moves DataYade to that PC: the Acer Predator Orion 3000 (Intel Core i7-10700, RTX 2060 with 6 GB, 32 GB RAM, hard drive, Windows 11).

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

## 2. Add the GPU software and the model
```powershell
.\scripts\setup-gpu.ps1
```
The script:
1. checks the driver and the Python version;
2. asks before each download: PyTorch with CUDA and diffusers (about 2.5 GB), then the model (about 2.5 GB);
3. makes two test pictures, so you see the real speed, and saves one to `data\gpu-test.png`.

Then restart the API. **AI pictures** on the dashboard is ready.

## 3. Use it
Dashboard, then **AI pictures**:
- Describe the picture, and optionally what to leave out.
- Pick a size, steps (more steps means more detail but slower), and a seed. The same seed and prompt give the same picture.
- Finished pictures go to the media library, tagged "ai", with the prompt and seed kept.
- You get a notification when each one is done or fails. "Reuse" puts a picture's settings back in the form.

## Troubleshooting
- **"No image model on this computer yet":** step 2 hasn't been run, or `DY_IMAGE_MODEL_DIR` points somewhere else.
- **"No NVIDIA GPU that PyTorch can use":** update the driver, then run the script again. To try it without a GPU (minutes per picture), set `DY_IMAGE_ALLOW_CPU=true`.
- **"The picture could not be made (OutOfMemoryError)":** another program is using the graphics card (a game, or video encoding). Close it, or use 512 × 512.
- **A hard drive is slow to load the model.** An SSD would make the first picture after a restart much faster. Later pictures aren't affected.
