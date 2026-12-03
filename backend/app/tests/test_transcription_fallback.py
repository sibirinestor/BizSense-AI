"""Fallback STT opt-in : un seul secours, sur erreurs récupérables uniquement."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.api import deps
from app.api.routes import health
from app.core.config import Settings
from app.main import validate_runtime_security
from app.services.ai_gateway import gateway, registry
from app.transcription.base import (
    AudioTranscriptionProvider,
    TranscriptionError,
    TranscriptionResult,
)
from app.transcription.fallback import FallbackTranscriptionProvider
from app.transcription.openai_whisper import OpenAITranscriptionProvider


class _FakeProvider(AudioTranscriptionProvider):
    def __init__(self, name: str, *, error: Exception | None = None) -> None:
        self.name = name
        self.error = error
        self.calls: list[dict] = []

    async def transcribe(self, *, audio_bytes, mime_type, filename=None, language=None):
        self.calls.append(
            {
                "size": len(audio_bytes),
                "mime_type": mime_type,
                "filename": filename,
                "language": language,
            }
        )
        if self.error is not None:
            raise self.error
        return TranscriptionResult(text=f"texte-{self.name}", provider=self.name)


def _settings(**overrides) -> SimpleNamespace:
    values = {
        "transcription_provider": "rodium",
        "transcription_timeout_seconds": 60.0,
        "transcription_fallback_providers": "",
        "rodium_api_key": "rd_fake_key",
        "rodium_api_url": "https://api.rodiumai.io/v1",
        "rodium_stt_model": "google/gemini-3.5-transcribe",
        "transcription_api_key": "",
        "transcription_api_url": "https://api.openai.com/v1/audio/transcriptions",
        "transcription_model": "openai/gpt-transcribe",
        "stt_api_key": "",
        "groq_api_key": "gsk_fake_key",
        "groq_api_url": "https://api.groq.com/openai/v1",
        "groq_stt_model": "whisper-large-v3",
        "ai_gateway_allowed_models": "rodium:google/gemini-3.5-transcribe,groq:whisper-large-v3",
        "ai_gateway_max_input_chars": 0,
        "ai_quota_timezone": "UTC",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _run(provider: AudioTranscriptionProvider) -> TranscriptionResult:
    return asyncio.run(
        provider.transcribe(
            audio_bytes=b"fake-audio",
            mime_type="audio/ogg",
            filename="note",
            language="fr",
        )
    )


# ---------------------------------------------------------------------------
# Construction de la chaîne
# ---------------------------------------------------------------------------


def test_no_fallback_returns_primary_provider(monkeypatch):
    monkeypatch.setattr(deps, "get_settings", lambda: _settings())
    provider = deps.get_transcription_provider()
    assert isinstance(provider, OpenAITranscriptionProvider)
    assert provider.name == "rodium"


def test_fallback_chain_is_built_in_declared_order(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _settings(
            transcription_fallback_providers="groq,openai",
            transcription_api_key="sk_fake_openai",
        ),
    )
    provider = deps.get_transcription_provider()
    assert isinstance(provider, FallbackTranscriptionProvider)
    assert [item.name for item in provider.providers] == ["rodium", "groq", "openai"]


def test_fallback_skips_primary_duplicate_unknown_and_simulated(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _settings(
            transcription_provider="groq",
            transcription_fallback_providers="groq,grok,simulated,RODIUM",
        ),
    )
    provider = deps.get_transcription_provider()
    assert isinstance(provider, FallbackTranscriptionProvider)
    assert [item.name for item in provider.providers] == ["groq", "rodium"]


def test_fallback_without_key_is_not_built(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _settings(
            transcription_provider="rodium",
            transcription_fallback_providers="groq",
            groq_api_key="",
        ),
    )
    provider = deps.get_transcription_provider()
    assert isinstance(provider, OpenAITranscriptionProvider)
    assert provider.name == "rodium"


def test_simulated_primary_never_gets_a_fallback(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: _settings(
            transcription_provider="simulated",
            transcription_fallback_providers="groq",
        ),
    )
    provider = deps.get_transcription_provider()
    assert provider is not None
    assert provider.name == "simulated"


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------


def test_primary_success_never_calls_fallback():
    primary = _FakeProvider("rodium")
    fallback = _FakeProvider("groq")
    result = _run(FallbackTranscriptionProvider([primary, fallback]))
    assert result.text == "texte-rodium"
    assert result.provider == "rodium"
    assert len(primary.calls) == 1
    assert fallback.calls == []


def test_retryable_error_calls_fallback_once():
    primary = _FakeProvider("rodium", error=TranscriptionError("timeout"))
    fallback = _FakeProvider("groq")
    result = _run(FallbackTranscriptionProvider([primary, fallback]))
    assert result.text == "texte-groq"
    assert result.provider == "groq"
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1
    assert fallback.calls[0]["size"] == len(b"fake-audio")
    assert fallback.calls[0]["mime_type"] == "audio/ogg"


def test_non_retryable_error_is_not_replayed():
    error = TranscriptionError("invalid audio", fallback_allowed=False, status_code=400)
    primary = _FakeProvider("rodium", error=error)
    fallback = _FakeProvider("groq")
    with pytest.raises(TranscriptionError, match="invalid audio"):
        _run(FallbackTranscriptionProvider([primary, fallback]))
    assert fallback.calls == []


def test_both_providers_failing_raises_the_last_error():
    primary = _FakeProvider("rodium", error=TranscriptionError("primary down"))
    fallback = _FakeProvider("groq", error=TranscriptionError("fallback down"))
    with pytest.raises(TranscriptionError, match="fallback down"):
        _run(FallbackTranscriptionProvider([primary, fallback]))
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1


def test_unexpected_exception_is_not_masked_by_fallback():
    primary = _FakeProvider("rodium", error=ValueError("bug"))
    fallback = _FakeProvider("groq")
    with pytest.raises(ValueError, match="bug"):
        _run(FallbackTranscriptionProvider([primary, fallback]))
    assert fallback.calls == []


def test_fallback_provider_requires_at_least_two_providers():
    with pytest.raises(ValueError):
        FallbackTranscriptionProvider([_FakeProvider("rodium")])


def _http_provider(status_code: int) -> OpenAITranscriptionProvider:
    return OpenAITranscriptionProvider(
        api_key="gsk_fake_key",
        api_url="https://api.groq.com/openai/v1/audio/transcriptions",
        model="whisper-large-v3",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status_code, json={"error": "fake"})
        ),
        name="groq",
    )


def test_http_400_is_not_eligible_for_fallback(monkeypatch):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    with pytest.raises(TranscriptionError) as excinfo:
        _run(_http_provider(400))
    assert excinfo.value.fallback_allowed is False
    assert excinfo.value.status_code == 400


def test_http_429_is_eligible_for_fallback(monkeypatch):
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    with pytest.raises(TranscriptionError) as excinfo:
        _run(_http_provider(429))
    assert excinfo.value.fallback_allowed is True
    assert excinfo.value.status_code == 429


# ---------------------------------------------------------------------------
# Readiness
# ---------------------------------------------------------------------------


def _health_settings(**overrides) -> Settings:
    values = {
        "whatsapp_provider": "simulated",
        "transcription_provider": "groq",
        "groq_api_key": "gsk_fake_key",
        "groq_stt_model": "whisper-large-v3",
        "rodium_api_key": "rd_fake_key",
        "rodium_stt_model": "google/gemini-3.5-transcribe",
        "transcription_fallback_providers": "rodium",
        "ai_gateway_allowed_models": (
            "groq:whisper-large-v3,rodium:google/gemini-3.5-transcribe"
        ),
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_readiness_exposes_a_ready_fallback(monkeypatch, raw_client):
    settings = _health_settings()
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    response = raw_client.get("/health/ready")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transcription_fallback_providers"] == ["rodium"]
    assert body["transcription_fallback_configured"] is True
    assert body["transcription_fallback_ready"] is True
    assert body["checks"]["transcription_fallback"] is True


def test_readiness_reports_a_fallback_missing_its_key(monkeypatch, raw_client):
    settings = _health_settings(rodium_api_key="")
    monkeypatch.setattr(health, "get_settings", lambda: settings)
    response = raw_client.get("/health/ready")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transcription_fallback_providers"] == ["rodium"]
    assert body["transcription_fallback_configured"] is True
    assert body["transcription_fallback_ready"] is False
    assert body["checks"]["transcription_fallback"] is False


# ---------------------------------------------------------------------------
# Démarrage en production
# ---------------------------------------------------------------------------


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
        "transcription_provider": "rodium",
        "rodium_api_key": "rd_fake_key",
        "rodium_stt_model": "google/gemini-3.5-transcribe",
        "groq_api_key": "gsk_fake_key",
        "groq_stt_model": "whisper-large-v3",
        "transcription_fallback_providers": "groq",
        "ai_gateway_allowed_models": (
            "rodium:google/gemini-3.5-transcribe,groq:whisper-large-v3"
        ),
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_production_accepts_a_fully_configured_fallback():
    validate_runtime_security(_production_settings())


def test_production_rejects_fallback_without_key():
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        validate_runtime_security(_production_settings(groq_api_key=""))


def test_production_rejects_fallback_without_allowlist_pair():
    with pytest.raises(RuntimeError, match="AI_GATEWAY_ALLOWED_MODELS"):
        validate_runtime_security(
            _production_settings(
                ai_gateway_allowed_models="rodium:google/gemini-3.5-transcribe"
            )
        )
