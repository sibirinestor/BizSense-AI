"""Passerelle IA : politique, quotas, usage et absence de contournement.

Aucun appel réseau : tous les transports sont des ``httpx.MockTransport`` et
les services de quota/coût sont remplacés par des sondes locales.
"""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.message_rewriter import RodiumMessageRewriter
from app.ai.sale_extraction import (
    OpenAISaleExtractionProvider,
    SaleExtractionUnavailable,
)
from app.api import deps
from app.core.config import Settings
from app.services.ai_gateway import context as ai_context
from app.services.ai_gateway import gateway, registry
from app.services.ai_gateway.contracts import (
    UsageMetadata,
    estimate_tokens_from_response,
    extract_usage_metadata,
)
from app.services.ai_gateway.context import (
    AIContext,
    bind_ai_db,
    get_ai_context,
    get_ai_db,
    reset_ai_context,
    reset_ai_db,
    set_ai_context,
)
from app.services.ai_gateway.errors import AIQuotaExceeded, AIRequestRejected
from app.services.financial_analysis_provider import FinancialAnalysisUnavailable
from app.services.providers.rodium_financial_provider import (
    RodiumFinancialAnalysisProvider,
)
from app.tests.test_phase5_p0_financial_analysis_provider import _snapshot
from app.transcription.base import TranscriptionError
from app.transcription.openai_whisper import OpenAITranscriptionProvider


def _settings(**overrides) -> SimpleNamespace:
    values = {
        "ai_gateway_allowed_models": "rodium:google/gemini-3.8-flash,rodium:google/gemini-3.5-transcribe",
        "ai_gateway_max_input_chars": 0,
        "ai_quota_timezone": "UTC",
        "rodium_timeout_seconds": 90.0,
        "rodium_fast_timeout_seconds": 25.0,
        "transcription_timeout_seconds": 60.0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture(autouse=True)
def _isolated_gateway(monkeypatch):
    """Configuration et contexte DB isolés pour chaque test de la passerelle."""
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    token = bind_ai_db(None)
    yield
    reset_ai_db(token)


@pytest.fixture
def usage_sink(monkeypatch):
    """Capture les réservations, enregistrements d'usage et cotations."""
    records: list[dict] = []
    estimates: list[dict] = []
    released: list[object] = []
    reserved: list[dict] = []

    def _reserve(db, *, merchant_id, feature, amount=1):
        reserved.append(
            {"merchant_id": merchant_id, "feature": feature, "amount": amount}
        )
        return object()

    def _release(db, quota, amount=1):
        released.append(quota)

    def _estimate(db, *, provider, model, input_tokens, output_tokens, cached_tokens=None):
        estimates.append(
            {
                "provider": provider,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cached_tokens": cached_tokens,
            }
        )
        return Decimal("1.25"), "USD"

    def _record(db, **kwargs):
        records.append(kwargs)
        return object()

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(gateway, "release_quota", _release)
    monkeypatch.setattr(gateway, "estimate_cost", _estimate)
    monkeypatch.setattr(gateway, "record_usage", _record)
    return SimpleNamespace(
        records=records, estimates=estimates, released=released, reserved=reserved
    )


def _transport(handler):
    calls: list[httpx.Request] = []

    def _wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    return httpx.MockTransport(_wrapped), calls


def _call(**overrides) -> dict:
    kwargs = {
        "method": "POST",
        "url": "https://provider.test/v1/chat/completions",
        "headers": {"Authorization": "Bearer secret-key", "Content-Type": "application/json"},
        "json_payload": {"model": "google/gemini-3.8-flash", "messages": [{"role": "user", "content": "bonjour"}]},
        "timeout_seconds": 5.0,
        "provider": "rodium",
        "model": "google/gemini-3.8-flash",
        "feature": "understand_message",
        "call_type": "llm",
    }
    kwargs.update(overrides)
    return kwargs


def _completion(with_usage: bool = False, content: str = "ok") -> httpx.Response:
    data = {"choices": [{"message": {"content": content}}]}
    if with_usage:
        data["usage"] = {
            "prompt_tokens": 10,
            "completion_tokens": 4,
            "total_tokens": 14,
            "cached_tokens": 3,
        }
    return httpx.Response(200, json=data, headers={"x-request-id": "provider-req-1"})


def _transcription_response() -> httpx.Response:
    """Réponse STT : aucun champ ``choices``, donc aucune estimation possible."""
    return httpx.Response(200, json={"text": "bonjour"}, headers={"x-request-id": "provider-req-1"})


# --- Quota global, marchand, fonctionnalité et borne d'entrée ----------------


def test_quota_exceeded_blocks_before_any_network_call(monkeypatch):
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))

    def _reserve(db, *, merchant_id, feature, amount=1):
        raise AIQuotaExceeded("quota")

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(gateway, "release_quota", lambda db, quota, amount=1: None)
    monkeypatch.setattr(
        gateway, "record_usage", lambda db, **kw: pytest.fail("usage recorded after refusal")
    )

    with pytest.raises(AIQuotaExceeded):
        asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    assert calls == []


def test_global_quota_exceeded_releases_first_reservation_before_network(monkeypatch):
    transport, calls = _transport(
        lambda request: pytest.fail("network call after global quota refusal")
    )
    merchant_quota = object()
    reserved: list[tuple[str | None, str]] = []
    released: list[tuple[object, int]] = []

    def _reserve(db, *, merchant_id, feature, amount=1):
        reserved.append((merchant_id, feature))
        if feature == gateway.GLOBAL_QUOTA_FEATURE:
            raise AIQuotaExceeded("global quota")
        return merchant_quota

    def _release(db, quota, amount=1):
        released.append((quota, amount))

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(gateway, "release_quota", _release)
    monkeypatch.setattr(
        gateway, "record_usage", lambda db, **kw: pytest.fail("usage recorded after refusal")
    )

    token = set_ai_context(
        AIContext(merchant_id="merchant-a", user_id="u-1", feature="understand_message")
    )
    try:
        with pytest.raises(AIQuotaExceeded):
            asyncio.run(
                gateway.execute_http_call(transport=transport, **_call(feature="understand_message"))
            )
    finally:
        reset_ai_context(token)

    assert reserved == [("merchant-a", "understand_message"), (None, "__all__")]
    assert released == [(merchant_quota, 1)]
    assert calls == []


def test_merchant_quota_exceeded_blocks_before_network(monkeypatch):
    transport, calls = _transport(lambda request: pytest.fail("network after merchant quota"))
    reserved: list[tuple[str | None, str]] = []

    def _reserve(db, *, merchant_id, feature, amount=1):
        reserved.append((merchant_id, feature))
        if merchant_id == "merchant-a":
            raise AIQuotaExceeded("merchant quota")
        return object()

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(
        gateway, "record_usage", lambda db, **kw: pytest.fail("usage recorded after refusal")
    )

    token = set_ai_context(AIContext(merchant_id="merchant-a", feature="extract_sale"))
    try:
        with pytest.raises(AIQuotaExceeded):
            asyncio.run(gateway.execute_http_call(transport=transport, **_call(feature="extract_sale")))
    finally:
        reset_ai_context(token)

    assert reserved == [("merchant-a", "extract_sale")]
    assert calls == []


def test_feature_quota_exceeded_blocks_before_network(monkeypatch):
    transport, calls = _transport(lambda request: pytest.fail("network after feature quota"))
    reserved: list[tuple[str | None, str]] = []

    def _reserve(db, *, merchant_id, feature, amount=1):
        reserved.append((merchant_id, feature))
        if feature == "analyze_financial_snapshot":
            raise AIQuotaExceeded("feature quota")
        return object()

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(
        gateway, "record_usage", lambda db, **kw: pytest.fail("usage recorded after refusal")
    )

    with pytest.raises(AIQuotaExceeded):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                **_call(feature="analyze_financial_snapshot", call_type="llm"),
            )
        )

    assert reserved == [(None, "analyze_financial_snapshot")]
    assert calls == []


def test_input_limit_refuses_before_network(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(
        gateway, "reserve_quota", lambda db, **kw: pytest.fail("quota reserved before refusal")
    )

    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                **_call(json_payload={"messages": [{"role": "user", "content": "x" * 100}]}),
            )
        )

    assert calls == []


def test_input_limit_zero_keeps_legacy_behavior(usage_sink):
    transport, calls = _transport(lambda request: _completion())
    asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(json_payload={"messages": [{"role": "user", "content": "x" * 5000}]}),
        )
    )
    assert len(calls) == 1
    assert len(usage_sink.records) == 1


# --- Registre et routage -----------------------------------------------------


def test_allowlist_is_required_and_blocks_unlisted_models(monkeypatch, usage_sink):
    assert registry.model_is_allowed("rodium", "configured-model") is False
    assert registry.model_is_allowed("rodium", "google/gemini-3.8-flash") is True

    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(ai_gateway_allowed_models="rodium:google/gemini-3.8-flash"),
    )
    assert registry.model_is_allowed("rodium", "google/gemini-3.8-flash") is True
    assert registry.model_is_allowed("rodium", "google/gemini-3.1-pro-preview") is False
    assert registry.model_is_allowed("openai", "gpt-4o-mini") is False

    transport, calls = _transport(lambda request: _completion())
    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                **_call(model="google/gemini-3.1-pro-preview"),
            )
        )
    assert calls == []
    assert usage_sink.records == []
    assert usage_sink.reserved == []


def test_resolve_model_returns_only_verified_and_allowed_models(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(ai_gateway_allowed_models=""))
    assert registry.resolve_model("understand_message") is None

    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(
            ai_gateway_allowed_models=(
                "rodium:google/gemini-3.8-flash, rodium:google/gemini-3.5-transcribe-live, "
                "rodium:google/gemini-9.9-unverified"
            )
        ),
    )
    assert registry.resolve_model("understand_message") == (
        "rodium",
        "google/gemini-3.8-flash",
    )
    assert registry.resolve_model("transcribe_audio") is None
    assert registry.resolve_model("unknown_feature") is None
    assert registry.model_is_verified("google/gemini-3.5-transcribe-live") is False
    assert registry.model_is_verified("google/gemini-9.9-unverified") is False


def test_gateway_refuses_model_for_undeclared_feature_before_network(usage_sink):
    # ``google/gemini-3.8-flash`` est autorisé (liste blanche) mais son
    # registre ne déclare pas ``transcribe_audio`` : refus avant réseau,
    # aucune réservation de quota, aucun usage.
    transport, calls = _transport(
        lambda request: pytest.fail("network call after feature refusal")
    )
    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                **_call(
                    feature="transcribe_audio",
                    call_type="stt",
                    model="google/gemini-3.8-flash",
                ),
            )
        )

    assert calls == []
    assert usage_sink.records == []
    assert usage_sink.reserved == []


def test_gateway_sends_only_the_headers_given_by_the_caller(usage_sink):
    transport, calls = _transport(lambda request: _completion())
    asyncio.run(gateway.execute_http_call(transport=transport, **_call()))
    request = calls[0]
    assert request.headers["authorization"] == "Bearer secret-key"
    assert request.headers["content-type"] == "application/json"
    assert not any(name.startswith("x-ai-gateway") for name in request.headers)


# --- Usage, mesures, coût et erreurs -----------------------------------------


def test_provider_without_usage_metadata_records_unavailable_measurements(usage_sink):
    transport, calls = _transport(lambda request: _transcription_response())
    response = asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(
                feature="transcribe_audio",
                call_type="stt",
                model="google/gemini-3.5-transcribe",
                json_payload=None,
            ),
        )
    )

    assert response.status_code == 200
    assert len(calls) == 1
    assert usage_sink.estimates == []  # aucun compteur -> aucune cotation
    record = usage_sink.records[0]
    assert record["input_tokens"] is None
    assert record["output_tokens"] is None
    assert record["total_tokens"] is None
    assert record["cached_tokens"] is None
    assert record["estimated_cost"] is None
    assert record["currency"] is None
    assert record["provider_request_id"] == "provider-req-1"
    assert record["status"] == "success"
    assert record["feature"] == "transcribe_audio"
    assert record["call_type"] == "stt"
    assert record["token_measurement"] == "unavailable"
    assert record["cost_kind"] == "unavailable"
    assert record["measurement"] == record["cost_kind"] == "unavailable"
    assert isinstance(record["latency_ms"], int)


def test_usage_metadata_is_extracted_and_cost_estimated(usage_sink):
    transport, _ = _transport(lambda request: _completion(with_usage=True))
    asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    record = usage_sink.records[0]
    assert record["input_tokens"] == 10
    assert record["output_tokens"] == 4
    assert record["total_tokens"] == 14
    assert record["cached_tokens"] == 3
    assert record["estimated_cost"] == Decimal("1.25")
    assert record["currency"] == "USD"
    assert record["token_measurement"] == "reported"
    assert record["cost_kind"] == "estimated"
    assert record["measurement"] == record["cost_kind"] == "estimated"
    assert usage_sink.estimates[0]["input_tokens"] == 10
    assert usage_sink.estimates[0]["cached_tokens"] == 3


def test_reported_tokens_are_never_overwritten_by_the_heuristic(usage_sink):
    transport, _ = _transport(
        lambda request: _completion(with_usage=True, content="x" * 400)
    )
    asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    record = usage_sink.records[0]
    assert record["output_tokens"] == 4
    assert record["total_tokens"] == 14
    assert record["token_measurement"] == "reported"


def test_missing_usage_is_estimated_from_request_and_response(usage_sink):
    content = "réponse fournisseur sans compteurs" * 4
    transport, _ = _transport(lambda request: _completion(content=content))
    asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    expected = max(1, (len(content) + 3) // 4)
    record = usage_sink.records[0]
    assert record["input_tokens"] is not None  # estimation depuis la requête
    assert record["output_tokens"] == expected
    assert record["total_tokens"] == record["input_tokens"] + expected
    assert record["cached_tokens"] is None
    assert record["token_measurement"] == "estimated"
    assert record["cost_kind"] == "estimated"
    assert record["measurement"] == record["cost_kind"] == "estimated"
    assert usage_sink.estimates[0]["output_tokens"] == expected


def test_estimate_tokens_from_response_never_logs_content(usage_sink, caplog):
    secret_content = "CONTENU_CONFIDENTIEL_NE_PAS_JOURNALISER"
    transport, _ = _transport(lambda request: _completion(content=secret_content))
    with caplog.at_level(logging.DEBUG, logger=gateway.logger.name):
        asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    assert secret_content not in caplog.text
    assert all(secret_content not in str(value) for record in usage_sink.records for value in record.values())


def test_estimate_tokens_from_response_respects_extract_usage_flag():
    response = _completion(content="x" * 40)
    assert estimate_tokens_from_response(response, extract_usage=False) == UsageMetadata()
    assert extract_usage_metadata(response, extract_usage=False) == UsageMetadata()

    estimated = estimate_tokens_from_response(response)
    assert estimated.tokens_are_estimated is True
    assert estimated.output_tokens == 10

    reported = estimate_tokens_from_response(_completion(with_usage=True, content="x" * 40))
    assert reported.tokens_are_estimated is False
    assert reported.total_tokens == 14


def test_cached_tokens_are_not_double_counted_by_real_estimate_cost():
    ai_usage_service = pytest.importorskip("app.services.ai_usage_service")
    models = pytest.importorskip("app.models.ai_usage")

    engine = create_engine("sqlite://")
    models.AIPrice.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        db.add(
            models.AIPrice(
                provider="rodium",
                model="google/gemini-3.8-flash",
                input_price_per_million=Decimal("1"),
                output_price_per_million=Decimal("2"),
                cached_price_per_million=Decimal("0.25"),
                currency="USD",
            )
        )
        db.flush()
        cost, currency = ai_usage_service.estimate_cost(
            db,
            provider="rodium",
            model="google/gemini-3.8-flash",
            input_tokens=100,
            output_tokens=50,
            cached_tokens=30,
        )
        expected = (
            Decimal(100 - 30) * Decimal("1")
            + Decimal(30) * Decimal("0.25")
            + Decimal(50) * Decimal("2")
        ) / Decimal(1000000)
        assert cost == expected
        assert currency == "USD"
    finally:
        db.close()
        engine.dispose()


def test_timeout_records_unknown_after_call_and_keeps_both_quotas(usage_sink):
    def _handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    transport, calls = _transport(_handler)
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    assert len(calls) == 1
    assert len(usage_sink.reserved) == 2
    record = usage_sink.records[0]
    assert record["status"] == "unknown_after_call"
    assert record["input_tokens"] is None
    assert record["estimated_cost"] is None
    assert record["token_measurement"] == "unavailable"
    assert record["cost_kind"] == "unavailable"
    assert record["measurement"] == "unavailable"
    assert usage_sink.released == []  # résultat incertain : quotas conservés


def test_connection_error_records_failed_releases_both_quotas_without_retry(usage_sink):
    def _handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    transport, calls = _transport(_handler)
    with pytest.raises(httpx.ConnectError):
        asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    assert len(calls) == 1
    assert usage_sink.records[0]["status"] == "failed"
    assert len(usage_sink.reserved) == 2
    assert len(usage_sink.released) == 2


def test_http_error_response_is_recorded_without_retry(usage_sink):
    transport, calls = _transport(lambda request: httpx.Response(429, json={"error": "slow down"}))
    response = asyncio.run(gateway.execute_http_call(transport=transport, **_call()))

    assert response.status_code == 429
    assert len(calls) == 1
    assert len(usage_sink.reserved) == 2
    assert usage_sink.released == []
    assert usage_sink.records[0]["status"] == "failed"


# --- Timeouts par fonctionnalité ---------------------------------------------


@pytest.mark.parametrize(
    "feature,setting,configured",
    [
        ("analyze_financial_snapshot", "rodium_timeout_seconds", 123.5),
        ("understand_message", "rodium_fast_timeout_seconds", 44.0),
        ("extract_sale", "rodium_fast_timeout_seconds", 44.0),
        ("transcribe_audio", "transcription_timeout_seconds", 77.0),
    ],
)
def test_feature_timeout_reads_existing_settings(monkeypatch, feature, setting, configured):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings(**{setting: configured}))
    assert gateway.feature_timeout(feature) == configured


def test_feature_timeout_floor_fallback_and_no_global_30s(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(transcription_timeout_seconds=0.2)
    )
    assert gateway.feature_timeout("transcribe_audio") == 1.0
    assert gateway.feature_timeout("unknown", fallback=3.0) == 3.0
    assert gateway.feature_timeout("unknown") == 1.0
    assert all(timeout != 30.0 for _, timeout in gateway._TIMEOUT_SETTINGS.values())


def test_settings_expose_no_inactive_monthly_limit_and_no_global_timeout():
    fields = Settings.model_fields
    assert "ai_gateway_monthly_call_limit" not in fields
    assert "ai_quota_timezone" in fields
    assert fields["ai_quota_timezone"].default == "UTC"
    assert "transcription_timeout_seconds" in fields
    assert fields["transcription_timeout_seconds"].default == 60.0
    assert fields["rodium_timeout_seconds"].default == 90.0
    assert fields["rodium_fast_timeout_seconds"].default == 25.0


def test_execute_http_call_uses_feature_timeout_when_not_provided(monkeypatch, usage_sink):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(transcription_timeout_seconds=77.0)
    )
    transport, calls = _transport(lambda request: _completion())
    # Modèle STT déclaré pour ``transcribe_audio`` dans le registre.
    kwargs = _call(
        feature="transcribe_audio",
        call_type="stt",
        model="google/gemini-3.5-transcribe",
        json_payload=None,
    )
    kwargs.pop("timeout_seconds")
    asyncio.run(gateway.execute_http_call(transport=transport, **kwargs))
    assert calls[0].extensions["timeout"]["read"] == 77.0

    transport, calls = _transport(lambda request: _completion())
    asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(
                feature="transcribe_audio",
                call_type="stt",
                model="google/gemini-3.5-transcribe",
                json_payload=None,
                timeout_seconds=5.0,
            ),
        )
    )
    assert calls[0].extensions["timeout"]["read"] == 5.0


@pytest.mark.parametrize(
    "provider,settings_kwargs",
    [
        (
            "rodium",
            {"rodium_api_key": "rd_sk_test", "rodium_stt_model": "stt-model"},
        ),
        (
            "openai",
            {"transcription_api_key": "sk-test", "transcription_model": "stt-model"},
        ),
    ],
)
def test_transcription_timeout_is_wired_in_deps(monkeypatch, provider, settings_kwargs):
    values = {
        "transcription_provider": provider,
        "rodium_api_url": "https://provider.test/v1",
        "rodium_fast_model": "fast-model",
        "stt_api_key": "",
        "transcription_api_url": "https://provider.test/v1/audio/transcriptions",
        "transcription_timeout_seconds": 42.0,
    }
    values.update(settings_kwargs)
    monkeypatch.setattr(deps, "get_settings", lambda: SimpleNamespace(**values))
    transcription = deps.get_transcription_provider()
    assert transcription is not None
    assert transcription.timeout_seconds == 42.0


# --- Isolation entre commerçants ---------------------------------------------


def test_merchant_context_is_isolated_between_concurrent_calls(usage_sink):
    async def _run(merchant_id: str) -> httpx.Response:
        token = set_ai_context(
            AIContext(merchant_id=merchant_id, user_id=f"u-{merchant_id}", feature="extract_sale")
        )
        try:
            transport, _ = _transport(lambda request: _completion())
            return await gateway.execute_http_call(
                transport=transport, **_call(feature=None, call_type=None)
            )
        finally:
            reset_ai_context(token)

    async def _both() -> None:
        await asyncio.gather(_run("merchant-a"), _run("merchant-b"))

    asyncio.run(_both())

    assert {record["merchant_id"] for record in usage_sink.records} == {
        "merchant-a",
        "merchant-b",
    }
    assert all(
        record["user_id"] == f"u-{record['merchant_id']}" for record in usage_sink.records
    )
    assert all(
        reservation["feature"] == "__all__" and reservation["merchant_id"] is None
        for reservation in usage_sink.reserved
        if reservation["feature"] == "__all__"
    )
    assert {
        reservation["merchant_id"]
        for reservation in usage_sink.reserved
        if reservation["feature"] == "extract_sale"
    } == {"merchant-a", "merchant-b"}
    assert len(usage_sink.reserved) == 4
    assert get_ai_context().merchant_id is None


def test_db_binding_is_restored_by_token():
    sentinel = object()
    assert get_ai_db() is None
    token = bind_ai_db(sentinel)
    assert get_ai_db() is sentinel
    reset_ai_db(token)
    assert get_ai_db() is None


def test_gateway_uses_the_bound_db_for_quota_and_usage(monkeypatch):
    # C4/C6 : la comptabilité IA ouvre des sessions courtes liées au même moteur,
    # sans réutiliser la transaction métier ni dépendre de son rollback.
    engine = create_engine("sqlite://")
    SessionFactory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    sentinel = SessionFactory()
    token = bind_ai_db(sentinel)
    seen: list[object] = []

    def _record(db, **kwargs):
        seen.append(db)
        return object()

    def _reserve(db, **kwargs):
        seen.append(db)
        return object()

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(gateway, "record_usage", _record)
    monkeypatch.setattr(
        gateway, "estimate_cost", lambda db, **kwargs: (None, None)
    )
    monkeypatch.setattr(gateway._ai_budgets, "reserve_budget", lambda *a, **k: None)
    monkeypatch.setattr(gateway._ai_budgets, "regularize_budget", lambda *a, **k: None)
    monkeypatch.setattr(gateway._ai_budgets, "release_budget", lambda *a, **k: None)
    try:
        transport, _ = _transport(lambda request: _completion(with_usage=True))
        asyncio.run(gateway.execute_http_call(transport=transport, **_call()))
    finally:
        reset_ai_db(token)

    # Deux réservations (fonctionnalité + global) puis un enregistrement d'usage.
    assert len(seen) == 3
    assert all(db is not None for db in seen)
    assert all(db is not sentinel for db in seen)  # sessions courtes distinctes
    assert all(db.get_bind() is engine for db in seen)
    sentinel.close()
    engine.dispose()


# --- Aucun contournement -----------------------------------------------------


def test_all_four_providers_go_through_the_gateway(monkeypatch, usage_sink):
    # La politique est en échec fermé : chaque paire provider/modèle utilisée
    # ici doit être vérifiée ET explicitement autorisée, sinon aucun appel
    # réseau n'a lieu et aucun usage n'est enregistré.
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(
            ai_gateway_allowed_models=(
                "openai:google/gemini-3.8-flash,rodium:google/gemini-3.8-flash,"
                "rodium:anthropic/claude-haiku-5-5,openai:google/gemini-3.5-transcribe"
            )
        ),
    )
    real_execute = gateway.execute_http_call
    seen: list[dict] = []

    async def _spy(**kwargs):
        seen.append(kwargs)
        return await real_execute(**kwargs)

    monkeypatch.setattr(gateway, "execute_http_call", _spy)

    def _refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    sale = OpenAISaleExtractionProvider(
        api_key="k",
        api_url="https://provider.test/v1/chat/completions",
        model="google/gemini-3.8-flash",
        timeout_seconds=7.0,
        transport=httpx.MockTransport(_refuse),
    )
    with pytest.raises(SaleExtractionUnavailable):
        asyncio.run(sale.extract_sale("j'ai vendu 2 sacs de riz à 18000"))
    assert seen[-1]["provider"] == "openai"
    assert seen[-1]["model"] == "google/gemini-3.8-flash"
    assert seen[-1]["feature"] == "extract_sale"
    assert seen[-1]["call_type"] == "llm"
    assert seen[-1]["timeout_seconds"] == 7.0
    assert seen[-1]["json_payload"]["model"] == "google/gemini-3.8-flash"

    rewriter = RodiumMessageRewriter(
        api_key="k",
        api_url="https://provider.test/v1",
        model="google/gemini-3.8-flash",
        timeout_seconds=3.0,
        max_output_tokens=100,
        transport=httpx.MockTransport(_refuse),
    )
    assert asyncio.run(rewriter.rewrite("j'ai eu 12 500 f")) is None
    assert seen[-1]["provider"] == "rodium"
    assert seen[-1]["feature"] == "understand_message"
    assert str(seen[-1]["url"]) == "https://provider.test/v1/chat/completions"
    assert seen[-1]["json_payload"]["max_tokens"] == 100

    financial = RodiumFinancialAnalysisProvider(
        api_key="k",
        api_url="https://provider.test/v1",
        model="anthropic/claude-haiku-5-5",
        timeout_seconds=9.0,
        max_output_tokens=1200,
        transport=httpx.MockTransport(_refuse),
    )
    with pytest.raises((FinancialAnalysisUnavailable, AIRequestRejected)):
        asyncio.run(financial.analyze(_snapshot()))
    assert seen[-1]["provider"] == "rodium"
    assert seen[-1]["feature"] == "analyze_financial_snapshot"
    assert seen[-1]["model"] == "anthropic/claude-haiku-5-5"
    assert seen[-1]["timeout_seconds"] == 9.0

    transcription = OpenAITranscriptionProvider(
        api_key="k",
        api_url="https://provider.test/v1/audio/transcriptions",
        model="google/gemini-3.5-transcribe",
        timeout_seconds=4.0,
        transport=httpx.MockTransport(_refuse),
    )
    with pytest.raises(TranscriptionError):
        asyncio.run(
            transcription.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", language="fr")
        )
    assert seen[-1]["provider"] == "openai"
    assert seen[-1]["feature"] == "transcribe_audio"
    assert seen[-1]["call_type"] == "stt"
    assert seen[-1]["data"]["model"] == "google/gemini-3.5-transcribe"
    assert seen[-1]["data"]["language"] == "fr"
    assert "FCFA" in seen[-1]["data"]["prompt"]
    assert seen[-1]["data"]["temperature"] == "0"
    assert seen[-1]["files"]["file"][0] == "audio.ogg"

    assert len(seen) == 4
    assert len(usage_sink.reserved) == 8


# --- Limite textuelle de 12 000 caractères (mission coûts/entrées) ----------

def test_input_limit_accepts_exactly_twelve_thousand_chars(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12000)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))

    asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(json_payload={"messages": [{"role": "user", "content": "x" * 12000}]}),
        )
    )

    assert len(calls) == 1


def test_input_limit_accepts_twelve_thousand_with_binary_audio(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12000)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))

    asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(
                json_payload={"messages": [{"role": "user", "content": "x" * 12000}]},
                files={"file": ("audio.ogg", b"\x00" * 1_000_000, "audio/ogg")},
            ),
        )
    )

    assert len(calls) == 1


def test_input_limit_rejects_twelve_thousand_and_one_chars(monkeypatch, usage_sink):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12000)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(
        gateway, "reserve_quota", lambda db, **kw: pytest.fail("quota reserved before refusal")
    )
    monkeypatch.setattr(
        gateway, "record_usage", lambda db, **kw: pytest.fail("usage recorded after refusal")
    )

    with pytest.raises(AIRequestRejected) as exc:
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                **_call(json_payload={"messages": [{"role": "user", "content": "x" * 12001}]}),
            )
        )

    assert calls == []
    assert usage_sink.records == []
    assert usage_sink.reserved == []
    assert getattr(exc.value, "limit", None) == 12000
    assert getattr(exc.value, "actual", None) == 12001


def test_input_limit_custom_value_is_respected(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=5)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))

    asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(json_payload={"messages": [{"role": "user", "content": "abcde"}]}),
        )
    )
    assert len(calls) == 1

    transport2, calls2 = _transport(lambda request: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(
        gateway, "reserve_quota", lambda db, **kw: pytest.fail("quota reserved before refusal")
    )
    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport2,
                **_call(json_payload={"messages": [{"role": "user", "content": "abcdef"}]}),
            )
        )
    assert calls2 == []


def test_input_limit_default_is_twelve_thousand():
    from app.core.config import Settings

    assert Settings.model_fields["ai_gateway_max_input_chars"].default == 12000


def test_input_limit_zero_keeps_legacy_unlimited(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=0)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))

    asyncio.run(
        gateway.execute_http_call(
            transport=transport,
            **_call(json_payload={"messages": [{"role": "user", "content": "x" * 50000}]}),
        )
    )

    assert len(calls) == 1


def test_input_limit_rejects_before_quota_and_network(monkeypatch, usage_sink):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12)
    )
    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))
    monkeypatch.setattr(
        gateway, "reserve_quota", lambda db, **kw: pytest.fail("quota reserved before refusal")
    )
    monkeypatch.setattr(
        gateway, "record_usage", lambda db, **kw: pytest.fail("usage recorded after refusal")
    )

    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                **_call(json_payload={"messages": [{"role": "user", "content": "x" * 13}]}),
            )
        )

    assert calls == []
    assert usage_sink.records == []
    assert usage_sink.reserved == []


def test_input_limit_indirect_sale_extraction(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12)
    )
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12))

    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))
    provider = OpenAISaleExtractionProvider(
        api_key="k",
        api_url="https://provider.test/v1/chat/completions",
        model="google/gemini-3.8-flash",
        timeout_seconds=3.0,
        max_output_tokens=100,
        transport=transport,
        provider="rodium",
    )

    with pytest.raises(SaleExtractionUnavailable):
        asyncio.run(provider.extract_sale("x" * 13))

    assert calls == []


def test_input_limit_indirect_financial_analysis(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12)
    )
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12))

    transport, calls = _transport(lambda request: httpx.Response(200, json={"ok": True}))
    provider = RodiumFinancialAnalysisProvider(
        api_key="k",
        api_url="https://provider.test/v1",
        model="google/gemini-3.8-flash",
        timeout_seconds=3.0,
        max_output_tokens=100,
        transport=transport,
    )

    # Force an oversized textual snapshot without changing business behaviour.
    import app.services.providers.rodium_financial_provider as provider_module

    original = provider_module.minimize_snapshot_for_provider
    monkeypatch.setattr(
        provider_module, "minimize_snapshot_for_provider", lambda snapshot: {"text": "x" * 13}
    )
    try:
        with pytest.raises((FinancialAnalysisUnavailable, AIRequestRejected)):
            asyncio.run(provider.analyze(_snapshot()))
    finally:
        monkeypatch.setattr(provider_module, "minimize_snapshot_for_provider", original)

    assert calls == []


def test_input_limit_indirect_message_rewriter(monkeypatch):
    monkeypatch.setattr(
        gateway, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12)
    )
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(ai_gateway_max_input_chars=12))

    seen = []

    def _refuse(request):
        seen.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"rewritten":"ok"}'}}]})

    transport = httpx.MockTransport(_refuse)
    rewriter = RodiumMessageRewriter(
        api_key="k",
        api_url="https://provider.test/v1",
        model="google/gemini-3.8-flash",
        timeout_seconds=3.0,
        max_output_tokens=100,
        transport=transport,
    )

    result = asyncio.run(rewriter.rewrite("x" * 13))

    # The rewriter has its own 1000-char guard, but the gateway bound must also
    # reject oversized payloads without a network call.
    assert result is None
    assert seen == []
