from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic


class InMemoryRateLimiter:
    """Dependency-free limiter for abuse-prone endpoints.

    A shared Redis-backed store is still required when the API runs on more
    than one instance. This local store protects development and single-node
    deployments without adding a new runtime dependency.
    """

    def __init__(self) -> None:
        self._events: dict[tuple[str, int], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def retry_after(self, key: str, *, limit: int, window_seconds: int) -> int | None:
        now = monotonic()
        cutoff = now - window_seconds
        bucket_key = (key, window_seconds)
        with self._lock:
            events = self._events[bucket_key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return max(1, int(events[0] + window_seconds - now + 0.999))
            events.append(now)
            return None


rate_limiter = InMemoryRateLimiter()
