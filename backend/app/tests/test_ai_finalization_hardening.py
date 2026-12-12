"""Durcissement final AI Token & Cost : contrats, STT, coût réel, réserves.

Aucun appel réseau : transports ``httpx.MockTransport`` uniquement, aucun
tarif ni modèle réel (identifiants factices créés dans la base de test).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.ai_usage import AIPrice, AIQuota, AIUsageRecord
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import User
from app.services import ai_usage_service as usage_service
from app.services.ai_gateway import gateway
from app.services.ai_gateway.context import (
    AIContext,
    bind_ai_db,
    get_ai_db,
    reset_ai_context,
    reset_ai_db,
    set_ai_context,
)
from app.services.ai_gateway.contracts import (
    extract_audio_duration,
    extract_request_id,
    extract_usage_metadata,
)
from app.services.ai_usage_service import (
    GLOBAL_QUOTA_FEATURE,
    apply_actual_cost,
    archive_expired_quota_periods,
    estimate_cost,
    record_usage,
    reconcile_stale_reservations,
    reserve_quota,
)
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _admin_headers(raw_client, db_session, email):
    admin = bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Admin durcissement IA",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _plain_admin_headers(raw_client, db_session, email):
    user = User(
        email=email,
        display_name="Admin limité IA",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    db_session.add(user)
    db_session.flush()
    db_session.commit()
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# --- 1. Contrats fournisseurs (formats réels connus, sans réseau) -----------


def test_usage_contract_variants_openai_anthropic_and_stt_duration():
    openai_resp = httpx.Response(
        200,
        json={
            "usage": {
                "prompt_tokens": 20,
                "completion_tokens": 5,
                "total_tokens": 25,
                "prompt_tokens_details": {"cached_tokens": 7},
            }
        },
    )
    parsed = extract_usage_metadata(openai_resp)
    assert (parsed.input_tokens, parsed.output_tokens, parsed.cached_tokens) == (20, 5, 7)

    anthropic_resp = httpx.Response(
        200,
        json={
            "usage": {
                "input_tokens": 10,
                "output_tokens": 3,
                "cache_read_input_tokens": 4,
                "cache_creation_input_tokens": 1,
            }
        },
    )
    parsed = extract_usage_metadata(anthropic_resp)
    # Anthropic exclut le cache de input_tokens : total d'entrée réintégré.
    assert parsed.input_tokens == 15
    assert parsed.cached_tokens == 4
    assert parsed.total_tokens == 18

    stt_resp = httpx.Response(
        200,
        json={"text": "bonjour", "duration": 12.5},
        headers={"x-requestid": "req-stt-1"},
    )
    assert extract_audio_duration(stt_resp) == 12.5
    assert extract_request_id(stt_resp) == "req-stt-1"
    assert extract_usage_metadata(stt_resp).audio_duration_seconds == 12.5


# --- 2. Tarifs STT par minute + cache sans double comptage --------------------


def test_per_minute_audio_pricing_and_missing_duration(db_session):
    db_session.add(
        AIPrice(
            provider="rodium",
            model="stt-test",
            pricing_unit="per_minute_audio",
            unit_price=Decimal("0.12"),
            currency="USD",
            is_active=True,
            effective_from=_now() - timedelta(days=1),
        )
    )
    db_session.flush()

    cost, currency = estimate_cost(
        db_session,
        provider="rodium",
        model="stt-test",
        input_tokens=None,
        output_tokens=None,
        duration_seconds=90,
    )
    assert cost == Decimal("0.12") * Decimal("1.5")
    assert currency == "USD"

    # Sans durée déclarée : coût indisponible, jamais inventé.
    assert estimate_cost(
        db_session,
        provider="rodium",
        model="stt-test",
        input_tokens=10,
        output_tokens=0,
        duration_seconds=None,
    ) == (None, None)


def test_token_pricing_cache_never_double_counts(db_session):
    db_session.add(
        AIPrice(
            provider="rodium",
            model="llm-test",
            pricing_unit="per_million_tokens",
            input_price_per_million=Decimal("3"),
            output_price_per_million=Decimal("6"),
            cached_price_per_million=Decimal("0.3"),
            currency="USD",
            is_active=True,
            effective_from=_now() - timedelta(days=1),
        )
    )
    db_session.flush()
    cost, _ = estimate_cost(
        db_session,
        provider="rodium",
        model="llm-test",
        input_tokens=1000,
        output_tokens=500,
        cached_tokens=200,
    )
    expected = (Decimal(800) * 3 + Decimal(200) * Decimal("0.3") + Decimal(500) * 6) / Decimal(
        1_000_000
    )
    assert cost == expected


# --- 3. Coût réel idempotent ---------------------------------------------------


def test_apply_actual_cost_is_idempotent_and_keeps_estimate(db_session):
    record = record_usage(
        db_session,
        provider="rodium",
        model="llm-test",
        feature="extract_sale",
        estimated_cost=Decimal("0.01000000"),
        currency="EUR",
        status="success",
        provider_request_id="req-actual-1",
    )
    first = apply_actual_cost(
        db_session,
        provider="rodium",
        provider_request_id="req-actual-1",
        amount=Decimal("0.0125"),
        currency="USD",
        billing_reference="inv-2026-001",
    )
    again = apply_actual_cost(
        db_session,
        provider="rodium",
        provider_request_id="req-actual-1",
        amount=Decimal("0.0125"),
        currency="USD",
        billing_reference="inv-2026-001",
    )
    assert first.id == again.id == record.id
    assert first.actual_cost == Decimal("0.0125")
    assert first.actual_currency == "USD"
    assert first.cost_kind == "actual"
    assert first.measurement == "actual"
    # L'estimation d'origine est intacte, dans sa propre devise.
    assert first.estimated_cost == Decimal("0.01000000")
    assert first.currency == "EUR"

    with pytest.raises(ValueError):
        apply_actual_cost(
            db_session,
            provider="rodium",
            provider_request_id="req-actual-1",
            amount=Decimal("9.99"),
            currency="USD",
            billing_reference="inv-2026-001",
        )


def test_actual_cost_endpoint_permission_audit_and_no_secret(raw_client, db_session):
    record = record_usage(
        db_session,
        provider="rodium",
        model="llm-test",
        feature="extract_sale",
        status="success",
        provider_request_id="req-actual-2",
    )
    db_session.commit()
    headers = _admin_headers(raw_client, db_session, "hardening.admin@example.com")
    limited = _plain_admin_headers(raw_client, db_session, "hardening.limited@example.com")

    payload = {
        "provider": "rodium",
        "provider_request_id": "req-actual-2",
        "amount": "1.25000000",
        "currency": "USD",
        "billing_reference": "inv-admin-1",
    }
    forbidden = raw_client.post("/api/admin/ai-billing/actual-costs", json=payload, headers=limited)
    assert forbidden.status_code == 403

    response = raw_client.post("/api/admin/ai-billing/actual-costs", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["usage_record_id"] == record.id
    assert body["actual_cost"] == 1.25
    assert body["cost_kind"] == "actual"

    # Idempotent : même référence, même montant -> même ligne, pas de doublon.
    replay = raw_client.post("/api/admin/ai-billing/actual-costs", json=payload, headers=headers)
    assert replay.status_code == 200
    rows = db_session.execute(select(AIUsageRecord)).scalars().all()
    assert len(rows) == 1

    # Appel inconnu -> 404 sans création.
    unknown = raw_client.post(
        "/api/admin/ai-billing/actual-costs",
        json={**payload, "provider_request_id": "inconnu", "billing_reference": "inv-x"},
        headers=headers,
    )
    assert unknown.status_code == 404

    # Champ inconnu (secret) -> 422, corps strict.
    sneaky = raw_client.post(
        "/api/admin/ai-billing/actual-costs",
        json={**payload, "api_key": "sk-ne-jamais"},
        headers=headers,
    )
    assert sneaky.status_code == 422

    audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.ai_billing_recorded")
    ).scalars().all()
    assert audit
    assert "sk-ne-jamais" not in (audit[0].metadata_json or "")


# --- 4. Plafond par défaut des lignes implicites -------------------------------


def test_default_quota_limit_applies_to_implicit_rows(db_session, monkeypatch):
    monkeypatch.setattr(
        usage_service,
        "get_settings",
        lambda: SimpleNamespace(ai_quota_default_limit=7),
    )
    quota = reserve_quota(
        db_session, merchant_id="marchand-defaut", feature="extract_sale", tz_name="UTC"
    )
    assert quota.limit == 7

    global_quota = reserve_quota(
        db_session, merchant_id=None, feature=GLOBAL_QUOTA_FEATURE, tz_name="UTC"
    )
    assert global_quota.limit == 7
    assert global_quota.merchant_id == ""


def test_unlimited_global_quota_alerts_in_admin_service(db_session):
    from app.services.admin_ai_usage_service import get_ai_quotas

    usage_service.set_quota_limit(
        db_session, merchant_id=None, feature=GLOBAL_QUOTA_FEATURE, limit=None
    )
    db_session.flush()
    row = db_session.execute(
        select(AIQuota).where(AIQuota.feature == GLOBAL_QUOTA_FEATURE)
    ).scalar_one()
    row.used = 3
    db_session.flush()

    body = get_ai_quotas(db_session, days=30)
    types = [alert["type"] for alert in body["alerts"]]
    assert "unlimited_global_quota" in types


# --- 5. Réservation tracée avant réseau + réconciliation ----------------------


def _mock_transport(payload, headers=None):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload, headers=headers or {})

    return httpx.MockTransport(handler)


def test_gateway_reserved_row_is_completed_on_same_line(db_session, monkeypatch):
    from app.services.ai_gateway import registry as ai_registry

    monkeypatch.setattr(
        ai_registry,
        "get_settings",
        lambda: SimpleNamespace(ai_gateway_allowed_models="rodium:google/gemini-3.8-flash"),
    )
    db_token = bind_ai_db(db_session)
    ctx_token = set_ai_context(
        AIContext(merchant_id="marchand-reserve", feature="extract_sale", call_type="llm")
    )
    try:
        response = asyncio.run(
            gateway.execute_http_call(
                method="POST",
                url="https://provider.test/v1/chat/completions",
                headers={"Authorization": "Bearer jamais-journalise"},
                json_payload={
                    "model": "google/gemini-3.8-flash",
                    "messages": [{"role": "user", "content": "vendu 10 sacs"}],
                },
                timeout_seconds=5.0,
                transport=_mock_transport(
                    {
                        "choices": [{"message": {"content": "{}"}}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
                    },
                    headers={"x-request-id": "req-reserve-1"},
                ),
                provider="rodium",
                model="google/gemini-3.8-flash",
                feature="extract_sale",
                call_type="llm",
            )
        )
    finally:
        reset_ai_context(ctx_token)
        reset_ai_db(db_token)

    assert response.status_code == 200
    assert get_ai_db() is None
    db_session.expire_all()
    rows = db_session.execute(select(AIUsageRecord)).scalars().all()
    # Une seule ligne : la réservation complétée, jamais un doublon reserved+final.
    assert len(rows) == 1
    assert rows[0].status == "success"
    assert rows[0].input_tokens == 10
    assert rows[0].provider_request_id == "req-reserve-1"

    quotas = db_session.execute(select(AIQuota)).scalars().all()
    used = {(q.merchant_id, q.feature): q.used for q in quotas}
    assert used[("marchand-reserve", "extract_sale")] == 1
    assert used[("", GLOBAL_QUOTA_FEATURE)] == 1


def test_gateway_stt_duration_prices_per_minute(db_session, monkeypatch):
    from app.services.ai_gateway import registry as ai_registry

    monkeypatch.setattr(
        ai_registry,
        "get_settings",
        lambda: SimpleNamespace(ai_gateway_allowed_models="rodium:google/gemini-3.5-transcribe"),
    )
    db_session.add(
        AIPrice(
            provider="rodium",
            model="google/gemini-3.5-transcribe",
            pricing_unit="per_minute_audio",
            unit_price=Decimal("0.12"),
            currency="USD",
            is_active=True,
            effective_from=_now() - timedelta(days=1),
        )
    )
    db_session.commit()

    db_token = bind_ai_db(db_session)
    ctx_token = set_ai_context(
        AIContext(merchant_id="marchand-stt", feature="transcribe_audio", call_type="stt")
    )
    try:
        asyncio.run(
            gateway.execute_http_call(
                method="POST",
                url="https://provider.test/v1/audio/transcriptions",
                headers={"Authorization": "Bearer jamais-journalise"},
                data={"model": "google/gemini-3.5-transcribe", "language": "fr"},
                files={"file": ("audio.ogg", b"abc", "audio/ogg")},
                timeout_seconds=5.0,
                transport=_mock_transport(
                    {"text": "bonjour", "duration": 120},
                    headers={"x-request-id": "req-stt-2"},
                ),
                provider="rodium",
                model="google/gemini-3.5-transcribe",
                feature="transcribe_audio",
                call_type="stt",
            )
        )
    finally:
        reset_ai_context(ctx_token)
        reset_ai_db(db_token)

    db_session.expire_all()
    rows = db_session.execute(select(AIUsageRecord)).scalars().all()
    assert len(rows) == 1
    assert rows[0].audio_duration_seconds == Decimal("120.000")
    assert rows[0].estimated_cost == Decimal("0.24000000")
    assert rows[0].currency == "USD"


def test_reconcile_stale_reservations_only_old_ones(db_session):
    old = AIUsageRecord(
        provider="rodium",
        model="llm-test",
        feature="extract_sale",
        status="reserved",
        measurement="unavailable",
        token_measurement="unavailable",
        cost_kind="unavailable",
        created_at=_now() - timedelta(minutes=60),
    )
    fresh = AIUsageRecord(
        provider="rodium",
        model="llm-test",
        feature="extract_sale",
        status="reserved",
        measurement="unavailable",
        token_measurement="unavailable",
        cost_kind="unavailable",
        created_at=_now(),
    )
    db_session.add_all([old, fresh])
    db_session.flush()

    count = reconcile_stale_reservations(db_session, stale_minutes=15)
    assert count == 1
    db_session.expire_all()
    assert db_session.get(AIUsageRecord, old.id).status == "unknown_after_call"
    assert db_session.get(AIUsageRecord, fresh.id).status == "reserved"


def test_expire_stale_budget_reservations_consumes_conservatively(db_session):
    from app.models.ai_usage import AIBudget, AIBudgetReservation
    from app.services import ai_budget_service as budgets

    budgets.set_budget(
        db_session, scope_type="global", limit_amount=Decimal("100"), currency="USD"
    )
    db_session.flush()
    budgets.reserve_budget(
        db_session, scope_type="global", amount=Decimal("6"), currency="USD"
    )
    budgets.reserve_budget(
        db_session, scope_type="global", amount=Decimal("4"), currency="USD"
    )
    db_session.flush()
    rows = (
        db_session.execute(
            select(AIBudgetReservation).order_by(AIBudgetReservation.created_at)
        )
        .scalars()
        .all()
    )
    assert len(rows) == 2
    rows[0].created_at = _now() - timedelta(minutes=120)
    db_session.flush()

    expired = budgets.expire_stale_budget_reservations(db_session, stale_minutes=15)
    assert expired == 1
    db_session.expire_all()
    budget = db_session.execute(select(AIBudget)).scalar_one()
    # Prudent : l'orphelin bascule en consommé (l'appel a pu être payé), le
    # frais reste réservé.
    assert budget.consumed_amount == Decimal("6.00000000")
    assert budget.reserved_amount == Decimal("4.00000000")
    statuses = {
        row.id: row.status
        for row in db_session.execute(select(AIBudgetReservation)).scalars().all()
    }
    assert statuses[rows[0].id] == "expired"
    assert statuses[rows[1].id] == "reserved"


# --- 6. Timeout de connexion séparé -------------------------------------------


def test_http_timeout_separates_connect_from_read(monkeypatch):
    monkeypatch.setattr(
        gateway,
        "get_settings",
        lambda: SimpleNamespace(ai_gateway_connect_timeout_seconds=5.0),
    )
    timeout = gateway._http_timeout(90.0)
    assert timeout.connect == 5.0
    assert timeout.read == 90.0
    assert timeout.write == 90.0
    # Le total reste le plafond : une feature courte ne connecte pas plus loin.
    assert gateway._http_timeout(3.0).connect == 3.0


# --- 7. Archivage logique des périodes ----------------------------------------


def test_archive_quota_periods_marks_without_deleting(db_session):
    record_usage(
        db_session,
        provider="rodium",
        model="llm-test",
        feature="extract_sale",
        status="success",
    )
    start, end, _tz = usage_service.quota_period(
        now=datetime(2026, 1, 15, tzinfo=timezone.utc), tz_name="UTC"
    )
    old_quota = AIQuota(
        merchant_id="marchand-ancien",
        feature="extract_sale",
        period_start=start,
        period_end=end,
        period_timezone="UTC",
        limit=10,
        used=5,
    )
    db_session.add(old_quota)
    db_session.flush()

    archived = archive_expired_quota_periods(
        db_session,
        retention_months=1,
        now=datetime(2026, 4, 15, tzinfo=timezone.utc),
    )
    assert archived == 1
    db_session.expire_all()
    stored = db_session.get(AIQuota, old_quota.id)
    assert stored is not None  # jamais supprimée
    assert stored.archived_at is not None
    assert stored.used == 5
    # L'historique d'usage est intact.
    assert len(db_session.execute(select(AIUsageRecord)).scalars().all()) == 1

    # Deuxième passage : rien de nouveau à archiver.
    assert (
        archive_expired_quota_periods(
            db_session,
            retention_months=1,
            now=datetime(2026, 4, 15, tzinfo=timezone.utc),
        )
        == 0
    )


# --- 1+8. Readiness sans réseau ni secret --------------------------------------


def test_readiness_endpoint_reports_without_secrets(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "hardening.readiness@example.com")
    response = raw_client.get("/api/admin/ai-readiness", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert "checks" in body
    keys = {check["key"] for check in body["checks"]}
    assert {"allowlist", "global_quota", "active_prices", "stale_reservations"} <= keys
    assert body["connect_timeout_seconds"] == pytest.approx(5.0)
    assert "timeouts" in body
    assert "Bearer" not in response.text
    # Aucun réglage inactif : l'ancien champ supprimé ne réapparaît pas.
    import json

    assert "ai_gateway_monthly_call_limit" not in json.dumps(body)
