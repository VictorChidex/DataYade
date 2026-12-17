"""Small in-process sliding-window limiter. Good enough for one API process (our beta); swap for Redis when we scale out."""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def hit(key: str, limit: int, window_s: int, message: str = "Too many attempts; try again shortly") -> None:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window_s:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(window_s - (now - q[0])))
            raise HTTPException(429, message, headers={"Retry-After": str(retry)})
        q.append(now)
        if len(_hits) > 20000:  # bound memory under key-spraying
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > window_s][:5000]:
                _hits.pop(k, None)


def reset() -> None:
    with _lock:
        _hits.clear()
