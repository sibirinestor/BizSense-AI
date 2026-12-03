"""Tests de la sérialisation et de l'éviction des verrous de conversation."""

from __future__ import annotations

import asyncio

import pytest

from app.services import conversation_locks


@pytest.mark.asyncio
async def test_serializes_critical_section():
    order = []

    async def worker(label: str, delay: float):
        async with conversation_locks.conversation_serialized("k"):
            order.append(f"start-{label}")
            await asyncio.sleep(delay)
            order.append(f"end-{label}")

    await asyncio.gather(worker("a", 0.05), worker("b", 0.0))
    # Le second ne démarre qu'après la fin du premier.
    assert order[0].startswith("start-")
    assert order.index("start-b") > order.index("end-a") or order.index("start-a") > order.index("end-b")


@pytest.mark.asyncio
async def test_evicts_after_use():
    async with conversation_locks.conversation_serialized("evict"):
        pass
    # Laisser la boucle traiter les callbacks éventuels.
    await asyncio.sleep(0)
    assert conversation_locks._registry_size() == 0


@pytest.mark.asyncio
async def test_no_two_active_locks_same_key():
    seen = []

    async def worker():
        async with conversation_locks.conversation_serialized("same"):
            seen.append(id(conversation_locks._locks.get("same")))
            await asyncio.sleep(0.02)

    await asyncio.gather(worker(), worker(), worker())
    # Pendant l'exécution, un seul objet verrou pour la clé.
    assert len(set(seen)) == 1


@pytest.mark.asyncio
async def test_exception_releases_lock():
    with pytest.raises(ValueError):
        async with conversation_locks.conversation_serialized("exc"):
            raise ValueError("boom")
    await asyncio.sleep(0)
    assert conversation_locks._registry_size() == 0
    # Le verrou est réutilisable ensuite.
    async with conversation_locks.conversation_serialized("exc"):
        pass


@pytest.mark.asyncio
async def test_cancellation_does_not_leak():
    async def holder():
        async with conversation_locks.conversation_serialized("cancel"):
            await asyncio.sleep(10)

    task = asyncio.create_task(holder())
    await asyncio.sleep(0.02)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    await asyncio.sleep(0)
    assert conversation_locks._registry_size() == 0


@pytest.mark.asyncio
async def test_concurrent_different_keys_independent():
    results = []

    async def worker(key):
        async with conversation_locks.conversation_serialized(key):
            await asyncio.sleep(0.02)
            results.append(key)

    await asyncio.gather(worker("a"), worker("b"))
    assert sorted(results) == ["a", "b"]
    await asyncio.sleep(0)
    assert conversation_locks._registry_size() == 0


@pytest.fixture(autouse=True)
def _clean_registry():
    conversation_locks.reset_registry()
    yield
    conversation_locks.reset_registry()
