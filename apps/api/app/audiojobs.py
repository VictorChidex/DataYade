"""Runs one AI audio job (see aiaudio.py): a voiceover from text, or a voice clean-up of a library file.
The result is a new file in the media library; the original is never changed."""
import hashlib
import logging
import shutil
import subprocess
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from . import aiaudio, notify, quota
from .config import settings
from .db import SessionLocal
from .mediatools import find_bin, probe
from .models import Asset, AudioJob, UsageEvent
from .storage import storage

log = logging.getLogger("dy.audiojobs")


def _ffmpeg(*args: str) -> None:
    exe = find_bin("ffmpeg")
    if not exe:
        raise aiaudio.EngineUnavailable("FFmpeg is not available")
    r = subprocess.run([exe, "-v", "error", "-y", *args], capture_output=True, timeout=3 * 3600)
    if r.returncode != 0:
        log.error("ffmpeg failed: %s", (r.stderr or b"")[-500:].decode(errors="replace"))
        raise RuntimeError("FFmpeg could not convert the audio")


def _slug(text: str, n: int = 6) -> str:
    return "-".join("".join(ch for ch in w if ch.isalnum()) for w in text.lower().split()[:n]).strip("-") or "voice"


def run(job_id: str) -> None:
    with SessionLocal() as db:
        j = db.get(AudioJob, job_id)
        if not j or j.status not in ("queued", "running"):
            return
        j.status = "running"
        db.commit()
        work = settings.render_dir / f"aiaudio-{j.id}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            if j.kind == "voice":
                out, name, mime, media_type, seconds = _voice(j, work)
            else:
                src = db.get(Asset, j.source_id)
                if not src or src.workspace_id != j.workspace_id:
                    return _fail(db, j, "The file was deleted")
                out, name, mime, media_type, seconds = _clean(j, src, work)
            _save(db, j, out, name, mime, media_type, seconds)
        except (aiaudio.EngineUnavailable, ValueError) as e:
            _fail(db, j, str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("AI audio job %s failed", j.id)
            _fail(db, j, f"It could not be made ({type(e).__name__})")
        finally:
            shutil.rmtree(work, ignore_errors=True)


def _voice(j: AudioJob, work):
    eng = aiaudio.get_voice()
    wav = work / "voice.wav"
    (secs, took) = aiaudio.timed(eng.speak, j.text, j.voice, j.speed, wav)
    j.engine, j.seconds = eng.name, took
    out = work / "voice.m4a"
    _ffmpeg("-i", str(wav), "-c:a", "aac", "-b:a", "160k", str(out))
    return out, f"voice-{_slug(j.text)}.m4a", "audio/mp4", "audio", secs


def _clean(j: AudioJob, src: Asset, work):
    path = storage.path(src.storage_key)
    if not (src.media_type == "audio" or src.meta.get("has_audio")):
        raise ValueError("This file has no sound to clean up")
    if float(src.meta.get("duration") or 0) > aiaudio.MAX_CLEAN_MINUTES * 60:
        raise ValueError(f"Too long: up to {aiaudio.MAX_CLEAN_MINUTES} minutes can be cleaned at a time")
    eng = aiaudio.get_clean()
    raw = work / "in.wav"
    _ffmpeg("-i", str(path), "-vn", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(raw))   # the model works on 48 kHz speech
    (done_dir := work / "out").mkdir()
    cleaned, took = aiaudio.timed(eng.clean, raw, done_dir)
    j.engine, j.seconds = eng.name, took
    stem = src.filename.rsplit(".", 1)[0][:80]
    if src.media_type == "video":   # same picture (copied, not re-encoded), cleaned sound
        out = work / "clean.mp4"
        _ffmpeg("-i", str(path), "-i", str(cleaned), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", str(out))
        return out, f"{stem} (voice cleaned).mp4", "video/mp4", "video", float(src.meta.get("duration") or 0)
    out = work / "clean.m4a"
    _ffmpeg("-i", str(cleaned), "-c:a", "aac", "-b:a", "192k", str(out))
    return out, f"{stem} (voice cleaned).m4a", "audio/mp4", "audio", float(src.meta.get("duration") or 0)


def _save(db, j: AudioJob, out, name: str, mime: str, media_type: str, seconds: float) -> None:
    data_size = out.stat().st_size
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    with quota.lock(j.workspace_id):
        asset = db.scalar(select(Asset).where(Asset.workspace_id == j.workspace_id, Asset.sha256 == digest))
        if not asset:
            try:
                quota.check(db, j.workspace_id, data_size)
            except Exception:  # noqa: BLE001  HTTPException 402
                return _fail(db, j, "Storage quota exceeded: free some space, then try again")
            key = f"{uuid.uuid4().hex}.{name.rsplit('.', 1)[-1]}"
            shutil.move(str(out), storage.path(key))
            meta = probe(storage.path(key))
            meta.update({"ai": j.kind, **({"voice": j.voice, "text": j.text[:500], "licence": aiaudio.voice_licence(j.voice)} if j.kind == "voice" else {"cleaned_from": j.source_id})})
            asset = Asset(workspace_id=j.workspace_id, uploader_id=j.user_id, filename=name[:255], media_type=media_type, mime=mime,
                          size=data_size, sha256=digest, storage_key=key, source="ai", tags=["ai", "ai-voice" if j.kind == "voice" else "cleaned"],
                          meta=meta)
            db.add(asset)
            db.add(UsageEvent(workspace_id=j.workspace_id, user_id=j.user_id, kind="storage.ai", quantity=data_size))
            db.flush()
        if j.kind == "voice":
            db.add(UsageEvent(workspace_id=j.workspace_id, user_id=j.user_id, kind="voice", quantity=max(1, round(seconds))))
        j.status, j.asset_id, j.result_seconds, j.finished_at = "ready", asset.id, round(seconds, 1), datetime.now(timezone.utc)
        db.commit()
    what = f"Your voiceover “{j.text[:60]}”" if j.kind == "voice" else "The cleaned-up copy"
    notify.add(db, j.user_id, j.workspace_id, f"{j.kind}.ready", f"{what} is ready in the media library", "/dashboard")


def _fail(db, j: AudioJob, why: str) -> None:
    j.status, j.error, j.finished_at = "failed", why[:300], datetime.now(timezone.utc)
    db.commit()
    what = "A voiceover" if j.kind == "voice" else "A voice clean-up"
    notify.add(db, j.user_id, j.workspace_id, f"{j.kind}.failed", f"{what} could not be made: {why}"[:300], "/dashboard")


def recover() -> None:
    """After a restart, unfinished jobs go back in the queue."""
    with SessionLocal() as db:
        for j in db.scalars(select(AudioJob).where(AudioJob.status.in_(("queued", "running")))).all():
            j.status = "queued"
            db.commit()
            aiaudio.enqueue(j.id)
