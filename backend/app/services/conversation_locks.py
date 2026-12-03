"""Sérialisation légère des tours vocaux par conversation.

Cette aide ne remplace pas les verrous base de données (``db_locking``) : elle
évite qu'un même onglet / deux requêtes concurrentes créent deux aperçus pour
une même conversation. La portée est celle du processus courant (un seul worker
uvicorn) ; en cas de plusieurs workers, l'idempotence par clé et les verrous
base de données restent la garantie financière.

L'éviction est sûre : un verrou n'est retiré du registre que lorsqu'aucun
appelant ne le détient ni ne l'attend (compteur de références). Deux verrous
actifs pour une même clé sont ainsi impossibles, y compris sous annulation
ou exception.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

_locks: dict[str, asyncio.Lock] = {}
_counts: dict[str, int] = {}
_registry_guard = asyncio.Lock()


async def _get_lock(key: str) -> tuple[asyncio.Lock, bool]:
    """Retourne le verrou pour ``key`` et indique s'il vient d'être créé.

    Le compteur de références est incrémenté sous le garde du registre, ce
    qui garantit qu'un verrou ne peut pas être évincé pendant qu'un appelant
    l'attend.
    """
    async with _registry_guard:
        lock = _locks.get(key)
        created = lock is None
        if created:
            lock = asyncio.Lock()
            _locks[key] = lock
        _counts[key] = _counts.get(key, 0) + 1
        return lock, created


@asynccontextmanager
async def conversation_serialized(key: str) -> AsyncIterator[None]:
    lock, _ = await _get_lock(key)
    try:
        async with lock:
            yield
    finally:
        async with _registry_guard:
            _counts[key] = _counts.get(key, 0) - 1
            if _counts[key] <= 0:
                # Éviction sûre : aucun appelant n'utilise ni n'attend ce
                # verrou. On ne supprime que si le verrou courant est bien
                # celui du registre (pas de substitution concurrente).
                if _locks.get(key) is lock:
                    _locks.pop(key, None)
                _counts.pop(key, None)


def _registry_size() -> int:
    """Taille du registre (usage tests/diagnostics)."""
    return len(_locks)


def reset_registry() -> None:
    """Vide le registre (usage tests uniquement)."""
    _locks.clear()
    _counts.clear()
