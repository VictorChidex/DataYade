"""Storage adapter. Local filesystem now; S3/R2 implements the same Protocol later."""
import re
from pathlib import Path
from typing import Protocol

from .config import settings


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
        self.path(key).unlink(missing_ok=True)


storage: Storage = LocalStorage(settings.media_dir)
