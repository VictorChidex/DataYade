"""In-process render worker. Single concurrent render (CPU-friendly); the same Job table
will feed a Redis-backed worker later without API changes.

Queue order: the worker always takes the queued export whose plan has the highest `queue_priority`, oldest first
within the same priority. A running export is never interrupted."""
import hashlib
import logging
import time
import shutil
import subprocess
import threading
import uuid
from datetime import datetime, timezone

from .config import settings
from .db import SessionLocal
from .mediatools import find_bin, find_font, graph_file_flag, pick_encoder
from .models import Asset, Job, Plan, UsageEvent, Workspace
from .renderer import AssetRef, build_command, export_filename, prepare_reversed
from .storage import storage
from .timeline import Timeline

log = logging.getLogger("dataYade.jobs")
_wake = threading.Event()
_worker: threading.Thread | None = None
_procs: dict[str, subprocess.Popen] = {}
_cancel: set[str] = set()
_lock = threading.Lock()
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


MAX_RESTARTS = 1   # an export interrupted by a restart runs again this many times; a further interruption fails it


def recover_stale() -> int:
    """After a restart: exports still waiting stay in the queue; one that was running goes back in the queue and starts
    again from the beginning (its half-made file is thrown away), at most MAX_RESTARTS times, so an export that keeps
    bringing the server down can't loop forever. Exports are only counted against the allowance when they finish, so a
    re-run isn't charged twice. Returns how many are queued; the worker is woken for them."""
    with SessionLocal() as db:
        for j in db.query(Job).filter(Job.status.in_(["running", "queued"])).all():
            if j.kind != "render":
                j.status, j.error = "failed", "Interrupted by server restart"
            elif j.status == "running":
                n = int((j.params or {}).get("restarts", 0))
                if n < MAX_RESTARTS:
                    j.params = {**(j.params or {}), "restarts": n + 1}   # a new dict, so the JSON column saves
                    j.status, j.progress, j.error = "queued", 0.0, ""
                else:
                    j.status, j.error = "failed", "Interrupted by a server restart again; start the export again"
                    j.finished_at = datetime.now(timezone.utc)
                _discard(j.id)
        db.commit()
        waiting = db.query(Job).filter(Job.status == "queued", Job.kind == "render").count()
    if waiting:
        log.info("%d export(s) waiting after the restart; starting the worker", waiting)
        submit("")
    return waiting


def _stem(job: Job) -> str:
    n = int((job.params or {}).get("restarts", 0))
    return job.id if not n else f"{job.id}-r{n}"


def _discard(job_id: str) -> None:
    """Throw away an interrupted export's half-made files. On Windows a file still held open (an FFmpeg left over from
    the stopped server) can't be deleted: skip it; the disk sweep removes it later."""
    for f in settings.render_dir.glob(f"{job_id}*"):
        try:
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        except OSError:
            log.warning("could not remove %s yet (still in use?)", f.name)


def queue(db) -> list[Job]:
    """Queued exports in the order they will run: plan priority (high first), then oldest first."""
    prio = {p.key: int(p.limits.get("queue_priority", 0)) for p in db.query(Plan)}
    plan_of = dict(db.query(Workspace.id, Workspace.plan_key))
    q = db.query(Job).filter(Job.status == "queued", Job.kind == "render").all()
    return sorted(q, key=lambda j: (-prio.get(plan_of.get(j.workspace_id), 0), _aware(j.created_at)))


def _aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def ahead(db, job: Job) -> int:
    """How many exports will run before this queued one (the running one included)."""
    if job.status != "queued":
        return 0
    order = [j.id for j in queue(db)]
    running = db.query(Job).filter(Job.status == "running", Job.kind == "render").count()
    return running + (order.index(job.id) if job.id in order else 0)


def _loop() -> None:
    while True:
        _wake.wait(5)   # also wakes on its own, so nothing waits forever if a signal is missed
        _wake.clear()
        last = None
        while True:
            with SessionLocal() as db:
                nxt = queue(db)
                job_id = nxt[0].id if nxt else None
            if not job_id or job_id == last:   # nothing queued, or the same job came back still queued: don't spin
                break
            last = job_id
            try:
                _run(job_id)
            except Exception:  # noqa: BLE001  one bad job must not stop the worker
                log.exception("render worker: job %s", job_id)
                with SessionLocal() as db:
                    j = db.get(Job, job_id)
                    if j and j.status in ("queued", "running"):
                        _finish(db, j, "failed", "Internal error")


def submit(job_id: str) -> None:
    """Wake the worker; it picks the highest-priority queued export (not necessarily this one)."""
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_loop, name="render", daemon=True)
            _worker.start()
    _wake.set()


def request_cancel(job_id: str) -> None:
    with _lock:
        _cancel.add(job_id)
        p = _procs.get(job_id)
    if p and p.poll() is None:
        p.terminate()


def _finish(db, job: Job, status: str, error: str = "") -> None:
    """Final state write. Retried: a job must never be left 'running' because of a transient DB error."""
    for attempt in range(5):
        try:
            job.status, job.error = status, error[:2000]
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
            if job.kind == "render" and status in ("done", "failed"):
                from . import notify
                name = job.params.get("title") or "your project"
                link = f"/editor/{job.workspace_id}/{job.project_id}" if job.project_id else "/dashboard"
                notify.add(db, job.user_id, job.workspace_id, f"export.{status}",
                           f"Export of “{name}” is ready in the media library" if status == "done"
                           else f"Export of “{name}” failed: {error[:160]}", link)
            return
        except Exception:
            log.exception("could not record final status for job %s (attempt %d)", job.id, attempt + 1)
            db.rollback()
            time.sleep(0.5 * (attempt + 1))


def time_limit(total_seconds: float) -> float:
    """Wall-clock seconds a render of `total_seconds` of output may take before it is stopped."""
    return min(settings.render_time_ceiling_s, max(settings.render_time_floor_s, settings.render_time_factor * total_seconds))


def _cover_path(db, job) -> str | None:
    """The cover image chosen for an MP3 export, if it is still in the workspace's library (else the export goes without one)."""
    cid = job.params.get("cover_asset_id")
    a = db.get(Asset, cid) if cid else None
    if not a or a.workspace_id != job.workspace_id or a.media_type != "image":
        return None
    return str(storage.path(a.storage_key))


def _run(job_id: str) -> None:
    settings.render_dir.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if not job or job.status != "queued":
            return
        fmt = job.params.get("format", "mp4")  # mp4 (video) or mp3 / wav (sound only)
        stem = _stem(job)   # a re-run after a restart gets its own names: a left-over FFmpeg may still hold the old file
        tmp = settings.render_dir / f"{stem}.{fmt}"
        if job_id in _cancel:
            _finish(db, job, "cancelled"); return
        job.status = "running"
        from . import fonts as _fonts
        _fonts.WORKSPACE.set(job.workspace_id)   # this workspace's uploaded fonts can be drawn, nobody else's
        db.commit()
        try:
            tl = Timeline.model_validate(job.params["timeline"])
            refs = {}
            for a in db.query(Asset).filter(Asset.workspace_id == job.workspace_id,
                                            Asset.id.in_({c.asset_id for t in tl.tracks if t.kind != 'text' and not t.hidden for c in t.clips})):
                refs[a.id] = AssetRef(str(storage.path(a.storage_key)), a.media_type,
                                      bool(a.meta.get("has_audio")))
            missing = {c.asset_id for t in tl.tracks if t.kind != 'text' and not t.hidden for c in t.clips} - refs.keys()
            if missing:
                raise ValueError(f"Missing assets: {sorted(missing)}")
            enc, enc_args = pick_encoder(job.params.get("hardware", True))
            workdir = settings.render_dir / f"{stem}-work"
            workdir.mkdir(exist_ok=True)
            tl, refs = prepare_reversed(tl, refs, find_bin("ffmpeg"), str(workdir))   # long reversed clips, on disk first
            cmd, total = build_command(tl, refs, str(tmp), enc, enc_args, find_bin("ffmpeg"),
                                       find_font(), str(workdir), graph_file_flag(), "" if fmt == "mp4" else fmt,
                                       window=(job.params["start"], job.params["end"]) if job.params.get("end") is not None else None,
                                       chapters=bool(job.params.get("chapters", True)), title=job.params.get("title", ""),
                                       year=job.created_at.year if job.created_at else None,
                                       loudness=job.params.get("loudness", ""), cover=_cover_path(db, job), artist=job.params.get("artist", ""),
                                       album=job.params.get("album", ""))
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 creationflags=_NOWIN)
            with _lock:
                _procs[job_id] = p
            limit = time_limit(total)
            timed_out = threading.Event()

            def _overtime():
                if p.poll() is None:
                    timed_out.set()
                    p.kill()
            watchdog = threading.Timer(limit, _overtime)
            watchdog.daemon = True
            watchdog.start()
            err_buf: list[str] = []
            threading.Thread(target=lambda: err_buf.append(p.stderr.read()), daemon=True).start()
            for line in p.stdout:
                if line.startswith("out_time_us="):
                    try:
                        prog = min(0.99, int(line.split("=")[1]) / 1e6 / total)
                        if prog - job.progress >= 0.01:  # keep DB writes sparse
                            job.progress = prog
                            db.commit()
                    except ValueError:
                        pass
            p.wait()
            watchdog.cancel()
            if timed_out.is_set():
                raise RuntimeError(f"Stopped: the export was still running after {limit / 60:.0f} min, the time limit for "
                                   f"{total / 60:.1f} min of video. Nothing was charged; try again or export a shorter range")
            if job_id in _cancel:
                _finish(db, job, "cancelled"); return
            if p.returncode != 0 or not tmp.exists():
                raise RuntimeError("FFmpeg failed: " + "".join(err_buf)[-800:])
            # Promote render into the library as a new asset (content-addressed key).
            h = hashlib.sha256()
            with open(tmp, "rb") as fh:
                while chunk := fh.read(1 << 20):
                    h.update(chunk)
            digest = h.hexdigest()
            existing = db.query(Asset).filter(Asset.workspace_id == job.workspace_id,
                                              Asset.sha256 == digest).first()
            if existing:  # identical output already in the library (e.g. re-export of an unchanged project)
                asset = existing
            else:
                key = f"{uuid.uuid4().hex}.{fmt}"
                tmp.replace(storage.path(key))
                from .mediatools import probe
                asset = Asset(workspace_id=job.workspace_id, uploader_id=job.user_id,
                              filename=export_filename(job.params.get("title", ""), fmt,
                                                       (job.params["start"], job.params["end"]) if job.params.get("end") is not None else None,
                                                       fallback=f"render-{job_id[:8]}"),
                              media_type="video" if fmt == "mp4" else "audio",
                              mime={"mp4": "video/mp4", "mp3": "audio/mpeg", "wav": "audio/wav"}[fmt],
                              size=storage.path(key).stat().st_size, sha256=digest,
                              storage_key=key, meta=probe(storage.path(key)), source="render")
                db.add(asset)
                db.flush()
            db.add(UsageEvent(workspace_id=job.workspace_id, user_id=job.user_id, kind="export",
                              quantity=1, meta={"seconds": total, "encoder": enc, "job": job_id}))
            job.result_asset_id, job.progress = asset.id, 1.0
            _finish(db, job, "done")
        except Exception as e:  # failure => no export usage recorded (no charge)
            log.exception("render job %s failed", job_id)
            db.rollback()
            _finish(db, job, "failed", str(e))
        finally:
            with _lock:
                _procs.pop(job_id, None)
                _cancel.discard(job_id)
            tmp.unlink(missing_ok=True)
            shutil.rmtree(settings.render_dir / f"{stem}-work", ignore_errors=True)
