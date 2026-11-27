"""Small in-memory sliding-window rate limiter (per client IP, per bucket).

Good enough for a single Railway instance. For multiple replicas swap this
for a Redis-backed limiter; the interface stays the same.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.exceptions import RateLimited


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, bucket: str, client: str, limit_per_minute: int) -> None:
        if limit_per_minute <= 0:
            return
        now = time.monotonic()
        window_start = now - 60.0
        key = (bucket, client)
        with self._lock:
            q = self._hits[key]
            while q and q[0] < window_start:
                q.popleft()
            if len(q) >= limit_per_minute:
                retry_after = max(1, int(q[0] - window_start) + 1)
                raise RateLimited(
                    f"Too many requests. Try again in {retry_after}s.",
                    details={"retry_after_seconds": retry_after},
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def client_ip(request: Request) -> str:
    # Railway / Vercel sit behind proxies; first X-Forwarded-For hop is the client.
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
