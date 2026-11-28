from __future__ import annotations

import threading
import time
from collections import deque


class LoginRateLimiter:
    """Small in-process failed-login limiter.

    Single-process only by design for the MVP. A shared store (Redis) is required
    before running multiple API workers in production; this is documented as a P1
    hardening item rather than hidden.
    """

    def __init__(self, max_attempts: int = 30, window_seconds: int = 300) -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.window_seconds = max(1, int(window_seconds))
        self._attempts: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._attempts.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def is_blocked(self, key: str, now: float | None = None) -> bool:
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._prune(key, timestamp)
            return len(bucket) >= self.max_attempts

    def record_failure(self, key: str, now: float | None = None) -> None:
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._prune(key, timestamp)
            bucket.append(timestamp)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()
