"""REG-M25/M26 — taxonomie d'erreurs STT côté adaptateur.

- REG-M25 : la classe canonique ``AIQuotaExceeded`` (ai_usage_service,
  RuntimeError distincte de la classe passerelle) doit être convertie en
  ``TranscriptionError`` non rejouable, pas propagée brute.
- REG-M26 : un timeout gateway est enregistré ``unknown_after_call``
  (possiblement facturé) : aucun fallback vers un second fournisseur.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.services.ai_gateway import gateway as _ai_gateway_module
from app.services.ai_usage_service import AIQuotaExceeded as CanonicalQuotaExceeded
from app.transcription.base import TranscriptionError
from app.transcription.openai_whisper import OpenAITranscriptionProvider
from app.transcription import openai_whisper


def _provider() -> OpenAITranscriptionProvider:
    return OpenAITranscriptionProvider(
        api_key="fake-key",
        api_url="https://example.invalid/audio/transcriptions",
        model="whisper-large-v3",
        name="groq",
    )


def _run(monkeypatch, error: Exception) -> TranscriptionError:
    async def _raise(*args, **kwargs):
        raise error

    monkeypatch.setattr(_ai_gateway_module, "execute_http_call", _raise)
    monkeypatch.setattr(openai_whisper, "_ai_gateway", _ai_gateway_module)
    with pytest.raises(TranscriptionError) as excinfo:
        asyncio.run(
            _provider().transcribe(
                audio_bytes=b"fake-audio", mime_type="audio/ogg", filename="note", language="fr"
            )
        )
    return excinfo.value


def test_canonical_quota_becomes_non_fallback_transcription_error(monkeypatch):
    error = _run(monkeypatch, CanonicalQuotaExceeded("quota exceeded for merchant='x'"))
    assert error.fallback_allowed is False


def test_timeout_is_not_fallback_eligible(monkeypatch):
    error = _run(monkeypatch, httpx.ReadTimeout("timeout"))
    assert error.fallback_allowed is False
