from __future__ import annotations

import logging

import httpx

from app.ai.assistant_language import transcription_language_hint
from app.services.ai_gateway import gateway as _ai_gateway
from app.services.ai_gateway.errors import AIGatewayError
from app.services.ai_usage_service import AIQuotaExceeded as CanonicalQuotaExceeded
from app.transcription.base import AudioTranscriptionProvider, TranscriptionError, TranscriptionResult

logger = logging.getLogger(__name__)


# Vocabulaire commerçant injecté comme indice de transcription (Whisper/Groq) :
# noms de produits et d'argent fréquemment mal transcrits sans contexte.
MERCHANT_VOCABULARY_PROMPT = (
    "BizSense AI, commerçant, vente, sacs de riz, FCFA, francs, momo, Flooz, "
    "TMoney, cash, espèces, transport, crédit, remboursement, stock, fournisseur, Mobile Money."
)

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
            raise TranscriptionError(
                "Transcription API key is not configured",
                fallback_allowed=False,
            )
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
        # Identifiant externe : la passerelle et le registre utilisent la
        # forme ``provider/model`` (ex. ``openai/gpt-transcribe``), mais le
        # fournisseur OpenAI attend le nom nu (``gpt-transcribe``). On ne
        # dépouille le préfixe que pour OpenAI, jamais pour Rodium (dont le
        # catalogue utilise la forme ``provider/model``).
        if self.name == "openai" and self.model.startswith("openai/"):
            external_model = self.model[len("openai/"):]
        else:
            external_model = self.model
        data = {"model": external_model}
        # Contrat unique fr/en pour tous les fournisseurs : mina/ewe (et toute
        # locale inconnue) retombent sur fr, jamais un code non listé envoyé.
        effective_language = transcription_language_hint(language) if language else None
        if effective_language:
            data["language"] = effective_language
            logger.debug(
                "transcription effective language provider=%s language=%s",
                self.name,
                effective_language,
            )
        if self.name in {"groq", "openai"}:
            # Indice de vocabulaire + déterminisme : le prompt Whisper est
            # documenté chez ces fournisseurs. Rodium (Gemini) ne le reçoit pas.
            data["prompt"] = MERCHANT_VOCABULARY_PROMPT
            data["temperature"] = "0"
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
            # REG-M26 : la passerelle enregistre un timeout en
            # `unknown_after_call` (requête possiblement traitée/facturée
            # chez le fournisseur). Rejouer chez un secours = double
            # facturation possible : jamais de fallback sur timeout.
            raise TranscriptionError(
                "Transcription service timed out",
                fallback_allowed=False,
            ) from e
        except httpx.HTTPError as e:
            raise TranscriptionError(
                "Transcription service unavailable",
                fallback_allowed=True,
            ) from e
        except CanonicalQuotaExceeded as e:
            # REG-M25 : la classe canonique (ai_usage_service) est distincte
            # de la classe passerelle ; sans cette capture elle remontait
            # brute et contournait la taxonomie (fallback/counting).
            raise TranscriptionError(
                "Transcription service not authorized",
                fallback_allowed=False,
            ) from e
        except AIGatewayError as e:
            # C1 : modèle non autorisé ou quota atteint -> aucun appel réseau.
            # Un quota épuisé ne doit pas être rejoué chez un autre fournisseur.
            raise TranscriptionError(
                "Transcription service not authorized",
                fallback_allowed=getattr(e, "code", "") != "quota_exceeded",
            ) from e

        if resp.status_code >= 400:
            # Do not include response body (may contain sensitive details).
            # Les erreurs liées au fichier (400/413/415/422) sont définitives :
            # les rejouer chez un autre fournisseur donnerait le même résultat.
            fallback_allowed = resp.status_code in {401, 403, 404, 408, 425, 429} or (
                resp.status_code >= 500
            )
            raise TranscriptionError(
                f"Transcription request failed ({resp.status_code})",
                fallback_allowed=fallback_allowed,
                status_code=resp.status_code,
            )

        try:
            payload = resp.json()
        except ValueError as e:
            raise TranscriptionError(
                "Invalid transcription response",
                fallback_allowed=True,
            ) from e
        if not isinstance(payload, dict):
            raise TranscriptionError(
                "Invalid transcription response",
                fallback_allowed=True,
            )

        raw_text = payload.get("text")
        if not isinstance(raw_text, str):
            raise TranscriptionError(
                "Invalid transcription response",
                fallback_allowed=True,
            )
        raw_language = payload.get("language")
        return TranscriptionResult(
            text=raw_text.strip(),
            provider=self.name,
            language=raw_language if isinstance(raw_language, str) else effective_language,
        )
