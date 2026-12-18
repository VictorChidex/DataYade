"""Background preview-proxy generation (one at a time; low priority CPU work).

A proxy's state lives in the asset's meta: "pending" (queued or being made), "ready" or "failed".
A failed encode is retried once automatically; after that the editor offers a manual retry, and
the original file is used for preview meanwhile. Pending proxies are re-queued when the server starts."""
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from . import mediatools
from .config import settings
from .db import SessionLocal
from .models import Asset
from .storage import storage

log = logging.getLogger("datayade.proxies")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="proxy")
AUTO_ATTEMPTS = 2  # the first try plus one automatic retry


def proxy_path(storage_key: str):
    return settings.cache_dir / f"{storage_key.split('.')[0]}.proxy.mp4"


def needs_proxy(a: Asset) -> bool:
    return a.media_type == "video" and (a.meta.get("height") or 0) > mediatools.PROXY_MIN_HEIGHT


def schedule(asset_id: str) -> None:
    _pool.submit(_run, asset_id)


def request(db, a: Asset, reset: bool = False) -> bool:
    """Mark the asset's proxy as pending and queue it (if this file should have one). Commits."""
    if not needs_proxy(a):
        return False
    a.meta = {**a.meta, "proxy": "pending", **({"proxy_attempts": 0} if reset else {})}
    db.commit()
    schedule(a.id)
    return True


def _run(asset_id: str) -> None:
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:  # short session: do NOT hold a DB connection during the long encode
        a = db.get(Asset, asset_id)
        key = a.storage_key if a else None
    if not key:
        return
    try:
        ok = mediatools.make_proxy(storage.path(key), proxy_path(key))
    except Exception:  # noqa: BLE001  (a timeout or a vanished file is a failed attempt, not a stuck "pending")
        log.exception("proxy for %s failed", asset_id)
        ok = False
    with SessionLocal() as db:
        a = db.get(Asset, asset_id)  # may have been deleted meanwhile
        if not a:
            return
        if ok:
            a.meta = {**a.meta, "proxy": "ready"}
            db.commit()
            return
        tries = int(a.meta.get("proxy_attempts") or 0) + 1
        again = tries < AUTO_ATTEMPTS
        a.meta = {**a.meta, "proxy": "pending" if again else "failed", "proxy_attempts": tries}
        db.commit()
    if again:
        schedule(asset_id)


def recover() -> int:
    """At startup: re-queue proxies that were waiting when the server stopped (and older files that never got one).
    A proxy file already on disk just marks the asset ready. Returns how many were queued."""
    queued = 0
    with SessionLocal() as db:
        for a in db.scalars(select(Asset).where(Asset.media_type == "video")).all():
            if not needs_proxy(a) or a.meta.get("proxy") in ("ready", "failed"):
                continue
            if proxy_path(a.storage_key).exists():
                a.meta = {**a.meta, "proxy": "ready"}
                db.commit()
            else:
                request(db, a)
                queued += 1
    return queued
