from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class TranscriptionError(RuntimeError):
    """Erreur de transcription contrôlée.

    ``fallback_allowed`` permet au fournisseur composite de distinguer une
    panne récupérable (timeout, 429, 5xx, clé refusée) d'un échec qui se
    reproduirait à l'identique chez un autre fournisseur (audio invalide,
    format refusé). Par défaut, une erreur reste éligible au fallback afin de
    préserver le comportement des fournisseurs qui ne renseignent pas ce champ.
    """

    def __init__(
        self,
        message: str,
        *,
        fallback_allowed: bool = True,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.fallback_allowed = fallback_allowed
        self.status_code = status_code


@dataclass
class TranscriptionResult:
    text: str
    provider: str
    language: str | None = None
    confidence: float | None = None


class AudioTranscriptionProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe audio bytes into text. Must not have side effects on business data."""
