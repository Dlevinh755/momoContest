"""Giới hạn tốc độ theo bucket, trong bộ nhớ (một tiến trình)."""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def check(bucket: str, limit: int, window: float = 60) -> None:
    now = time.monotonic()
    with _hits_lock:
        q = _hits[bucket]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Quá nhiều request, thử lại sau 1 phút")
        q.append(now)
