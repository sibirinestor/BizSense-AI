from __future__ import annotations

import httpx

from app.services.ai_gateway import gateway as _ai_gateway
from app.services.ai_gateway.errors import AIGatewayError
from app.transcription.base import AudioTranscriptionProvider, TranscriptionError, TranscriptionResult


_MIME_TO_EXT = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/wav": "wav",
    "audio/webm": "webm",
}


def _normalized_mime(mime_type: str | None) -> str:
    return (mime_type or "").split(";", 1)[0].strip().lower()


def _upload_filename(filename: str | None, ext: str) -> str:
    """Ajoute une extension quand Meta fournit seulement un identifiant média."""
    if not filename:
        return f"audio.{ext}"
    base = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not base:
        return f"audio.{ext}"
    if "." in base:
        return base
    return f"{base}.{ext}"


class OpenAITranscriptionProvider(AudioTranscriptionProvider):
    name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        api_url: str,
        model: str,
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        name: str = "openai",
    ) -> None:
        self.name = name
        if not api_key:
            raise TranscriptionError("Transcription API key is not configured")
        self.api_key = api_key
        self.api_url = api_url
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        normalized_mime = _normalized_mime(mime_type)
        ext = _MIME_TO_EXT.get(normalized_mime, "ogg")
        fname = _upload_filename(filename, ext)
        data = {"model": self.model}
        if language:
            data["language"] = language
        files = {"file": (fname, audio_bytes, normalized_mime or "application/octet-stream")}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            resp = await _ai_gateway.execute_http_call(
                method="POST",
                url=self.api_url,
                headers=headers,
                data=data,
                files=files,
                timeout_seconds=self.timeout_seconds,
                transport=self._transport,
                provider=self.name,
                model=self.model,
                feature="transcribe_audio",
                call_type="stt",
            )
        except httpx.TimeoutException as e:
            raise TranscriptionError("Transcription service timed out") from e
        except httpx.HTTPError as e:
            raise TranscriptionError("Transcription service unavailable") from e
        except AIGatewayError as e:
            # C1 : modèle non autorisé ou quota atteint -> aucun appel réseau.
            raise TranscriptionError("Transcription service not authorized") from e

        if resp.status_code >= 400:
            # Do not include response body (may contain sensitive details)
            raise TranscriptionError(f"Transcription request failed ({resp.status_code})")

        try:
            payload = resp.json()
        except ValueError as e:
            raise TranscriptionError("Invalid transcription response") from e
        if not isinstance(payload, dict):
            raise TranscriptionError("Invalid transcription response")

        raw_text = payload.get("text")
        if not isinstance(raw_text, str):
            raise TranscriptionError("Invalid transcription response")
        raw_language = payload.get("language")
        return TranscriptionResult(
            text=raw_text.strip(),
            provider=self.name,
            language=raw_language if isinstance(raw_language, str) else language,
        )
