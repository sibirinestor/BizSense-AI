"""Synthèse vocale serveur : provider simulé par transport mocké, aucun réseau."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services.tts import (
    OpenAISpeechProvider,
    SpeechError,
    _speech_ready_text,
    build_speech_provider,
    synthesize_reply_audio,
)


def _provider(handler, *, model="gpt-4o-mini-tts") -> OpenAISpeechProvider:
    return OpenAISpeechProvider(
        api_key="test-key",
        base_url="https://api.example.test/v1",
        model=model,
        voice="alloy",
        instructions="Parle avec un accent ouest-africain naturel.",
        transport=httpx.MockTransport(handler),
    )


def test_synthesize_posts_opus_with_instructions_for_4o_model():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, content=b"fake-opus-bytes")

    audio = asyncio.run(_provider(handler).synthesize("Bonjour Kossi"))
    assert audio == b"fake-opus-bytes"
    assert seen["url"].endswith("/audio/speech")
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["model"] == "gpt-4o-mini-tts"
    assert seen["body"]["response_format"] == "opus"
    assert "ouest-africain" in seen["body"]["instructions"]


def test_synthesize_omits_instructions_for_non_4o_model():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=b"opus")

    asyncio.run(_provider(handler, model="tts-1").synthesize("Bonjour"))
    assert "instructions" not in seen["body"]


def test_synthesize_http_error_raises_speech_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(SpeechError):
        asyncio.run(_provider(handler).synthesize("Bonjour"))


def test_build_provider_disabled_without_config_or_key():
    assert build_speech_provider(SimpleNamespace(tts_provider="none")) is None
    assert (
        build_speech_provider(
            SimpleNamespace(tts_provider="openai", tts_api_key="", transcription_api_key="")
        )
        is None
    )
    provider = build_speech_provider(
        SimpleNamespace(
            tts_provider="openai",
            tts_api_key="k",
            tts_base_url="https://api.openai.com/v1",
            tts_model="gpt-4o-mini-tts",
            tts_voice="alloy",
            tts_instructions="accent",
            tts_timeout_seconds=30.0,
        )
    )
    assert provider is not None
    assert provider.voice == "alloy"


def test_speech_ready_text_bounds_at_sentence_end():
    text = "Première phrase assez longue ici. " + "x" * 200 + ". Dernière."
    ready = _speech_ready_text(text, max_chars=60)
    assert len(ready) <= 60
    assert ready.endswith(".")


def test_synthesize_reply_audio_swallows_speech_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="down")

    result = asyncio.run(synthesize_reply_audio(_provider(handler), "Bonjour"))
    assert result is None
