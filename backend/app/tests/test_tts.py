"""Synthèse vocale serveur : provider simulé par transport mocké, aucun réseau."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.services.tts import (
    ElevenLabsSpeechProvider,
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


def _eleven_provider(handler, *, voice_id="voice-ouest") -> ElevenLabsSpeechProvider:
    return ElevenLabsSpeechProvider(
        api_key="test-key",
        base_url="https://api.elevenlabs.io",
        voice_id=voice_id,
        model_id="eleven_multilingual_v2",
        output_format="opus_48000_128",
        voice_settings={"stability": 0.45, "similarity_boost": 0.8, "speed": 0.95},
        transport=httpx.MockTransport(handler),
    )


def test_elevenlabs_posts_to_voice_endpoint_with_opus_output():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["path"] = request.url.path
        seen["format"] = request.url.params.get("output_format")
        seen["key"] = request.headers.get("xi-api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=b"fake-opus")

    audio = asyncio.run(_eleven_provider(handler).synthesize("Bonjour, votre vente est enregistrée."))
    assert audio == b"fake-opus"
    assert seen["path"] == "/v1/text-to-speech/voice-ouest"
    assert seen["format"] == "opus_48000_128"
    assert seen["key"] == "test-key"
    assert seen["body"]["model_id"] == "eleven_multilingual_v2"
    assert seen["body"]["voice_settings"] == {
        "stability": 0.45,
        "similarity_boost": 0.8,
        "speed": 0.95,
    }


def test_elevenlabs_quota_error_is_speech_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"detail": "quota"})

    with pytest.raises(SpeechError):
        asyncio.run(_eleven_provider(handler).synthesize("Bonjour"))


def test_elevenlabs_factory_requires_key_and_voice():
    assert (
        build_speech_provider(
            SimpleNamespace(
                tts_provider="elevenlabs",
                elevenlabs_api_key="k",
                elevenlabs_voice_id="",
                tts_voice="alloy",
            )
        )
        is None
    )
    provider = build_speech_provider(
        SimpleNamespace(
            tts_provider="elevenlabs",
            elevenlabs_api_key="k",
            elevenlabs_base_url="https://api.elevenlabs.io",
            elevenlabs_voice_id="voice-ouest",
            elevenlabs_model_id="eleven_multilingual_v2",
            elevenlabs_output_format="opus_48000_64",
            elevenlabs_stability=0.45,
            elevenlabs_similarity_boost=None,
            elevenlabs_style=None,
            elevenlabs_speed=0.95,
            tts_timeout_seconds=30.0,
        )
    )
    assert provider is not None
    assert provider.voice_id == "voice-ouest"
    assert provider.model_id == "eleven_multilingual_v2"
    assert provider.output_format == "opus_48000_64"
    assert provider.voice_settings == {"stability": 0.45, "speed": 0.95}
