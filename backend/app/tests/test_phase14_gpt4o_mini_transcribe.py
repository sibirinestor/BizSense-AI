from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.services.ai_gateway import gateway, registry
from app.services.ai_gateway.contracts import (
    CALL_TYPE_STT,
    FEATURE_TRANSCRIBE_AUDIO,
)
from app.services.ai_gateway.errors import AIRequestRejected
from app.transcription.base import TranscriptionError
from app.transcription.openai_whisper import OpenAITranscriptionProvider


def _settings(allowlist: str) -> SimpleNamespace:
    return SimpleNamespace(
        ai_gateway_allowed_models=allowlist,
        ai_gateway_max_input_chars=0,
        rodium_timeout_seconds=90.0,
        rodium_fast_timeout_seconds=25.0,
        transcription_timeout_seconds=60.0,
    )


def _transport(handler):
    calls: list[httpx.Request] = []

    def _wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    return httpx.MockTransport(_wrapped), calls


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------


def test_gpt4o_mini_transcribe_is_verified_with_stt_metadata():
    assert registry.model_is_verified("openai/gpt-4o-mini-transcribe") is True
    info = registry._VERIFIED_MODELS["openai/gpt-4o-mini-transcribe"]
    assert info["publisher"] == "OpenAI"
    assert info["call_type"] == CALL_TYPE_STT
    assert info["features"] == frozenset({FEATURE_TRANSCRIBE_AUDIO})
    assert info["status"] == "available"
    assert info["tier"] == "standard"


def test_unknown_model_remains_unverified():
    assert registry.model_is_verified("openai/gpt-4o-mini-unknown") is False
    assert registry.model_is_verified("openai/gpt-4o-mini-transcribe-typo") is False


# ---------------------------------------------------------------------------
# Autorisation
# ---------------------------------------------------------------------------


def test_allowed_only_for_rodium_provider(monkeypatch):
    monkeypatch.setattr(
        registry, "get_settings", lambda: _settings("rodium:openai/gpt-4o-mini-transcribe")
    )
    assert registry.model_is_allowed("rodium", "openai/gpt-4o-mini-transcribe") is True
    assert registry.model_is_allowed("openai", "openai/gpt-4o-mini-transcribe") is False
    assert registry.model_is_allowed("mistral", "openai/gpt-4o-mini-transcribe") is False
    assert registry.model_is_allowed("rodium ", "openai/gpt-4o-mini-transcribe") is True


def test_empty_allowlist_still_blocks(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(""))
    assert registry.model_is_allowed("rodium", "openai/gpt-4o-mini-transcribe") is False


def test_unknown_model_blocked_even_if_allowlisted(monkeypatch):
    monkeypatch.setattr(
        registry, "get_settings", lambda: _settings("rodium:openai/gpt-4o-mini-unknown")
    )
    assert registry.model_is_verified("openai/gpt-4o-mini-unknown") is False
    assert registry.model_is_allowed("rodium", "openai/gpt-4o-mini-unknown") is False


# ---------------------------------------------------------------------------
# Passerelle
# ---------------------------------------------------------------------------


def test_gateway_refuses_non_authorized_provider_before_network(monkeypatch):
    allowlist = "rodium:openai/gpt-4o-mini-transcribe"
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings(allowlist))
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(allowlist))

    transport, calls = _transport(lambda request: httpx.Response(200, json={"text": "ok"}))

    def _reserve_fail(*args, **kwargs):
        raise AssertionError("quota reserved for a rejected model")

    def _record_fail(*args, **kwargs):
        raise AssertionError("usage recorded for a rejected model")

    monkeypatch.setattr(gateway, "reserve_quota", _reserve_fail)
    monkeypatch.setattr(gateway, "record_usage", _record_fail)

    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                method="POST",
                url="https://provider.test/v1/audio/transcriptions",
                headers={"Authorization": "Bearer secret"},
                data={"model": "openai/gpt-4o-mini-transcribe", "language": "fr"},
                files={"file": ("audio.ogg", b"audio", "audio/ogg")},
                timeout_seconds=5.0,
                provider="openai",
                model="openai/gpt-4o-mini-transcribe",
                feature="transcribe_audio",
                call_type="stt",
            )
        )

    assert calls == []


def test_gateway_refuses_unknown_model_even_if_allowlisted(monkeypatch):
    allowlist = "rodium:openai/gpt-4o-mini-unknown"
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings(allowlist))
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(allowlist))

    transport, calls = _transport(lambda request: httpx.Response(200, json={"text": "ok"}))
    monkeypatch.setattr(gateway, "reserve_quota", lambda *a, **k: None)
    monkeypatch.setattr(gateway, "record_usage", lambda *a, **k: None)

    with pytest.raises(AIRequestRejected):
        asyncio.run(
            gateway.execute_http_call(
                transport=transport,
                method="POST",
                url="https://provider.test/v1/audio/transcriptions",
                headers={"Authorization": "Bearer secret"},
                data={"model": "openai/gpt-4o-mini-unknown", "language": "fr"},
                files={"file": ("audio.ogg", b"audio", "audio/ogg")},
                timeout_seconds=5.0,
                provider="rodium",
                model="openai/gpt-4o-mini-unknown",
                feature="transcribe_audio",
                call_type="stt",
            )
        )

    assert calls == []


# ---------------------------------------------------------------------------
# Adaptateur STT
# ---------------------------------------------------------------------------


def test_rodium_adapter_transmits_full_model_without_prefix_stripping(monkeypatch):
    allowlist = "rodium:openai/gpt-4o-mini-transcribe"
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings(allowlist))
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(allowlist))

    transport, calls = _transport(lambda request: httpx.Response(200, json={"text": "bonjour"}))

    seen: list[dict] = []
    real_execute = gateway.execute_http_call

    async def _spy(**kwargs):
        seen.append(kwargs)
        return await real_execute(**kwargs)

    monkeypatch.setattr(gateway, "execute_http_call", _spy)

    provider = OpenAITranscriptionProvider(
        api_key="k",
        api_url="https://provider.test/v1/audio/transcriptions",
        model="openai/gpt-4o-mini-transcribe",
        timeout_seconds=4.0,
        transport=transport,
        name="rodium",
    )

    result = asyncio.run(
        provider.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", language="fr")
    )

    assert result.text == "bonjour"
    assert len(seen) == 1
    assert seen[0]["provider"] == "rodium"
    assert seen[0]["model"] == "openai/gpt-4o-mini-transcribe"
    assert seen[0]["data"]["model"] == "openai/gpt-4o-mini-transcribe"
    assert len(calls) == 1
    assert b"openai/gpt-4o-mini-transcribe" in calls[0].content


def test_openai_adapter_still_strips_prefix_for_openai_provider(monkeypatch):
    allowlist = "openai:openai/gpt-transcribe"
    monkeypatch.setattr(gateway, "get_settings", lambda: _settings(allowlist))
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(allowlist))

    transport, calls = _transport(lambda request: httpx.Response(200, json={"text": "ok"}))

    seen: list[dict] = []
    real_execute = gateway.execute_http_call

    async def _spy(**kwargs):
        seen.append(kwargs)
        return await real_execute(**kwargs)

    monkeypatch.setattr(gateway, "execute_http_call", _spy)

    provider = OpenAITranscriptionProvider(
        api_key="k",
        api_url="https://provider.test/v1/audio/transcriptions",
        model="openai/gpt-transcribe",
        timeout_seconds=4.0,
        transport=transport,
        name="openai",
    )

    asyncio.run(provider.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", language="fr"))

    assert seen[0]["data"]["model"] == "gpt-transcribe"
    assert b'name="model"' in calls[0].content


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


def test_resolve_model_transcribe_audio_includes_new_model_without_regression(monkeypatch):
    # Ordre allowlist : gemini d'abord -> la resolution doit rester gemini
    # (pas de changement inattendu pour la configuration courante).
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(
            "rodium:google/gemini-3.5-transcribe,rodium:openai/gpt-4o-mini-transcribe"
        ),
    )
    assert registry.resolve_model("transcribe_audio") == (
        "rodium",
        "google/gemini-3.5-transcribe",
    )

    # Si l'allowlist place le nouveau modele en premier, la resolution le
    # choisit (comportement existant de tri par tier puis ordre d'allowlist).
    monkeypatch.setattr(
        registry,
        "get_settings",
        lambda: _settings(
            "rodium:openai/gpt-4o-mini-transcribe,rodium:google/gemini-3.5-transcribe"
        ),
    )
    assert registry.resolve_model("transcribe_audio") == (
        "rodium",
        "openai/gpt-4o-mini-transcribe",
    )
