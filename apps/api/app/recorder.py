"""Recording lifecycle: reconcile with Egress, then move the finished file into the media library as an Asset."""
import hashlib
import logging
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import livekit
from .config import settings
from .db import SessionLocal
from .mediatools import probe
from .models import Asset, Recording, Studio, UsageEvent
from .storage import storage

log = logging.getLogger("dy.recorder")
OPEN = ("starting", "recording", "paused", "processing")


def raw_path(rec_id: str):
    return settings.recordings_dir / f"{rec_id}.mp4"


def container_path(rec_id: str, part: int = 0) -> str:
    # where infra/docker-compose.yml mounts settings.recordings_dir inside Egress
    return f"/out/{rec_id}.mp4" if part == 0 else f"/out/{rec_id}_{part}.mp4"


def part_path(rec_id: str, part: int):
    return raw_path(rec_id) if part == 0 else settings.recordings_dir / f"{rec_id}_{part}.mp4"


def _join(rec: Recording, parts: list):
    """Pieces recorded between pauses -> one file. Same Egress preset each time, so the streams are copied, not re-encoded."""
    import subprocess
    from .mediatools import find_bin
    out = settings.recordings_dir / f"{rec.id}_joined.mp4"
    lst = settings.recordings_dir / f"{rec.id}_parts.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    try:
        r = subprocess.run([find_bin("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                            "-movflags", "+faststart", str(out)], capture_output=True, timeout=1800)
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(r.stderr.decode(errors="replace")[-300:])
    finally:
        lst.unlink(missing_ok=True)
    for p in parts:
        p.unlink(missing_ok=True)
    return out


def _fail(db: Session, rec: Recording, msg: str) -> None:
    rec.status, rec.error, rec.ended_at = "failed", msg[:300], rec.ended_at or datetime.now(timezone.utc)
    db.commit()
    from . import notify
    studio = db.get(Studio, rec.studio_id)
    notify.add(db, rec.started_by, rec.workspace_id, "recording.failed",
               f"Recording in “{studio.name if studio else 'a studio'}” failed: {msg[:160]}", "/dashboard")


def _settled(p) -> bool:
    """File exists, has content and has stopped growing."""
    try:
        n = p.stat().st_size
        if n == 0:
            return False
        time.sleep(0.3)
        return p.stat().st_size == n
    except OSError:
        return False


def ingest(db: Session, rec: Recording) -> None:
    """Claim the recording (so concurrent pollers don't both import it), then turn the file into an Asset."""
    claimed = db.execute(update(Recording).where(Recording.id == rec.id, Recording.status.in_(OPEN)).values(status="ingesting")).rowcount
    db.commit()
    if claimed != 1:
        db.refresh(rec)
        return
    db.refresh(rec)
    paths = [part_path(rec.id, i) for i in range(rec.parts or 1)]
    ready = [p for p in paths if _settled(p)]
    if len(ready) < len(paths):
        ended = rec.ended_at or datetime.now(timezone.utc)
        if (datetime.now(timezone.utc) - (ended if ended.tzinfo else ended.replace(tzinfo=timezone.utc))).total_seconds() < settings.recording_import_wait_s:
            rec.status = "processing"  # Egress says done but a file isn't visible/finished yet: try again on the next poll
            db.commit()
            return
        if not ready:
            return _fail(db, rec, "The recording file was not found. Is the recordings folder shared with the Egress container?")
        log.warning("recording %s: %d of %d pieces missing; importing the rest", rec.id, len(paths) - len(ready), len(paths))
    key = f"{uuid.uuid4().hex}.mp4"
    dst = storage.path(key)
    try:
        src = ready[0] if len(ready) == 1 else _join(rec, ready)
        shutil.move(str(src), str(dst))
        h = hashlib.sha256()
        with open(dst, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        meta = probe(dst)
        studio = db.get(Studio, rec.studio_id)
        stamp = (rec.started_at if rec.started_at.tzinfo else rec.started_at.replace(tzinfo=timezone.utc)).strftime("%Y-%m-%d %H-%M")
        name = f"{(studio.name if studio else 'Studio')[:80]} recording {stamp}.mp4"
        asset = Asset(workspace_id=rec.workspace_id, uploader_id=rec.started_by, filename=name, media_type="video", mime="video/mp4",
                      size=dst.stat().st_size, sha256=h.hexdigest(), storage_key=key, meta=meta, source="recording")
        db.add(asset)
        db.add(UsageEvent(workspace_id=rec.workspace_id, user_id=rec.started_by, kind="storage.recording", quantity=asset.size))
        db.flush()
        rec.asset_id, rec.status = asset.id, "ready"
        rec.ended_at = rec.ended_at or datetime.now(timezone.utc)
        db.commit()
        asset_id = asset.id
        from . import notify, peaks, proxies, transcribe
        notify.add(db, rec.started_by, rec.workspace_id, "recording.ready", f"“{name}” is ready in the media library", "/dashboard")
        proxies.request(db, asset)
        peaks.schedule(asset)  # recordings are often 720p+: give them a light preview copy too
        transcribe.auto_enqueue(asset_id)
    except Exception:  # noqa: BLE001
        log.exception("could not import recording %s", rec.id)
        db.rollback()
        try:
            storage.delete(key)
        except ValueError:
            pass
        rec = db.get(Recording, rec.id)
        _fail(db, rec, "The recording finished but could not be saved to the library")


def sync(db: Session, rec: Recording, studio: Studio) -> Recording:
    """Bring our row in line with Egress. A recording can end by itself (room emptied, egress crash)."""
    if rec.status not in OPEN or rec.status == "paused" or not rec.egress_id:
        return rec  # paused: the last piece's Egress has ended on purpose; nothing to import until Stop
    try:
        items = livekit.list_egress(studio.room_name, rec.egress_id)
    except Exception:  # noqa: BLE001
        return rec
    st = (items[0].get("status") if items else "EGRESS_COMPLETE") or ""
    if st == "EGRESS_ACTIVE" and rec.status == "starting":
        rec.status = "recording"
        db.commit()
    elif st == "EGRESS_COMPLETE":
        ingest(db, rec)
    elif st in ("EGRESS_FAILED", "EGRESS_ABORTED", "EGRESS_LIMIT_REACHED"):
        _fail(db, rec, "The recording failed or was cut off")
    return rec


def finalize_later(rec_id: str, timeout: int = 180) -> None:
    """After Stop, wait for Egress to finish the file even if nobody keeps the page open."""
    def run():
        end = time.time() + timeout
        while time.time() < end:
            with SessionLocal() as db:
                rec = db.get(Recording, rec_id)
                if not rec or rec.status not in OPEN:
                    return
                sync(db, rec, db.get(Studio, rec.studio_id))
                if rec.status not in OPEN:
                    return
            time.sleep(2)
        with SessionLocal() as db:
            rec = db.get(Recording, rec_id)
            if rec and rec.status in OPEN:
                _fail(db, rec, "Timed out waiting for the recording to finish")
    threading.Thread(target=run, name=f"rec-{rec_id[:6]}", daemon=True).start()


def recover() -> None:
    """On startup: anything still open from before a restart is reconciled (finished files are imported, dead ones fail)."""
    with SessionLocal() as db:
        for rec in db.scalars(select(Recording).where(Recording.status.in_(OPEN + ("ingesting",)))).all():
            if rec.status == "ingesting":  # crashed mid-import
                rec.status = "processing"
                db.commit()
            studio = db.get(Studio, rec.studio_id)
            if studio:
                sync(db, rec, studio)
            if rec.status in OPEN:
                # Egress unreachable now; if the file is already complete on disk we can still import, otherwise leave it open to retry
                if raw_path(rec.id).exists() and rec.status == "processing":
                    ingest(db, rec)
