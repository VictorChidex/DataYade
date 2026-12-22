"""Waveform peaks, built in the background so a long file never holds up a request.

Uploads and recordings queue their waveform as soon as they land. The waveform endpoint answers 202
("pending") until it is ready; actions that need the numbers right away (Remove silences) build it inline.
A per-file lock means a background build and an inline one never both decode the same file."""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import mediatools
from .config import settings
from .db import SessionLocal
from .models import Asset
from .storage import storage

log = logging.getLogger("datayade.peaks")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="peaks")
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()
_queued: set[str] = set()
_failed: dict[str, float] = {}  # storage key -> when the last build failed
RETRY_AFTER_FAIL_S = 60


def has_audio(a: Asset) -> bool:
    return a.media_type == "audio" or bool(a.meta.get("has_audio"))


def path(a: Asset):
    return settings.cache_dir / f"{a.storage_key.split('.')[0]}.peaks.json"


def cached(a: Asset) -> list[int] | None:
    """The cached peaks, or None. On Windows a file being swapped in can't be opened for a moment: that reads as
    "not yet" rather than an error (the next ask finds it)."""
    p = path(a)
    try:
        return json.loads(p.read_text())
    except FileNotFoundError:
        return None
    except (PermissionError, json.JSONDecodeError):
        return None


def _swap_in(tmp, dest, tries: int = 20) -> None:
    """Replace dest with tmp; on Windows that fails while someone has dest open for reading, so try again briefly."""
    for i in range(tries):
        try:
            tmp.replace(dest)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05)


def _lock(key: str) -> threading.Lock:
    with _guard:
        return _locks.setdefault(key, threading.Lock())


def build(a: Asset) -> list[int] | None:
    """Decode and cache the peaks now (or return them if another thread just did). None if it failed."""
    key = a.storage_key
    with _lock(key):
        got = cached(a)
        if got is not None:
            return got
        try:
            peaks = mediatools.waveform(storage.path(key))
        except Exception:  # noqa: BLE001  (a timeout is a failure, not a crash of the worker)
            log.exception("waveform for %s failed", a.id)
            peaks = None
        if peaks is None:
            _failed[key] = time.monotonic()
            return None
        _failed.pop(key, None)
        settings.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path(a).with_suffix(".part")
        tmp.write_text(json.dumps(peaks))
        _swap_in(tmp, path(a))  # readers never see half a file
        return peaks


def recently_failed(a: Asset) -> bool:
    t = _failed.get(a.storage_key)
    return t is not None and time.monotonic() - t < RETRY_AFTER_FAIL_S


def _run(asset_id: str) -> None:
    try:
        with SessionLocal() as db:
            a = db.get(Asset, asset_id)
            if a:
                db.expunge(a)  # keep only the fields we need; no connection held during the decode
        if a:
            build(a)
    finally:
        with _guard:
            _queued.discard(asset_id)


def schedule(a: Asset) -> bool:
    """Queue a background build for a file with audio (once at a time per file). Returns whether one was queued."""
    if not has_audio(a) or path(a).exists():
        return False
    with _guard:
        if a.id in _queued:
            return False
        _queued.add(a.id)
    _pool.submit(_run, a.id)
    return True
