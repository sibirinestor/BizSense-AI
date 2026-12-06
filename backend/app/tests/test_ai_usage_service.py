"""Tests unitaires du suivi de coûts IA (aucun appel réseau)."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.db.session import SessionLocal
from app.models.ai_usage import AIQuota, AIPrice, AIUsageRecord, quota_period_bounds
from app.services.ai_usage_service import (
    AIQuotaExceeded,
    GLOBAL_QUOTA_FEATURE,
    estimate_cost,
    quota_period,
    record_usage,
    release_quota,
    reserve_quota,
    set_quota_limit,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


JANUARY = datetime(2026, 1, 20, 12, 0, tzinfo=timezone.utc)
FEBRUARY = datetime(2026, 2, 3, 12, 0, tzinfo=timezone.utc)


def _price(**overrides) -> AIPrice:
    values = {
        "provider": "openai",
        "model": "gpt-test",
        "input_price_per_million": Decimal("3"),
        "output_price_per_million": Decimal("6"),
        "cached_price_per_million": Decimal("0.3"),
        "currency": "USD",
        "is_active": True,
        "effective_from": _now() - timedelta(days=1),
    }
    values.update(overrides)
    return AIPrice(**values)


def _quota(
    db,
    *,
    merchant_id: str,
    limit: int | None,
    feature: str = "chat",
    now: datetime | None = None,
    used: int = 0,
) -> AIQuota:
    start, end, name = quota_period(now=now)
    row = AIQuota(
        merchant_id=merchant_id,
        feature=feature,
        limit=limit,
        used=used,
        period_start=start,
        period_end=end,
        period_timezone=name,
    )
    db.add(row)
    db.flush()
    return row


def _utc_naive(value: datetime) -> datetime:
    """SQLite restitue les datetime sans fuseau : comparaison en UTC naïf."""
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def _stored_quota(
    db, *, merchant_id: str, feature: str = "chat", now: datetime | None = None
) -> AIQuota:
    start, _, _ = quota_period(now=now)
    return db.execute(
        select(AIQuota).where(
            AIQuota.merchant_id == merchant_id,
            AIQuota.feature == feature,
            AIQuota.period_start == start,
        )
    ).scalar_one()


def test_estimate_cost_computes_input_output_and_cached_tokens(db_session):
    db_session.add(_price())
    db_session.flush()

    cost, currency = estimate_cost(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=1000,
        output_tokens=500,
        cached_tokens=200,
    )

    expected = (
        Decimal(800) * Decimal("3")
        + Decimal(200) * Decimal("0.3")
        + Decimal(500) * Decimal("6")
    ) / Decimal(1_000_000)
    assert cost == expected
    assert currency == "USD"


def test_estimate_cost_without_active_price_returns_none(db_session):
    assert estimate_cost(
        db_session,
        provider="unknown",
        model="unknown-model",
        input_tokens=10,
        output_tokens=10,
    ) == (None, None)

    db_session.add(_price(is_active=False, effective_from=_now() - timedelta(days=2)))
    db_session.add(_price(effective_to=_now() - timedelta(days=1), effective_from=_now() - timedelta(days=3)))
    db_session.flush()
    assert estimate_cost(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=10,
        output_tokens=10,
    ) == (None, None)


def test_estimate_cost_uses_latest_active_version(db_session):
    db_session.add(
        _price(
            effective_from=_now() - timedelta(days=5),
            input_price_per_million=Decimal("100"),
            output_price_per_million=Decimal("100"),
            cached_price_per_million=None,
        )
    )
    db_session.add(
        _price(
            effective_from=_now() - timedelta(days=1),
            input_price_per_million=Decimal("1"),
            output_price_per_million=Decimal("2"),
            cached_price_per_million=None,
            currency="EUR",
        )
    )
    db_session.flush()

    cost, currency = estimate_cost(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cached_tokens=400_000,
    )
    # Version récente : 600k input plein + 400k input remis au prix input
    # (pas de tarif cache dédié) + 1M output.
    assert cost == Decimal("1") * Decimal("0.6") + Decimal("1") * Decimal("0.4") + Decimal("2")
    assert currency == "EUR"


def test_estimate_cost_clamps_cached_tokens_and_missing_counts(db_session):
    db_session.add(_price())
    db_session.flush()

    clamped, _ = estimate_cost(
        db_session, provider="openai", model="gpt-test", input_tokens=100, output_tokens=0, cached_tokens=500
    )
    all_cached, _ = estimate_cost(
        db_session, provider="openai", model="gpt-test", input_tokens=100, output_tokens=0, cached_tokens=100
    )
    assert clamped == all_cached

    empty, _ = estimate_cost(
        db_session, provider="openai", model="gpt-test", input_tokens=None, output_tokens=None
    )
    assert empty == Decimal("0")


def test_estimate_cost_never_double_counts_cached_tokens(db_session):
    """Le cache est soustrait de l'input et tarifé séparément, pas deux fois."""
    db_session.add(_price(cached_price_per_million=Decimal("0.5")))
    db_session.flush()

    cached, _ = estimate_cost(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=1000,
        output_tokens=0,
        cached_tokens=1000,
    )
    full, _ = estimate_cost(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=1000,
        output_tokens=0,
        cached_tokens=0,
    )
    assert cached == Decimal("0.0005")
    assert full == Decimal("0.003")
    assert cached < full


def test_reserve_quota_creates_unlimited_row_by_default(db_session):
    quota = reserve_quota(db_session, merchant_id=None, feature="chat", amount=2)

    assert quota.limit is None
    assert quota.used == 2
    assert quota.merchant_id == ""
    assert _stored_quota(db_session, merchant_id="").used == 2
    start, end, name = quota_period()
    assert quota.period_start == start
    assert quota.period_end == end
    assert quota.period_timezone == name


def test_quota_exceeded_then_released(db_session):
    _quota(db_session, merchant_id="merchant-1", limit=2)

    first = reserve_quota(db_session, merchant_id="merchant-1", feature="chat", amount=1)
    second = reserve_quota(db_session, merchant_id="merchant-1", feature="chat", amount=1)

    with pytest.raises(AIQuotaExceeded) as excinfo:
        reserve_quota(db_session, merchant_id="merchant-1", feature="chat", amount=1)
    assert excinfo.value.code == "quota_exceeded"
    assert _stored_quota(db_session, merchant_id="merchant-1").used == 2

    release_quota(db_session, second, amount=1)
    assert _stored_quota(db_session, merchant_id="merchant-1").used == 1

    again = reserve_quota(db_session, merchant_id="merchant-1", feature="chat", amount=1)
    assert again.used == 2
    assert first.id == second.id == again.id


def test_release_quota_never_goes_below_zero(db_session):
    quota = reserve_quota(db_session, merchant_id="merchant-2", feature="chat", amount=1)

    release_quota(db_session, quota, amount=5)
    assert _stored_quota(db_session, merchant_id="merchant-2").used == 0


def test_quota_isolation_between_merchants(db_session):
    _quota(db_session, merchant_id="merchant-a", limit=1)
    _quota(db_session, merchant_id="merchant-b", limit=1)

    reserve_quota(db_session, merchant_id="merchant-a", feature="chat", amount=1)
    with pytest.raises(AIQuotaExceeded):
        reserve_quota(db_session, merchant_id="merchant-a", feature="chat", amount=1)

    # Le dépassement du premier marchand ne doit pas toucher le second.
    other = reserve_quota(db_session, merchant_id="merchant-b", feature="chat", amount=1)
    assert other.used == 1
    assert _stored_quota(db_session, merchant_id="merchant-a").used == 1
    assert _stored_quota(db_session, merchant_id="merchant-b").used == 1


def test_quota_isolation_between_features(db_session):
    _quota(db_session, merchant_id="merchant-f", feature="chat", limit=1)

    reserve_quota(db_session, merchant_id="merchant-f", feature="chat", amount=1)
    with pytest.raises(AIQuotaExceeded):
        reserve_quota(db_session, merchant_id="merchant-f", feature="chat", amount=1)

    other = reserve_quota(db_session, merchant_id="merchant-f", feature="analyze_financial_snapshot")
    assert other.used == 1
    assert _stored_quota(db_session, merchant_id="merchant-f", feature="chat").used == 1


def test_global_quota_uses_dedicated_feature_and_none_merchant(db_session):
    """Le plafond global est distinct des quotas marchand et fonctionnalité."""
    global_quota = set_quota_limit(
        db_session, merchant_id=None, feature=GLOBAL_QUOTA_FEATURE, limit=1
    )
    assert global_quota.merchant_id == ""
    assert GLOBAL_QUOTA_FEATURE == "__all__"

    reserve_quota(db_session, merchant_id=None, feature=GLOBAL_QUOTA_FEATURE, amount=1)
    with pytest.raises(AIQuotaExceeded):
        reserve_quota(db_session, merchant_id=None, feature=GLOBAL_QUOTA_FEATURE, amount=1)

    # Ni le quota marchand ni un autre quota global (autre feature) ne bougent.
    merchant = reserve_quota(db_session, merchant_id="merchant-g", feature="chat", amount=1)
    other_global = reserve_quota(db_session, merchant_id=None, feature="chat", amount=1)
    assert merchant.used == 1
    assert other_global.used == 1
    assert _stored_quota(db_session, merchant_id="", feature=GLOBAL_QUOTA_FEATURE).used == 1


def test_quota_period_uses_explicit_timezone_and_utc_fallback():
    # 2026-01-31 23:30 UTC = 18:30 EST : toujours janvier côté fuseau local.
    start, end, name = quota_period(
        now=datetime(2026, 1, 31, 23, 30, tzinfo=timezone.utc), tz_name="America/New_York"
    )
    assert name == "America/New_York"
    assert start == datetime(2026, 1, 1, 5, tzinfo=timezone.utc)
    assert end == datetime(2026, 2, 1, 5, tzinfo=timezone.utc)

    # Un fuseau invalide retombe sur UTC, sans lever d'exception.
    start, end, name = quota_period(
        now=datetime(2026, 2, 1, 0, 30, tzinfo=timezone.utc), tz_name="Not/AZone"
    )
    assert name == "UTC"
    assert start == datetime(2026, 2, 1, tzinfo=timezone.utc)
    assert end == datetime(2026, 3, 1, tzinfo=timezone.utc)


def test_quota_period_reads_configured_timezone(monkeypatch):
    class _Settings:
        ai_quota_timezone = "America/New_York"

    monkeypatch.setattr("app.models.ai_usage.get_settings", lambda: _Settings())
    # 2026-03-01 02:00 UTC = 2026-02-28 21:00 EST : la période reste février.
    start, _, name = quota_period(now=datetime(2026, 3, 1, 2, 0, tzinfo=timezone.utc))
    assert name == "America/New_York"
    assert start == datetime(2026, 2, 1, 5, tzinfo=timezone.utc)
    # Le service et le modèle partagent exactement le même calcul.
    assert (start, name) == (
        quota_period_bounds(datetime(2026, 3, 1, 2, 0, tzinfo=timezone.utc))[0],
        quota_period_bounds(datetime(2026, 3, 1, 2, 0, tzinfo=timezone.utc))[2],
    )


def test_quota_model_defaults_use_period_factories(db_session):
    quota = AIQuota(merchant_id="merchant-defaults", feature="chat", limit=1)
    db_session.add(quota)
    db_session.flush()

    start, end, name = quota_period()
    assert quota.period_start == start
    assert quota.period_end == end
    assert quota.period_timezone == name


def test_month_rollover_creates_new_row_and_keeps_old_one(db_session):
    """Le mois suivant crée une ligne ; l'ancienne n'est ni reset ni supprimée."""
    _quota(db_session, merchant_id="merchant-roll", limit=5, now=JANUARY)
    record = record_usage(
        db_session, provider="openai", model="gpt-test", merchant_id="merchant-roll"
    )
    record_id = record.id

    january = reserve_quota(db_session, merchant_id="merchant-roll", feature="chat", now=JANUARY)
    february = reserve_quota(db_session, merchant_id="merchant-roll", feature="chat", now=FEBRUARY)

    assert january.id != february.id
    assert january.used == 1
    assert february.used == 0 + 1
    assert february.period_start == quota_period(now=FEBRUARY)[0]
    assert _utc_naive(january.period_end) == _utc_naive(february.period_start)

    db_session.expire_all()
    rows = db_session.execute(
        select(AIQuota).where(AIQuota.merchant_id == "merchant-roll")
    ).scalars().all()
    assert len(rows) == 2
    assert {_utc_naive(row.period_start) for row in rows} == {
        _utc_naive(quota_period(now=JANUARY)[0]),
        _utc_naive(quota_period(now=FEBRUARY)[0]),
    }
    assert db_session.get(AIUsageRecord, record_id) is not None


def test_month_rollover_resets_counter_logically_only(db_session):
    """Le compteur repart de zéro dans la nouvelle période, pas dans l'historique."""
    set_quota_limit(db_session, merchant_id="merchant-reset", feature="chat", limit=3, now=JANUARY)
    reserve_quota(db_session, merchant_id="merchant-reset", feature="chat", amount=2, now=JANUARY)
    january_id = _stored_quota(db_session, merchant_id="merchant-reset", now=JANUARY).id

    february = reserve_quota(db_session, merchant_id="merchant-reset", feature="chat", now=FEBRUARY)
    assert february.used == 1
    assert _stored_quota(db_session, merchant_id="merchant-reset", now=JANUARY).used == 2
    assert _stored_quota(db_session, merchant_id="merchant-reset", now=JANUARY).id == january_id

    # Réserver à nouveau en février ne réutilise pas la ligne de janvier.
    again = reserve_quota(db_session, merchant_id="merchant-reset", feature="chat", now=FEBRUARY)
    assert again.id == february.id
    assert again.used == 2
    assert _stored_quota(db_session, merchant_id="merchant-reset", now=JANUARY).used == 2


def test_set_quota_limit_upserts_current_period_without_touching_used(db_session):
    reserve_quota(db_session, merchant_id="merchant-limit", feature="chat", amount=2, now=JANUARY)

    quota = set_quota_limit(
        db_session, merchant_id="merchant-limit", feature="chat", limit=4, now=JANUARY
    )
    assert quota.limit == 4
    assert quota.used == 2
    assert quota.id == _stored_quota(db_session, merchant_id="merchant-limit", now=JANUARY).id

    lowered = set_quota_limit(
        db_session, merchant_id="merchant-limit", feature="chat", limit=2, now=JANUARY
    )
    assert lowered.id == quota.id
    assert lowered.used == 2
    with pytest.raises(AIQuotaExceeded):
        reserve_quota(db_session, merchant_id="merchant-limit", feature="chat", now=JANUARY)

    # La période suivante possède son propre plafond, avec un compteur à zéro.
    next_month = set_quota_limit(
        db_session, merchant_id="merchant-limit", feature="chat", limit=1, now=FEBRUARY
    )
    assert next_month.id != quota.id
    assert next_month.limit == 1
    assert next_month.used == 0
    assert _stored_quota(db_session, merchant_id="merchant-limit", now=JANUARY).used == 2

    unlimited = set_quota_limit(
        db_session, merchant_id="merchant-limit", feature="chat", limit=None, now=FEBRUARY
    )
    assert unlimited.limit is None
    assert unlimited.used == 0
    with pytest.raises(ValueError):
        set_quota_limit(db_session, merchant_id="merchant-limit", feature="chat", limit=-1)


def test_concurrent_reservations_never_exceed_limit():
    """Plusieurs sessions concurrentes ne peuvent pas dépasser le plafond."""
    db = SessionLocal()
    try:
        _quota(db, merchant_id="merchant-concurrent", limit=2)
        db.commit()
    finally:
        db.close()

    barrier = threading.Barrier(4)
    outcomes: list[str] = []
    outcomes_lock = threading.Lock()

    def worker() -> None:
        session = SessionLocal()
        try:
            barrier.wait(timeout=10)
            for attempt in range(8):
                try:
                    with session.begin():
                        reserve_quota(
                            session, merchant_id="merchant-concurrent", feature="chat", amount=1
                        )
                    with outcomes_lock:
                        outcomes.append("ok")
                    return
                except AIQuotaExceeded:
                    with outcomes_lock:
                        outcomes.append("exceeded")
                    return
                except OperationalError:
                    # SQLite sérialise les écritures : on rejoue après le lock.
                    session.rollback()
                    time.sleep(0.01 * (attempt + 1))
            with outcomes_lock:
                outcomes.append("locked")
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
        assert not thread.is_alive()

    assert outcomes.count("ok") == 2
    assert outcomes.count("exceeded") == 2
    check = SessionLocal()
    try:
        assert _stored_quota(check, merchant_id="merchant-concurrent").used == 2
    finally:
        check.close()


def test_record_usage_persists_estimated_measurement_without_sensitive_content(db_session):
    cost, currency = estimate_cost(
        db_session, provider="openai", model="gpt-test", input_tokens=10, output_tokens=5
    )
    assert cost is None and currency is None

    record = record_usage(
        db_session,
        provider="openai",
        model="gpt-test",
        merchant_id="merchant-1",
        user_id="user-1",
        feature="chat",
        call_type="llm",
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
        estimated_cost=Decimal("0.00001234"),
        currency="USD",
        latency_ms=120,
        status="success",
        measurement="estimated",
        token_measurement="estimated",
        cost_kind="estimated",
        provider_request_id="req-123",
        correlation_id="corr-456",
    )

    db_session.expire_all()
    stored = db_session.get(AIUsageRecord, record.id)
    assert stored.provider == "openai"
    assert stored.model == "gpt-test"
    assert stored.merchant_id == "merchant-1"
    assert stored.user_id == "user-1"
    assert stored.total_tokens == 15
    assert stored.estimated_cost == Decimal("0.00001234")
    assert stored.currency == "USD"
    assert stored.status == "success"
    assert stored.measurement == "estimated"
    assert stored.token_measurement == "estimated"
    assert stored.cost_kind == "estimated"
    assert stored.provider_request_id == "req-123"
    assert stored.correlation_id == "corr-456"
    # Aucun champ ne peut accueillir de prompt, réponse ou secret.
    for field in ("prompt", "response", "messages", "api_key", "headers", "content"):
        assert not hasattr(stored, field)


def test_record_usage_persists_access_and_model_provider(db_session):
    # La passerelle transmet access_provider/model_provider à chaque appel :
    # la persistance doit les accepter et les stocker (régression
    # usage_persist_failed : TypeError sur ces deux kwargs au HEAD commité).
    record = record_usage(
        db_session,
        provider="rodium",
        access_provider="rodium",
        model="anthropic/claude-haiku-5-5",
        model_provider="Anthropic",
        feature="understand_message",
        call_type="llm",
        status="success",
    )
    db_session.expire_all()
    stored = db_session.get(AIUsageRecord, record.id)
    assert stored.access_provider == "rodium"
    assert stored.model_provider == "Anthropic"

    fallback = record_usage(
        db_session, provider="groq", model="whisper-large-v3", status="success"
    )
    db_session.expire_all()
    stored_fallback = db_session.get(AIUsageRecord, fallback.id)
    assert stored_fallback.access_provider == "groq"
    assert stored_fallback.model_provider is None


def test_record_usage_distinguishes_actual_and_estimated_measurements(db_session):
    estimated = record_usage(
        db_session,
        provider="openai",
        model="gpt-test",
        status="success",
        measurement="estimated",
        estimated_cost=Decimal("0.00000100"),
        currency="USD",
    )
    actual = record_usage(
        db_session,
        provider="openai",
        model="gpt-test",
        call_type="stt",
        status="error",
        measurement="actual",
        estimated_cost=Decimal("0.00000200"),
        currency="USD",
        latency_ms=900,
        correlation_id="failed-call",
    )

    assert estimated.measurement == "estimated"
    assert estimated.status == "success"
    assert estimated.call_type == "llm"
    assert actual.measurement == "actual"
    assert actual.status == "error"
    assert actual.call_type == "stt"
    assert actual.latency_ms == 900
    assert db_session.execute(select(AIUsageRecord)).scalars().all() != []
    assert len(db_session.execute(select(AIUsageRecord)).scalars().all()) == 2


def test_cost_unavailable_is_explicitly_recorded(db_session):
    """Aucun tarif : coût indisponible, sans valeur inventée."""
    assert estimate_cost(
        db_session, provider="unknown", model="unknown-model", input_tokens=None, output_tokens=None
    ) == (None, None)

    record = record_usage(db_session, provider="unknown", model="unknown-model", status="success")
    assert record.token_measurement == "unavailable"
    assert record.cost_kind == "unavailable"
    assert record.measurement == "unavailable"
    assert record.estimated_cost is None
    assert record.actual_cost is None
    assert record.billing_reference is None


def test_cost_estimated_is_recorded_with_reported_tokens(db_session):
    """Tokens réels fournis par le fournisseur + coût calculé localement."""
    db_session.add(_price())
    db_session.flush()
    cost, currency = estimate_cost(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=100,
        output_tokens=50,
        cached_tokens=20,
    )
    assert cost is not None

    record = record_usage(
        db_session,
        provider="openai",
        model="gpt-test",
        input_tokens=100,
        output_tokens=50,
        cached_tokens=20,
        total_tokens=150,
        estimated_cost=cost,
        currency=currency,
        token_measurement="reported",
        cost_kind="estimated",
    )
    assert record.token_measurement == "reported"
    assert record.cost_kind == "estimated"
    assert record.measurement == "estimated"
    assert record.estimated_cost == cost
    assert record.actual_cost is None


def test_tokens_estimated_vs_reported_are_distinguished(db_session):
    estimated = record_usage(
        db_session, provider="openai", model="gpt-test", token_measurement="estimated"
    )
    reported = record_usage(
        db_session, provider="openai", model="gpt-test", token_measurement="reported"
    )
    assert estimated.token_measurement == "estimated"
    assert reported.token_measurement == "reported"
    assert estimated.cost_kind == reported.cost_kind == "unavailable"


def test_explicit_actual_cost_is_recorded_with_billing_reference(db_session):
    record = record_usage(
        db_session,
        provider="rodium",
        model="google/gemini-3.5-transcribe",
        call_type="stt",
        token_measurement="reported",
        cost_kind="actual",
        actual_cost=Decimal("0.12345678"),
        currency="USD",
        billing_reference="invoice-2026-11-0001",
    )

    db_session.expire_all()
    stored = db_session.get(AIUsageRecord, record.id)
    assert stored.cost_kind == "actual"
    assert stored.measurement == "actual"  # mirror de cost_kind
    assert stored.actual_cost == Decimal("0.12345678")
    assert stored.billing_reference == "invoice-2026-11-0001"


def test_multi_tenant_usage_records_and_quotas_are_isolated(db_session):
    _quota(db_session, merchant_id="tenant-a", limit=1, feature="chat")
    _quota(db_session, merchant_id="tenant-b", limit=1, feature="chat")

    record_a = record_usage(
        db_session,
        provider="openai",
        model="gpt-test",
        merchant_id="tenant-a",
        user_id="user-a",
        feature="chat",
        token_measurement="reported",
        cost_kind="estimated",
        estimated_cost=Decimal("0.00000010"),
    )
    record_b = record_usage(
        db_session,
        provider="openai",
        model="gpt-test",
        merchant_id="tenant-b",
        user_id="user-b",
        feature="chat",
        token_measurement="unavailable",
        cost_kind="unavailable",
    )

    reserve_quota(db_session, merchant_id="tenant-a", feature="chat", amount=1)
    with pytest.raises(AIQuotaExceeded):
        reserve_quota(db_session, merchant_id="tenant-a", feature="chat", amount=1)
    reserve_quota(db_session, merchant_id="tenant-b", feature="chat", amount=1)

    assert _stored_quota(db_session, merchant_id="tenant-a").used == 1
    assert _stored_quota(db_session, merchant_id="tenant-b").used == 1
    assert record_a.merchant_id == "tenant-a" and record_a.user_id == "user-a"
    assert record_b.merchant_id == "tenant-b" and record_b.user_id == "user-b"
    assert record_a.cost_kind != record_b.cost_kind
