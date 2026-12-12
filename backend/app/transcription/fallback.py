from __future__ import annotations

import logging

from app.transcription.base import (
    AudioTranscriptionProvider,
    TranscriptionError,
    TranscriptionResult,
)

logger = logging.getLogger(__name__)


class FallbackTranscriptionProvider(AudioTranscriptionProvider):
    """Essaie les fournisseurs dans l'ordre, au plus un secours.

    Le fallback est volontairement simple et borné :

    - chaque fournisseur n'est appelé qu'une seule fois ;
    - un fallback n'a lieu qu'après une ``TranscriptionError`` explicitement
      marquée comme récupérable ;
    - une erreur d'audio invalide (400/413/415/422) n'est jamais rejouée ;
    - aucune exception inattendue n'est masquée par un second appel.

    Les octets audio ne sont ni journalisés ni modifiés entre deux tentatives.
    """

    name = "fallback"

    def __init__(self, providers: list[AudioTranscriptionProvider]) -> None:
        if len(providers) < 2:
            raise ValueError("FallbackTranscriptionProvider requires at least two providers")
        self.providers = tuple(providers)

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        last_error: TranscriptionError | None = None
        empty_fallback_used = False
        for index, provider in enumerate(self.providers):
            try:
                result = await provider.transcribe(
                    audio_bytes=audio_bytes,
                    mime_type=mime_type,
                    filename=filename,
                    language=language,
                )
                if result.text and result.text.strip():
                    return result
                # REG-M29 : un transcript vide du primaire est un succès
                # creux, pas un résultat exploitable. Un seul secours est
                # tenté pour vide (même en config à 3 fournisseurs : ne pas
                # multiplier les appels payés sur audio silencieux) ; un
                # second vide est renvoyé tel quel (le pipeline répondra
                # alors « transcription échouée », sans aucune écriture).
                has_next = index + 1 < len(self.providers)
                if not has_next or empty_fallback_used:
                    return result
                empty_fallback_used = True
                logger.warning(
                    "transcription.fallback provider=%s next=%s reason=empty_transcript",
                    provider.name,
                    self.providers[index + 1].name,
                )
                continue
            except TranscriptionError as exc:
                last_error = exc
                has_next = index + 1 < len(self.providers)
                if not has_next or not getattr(exc, "fallback_allowed", True):
                    raise
                logger.warning(
                    "transcription.fallback provider=%s next=%s reason=%s",
                    provider.name,
                    self.providers[index + 1].name,
                    type(exc).__name__,
                )

        # La boucle est toujours soit return, soit raise : ce garde-fou rend
        # l'invariant explicite pour les analyseurs statiques.
        if last_error is not None:
            raise last_error
        raise TranscriptionError("Transcription service unavailable")
