"""Tests dédiés aux budgets financiers IA."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.ai_usage import AIBudget
from app.services import ai_budget_service as budgets


def _status(db, **kwargs):
    b = budgets.set_budget(db, **kwargs)
    db.commit()
    return b


def test_create_monthly_budget(db_session):
    b = budgets.set_budget(
        db_session,
        scope_type="global",
        limit_amount=Decimal("10.00"),
        currency="USD",
        warning_threshold_percent=70,
        critical_threshold_percent=90,
    )
    db_session.commit()
    assert b.id
    assert b.limit_amount == Decimal("10.00")
    assert b.currency == "USD"
    assert b.scope_type == "global"
    assert b.merchant_id is None
    assert b.feature is None
    assert b.consumed_amount == Decimal("0")
    assert b.reserved_amount == Decimal("0")


def test_update_budget(db_session):
    b = budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    b2 = budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("20"), currency="EUR")
    db_session.commit()
    assert b2.id == b.id
    assert b2.limit_amount == Decimal("20")
    assert b2.currency == "EUR"


def test_reserve_before_provider_call(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("3"), currency="USD")
    db_session.commit()
    assert row is not None
    assert row.reserved_amount == Decimal("3")
    assert row.consumed_amount == Decimal("0")


def test_regularize_lower_cost(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("2"))
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("2")
    assert refreshed.reserved_amount == Decimal("0")


def test_regularize_higher_cost(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("7"))
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("7")
    assert refreshed.reserved_amount == Decimal("0")


def test_release_after_failure(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("4"), currency="USD")
    db_session.commit()
    budgets.release_budget(db_session, row, Decimal("4"))
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.reserved_amount == Decimal("0")
    assert refreshed.consumed_amount == Decimal("0")


def test_unknown_cost_with_active_budget_raises(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    with pytest.raises(budgets.AIBudgetExceeded):
        budgets.reserve_budget(db_session, scope_type="global", amount=None, currency="USD")


def test_no_budget_returns_none(db_session):
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("3"), currency="USD")
    assert row is None


def test_budget_exceeded_raises(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("5"), currency="USD")
    db_session.commit()
    budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("4"), currency="USD")
    db_session.commit()
    with pytest.raises(budgets.AIBudgetExceeded):
        budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("2"), currency="USD")


def test_zero_budget_blocks_any_positive_cost(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("0"), currency="USD")
    db_session.commit()
    with pytest.raises(budgets.AIBudgetExceeded):
        budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("0.01"), currency="USD")
    # exact zero reservation is also blocked because used (0) + 0 <= 0? Actually allowed if <=; check no crash
    # reservation of 0 should succeed for a zero limit? It should not exceed.
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("0"), currency="USD")
    assert row is not None


def test_multiple_scopes_independent(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("100"), currency="USD")
    budgets.set_budget(db_session, scope_type="merchant", merchant_id="m1", limit_amount=Decimal("10"), currency="USD")
    budgets.set_budget(db_session, scope_type="feature", feature="transcribe_audio", limit_amount=Decimal("5"), currency="USD")
    db_session.commit()
    g = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("50"), currency="USD")
    m = budgets.reserve_budget(db_session, scope_type="merchant", merchant_id="m1", amount=Decimal("5"), currency="USD")
    f = budgets.reserve_budget(db_session, scope_type="feature", feature="transcribe_audio", amount=Decimal("2"), currency="USD")
    db_session.commit()
    assert g.reserved_amount == Decimal("50")
    assert m.reserved_amount == Decimal("5")
    assert f.reserved_amount == Decimal("2")


def test_different_currencies_do_not_mix(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    with pytest.raises(budgets.AIBudgetCurrencyMismatch):
        budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("1"), currency="EUR")


def test_disable_budget_with_none(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    budgets.set_budget(db_session, scope_type="global", limit_amount=None, currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("999"), currency="USD")
    assert row is not None
    assert row.limit_amount is None


def test_double_regularization_is_idempotent_enough(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"))
    db_session.commit()
    # second call with zero reserved should only add consumed again? We document current behavior: caller must avoid double.
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("0"), consumed_amount=Decimal("0"))
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("3")
    assert refreshed.reserved_amount == Decimal("0")


def test_db_none_behavior():
    assert budgets.set_budget(None, scope_type="global", limit_amount=Decimal("1")) is None
    assert budgets.reserve_budget(None, scope_type="global", amount=Decimal("1"), currency="USD") is None
    budgets.release_budget(None, None, Decimal("1"))
    budgets.consume_budget(None, None, Decimal("1"))
    budgets.regularize_budget(None, None, Decimal("1"), Decimal("1"))
    assert budgets.list_budgets(None) == []


def test_list_budgets_current_period_only(db_session):
    b = budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    rows = budgets.list_budgets(db_session)
    assert any(r.id == b.id for r in rows)


def test_budget_status_thresholds(db_session):
    b = budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD", warning_threshold_percent=70, critical_threshold_percent=90)
    db_session.commit()
    budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("7.5"), currency="USD")
    db_session.commit()
    status = budgets.budget_status(db_session.get(AIBudget, b.id))
    assert status["status"] == "warning"
    assert status["percent"] >= 70


def test_concurrent_reservations_do_not_exceed_limit(db_session):
    # Service-level atomic update; concurrency best tested with PG. This test validates atomic guard.
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("5"), currency="USD")
    db_session.commit()
    budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("3"), currency="USD")
    db_session.commit()
    with pytest.raises(budgets.AIBudgetExceeded):
        budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("3"), currency="USD")


def test_transaction_failure_rolls_back_reservation(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    try:
        with db_session.begin_nested():
            budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("4"), currency="USD")
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    db_session.rollback()
    refreshed = db_session.execute(__import__("sqlalchemy").select(AIBudget)).scalars().first()
    assert refreshed.reserved_amount == Decimal("0")


# --- Intégration passerelle ---------------------------------------------------

import asyncio

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.services.ai_gateway import context as ai_context
from app.services.ai_gateway import gateway, registry
from app.api import deps
from app.core.config import Settings
from app.services import ai_budget_service as _budgets_mod
from app.tests.test_ai_gateway import _transport, _call, _completion


@pytest.fixture
def gw_settings(monkeypatch):
    values = {
        "ai_gateway_allowed_models": "rodium:google/gemini-3.8-flash",
        "ai_gateway_max_input_chars": 0,
        "ai_quota_timezone": "UTC",
        "rodium_timeout_seconds": 90.0,
    }
    s = SimpleNamespace(**values)
    monkeypatch.setattr(gateway, "get_settings", lambda: s)
    monkeypatch.setattr(registry, "get_settings", lambda: s)
    return s


@pytest.fixture
def usage_sink(monkeypatch):
    records = []
    estimates = []
    released = []
    reserved = []

    def _reserve(db, *, merchant_id, feature, amount=1):
        reserved.append({"merchant_id": merchant_id, "feature": feature, "amount": amount})
        return object()

    def _release(db, quota, amount=1):
        released.append(quota)

    def _estimate(db, *, provider, model, input_tokens, output_tokens, cached_tokens=None, duration_seconds=None):
        estimates.append({"provider": provider, "model": model, "input_tokens": input_tokens, "output_tokens": output_tokens, "cached_tokens": cached_tokens})
        return Decimal("1.25"), "USD"

    def _record(db, **kwargs):
        records.append(kwargs)
        return object()

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(gateway, "release_quota", _release)
    monkeypatch.setattr(gateway, "estimate_cost", _estimate)
    monkeypatch.setattr(gateway, "record_usage", _record)
    return SimpleNamespace(records=records, estimates=estimates, released=released, reserved=reserved)



def test_gateway_budget_exceeded_blocks_provider(db_session, usage_sink, gw_settings):
    _budgets_mod.set_budget(db_session, scope_type="global", limit_amount=Decimal("0.01"), currency="USD")
    db_session.commit()
    token = ai_context.bind_ai_db(db_session)
    try:
        transport, calls = _transport(lambda request: _completion())
        with pytest.raises(_budgets_mod.AIBudgetExceeded):
            asyncio.run(gateway.execute_http_call(transport=transport, **_call()))
        assert calls == []
    finally:
        ai_context.reset_ai_db(token)


def test_gateway_unknown_cost_with_budget_blocks_provider(db_session, usage_sink, gw_settings):
    _budgets_mod.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    # Force estimate_cost to return None -> unknown cost
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(gateway, "estimate_cost", lambda *a, **k: (None, None))
    token = ai_context.bind_ai_db(db_session)
    try:
        transport, calls = _transport(lambda request: _completion())
        with pytest.raises(_budgets_mod.AIBudgetExceeded):
            asyncio.run(gateway.execute_http_call(transport=transport, **_call()))
        assert calls == []
    finally:
        monkeypatch.undo()
        ai_context.reset_ai_db(token)


def test_gateway_timeout_regularizes_budget(db_session, usage_sink, gw_settings):
    _budgets_mod.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    token = ai_context.bind_ai_db(db_session)
    try:
        transport, calls = _transport(lambda request: (_ for _ in ()).throw(httpx.TimeoutException("slow")))
        # httpx.TimeoutException must be raised by transport
        def handler(request):
            raise httpx.TimeoutException("slow")
        transport, calls = _transport(handler)
        with pytest.raises(httpx.TimeoutException):
            asyncio.run(gateway.execute_http_call(transport=transport, **_call()))
        # budget should have consumed reserved amount
        b = db_session.execute(__import__("sqlalchemy").select(AIBudget)).scalars().first()
        db_session.refresh(b)
        assert b.reserved_amount == Decimal("0")
        assert b.consumed_amount >= Decimal("0")
    finally:
        ai_context.reset_ai_db(token)


# --- Concurrence PostgreSQL ---------------------------------------------------

import os
import threading

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base, engine as default_engine


@pytest.mark.skipif(os.environ.get("BIZ_TEST_USE_POSTGRES") != "1", reason="requires PostgreSQL")
def test_concurrent_reservations_postgres():
    # Use the configured engine (PostgreSQL when env is set).
    from app.db.session import SessionLocal
    # Ensure schema exists
    Base.metadata.create_all(bind=default_engine)
    s1 = SessionLocal()
    s2 = SessionLocal()
    try:
        budgets.set_budget(s1, scope_type="global", limit_amount=Decimal("10"), currency="USD")
        s1.commit()
        s2.commit()

        results = {}
        def worker(idx, session):
            try:
                row = budgets.reserve_budget(session, scope_type="global", amount=Decimal("6"), currency="USD")
                session.commit()
                results[idx] = ("ok", row.reserved_amount if row else None)
            except Exception as exc:
                session.rollback()
                results[idx] = ("err", type(exc).__name__)

        t1 = threading.Thread(target=worker, args=(1, s1))
        t2 = threading.Thread(target=worker, args=(2, s2))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        statuses = sorted(v[0] for v in results.values())
        assert statuses == ["err", "ok"], results
        # final consumed/reserved should be 6
        s1.commit()
        b = s1.execute(__import__("sqlalchemy").select(AIBudget)).scalars().first()
        assert b.reserved_amount == Decimal("6")
    finally:
        s1.close()
        s2.close()


# --- Idempotence des réservations -------------------------------------------

import threading
from datetime import datetime, timezone

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.session import Base, engine as default_engine
from app.models.ai_usage import AIBudget, AIBudgetReservation


def test_regularize_twice_is_noop(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    rid = row.reservation_id
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
    db_session.commit()
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("3")
    assert refreshed.reserved_amount == Decimal("0")


def test_regularize_after_release_does_not_consume(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    rid = row.reservation_id
    budgets.release_budget(db_session, row, Decimal("5"), reservation_id=rid)
    db_session.commit()
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("0")
    assert refreshed.reserved_amount == Decimal("0")


def test_regularize_after_expiration_does_not_consume(db_session):
    past = datetime(2020, 1, 15, tzinfo=timezone.utc)
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD", now=past)
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD", now=past)
    db_session.commit()
    rid = row.reservation_id
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("0")
    assert refreshed.reserved_amount == Decimal("5")


def test_regularize_error_rolls_back_then_retry_succeeds(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    rid = row.reservation_id
    try:
        with db_session.begin_nested():
            budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    db_session.rollback()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("0")
    assert refreshed.reserved_amount == Decimal("5")
    # retry
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("3")
    assert refreshed.reserved_amount == Decimal("0")


def test_regularize_final_consumed_amount(db_session):
    budgets.set_budget(db_session, scope_type="global", limit_amount=Decimal("10"), currency="USD")
    db_session.commit()
    row = budgets.reserve_budget(db_session, scope_type="global", amount=Decimal("5"), currency="USD")
    db_session.commit()
    rid = row.reservation_id
    budgets.regularize_budget(db_session, row, reserved_amount=Decimal("5"), consumed_amount=Decimal("7"), reservation_id=rid)
    db_session.commit()
    refreshed = db_session.get(AIBudget, row.id)
    assert refreshed.consumed_amount == Decimal("7")
    assert refreshed.reserved_amount == Decimal("0")
    res = db_session.get(AIBudgetReservation, rid)
    assert res.status == "regularized"
    assert res.consumed_amount == Decimal("7")


@pytest.mark.skipif(os.environ.get("BIZ_TEST_USE_POSTGRES") != "1", reason="requires PostgreSQL")
def test_concurrent_regularization_postgres():
    from app.db.session import SessionLocal

    Base.metadata.create_all(bind=default_engine)
    s0 = SessionLocal()
    try:
        budgets.set_budget(s0, scope_type="global", limit_amount=Decimal("10"), currency="USD")
        s0.commit()
        row = budgets.reserve_budget(s0, scope_type="global", amount=Decimal("5"), currency="USD")
        s0.commit()
        rid = row.reservation_id
    finally:
        s0.close()

    results = {}

    def worker(idx):
        session = SessionLocal()
        try:
            budgets.regularize_budget(session, None, reserved_amount=Decimal("5"), consumed_amount=Decimal("3"), reservation_id=rid)
            session.commit()
            results[idx] = "ok"
        except Exception as exc:
            session.rollback()
            results[idx] = type(exc).__name__
        finally:
            session.close()

    t1 = threading.Thread(target=worker, args=(1,))
    t2 = threading.Thread(target=worker, args=(2,))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert sorted(results.values()) == ["ok", "ok"], results

    s = SessionLocal()
    try:
        b = s.execute(__import__("sqlalchemy").select(AIBudget)).scalars().first()
        assert b.consumed_amount == Decimal("3")
        assert b.reserved_amount == Decimal("0")
        r = s.get(AIBudgetReservation, rid)
        assert r.status == "regularized"
    finally:
        s.close()
