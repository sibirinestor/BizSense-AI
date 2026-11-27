from __future__ import annotations

from app.transcription.base import AudioTranscriptionProvider, TranscriptionError, TranscriptionResult


class SimulatedTranscriptionProvider(AudioTranscriptionProvider):
    name = "simulated"

    def __init__(
        self,
        *,
        text: str | None = None,
        responses: dict[str, str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.text = text
        self.responses = responses or {}
        self.error = error
        self.calls: list[dict] = []

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        self.calls.append(
            {
                "size": len(audio_bytes),
                "mime_type": mime_type,
                "filename": filename,
                "language": language,
            }
        )
        if self.error is not None:
            if isinstance(self.error, Exception):
                raise self.error
            raise TranscriptionError(str(self.error))

        # Allow mapping by filename (often used as media_id in tests)
        if filename and filename in self.responses:
            text = self.responses[filename]
        elif self.text is not None:
            text = self.text
        else:
            # Deterministic fallback for simple simulations
            text = ""

        return TranscriptionResult(text=text, provider=self.name, language=language or "fr")
