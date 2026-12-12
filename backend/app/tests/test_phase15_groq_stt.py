"""Groq Whisper Large V3 : configuration, requête, erreurs et non-régression.

Aucun test ne contacte Groq, Rodium ou OpenAI : les transports HTTP sont des
``httpx.MockTransport`` et les clés sont factices.
"""

from __future__ import annotations

import asyncio
import json
import logging
from types import SimpleNamespace

import httpx
import pytest

from app.api import deps
from app.api.routes import assistant_voice, health, whatsapp_status
from app.core.config import Settings
from app.main import app, validate_runtime_security
from app.services.ai_gateway import gateway, registry
from app.services.ai_gateway.contracts import (
    CALL_TYPE_STT,
    FEATURE_TRANSCRIBE_AUDIO,
)
from app.transcription.base import (
    AudioTranscriptionProvider,
    TranscriptionError,
    TranscriptionResult,
)
from app.transcription.openai_whisper import OpenAITranscriptionProvider

FAKE_GROQ_KEY = "gsk_test_fake_key_never_real"
GROQ_MODEL = "whisper-large-v3"
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _settings(**overrides) -> SimpleNamespace:
    values = {
        "ai_gateway_allowed_models": f"groq:{GROQ_MODEL}",
        "ai_gateway_max_input_chars": 0,
        "ai_quota_timezone": "UTC",
        "rodium_timeout_seconds": 90.0,
        "rodium_fast_timeout_seconds": 25.0,
        "transcription_timeout_seconds": 60.0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _provider(transport: httpx.AsyncBaseTransport, *, model: str = GROQ_MODEL):
    return OpenAITranscriptionProvider(
        api_key=FAKE_GROQ_KEY,
        api_url=GROQ_URL,
        model=model,
        timeout_seconds=60.0,
        transport=transport,
        name="groq",
    )


def _transport(handler):
    calls: list[httpx.Request] = []

    def _wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    return httpx.MockTransport(_wrapped), calls


@pytest.fixture
def gateway_sink(monkeypatch):
    records: list[dict] = []
    estimates: list[dict] = []
    reserved: list[dict] = []
    released: list[object] = []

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
            }
        )
        return None, None

    def _record(db, **kwargs):
        records.append(kwargs)
        return object()

    monkeypatch.setattr(gateway, "reserve_quota", _reserve)
    monkeypatch.setattr(gateway, "release_quota", _release)
    monkeypatch.setattr(gateway, "estimate_cost", _estimate)
    monkeypatch.setattr(gateway, "record_usage", _record)
    return SimpleNamespace(
        records=records,
        estimates=estimates,
        reserved=reserved,
        released=released,
    )


def _production_settings(**overrides) -> Settings:
    values = {
        "app_env": "production",
        "debug": False,
        "auth_secret_key": "a-very-strong-production-secret-key-123456",
        "otp_hash_secret": "a-dedicated-strong-otp-hmac-secret-9876543210",
        "cors_origins": "https://app.example.com",
        "email_provider": "smtp",
        "smtp_host": "smtp.example.com",
        "smtp_from": "BizSense <no-reply@example.com>",
        "privacy_contact_email": "privacy@example.com",
        "proxy_shared_secret": "proxy-shared-secret-production-123456",
        "whatsapp_provider": "cloud",
        "whatsapp_verify_token": "verify-token-production-1234",
        "whatsapp_app_secret": "0123456789abcdef",
        "whatsapp_access_token": "EAAG-production-token",
        "whatsapp_phone_number_id": "1234567890",
        "whatsapp_otp_template_name": "bizsense_otp_auth",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


# ---------------------------------------------------------------------------
# A. Catalogue et allowlist
# ---------------------------------------------------------------------------


def test_whisper_large_v3_is_verified_with_stt_metadata():
    assert registry.model_is_verified(GROQ_MODEL) is True
    info = registry._VERIFIED_MODELS[GROQ_MODEL]
    assert info["publisher"] == "OpenAI"
    assert info["call_type"] == CALL_TYPE_STT
    assert info["features"] == frozenset({FEATURE_TRANSCRIBE_AUDIO})
    assert info["status"] == "available"
    assert info["tier"] == "standard"


def test_groq_pair_allows_groq_only(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    assert registry.model_is_allowed("groq", GROQ_MODEL) is True
    assert registry.model_is_allowed("rodium", GROQ_MODEL) is False
    assert registry.model_is_allowed("openai", GROQ_MODEL) is False
    assert registry.model_is_allowed("groq ", GROQ_MODEL) is True


def test_empty_allowlist_refuses_groq(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(ai_gateway_allowed_models=""))
    assert registry.model_is_allowed("groq", GROQ_MODEL) is False


def test_rodium_allowlist_does_not_authorize_groq(monkeypatch):
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(ai_gateway_allowed_models=f"rodium:{GROQ_MODEL}"),
    )
    assert registry.model_is_allowed("groq", GROQ_MODEL) is False
    assert registry.model_is_allowed("rodium", GROQ_MODEL) is True


def test_unknown_model_is_refused_even_if_allowlisted(monkeypatch):
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(ai_gateway_allowed_models="groq:whisper-large-v3-typo"),
    )
    assert registry.model_is_allowed("groq", "whisper-large-v3-typo") is False


def test_current_configuration_keeps_gemini_as_default(monkeypatch):
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(
            ai_gateway_allowed_models=(
                "rodium:google/gemini-3.5-transcribe,"
                "rodium:openai/gpt-4o-mini-transcribe,"
                f"groq:{GROQ_MODEL}"
            )
        ),
    )
    assert registry.resolve_model("transcribe_audio") == (
        "rodium",
        "google/gemini-3.5-transcribe",
    )


def test_resolution_follows_allowlist_order_when_groq_is_first(monkeypatch):
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(
            ai_gateway_allowed_models=(
                f"groq:{GROQ_MODEL},"
                "rodium:google/gemini-3.5-transcribe"
            )
        ),
    )
    assert registry.resolve_model("transcribe_audio") == ("groq", GROQ_MODEL)


def test_describe_policy_contains_no_secret(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    policy = registry.describe_policy()
    serialized = json.dumps(policy)
    assert {"provider": "groq", "model": GROQ_MODEL} in policy["allowed_pairs"]
    assert FAKE_GROQ_KEY not in serialized
    assert "api_key" not in serialized.lower()


# ---------------------------------------------------------------------------
# B. Initialisation
# ---------------------------------------------------------------------------


def _deps_settings(**overrides) -> SimpleNamespace:
    values = {
        "transcription_provider": "groq",
        "transcription_timeout_seconds": 42.0,
        "groq_api_key": FAKE_GROQ_KEY,
        "groq_api_url": "https://api.groq.com/openai/v1",
        "groq_stt_model": GROQ_MODEL,
        "rodium_api_key": "",
        "rodium_api_url": "https://api.rodiumai.io/v1",
        "rodium_stt_model": GROQ_MODEL,
        "transcription_api_key": "",
        "transcription_api_url": "https://api.openai.com/v1/audio/transcriptions",
        "transcription_model": "openai/gpt-transcribe",
        "stt_api_key": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_groq_provider_is_built_with_dedicated_settings(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: _deps_settings())
    provider = deps.get_transcription_provider()
    assert isinstance(provider, OpenAITranscriptionProvider)
    assert provider.name == "groq"
    assert provider.model == GROQ_MODEL
    assert provider.api_url == GROQ_URL
    assert provider.timeout_seconds == 42.0
    assert provider.api_key == FAKE_GROQ_KEY


def test_groq_without_key_returns_no_provider(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: _deps_settings(groq_api_key=""))
    assert deps.get_transcription_provider() is None


def test_groq_with_empty_model_returns_no_provider(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: _deps_settings(groq_stt_model=""))
    assert deps.get_transcription_provider() is None


def test_groq_with_empty_url_returns_no_provider(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: _deps_settings(groq_api_url=""))
    assert deps.get_transcription_provider() is None


def test_groq_never_uses_another_provider_key(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _deps_settings(
            groq_api_key="",
            rodium_api_key="rd_fake_other_provider",
            transcription_api_key="sk_fake_other_provider",
            stt_api_key="sk_fake_legacy",
        ),
    )
    assert deps.get_transcription_provider() is None


def test_groq_provider_never_leaks_the_key_in_repr_or_logs(monkeypatch, caplog):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    transport, _ = _transport(lambda request: httpx.Response(200, json={"text": "ok"}))
    provider = _provider(transport)
    assert FAKE_GROQ_KEY not in repr(provider)

    caplog.set_level(logging.DEBUG)
    asyncio.run(
        provider.transcribe(
            audio_bytes=b"audio", mime_type="audio/mpeg", filename="audio", language="fr"
        )
    )
    assert FAKE_GROQ_KEY not in caplog.text


# ---------------------------------------------------------------------------
# C. Requête HTTP et réponse
# ---------------------------------------------------------------------------


def test_groq_request_is_post_multipart_with_bearer(monkeypatch, gateway_sink):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    transport, calls = _transport(
        lambda request: httpx.Response(200, json={"text": "Bonjour"})
    )
    provider = _provider(transport)

    result = asyncio.run(
        provider.transcribe(
            audio_bytes=b"fake-mp3-bytes",
            mime_type="audio/mpeg",
            filename="note",
            language="fr",
        )
    )

    assert result.text == "Bonjour"
    assert result.provider == "groq"
    assert result.language == "fr"
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert str(request.url) == GROQ_URL
    assert request.headers["authorization"] == f"Bearer {FAKE_GROQ_KEY}"
    body = request.content
    assert b'name="file"' in body
    assert b'filename="note.mp3"' in body
    assert b'name="model"' in body
    assert GROQ_MODEL.encode() in body
    assert b'name="language"' in body
    assert b"fr" in body
    assert len(gateway_sink.records) == 1
    assert gateway_sink.records[0]["provider"] == "groq"
    assert gateway_sink.records[0]["status"] == "success"


def test_groq_response_language_is_honoured(monkeypatch, gateway_sink):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    transport, _ = _transport(
        lambda request: httpx.Response(200, json={"text": " hello ", "language": "en"})
    )
    result = asyncio.run(
        _provider(transport).transcribe(
            audio_bytes=b"audio", mime_type="audio/mpeg", language="fr"
        )
    )
    assert result.text == "hello"
    assert result.language == "en"


@pytest.mark.parametrize(
    "payload",
    [
        b"not-json",
        json.dumps({"language": "fr"}).encode(),
        json.dumps({"text": 42}).encode(),
        json.dumps(["Bonjour"]).encode(),
    ],
)
def test_invalid_groq_response_is_controlled(monkeypatch, gateway_sink, payload):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    transport, calls = _transport(
        lambda request: httpx.Response(200, content=payload, headers={"content-type": "application/json"})
    )
    with pytest.raises(TranscriptionError, match="Invalid transcription response"):
        asyncio.run(
            _provider(transport).transcribe(
                audio_bytes=b"audio", mime_type="audio/mpeg", language="fr"
            )
        )
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# D. Erreurs HTTP, timeout et connexion
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status_code", [401, 403, 413, 429, 500, 502, 503])
def test_groq_http_errors_are_single_safe_attempts(
    monkeypatch, gateway_sink, status_code
):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    secrets_in_body = "RESPONSE_BODY_MUST_NOT_LEAK"
    transport, calls = _transport(
        lambda request: httpx.Response(
            status_code, json={"error": {"message": secrets_in_body}}
        )
    )

    with pytest.raises(
        TranscriptionError, match=rf"Transcription request failed \({status_code}\)"
    ) as excinfo:
        asyncio.run(
            _provider(transport).transcribe(
                audio_bytes=b"audio", mime_type="audio/mpeg", language="fr"
            )
        )

    assert len(calls) == 1
    assert secrets_in_body not in str(excinfo.value)
    assert FAKE_GROQ_KEY not in str(excinfo.value)
    assert len(gateway_sink.records) == 1
    assert gateway_sink.records[0]["status"] == "failed"
    assert len(gateway_sink.reserved) == 2
    assert gateway_sink.released == []


def test_groq_timeout_keeps_quotas_and_records_unknown(monkeypatch, gateway_sink):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    def _timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    transport, calls = _transport(_timeout)
    with pytest.raises(TranscriptionError, match="timed out"):
        asyncio.run(
            _provider(transport).transcribe(
                audio_bytes=b"audio", mime_type="audio/mpeg", language="fr"
            )
        )

    assert len(calls) == 1
    assert len(gateway_sink.records) == 1
    assert gateway_sink.records[0]["status"] == "unknown_after_call"
    assert len(gateway_sink.reserved) == 2
    assert gateway_sink.released == []


def test_groq_connection_error_releases_quotas_and_records_failure(
    monkeypatch, gateway_sink
):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    def _offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    transport, calls = _transport(_offline)
    with pytest.raises(TranscriptionError, match="unavailable"):
        asyncio.run(
            _provider(transport).transcribe(
                audio_bytes=b"audio", mime_type="audio/mpeg", language="fr"
            )
        )

    assert len(calls) == 1
    assert len(gateway_sink.records) == 1
    assert gateway_sink.records[0]["status"] == "failed"
    assert len(gateway_sink.reserved) == 2
    assert len(gateway_sink.released) == 2


# ---------------------------------------------------------------------------
# E. Facturation et idempotence
# ---------------------------------------------------------------------------


def test_two_distinct_groq_attempts_are_two_usage_records(monkeypatch, gateway_sink):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    transport, calls = _transport(
        lambda request: httpx.Response(200, json={"text": "ok"})
    )
    provider = _provider(transport)
    for _ in range(2):
        asyncio.run(
            provider.transcribe(
                audio_bytes=b"audio", mime_type="audio/mpeg", language="fr"
            )
        )

    assert len(calls) == 2
    assert len(gateway_sink.records) == 2
    assert len(gateway_sink.reserved) == 4


class _CountingTranscriber(AudioTranscriptionProvider):
    name = "groq-test"

    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return TranscriptionResult(text="Bonjour", provider=self.name, language=language)


@pytest.fixture
def voice_turn(monkeypatch):
    settings = SimpleNamespace(
        transcription_allowed_mime_types=(
            "audio/ogg,audio/mpeg,audio/mp4,audio/wav,audio/webm,audio/m4a,audio/x-m4a"
        ),
        transcription_max_bytes=1_000_000,
        transcription_max_duration_seconds=300,
        voice_turn_idempotency_lock_seconds=120,
    )
    monkeypatch.setattr(assistant_voice, "get_settings", lambda: settings)
    state = {"transcriber": _CountingTranscriber()}
    app.dependency_overrides[deps.get_transcription_provider] = (
        lambda: state["transcriber"]
    )
    app.dependency_overrides[deps.get_sale_extraction_provider] = lambda: None
    app.dependency_overrides[deps.get_financial_analysis_provider] = lambda: None

    def use(**kwargs):
        state["transcriber"] = _CountingTranscriber(**kwargs)
        app.dependency_overrides[deps.get_transcription_provider] = (
            lambda: state["transcriber"]
        )
        return state["transcriber"]

    yield use

    for dependency in (
        deps.get_transcription_provider,
        deps.get_sale_extraction_provider,
        deps.get_financial_analysis_provider,
    ):
        app.dependency_overrides.pop(dependency, None)


def _post_turn(http, key: str):
    return http.post(
        "/api/assistant/voice/turn",
        files={"audio": ("tour.webm", b"fake-webm-audio", "audio/webm")},
        headers={"Idempotency-Key": key},
    )


def test_replayed_voice_turn_does_not_call_groq_twice(client, voice_turn):
    transcriber = voice_turn()
    first = _post_turn(client, "groq-replay-0001")
    assert first.status_code == 200, first.text
    second = _post_turn(client, "groq-replay-0001")
    assert second.status_code == 200, second.text
    assert second.headers.get("X-Idempotent-Replay") == "true"
    assert transcriber.calls == 1


def test_transcription_failure_key_is_reusable_and_retries_provider(client, voice_turn):
    # REG-M22 : un 502 STT (avant toute écriture) ne brûle plus la clé 24 h
    # comme un tour complété. Un retry explicite avec la même clé rappelle
    # le fournisseur (ici toujours en panne -> second 502, sans replay).
    transcriber = voice_turn(error=TranscriptionError("provider down"))
    first = _post_turn(client, "groq-failure-replay-01")
    assert first.status_code == 502, first.text
    second = _post_turn(client, "groq-failure-replay-01")
    assert second.status_code == 502, second.text
    assert second.headers.get("X-Idempotent-Replay") is None
    assert transcriber.calls == 2


# ---------------------------------------------------------------------------
# F. Non-régression Rodium / OpenAI
# ---------------------------------------------------------------------------


def test_rodium_branch_is_unchanged(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _deps_settings(
            transcription_provider="rodium",
            rodium_api_key="rd_fake_key",
            rodium_stt_model="google/gemini-3.5-transcribe",
        ),
    )
    provider = deps.get_transcription_provider()
    assert provider is not None
    assert provider.name == "rodium"
    assert provider.model == "google/gemini-3.5-transcribe"
    assert provider.api_url == "https://api.rodiumai.io/v1/audio/transcriptions"
    assert provider.api_key == "rd_fake_key"


def test_openai_branch_is_unchanged(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _deps_settings(
            transcription_provider="openai",
            transcription_api_key="sk_fake_key",
            transcription_model="openai/gpt-transcribe",
        ),
    )
    provider = deps.get_transcription_provider()
    assert provider is not None
    assert provider.name == "openai"
    assert provider.model == "openai/gpt-transcribe"
    assert provider.api_url == "https://api.openai.com/v1/audio/transcriptions"
    assert provider.api_key == "sk_fake_key"


def test_groq_addition_does_not_change_default_provider(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _deps_settings(transcription_provider="none"),
    )
    assert deps.get_transcription_provider() is None


# ---------------------------------------------------------------------------
# G. Santé, statut WhatsApp et sécurité au démarrage
# ---------------------------------------------------------------------------


def _health_settings(**overrides) -> Settings:
    values = {
        "whatsapp_provider": "simulated",
        "transcription_provider": "groq",
        "groq_api_key": FAKE_GROQ_KEY,
        "groq_stt_model": GROQ_MODEL,
        "ai_gateway_allowed_models": f"groq:{GROQ_MODEL}",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _readiness(monkeypatch, raw_client, settings):
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    monkeypatch.setattr(registry, "get_settings", lambda: settings)
    response = raw_client.get("/health/ready")
    assert response.status_code == 200, response.text
    return response.json()


def test_readiness_reports_groq_configured_verified_and_allowed(
    monkeypatch, raw_client
):
    body = _readiness(
        monkeypatch,
        raw_client,
        _health_settings(),
    )
    assert body["transcription_provider"] == "groq"
    assert body["transcription_model"] == GROQ_MODEL
    assert body["transcription_configured"] is True
    assert body["transcription_model_verified"] is True
    assert body["transcription_allowed"] is True
    assert body["checks"]["transcription"] is True


def test_readiness_does_not_confuse_key_presence_with_authorization(
    monkeypatch, raw_client
):
    body = _readiness(
        monkeypatch,
        raw_client,
        _health_settings(ai_gateway_allowed_models=""),
    )
    assert body["transcription_configured"] is True
    assert body["transcription_model_verified"] is True
    assert body["transcription_allowed"] is False


def test_whatsapp_status_reports_groq_authorization(monkeypatch, client):
    settings = _health_settings()
    monkeypatch.setattr(whatsapp_status, "get_settings", lambda: settings)
    monkeypatch.setattr(registry, "get_settings", lambda: settings)

    body = client.get("/api/whatsapp/status").json()
    assert body["transcription_provider"] == "groq"
    assert body["transcription_model"] == GROQ_MODEL
    assert body["transcription_enabled"] is True
    assert body["transcription_allowed"] is True


def test_whatsapp_status_disables_groq_without_allowlist(monkeypatch, client):
    settings = _health_settings(ai_gateway_allowed_models="")
    monkeypatch.setattr(whatsapp_status, "get_settings", lambda: settings)
    monkeypatch.setattr(registry, "get_settings", lambda: settings)

    body = client.get("/api/whatsapp/status").json()
    assert body["transcription_enabled"] is False
    assert body["transcription_allowed"] is False


def test_whatsapp_status_disables_groq_without_key(monkeypatch, client):
    settings = _health_settings(groq_api_key="")
    monkeypatch.setattr(whatsapp_status, "get_settings", lambda: settings)
    monkeypatch.setattr(registry, "get_settings", lambda: settings)

    body = client.get("/api/whatsapp/status").json()
    assert body["transcription_enabled"] is False
    assert body["transcription_allowed"] is True


def test_production_rejects_groq_without_key():
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        validate_runtime_security(
            _production_settings(
                transcription_provider="groq",
                groq_api_key="",
                ai_gateway_allowed_models=f"groq:{GROQ_MODEL}",
            )
        )


def test_production_rejects_groq_without_allowlist():
    with pytest.raises(RuntimeError, match="AI_GATEWAY_ALLOWED_MODELS"):
        validate_runtime_security(
            _production_settings(
                transcription_provider="groq",
                groq_api_key=FAKE_GROQ_KEY,
                ai_gateway_allowed_models="",
            )
        )


def test_production_rejects_groq_with_wrong_allowlist_pair():
    with pytest.raises(RuntimeError, match="AI_GATEWAY_ALLOWED_MODELS"):
        validate_runtime_security(
            _production_settings(
                transcription_provider="groq",
                groq_api_key=FAKE_GROQ_KEY,
                ai_gateway_allowed_models=f"rodium:{GROQ_MODEL}",
            )
        )


def test_production_accepts_groq_without_rodium_key():
    validate_runtime_security(
        _production_settings(
            transcription_provider="groq",
            groq_api_key=FAKE_GROQ_KEY,
            groq_stt_model=GROQ_MODEL,
            ai_gateway_allowed_models=f"groq:{GROQ_MODEL}",
            rodium_api_key="",
        )
    )


def test_groq_request_includes_merchant_vocabulary_prompt(monkeypatch, gateway_sink):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())

    transport, calls = _transport(
        lambda request: httpx.Response(200, json={"text": "Bonjour"})
    )
    provider = _provider(transport)
    asyncio.run(
        provider.transcribe(
            audio_bytes=b"fake-mp3-bytes",
            mime_type="audio/mpeg",
            filename="note",
            language="fr",
        )
    )
    assert len(calls) == 1
    body = calls[0].content
    assert b'name="prompt"' in body
    assert "FCFA".encode() in body
    assert "momo".encode() in body
    assert b'name="temperature"' in body
