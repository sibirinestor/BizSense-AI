"""REG-M29 : un transcript vide du primaire tente un seul secours."""

from __future__ import annotations

import asyncio

from app.transcription.base import AudioTranscriptionProvider, TranscriptionResult
from app.transcription.fallback import FallbackTranscriptionProvider


class _Fake(AudioTranscriptionProvider):
    def __init__(self, name, text):
        self.name = name
        self.text = text
        self.calls = 0

    async def transcribe(self, *, audio_bytes, mime_type, filename=None, language=None):
        self.calls += 1
        return TranscriptionResult(text=self.text, provider=self.name)


def _run(primary, secondary):
    provider = FallbackTranscriptionProvider([primary, secondary])
    return asyncio.run(
        provider.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", filename="n", language="fr")
    )


def test_empty_primary_falls_back_once():
    primary = _Fake("primaire", "   ")
    secondary = _Fake("secours", "trois sacs à 8500")
    result = _run(primary, secondary)
    assert result.text == "trois sacs à 8500"
    assert result.provider == "secours"
    assert primary.calls == 1 and secondary.calls == 1


def test_all_empty_returns_empty_without_extra_calls():
    primary = _Fake("primaire", "")
    secondary = _Fake("secours", "")
    result = _run(primary, secondary)
    assert result.text == ""
    assert primary.calls == 1 and secondary.calls == 1


def test_empty_fallback_only_once_with_three_providers():
    primary = _Fake("primaire", "")
    secondary = _Fake("secours", "")
    tertiary = _Fake("troisieme", "jamais appelé pour vide")
    provider = FallbackTranscriptionProvider([primary, secondary, tertiary])
    result = asyncio.run(
        provider.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", filename="n", language="fr")
    )
    assert result.text == ""
    assert primary.calls == 1 and secondary.calls == 1
    assert tertiary.calls == 0


def test_non_empty_primary_never_calls_secondary():
    primary = _Fake("primaire", "bonjour")
    secondary = _Fake("secours", "autre chose")
    result = _run(primary, secondary)
    assert result.text == "bonjour"
    assert secondary.calls == 0
