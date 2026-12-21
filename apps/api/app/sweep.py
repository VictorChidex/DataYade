"""Disk sweep: remove files that no database record points at, and keep the rebuildable cache under a size cap.

What counts as in use:
- media folder: an asset's storage key, or the part file of an unfinished chunked upload or local recording;
- cache folder: thumbnails/waveforms/proxies whose stem is a live asset's storage key (the `exports` folder is left to the purge);
- renders folder: the output file and work folder of a queued or running job.
Only files older than `sweep_min_age_minutes` are touched, so a file written moments before its row is committed is safe.
Thumbnails and waveforms are rebuilt on request, so when the cache is over `cache_limit_mb` the oldest of them go first.
Proxies are left alone by the cap (the editor falls back to the original while one is missing, but rebuilding is slow).

Run by hand with `python -m app.sweep` (add `--apply` to delete; without it, it only reports).
"""
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import Asset, Job, LocalTrack, UploadSession

log = logging.getLogger("dy.sweep")
REBUILDABLE = (".thumb.jpg", ".peaks.json")


def _size(p: Path) -> int:
    if p.is_dir():
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    return p.stat().st_size


def _remove(p: Path) -> None:
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    else:
        p.unlink(missing_ok=True)


def sweep(db: Session, now: datetime | None = None, apply: bool = True) -> dict:
    """Find (and with apply=True delete) orphaned files and trim the cache. Returns counts, bytes and the paths involved."""
    now_ts = (now or datetime.now(timezone.utc)).timestamp()
    min_age = settings.sweep_min_age_minutes * 60
    old = lambda p: now_ts - p.stat().st_mtime > min_age  # noqa: E731
    keys = set(db.scalars(select(Asset.storage_key)))
    stems = {k.split(".")[0] for k in keys}
    parts = {u.part_key for u in db.scalars(select(UploadSession))}
    parts |= {t.part_key for t in db.scalars(select(LocalTrack).where(LocalTrack.status.in_(("uploading", "saving"))))}
    active_jobs = set(db.scalars(select(Job.id).where(Job.status.in_(("queued", "running")))))

    orphans: list[Path] = []
    if settings.media_dir.exists():
        orphans += [p for p in settings.media_dir.iterdir() if p.is_file() and p.name not in keys and p.name not in parts and old(p)]
    if settings.cache_dir.exists():
        orphans += [p for p in settings.cache_dir.iterdir() if p.is_file() and p.name.split(".")[0] not in stems and old(p)]
    if settings.render_dir.exists():
        orphans += [p for p in settings.render_dir.iterdir()
                    if p.name.split(".")[0].removesuffix("-work") not in active_jobs and old(p)]

    r = {"orphans": len(orphans), "orphan_bytes": sum(_size(p) for p in orphans), "trimmed": 0, "trimmed_bytes": 0,
         "paths": [str(p) for p in orphans]}
    if apply:
        for p in orphans:
            _remove(p)

    # size cap on what can be rebuilt on request (oldest first)
    if settings.cache_dir.exists():
        gone = set(orphans)
        files = [p for p in settings.cache_dir.iterdir() if p.is_file() and p not in gone]
        total = sum(p.stat().st_size for p in files)
        limit = settings.cache_limit_mb * 1024 * 1024
        for p in sorted((p for p in files if p.name.endswith(REBUILDABLE)), key=lambda p: p.stat().st_mtime):
            if total <= limit:
                break
            n = p.stat().st_size
            total -= n
            r["trimmed"] += 1
            r["trimmed_bytes"] += n
            r["paths"].append(str(p))
            if apply:
                p.unlink(missing_ok=True)
        r["cache_bytes_after"] = total
    return r


if __name__ == "__main__":  # pragma: no cover - manual tool
    import sys

    from .db import SessionLocal
    do = "--apply" in sys.argv
    with SessionLocal() as db:
        res = sweep(db, apply=do)
    for p in res.pop("paths"):
        print(("deleted " if do else "would delete ") + p)
    print(res)
