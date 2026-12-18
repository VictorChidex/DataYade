"""Storage adapter. Local filesystem now; S3/R2 implements the same Protocol later."""
import logging
import re
import time
from pathlib import Path
from typing import Protocol

from .config import settings


log = logging.getLogger("dy.storage")


def remove_file(p: Path, wait: float = 2.0) -> bool:
    """Delete a file, tolerating Windows' "in use by another process" while a background reader (waveform, proxy,
    transcription) finishes with it: retry for up to `wait` seconds, then leave it for the orphan sweep and return False.
    A missing file counts as removed."""
    end = time.monotonic() + wait
    while True:
        try:
            p.unlink(missing_ok=True)
            return True
        except PermissionError:
            if time.monotonic() >= end:
                log.warning("file still in use, left for the sweep: %s", p.name)
                return False
            time.sleep(0.1)


class Storage(Protocol):
    def path(self, key: str) -> Path: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}(\.[a-z0-9]{1,5})?", key):
            raise ValueError("invalid storage key")
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("path escape")
        return p

    def delete(self, key: str) -> None:
        remove_file(self.path(key))


storage: Storage = LocalStorage(settings.media_dir)
