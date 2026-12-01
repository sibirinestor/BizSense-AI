from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text

from app.models.rate_limit import RateLimitCounter


class LoginRateLimiter:
    """Small in-process failed-login limiter.

    Single-process only by design for the MVP. A shared store (Redis) is required
    before running multiple API workers in production; this is documented as a P1
    hardening item rather than hidden. This limiter is NOT used by OtpService or
    any OTP/credential-sensitive path.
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


class RateLimitUnavailable(RuntimeError):
    """Stockage rate limit indisponible : refus contrôlé, jamais fallback mémoire."""


def _as_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class SharedRateLimiter:
    """Limiteur durable PostgreSQL atomique, partagé entre instances.

    - Aucun compteur mémoire comme fallback de sécurité.
    - Si la base est indisponible, ``RateLimitUnavailable`` est levée et
      l'appelant doit refuser l'opération (503). Aucune limite n'est contournée.
    - ``INSERT ... ON CONFLICT DO NOTHING`` évite la course sur la création de
      la ligne ; ``SELECT ... FOR UPDATE`` sérialise vérification et incrément.
    - ``consume`` / ``consume_many`` peuvent recevoir la session SQLAlchemy de
      l'appelant : l'ensemble vérification + incrément reste alors dans la même
      transaction métier (aucun double comptage, rollback cohérent).
    """

    def __init__(self, max_attempts: int = 30, window_seconds: int = 300, prefix: str = "rate") -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.window_seconds = max(1, int(window_seconds))
        self.prefix = prefix

    def _key(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(timezone.utc)

    def _insert_missing(self, db, stored_key: str, now: datetime) -> None:
        # PostgreSQL et SQLite supportent tous deux cette syntaxe. La ligne est
        # créée sans écraser un compteur concurrent déjà existant.
        db.execute(
            text(
                "INSERT INTO rate_limit_counters "
                "(key, count, window_started_at, updated_at) "
                "VALUES (:key, 0, :now, :now) "
                "ON CONFLICT (key) DO NOTHING"
            ),
            {"key": stored_key, "now": now},
        )

    def _lock_row(self, db, stored_key: str, now: datetime) -> RateLimitCounter:
        self._insert_missing(db, stored_key, now)
        row = db.execute(
            select(RateLimitCounter)
            .where(RateLimitCounter.key == stored_key)
            .with_for_update()
        ).scalar_one()
        started = _as_utc(row.window_started_at)
        if started is None or (now - started).total_seconds() >= self.window_seconds:
            row.count = 0
            row.window_started_at = now
        return row

    def _consume_in_session(self, db, key: str, now: datetime) -> bool:
        row = self._lock_row(db, self._key(key), now)
        if int(row.count) >= self.max_attempts:
            db.flush()
            return True
        row.count = int(row.count) + 1
        row.updated_at = now
        db.flush()
        return False

    def is_blocked(self, key: str, now: datetime | None = None, db=None) -> bool:
        timestamp = self._utcnow() if now is None else now
        if db is not None:
            row = self._lock_row(db, self._key(key), timestamp)
            return int(row.count) >= self.max_attempts
        try:
            from app.db.session import SessionLocal

            with SessionLocal() as session:
                blocked = self.is_blocked(key, now=timestamp, db=session)
                session.commit()
                return blocked
        except RateLimitUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - jamais de fallback mémoire
            raise RateLimitUnavailable("Rate limiting store unavailable.") from exc

    def record_failure(self, key: str, now: datetime | None = None, db=None) -> bool:
        """Incrémente atomiquement ; retourne True si le plafond est déjà atteint."""
        return self.consume(key, now=now, db=db)

    def consume(self, key: str, now: datetime | None = None, db=None) -> bool:
        """Vérification + incrément atomiques; True si bloqué, False sinon."""
        timestamp = self._utcnow() if now is None else now
        if db is not None:
            try:
                return self._consume_in_session(db, key, timestamp)
            except RateLimitUnavailable:
                raise
            except Exception as exc:  # noqa: BLE001
                raise RateLimitUnavailable("Rate limiting store unavailable.") from exc
        try:
            from app.db.session import SessionLocal

            with SessionLocal() as session:
                blocked = self._consume_in_session(session, key, timestamp)
                session.commit()
                return blocked
        except RateLimitUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise RateLimitUnavailable("Rate limiting store unavailable.") from exc

    def reset(self, key: str, db=None) -> None:
        if db is not None:
            row = db.execute(
                select(RateLimitCounter)
                .where(RateLimitCounter.key == self._key(key))
                .with_for_update()
            ).scalar_one_or_none()
            if row is not None:
                db.delete(row)
                db.flush()
            return
        try:
            from app.db.session import SessionLocal

            with SessionLocal() as session:
                self.reset(key, db=session)
                session.commit()
        except RateLimitUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise RateLimitUnavailable("Rate limiting store unavailable.") from exc

    def clear(self, db=None) -> None:
        if db is not None:
            rows = db.execute(
                select(RateLimitCounter).where(RateLimitCounter.key.like(f"{self.prefix}:%"))
            ).scalars().all()
            for row in rows:
                db.delete(row)
            db.flush()
            return
        try:
            from app.db.session import SessionLocal

            with SessionLocal() as session:
                self.clear(db=session)
                session.commit()
        except RateLimitUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise RateLimitUnavailable("Rate limiting store unavailable.") from exc


def consume_many(entries: list[tuple[SharedRateLimiter, str]], *, now: datetime | None = None, db=None) -> str | None:
    """Consomme plusieurs limites dans UNE transaction atomique.

    - Toutes les lignes sont verrouillées avant toute décision.
    - Si une limite est atteinte, aucune autre n'est incrémentée.
    - Si ``db`` est fourni, aucune commit n'est faite : la transaction métier
      contrôle l'atomicité (un rollback annule aussi les compteurs).
    - Retourne la clé bloquante, ou ``None`` si toutes les limites passent.
    """
    timestamp = now or datetime.now(timezone.utc)
    owned = db is None
    session = db
    if owned:
        from app.db.session import SessionLocal

        session = SessionLocal()
    try:
        # Ordre déterministe pour éviter les interblocages entre requêtes.
        ordered = sorted(entries, key=lambda item: item[0]._key(item[1]))
        # Déduplique une même ligne (deux limites ne doivent pas la verrouiller
        # deux fois dans la même transaction).
        unique: dict[str, tuple[SharedRateLimiter, str, RateLimitCounter]] = {}
        for limiter, key in ordered:
            stored = limiter._key(key)
            if stored in unique:
                continue
            row = limiter._lock_row(session, stored, timestamp)
            unique[stored] = (limiter, key, row)

        for limiter, key, row in unique.values():
            if int(row.count) >= limiter.max_attempts:
                if owned:
                    session.commit()
                return key

        for limiter, key, row in unique.values():
            row.count = int(row.count) + 1
            row.updated_at = timestamp
        session.flush()
        if owned:
            session.commit()
        return None
    except RateLimitUnavailable:
        if owned:
            session.rollback()
        raise
    except Exception as exc:  # noqa: BLE001 - aucun fallback mémoire
        if owned:
            session.rollback()
        raise RateLimitUnavailable("Rate limiting store unavailable.") from exc
    finally:
        if owned:
            session.close()
