"""AI audio on this machine: a voice from text (Kokoro) and voice clean-up (DeepFilterNet). Nothing is sent anywhere.

- Voice: Kokoro-82M through kokoro-onnx (Apache-2.0 model, MIT package). Model files live in data/models/kokoro and are
  put there once by scripts/setup-gpu.ps1. Runs on the CPU (faster than real time on a desktop CPU) or the GPU.
- Clean-up: the `deep-filter` command-line program from DeepFilterNet (MIT/Apache-2.0), in data/tools. It removes
  background noise and room echo from speech; it runs on the CPU, faster than real time.

Both run as background jobs, one at a time; results go into the media library as new files (the original is kept).
The engines sit behind small interfaces so the tests (and later a cloud service, with approval) can replace them."""
import logging
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Protocol

from .config import settings

log = logging.getLogger("dy.aiaudio")
VOICE_LICENCE = "Kokoro-82M (Apache-2.0)"
MAX_TEXT = 3000          # characters per voiceover
MAX_CLEAN_MINUTES = 120  # length of media that can be cleaned in one go


class EngineUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------- voice from text
class VoiceEngine(Protocol):
    name: str

    def status(self) -> tuple[bool, str]: ...

    def voices(self) -> list[str]: ...

    def speak(self, text: str, voice: str, speed: float, out_wav: Path) -> float:
        """Write a WAV file; returns its length in seconds."""


# English voices from Kokoro v1.0, with a plain description (a = American, b = British; f = female, m = male)
VOICES = {
    "af_heart": "Heart (US, female)", "af_bella": "Bella (US, female)", "af_sarah": "Sarah (US, female)", "af_nicole": "Nicole (US, female)",
    "am_michael": "Michael (US, male)", "am_adam": "Adam (US, male)", "am_eric": "Eric (US, male)",
    "bf_emma": "Emma (UK, female)", "bf_isabella": "Isabella (UK, female)", "bm_george": "George (UK, male)", "bm_lewis": "Lewis (UK, male)",
}


class KokoroEngine:
    def __init__(self):
        self._k = None
        self._lock = threading.Lock()
        self.name = "kokoro-82m"

    def _files(self) -> tuple[Path, Path]:
        d = settings.voice_model_dir
        return d / "kokoro-v1.0.onnx", d / "voices-v1.0.bin"

    def status(self) -> tuple[bool, str]:
        model, voices = self._files()
        if not (model.exists() and voices.exists()):
            return False, "No voice model on this computer yet (run scripts/setup-gpu.ps1)"
        try:
            import kokoro_onnx  # noqa: F401
        except ImportError as e:
            return False, f"The voice software is not installed ({e.name}); run scripts/setup-gpu.ps1"
        return True, ""

    def _load(self):
        if self._k is None:
            ok, why = self.status()
            if not ok:
                raise EngineUnavailable(why)
            from kokoro_onnx import Kokoro
            model, voices = self._files()
            self._k = Kokoro(str(model), str(voices))
        return self._k

    def voices(self) -> list[str]:
        return list(VOICES)

    def speak(self, text, voice, speed, out_wav):
        import wave
        import numpy as np
        with self._lock:
            k = self._load()
            samples, rate = k.create(text, voice=voice, speed=speed, lang="en-us" if voice.startswith("a") else "en-gb")
        pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1, 1) * 32767).astype("<i2")
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(rate))
            w.writeframes(pcm.tobytes())
        return len(pcm) / float(rate)


# ---------------------------------------------------------------- voice clean-up
class CleanEngine(Protocol):
    name: str

    def status(self) -> tuple[bool, str]: ...

    def clean(self, in_wav: Path, out_dir: Path) -> Path:
        """Takes a 48 kHz WAV; returns the cleaned WAV's path (inside out_dir)."""


def deep_filter_bin() -> Path | None:
    if settings.deepfilter_bin and Path(settings.deepfilter_bin).exists():
        return Path(settings.deepfilter_bin)
    for p in sorted(settings.tools_dir.glob("deep-filter*.exe")) + sorted(settings.tools_dir.glob("deep-filter*")):
        if p.is_file():
            return p
    return None


class DeepFilterEngine:
    name = "deepfilternet3"

    def status(self) -> tuple[bool, str]:
        if not deep_filter_bin():
            return False, "The voice clean-up program isn't on this computer yet (run scripts/setup-gpu.ps1)"
        return True, ""

    def clean(self, in_wav, out_dir):
        exe = deep_filter_bin()
        if not exe:
            raise EngineUnavailable(self.status()[1])
        r = subprocess.run([str(exe), "-o", str(out_dir), str(in_wav)], capture_output=True, timeout=3 * 3600)
        out = out_dir / in_wav.name
        if r.returncode != 0 or not out.exists():
            log.error("deep-filter failed: %s", (r.stderr or b"")[-500:].decode(errors="replace"))
            raise RuntimeError("The clean-up program stopped with an error")
        return out


_voice: VoiceEngine | None = None
_clean: CleanEngine | None = None


def get_voice() -> VoiceEngine:
    global _voice
    _voice = _voice or KokoroEngine()
    return _voice


def get_clean() -> CleanEngine:
    global _clean
    _clean = _clean or DeepFilterEngine()
    return _clean


# ---------------------------------------------------------------- worker (one job at a time, both kinds)
_q: "queue.Queue[str]" = queue.Queue()
_started = False
_start_lock = threading.Lock()


def enqueue(job_id: str) -> None:
    global _started
    _q.put(job_id)
    with _start_lock:
        if not _started:
            threading.Thread(target=_loop, name="aiaudio", daemon=True).start()
            _started = True


def _loop() -> None:
    from . import audiojobs
    while True:
        jid = _q.get()
        try:
            audiojobs.run(jid)
        except Exception:  # noqa: BLE001
            log.exception("AI audio job crashed for %s", jid)


def timed(fn, *a):
    t0 = time.monotonic()
    res = fn(*a)
    return res, round(time.monotonic() - t0, 1)
