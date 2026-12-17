"""Background preview-proxy generation (one at a time; low priority CPU work)."""
from concurrent.futures import ThreadPoolExecutor

from .config import settings
from .db import SessionLocal
from .mediatools import make_proxy
from .models import Asset
from .storage import storage

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="proxy")


def proxy_path(storage_key: str):
    return settings.cache_dir / f"{storage_key.split('.')[0]}.proxy.mp4"


def schedule(asset_id: str) -> None:
    _pool.submit(_run, asset_id)


def _run(asset_id: str) -> None:
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:  # short session: do NOT hold a DB connection during the long encode
        a = db.get(Asset, asset_id)
        key = a.storage_key if a else None
    if not key:
        return
    ok = make_proxy(storage.path(key), proxy_path(key))
    with SessionLocal() as db:
        a = db.get(Asset, asset_id)  # may have been deleted meanwhile
        if a:
            a.meta = {**a.meta, "proxy": "ready" if ok else "failed"}
            db.commit()
