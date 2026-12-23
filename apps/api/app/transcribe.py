"""Speech-to-text. The engine sits behind a tiny interface so a cloud service can replace local Whisper later.

Runs one job at a time on a background thread (it is CPU heavy). Audio is decoded with FFmpeg, so no extra
audio library is needed."""
import logging
import queue
import subprocess
import sys
import threading
import types
from datetime import datetime, timezone
from typing import Callable, Protocol

from sqlalchemy import select

from .config import settings
from .db import SessionLocal
from .mediatools import find_bin
from .models import Asset, Transcript, UsageEvent
from .storage import storage

log = logging.getLogger("dy.transcribe")
SAMPLE_RATE = 16000


class EngineUnavailable(RuntimeError):
    pass


class Engine(Protocol):
    name: str

    def transcribe(self, samples, language: str, progress: Callable[[float], None]) -> tuple[list[dict], str]:
        """samples: float32 mono 16 kHz numpy array. Returns ([{start, end, text}], language)."""


def pick_device() -> str:
    """Where Whisper runs: "cuda" when an NVIDIA GPU is usable, else "cpu" (DY_TRANSCRIBE_DEVICE: auto|cpu|cuda).
    The GPU path needs NVIDIA's cuBLAS and cuDNN libraries; PyTorch's CUDA build ships them, so the GPU is only used
    when PyTorch itself can see the GPU (installed by scripts/setup-gpu.ps1). Without them a CUDA load can crash the
    process, which is why "auto" doesn't simply try it."""
    pref = (settings.transcribe_device or "auto").lower()
    if pref == "cpu":
        return "cpu"
    try:
        import torch
        ok = bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001  not installed, or a broken install
        ok = False
    if ok:
        import os
        from pathlib import Path
        if hasattr(os, "add_dll_directory"):   # Windows: let CTranslate2 find the cuBLAS/cuDNN DLLs that come with PyTorch
            lib = Path(torch.__file__).parent / "lib"
            if lib.is_dir():
                os.add_dll_directory(str(lib))
        return "cuda"
    if pref == "cuda":
        raise EngineUnavailable("DY_TRANSCRIBE_DEVICE=cuda, but no NVIDIA GPU that PyTorch can use was found (run scripts/setup-gpu.ps1)")
    return "cpu"


class WhisperEngine:
    """faster-whisper running on this machine (CPU, or an NVIDIA GPU when there is one). Nothing is uploaded anywhere."""
    def __init__(self):
        self._model = None
        self._lock = threading.Lock()
        self.device = ""
        self.name = f"whisper:{settings.transcribe_model_dir.name}"

    def _load(self):
        if self._model is None:
            if not (settings.transcribe_model_dir / "model.bin").exists():
                raise EngineUnavailable(f"Speech model not found in {settings.transcribe_model_dir}")
            try:
                try:
                    import av  # noqa: F401
                except ImportError:  # faster-whisper imports PyAV for its own audio decoding, which we never use (FFmpeg does that)
                    sys.modules["av"] = types.ModuleType("av")
                from faster_whisper import WhisperModel
            except ImportError as e:
                raise EngineUnavailable(f"faster-whisper is not installed ({e.name})")
            self.device = pick_device()
            try:
                # GPU: 8-bit weights with 16-bit maths (fits a medium model in about 1 GB of a 6 GB card); CPU: 8-bit
                self._model = WhisperModel(str(settings.transcribe_model_dir), device=self.device,
                                           compute_type="int8_float16" if self.device == "cuda" else "int8")
            except Exception:  # noqa: BLE001
                if self.device != "cuda" or (settings.transcribe_device or "auto").lower() == "cuda":
                    raise
                log.exception("Whisper could not start on the GPU; using the CPU")
                self.device = "cpu"
                self._model = WhisperModel(str(settings.transcribe_model_dir), device="cpu", compute_type="int8")
            self.name = f"whisper:{settings.transcribe_model_dir.name}:{self.device}"
        return self._model

    def transcribe(self, samples, language, progress):
        with self._lock:
            model = self._load()
            total = max(len(samples) / SAMPLE_RATE, 0.001)
            # word timestamps make caption boundaries follow the actual speech (segment times alone are coarse)
            # the prompt makes the model keep hesitations ("um", "uh") instead of silently dropping them: we need them to cut them out
            segs, info = model.transcribe(samples, language=language or None, vad_filter=False, condition_on_previous_text=False,
                                          word_timestamps=True, initial_prompt=FILLER_PROMPT if (language or "en").startswith("en") else None)
            out = []
            for s in segs:  # lazy: lets us report progress
                words = [w for w in (s.words or []) if w.end > w.start]
                text = strip_fillers(s.text.strip())  # captions read clean; the fillers stay in `words` so they can be cut
                if text:
                    clean = [w for w in words if not is_filler(w.word)] or words
                    start, end = (clean[0].start, clean[-1].end) if clean else (s.start, s.end)
                    out.append({"start": round(float(start), 2), "end": round(float(end), 2), "text": text,
                                "words": [[round(float(w.start), 2), round(float(w.end), 2), w.word.strip()] for w in words]})
                elif words:
                    out.append({"start": 0, "end": 0, "text": "", "words": [[round(float(w.start), 2), round(float(w.end), 2), w.word.strip()] for w in words]})
                progress(min(1.0, float(s.end) / total))
            return drop_silent(out, samples), info.language


def drop_silent(segs: list[dict], samples, quiet: float = 0.12) -> list[dict]:
    """Whisper sometimes writes words that were never said, mostly over silence at the end ("And that's it for the
    next one."). A caption whose words mostly sit where the sound is far quieter than the speech around it (under
    `quiet` times the typical word's loudness) is dropped. Real speech always has sound under it."""
    import numpy as np
    a = np.abs(np.asarray(samples, dtype=np.float32))
    def level(w):
        i, j = int(w[0] * SAMPLE_RATE), max(int(w[1] * SAMPLE_RATE), int(w[0] * SAMPLE_RATE) + 1)
        return float(a[i:j].mean()) if i < len(a) else 0.0
    levels = [level(w) for s in segs for w in s.get("words") or []]
    if len(levels) < 8:
        return segs
    floor = float(np.median(levels)) * quiet
    keep = []
    for s in segs:
        ws = s.get("words") or []
        if ws and sum(level(w) < floor for w in ws) * 2 > len(ws):
            log.info("dropped words heard in silence: %r", s.get("text") or " ".join(w[2] for w in ws))
            continue
        keep.append(s)
    return keep


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if settings.transcribe_engine != "whisper":
        raise EngineUnavailable("Transcription is turned off on this server")
    _engine = _engine or WhisperEngine()
    return _engine


def decode_audio(path) -> "object":
    """Audio track -> float32 mono 16 kHz array, via FFmpeg."""
    import numpy as np
    exe = find_bin("ffmpeg")
    if not exe:
        raise EngineUnavailable("FFmpeg is not available")
    r = subprocess.run([exe, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"],
                       capture_output=True, timeout=3600)
    if r.returncode != 0 or not r.stdout:
        raise ValueError("The audio could not be read")
    return np.frombuffer(r.stdout, dtype=np.float32)


# ---------------------------------------------------------------- worker
_q: "queue.Queue[str]" = queue.Queue()
_started = False
_start_lock = threading.Lock()


def enqueue(transcript_id: str) -> None:
    global _started
    _q.put(transcript_id)
    with _start_lock:
        if not _started:
            threading.Thread(target=_loop, name="transcribe", daemon=True).start()
            _started = True


def recover() -> None:
    """After a restart, anything unfinished goes back in the queue."""
    with SessionLocal() as db:
        for t in db.scalars(select(Transcript).where(Transcript.status.in_(("queued", "running")))).all():
            t.status, t.progress = "queued", 0.0
            db.commit()
            enqueue(t.id)


def _loop() -> None:
    while True:
        tid = _q.get()
        try:
            run(tid)
        except Exception:  # noqa: BLE001
            log.exception("transcription crashed for %s", tid)


def _set(db, t: Transcript, **kw) -> None:
    for k, v in kw.items():
        setattr(t, k, v)
    t.updated_at = datetime.now(timezone.utc)
    db.commit()
    if kw.get("status") in ("ready", "failed"):
        from . import notify
        a = db.get(Asset, t.asset_id)
        if a:
            notify.add(db, a.uploader_id, t.workspace_id, f"transcript.{kw['status']}",
                       f"Transcript of “{a.filename}” is ready" if kw["status"] == "ready"
                       else f"Transcript of “{a.filename}” failed: {str(kw.get('error', ''))[:160]}", "/dashboard")


def run(transcript_id: str) -> None:
    with SessionLocal() as db:
        t = db.get(Transcript, transcript_id)
        if not t or t.status != "queued":
            return
        a = db.get(Asset, t.asset_id)
        if not a:
            return _set(db, t, status="failed", error="The media was deleted")
        _set(db, t, status="running", progress=0.0, error="")
        try:
            samples = decode_audio(storage.path(a.storage_key))
            dur = len(samples) / SAMPLE_RATE
            if dur > settings.transcribe_max_minutes * 60:
                return _set(db, t, status="failed", error=f"Too long: the limit is {settings.transcribe_max_minutes} minutes")
            last = [0.0]

            def progress(p: float) -> None:
                if p - last[0] >= 0.03:  # don't hammer the database
                    last[0] = p
                    _set(db, t, progress=round(p, 3))

            segs, lang = get_engine().transcribe(samples, settings.transcribe_language, progress)
            words = [w for s in segs for w in s.pop("words", [])]
            segs = [s for s in segs if s["text"].strip()]
            for i, s in enumerate(segs):
                s["id"] = i
            db.add(UsageEvent(workspace_id=t.workspace_id, user_id=t.requested_by or "", kind="transcription",
                              quantity=int(round(dur)), meta={"asset": a.id}))  # counts toward the monthly transcription minutes
            _set(db, t, status="ready", progress=1.0, segments=segs, words=words, language=lang or "", duration=round(dur, 2),
                 engine=get_engine().name, edited=False)
        except EngineUnavailable as e:
            _set(db, t, status="failed", error=str(e)[:300])
        except ValueError as e:
            _set(db, t, status="failed", error=str(e)[:300])
        except Exception:  # noqa: BLE001
            log.exception("transcription failed for asset %s", t.asset_id)
            _set(db, t, status="failed", error="Transcription failed unexpectedly")


MAX_AUTO_QUEUED = 10  # per workspace: a bulk upload can't bury the machine under hours of speech-to-text


def auto_enqueue(asset_id: str) -> bool:
    """If the workspace opted in, queue transcription for a new upload/recording. Best effort: never raises, never blocks the caller."""
    try:
        if settings.transcribe_engine != "whisper":
            return False
        from sqlalchemy import func
        from .models import AuditLog, Workspace
        with SessionLocal() as db:
            a = db.get(Asset, asset_id)
            if not a or a.media_type not in ("video", "audio") or a.source == "render" or not a.meta.get("has_audio", a.media_type == "audio"):
                return False
            ws = db.get(Workspace, a.workspace_id)
            if not ws or not ws.auto_captions or (a.meta.get("duration") or 0) > settings.transcribe_max_minutes * 60:
                return False
            if db.scalar(select(Transcript.id).where(Transcript.asset_id == a.id)):
                return False
            pending = db.scalar(select(func.count()).select_from(Transcript).where(Transcript.workspace_id == ws.id, Transcript.status.in_(("queued", "running"))))
            if pending >= MAX_AUTO_QUEUED:
                return False
            from . import guard, usage
            if guard.blocked(db):
                log.info("auto-captions skipped for %s: heavy work is paused (spending guard)", a.id)
                return False
            if not usage.transcription_room(db, ws.id, a.meta.get("duration") or 0)[0]:
                log.info("auto-captions skipped for %s: monthly transcription minutes used up", a.id)
                return False
            t = Transcript(asset_id=a.id, workspace_id=ws.id, requested_by=a.uploader_id, status="queued")
            db.add(t)
            db.add(AuditLog(actor_id=a.uploader_id, action="transcript.auto", detail={"asset": a.id}))
            db.commit()
            enqueue(t.id)
            return True
    except Exception:  # noqa: BLE001
        log.exception("auto-transcribe could not be queued")
        return False


# ------------------------------------------------------------------ filler words
FILLER_PROMPT = "Um, uh, so, you know, I mean, er, hmm, like."
FILLERS = {"um", "umm", "uhm", "uh", "uhh", "er", "err", "erm", "ah", "ahh", "hm", "hmm", "hmmm", "mm", "mmm", "mhm"}
_FILLER_RE = None


def _norm(w: str) -> str:
    return "".join(ch for ch in w.lower() if ch.isalpha())


def is_filler(word: str) -> bool:
    return _norm(word) in FILLERS


def strip_fillers(text: str) -> str:
    """Remove stand-alone hesitation sounds from caption text (and the punctuation hugging them).
    If a removed filler started a sentence, the next word gets the capital."""
    import re
    global _FILLER_RE
    _FILLER_RE = _FILLER_RE or re.compile(r"(?:(?<=\s)|^)(?:%s)\b[,.!?…-]*\s*" % "|".join(sorted(FILLERS, key=len, reverse=True)), re.I)
    out, last, cap_at = [], 0, []
    for m in _FILLER_RE.finditer(text):
        before = text[:m.start()].rstrip()
        out.append(text[last:m.start()])
        if not before or before[-1] in ".!?":
            cap_at.append(sum(len(x) for x in out))  # index in the output where the next word starts
        last = m.end()
    out.append(text[last:])
    res = "".join(out)
    res = re.sub(r"\s+([,.!?])", r"\1", res)
    lead = len(res) - len(res.lstrip(" ,."))
    res = res.lstrip(" ,.")
    res = res.rstrip()
    chars = list(res)
    for k in cap_at:
        k = max(0, k - lead)
        while k < len(chars) and not chars[k].isalpha():
            k += 1
        if k < len(chars):
            chars[k] = chars[k].upper()
    return "".join(chars)


def find_fillers(words: list, pad_before: float = 0.08, pad_after: float = 0.15) -> list[dict]:
    """Hesitation words with padding (the model's word edges are a little tight, a tail of the sound would remain),
    clamped so a cut never reaches into the neighbouring word; touching cuts are merged. words: [[start, end, text], ...]."""
    out: list[dict] = []
    for i, (s, e, w) in enumerate(words):
        if not is_filler(str(w)):
            continue
        prev_end = float(words[i - 1][1]) if i > 0 else 0.0
        next_start = float(words[i + 1][0]) if i + 1 < len(words) else float("inf")
        a = max(float(s) - pad_before, min(prev_end, float(s)), 0.0)
        b = min(float(e) + pad_after, max(next_start, float(e)))
        if out and a <= out[-1]["end"] + 1e-6:
            out[-1]["end"] = round(max(out[-1]["end"], b), 3)
            out[-1]["word"] += " " + str(w).strip(" ,.")
        else:
            out.append({"start": round(a, 3), "end": round(b, 3), "word": str(w).strip(" ,.")})
    return out
