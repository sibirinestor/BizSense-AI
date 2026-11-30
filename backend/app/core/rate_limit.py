from __future__ import annotations

import threading
import time
from collections import deque

from sqlalchemy import select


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


class SharedRateLimiter:
    """Limiteur partagé via la base de données, sans dépendance Redis.

    Le compteur est persisté dans ``rate_limit_counters`` : toutes les instances
    de l'API voient les mêmes tentatives. En cas d'indisponibilité de la base,
    un limiteur local prend le relais pour ne jamais laisser une route sensible
    sans protection.
    """

    def __init__(self, max_attempts: int = 30, window_seconds: int = 300, prefix: str = "rate") -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.window_seconds = max(1, int(window_seconds))
        self.prefix = prefix
        self._fallback = LoginRateLimiter(max_attempts, window_seconds)

    def _key(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    @staticmethod
    def _utcnow():
        from datetime import datetime, timezone
        return datetime.now(timezone.utc)

    @staticmethod
    def _as_utc(value):
        from datetime import timezone
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _row(self, db, key: str, now):
        from app.models.rate_limit import RateLimitCounter

        stored_key = self._key(key)
        row = db.get(RateLimitCounter, stored_key)
        if row is None:
            row = RateLimitCounter(key=stored_key, count=0, window_started_at=now, updated_at=now)
            db.add(row)
            db.flush()
            return row
        if (now - self._as_utc(row.window_started_at)).total_seconds() >= self.window_seconds:
            row.count = 0
            row.window_started_at = now
        return row

    def is_blocked(self, key: str, now=None) -> bool:
        timestamp = self._utcnow() if now is None else now
        if now is not None:
            return self._fallback.is_blocked(key, now=now)
        try:
            from app.db.session import SessionLocal
            with SessionLocal() as db:
                row = self._row(db, key, timestamp)
                blocked = int(row.count) >= self.max_attempts
                db.commit()
                return blocked
        except Exception:
            return self._fallback.is_blocked(key)

    def record_failure(self, key: str, now=None) -> None:
        timestamp = self._utcnow() if now is None else now
        if now is not None:
            self._fallback.record_failure(key, now=now)
            return
        try:
            from app.db.session import SessionLocal
            with SessionLocal() as db:
                row = self._row(db, key, timestamp)
                row.count = int(row.count) + 1
                row.updated_at = timestamp
                db.commit()
        except Exception:
            self._fallback.record_failure(key)

    def reset(self, key: str) -> None:
        try:
            from app.db.session import SessionLocal
            from app.models.rate_limit import RateLimitCounter
            with SessionLocal() as db:
                row = db.get(RateLimitCounter, self._key(key))
                if row is not None:
                    db.delete(row)
                    db.commit()
        except Exception:
            pass
        self._fallback.reset(key)

    def clear(self) -> None:
        try:
            from app.db.session import SessionLocal
            from app.models.rate_limit import RateLimitCounter
            with SessionLocal() as db:
                rows = db.execute(
                    select(RateLimitCounter).where(RateLimitCounter.key.like(f"{self.prefix}:%"))
                ).scalars().all()
                for row in rows:
                    db.delete(row)
                db.commit()
        except Exception:
            pass
        self._fallback.clear()
