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
from .models import Asset, Transcript
from .storage import storage

log = logging.getLogger("dy.transcribe")
SAMPLE_RATE = 16000


class EngineUnavailable(RuntimeError):
    pass


class Engine(Protocol):
    name: str

    def transcribe(self, samples, language: str, progress: Callable[[float], None]) -> tuple[list[dict], str]:
        """samples: float32 mono 16 kHz numpy array. Returns ([{start, end, text}], language)."""


class WhisperEngine:
    """faster-whisper running on this machine. Nothing is uploaded anywhere."""
    def __init__(self):
        self._model = None
        self._lock = threading.Lock()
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
            self._model = WhisperModel(str(settings.transcribe_model_dir), device="cpu", compute_type="int8")
        return self._model

    def transcribe(self, samples, language, progress):
        with self._lock:
            model = self._load()
            total = max(len(samples) / SAMPLE_RATE, 0.001)
            # word timestamps make caption boundaries follow the actual speech (segment times alone are coarse)
            segs, info = model.transcribe(samples, language=language or None, vad_filter=False, condition_on_previous_text=False,
                                          word_timestamps=True)
            out = []
            for s in segs:  # lazy: lets us report progress
                text = s.text.strip()
                if text:
                    words = [w for w in (s.words or []) if w.end > w.start]
                    start, end = (words[0].start, words[-1].end) if words else (s.start, s.end)
                    out.append({"start": round(float(start), 2), "end": round(float(end), 2), "text": text})
                progress(min(1.0, float(s.end) / total))
            return out, info.language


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
            for i, s in enumerate(segs):
                s["id"] = i
            _set(db, t, status="ready", progress=1.0, segments=segs, language=lang or "", duration=round(dur, 2),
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
            t = Transcript(asset_id=a.id, workspace_id=ws.id, requested_by=a.uploader_id, status="queued")
            db.add(t)
            db.add(AuditLog(actor_id=a.uploader_id, action="transcript.auto", detail={"asset": a.id}))
            db.commit()
            enqueue(t.id)
            return True
    except Exception:  # noqa: BLE001
        log.exception("auto-transcribe could not be queued")
        return False
