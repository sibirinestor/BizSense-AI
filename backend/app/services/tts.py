"""Synthèse vocale des réponses du bot (TTS serveur, optionnel).

Désactivée par défaut (`tts_provider=none`) : aucun audio n'est généré et
les réponses restent purement textuelles. Quand un fournisseur compatible
OpenAI `/audio/speech` est configuré, un modèle instructable reçoit les
instructions d'accent (`tts_instructions`, défaut : français ouest-africain
naturel). Tout échec (réseau, quota, format) est silencieux pour
l'utilisateur : la réponse texte déjà envoyée reste la vérité.
"""

from __future__ import annotations

import re
from typing import Protocol
from urllib.parse import quote

import httpx


class SpeechError(RuntimeError):
    """Échec de synthèse vocale (aucun contenu journalisé)."""


class SpeechProvider(Protocol):
    async def synthesize(self, text: str) -> bytes:
        """Retourne les octets audio prêts à téléverser comme note vocale."""
        ...


class OpenAISpeechProvider:
    """POST /audio/speech compatible OpenAI/Rodium, sortie opus (notes vocales)."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        voice: str = "alloy",
        instructions: str = "",
        output_format: str = "opus",
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = (base_url or "").rstrip("/")
        self.model = model
        self.voice = voice
        self.instructions = instructions
        self.output_format = (output_format or "opus").strip().lower()
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    async def synthesize(self, text: str) -> bytes:
        payload: dict[str, object] = {
            "model": self.model,
            "input": text,
            "voice": self.voice,
            "response_format": self.output_format,
        }
        # Les instructions de style n'existent que sur les modèles 4o TTS.
        if self.instructions and "gpt-4o" in self.model:
            payload["instructions"] = self.instructions
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self._transport
            ) as client:
                response = await client.post(
                    f"{self.base_url}/audio/speech", json=payload, headers=headers
                )
        except httpx.HTTPError as exc:
            raise SpeechError("speech service unavailable") from exc
        if response.status_code >= 400:
            raise SpeechError(f"speech service failed ({response.status_code})")
        if not response.content:
            raise SpeechError("speech service returned empty audio")
        return response.content


class ElevenLabsSpeechProvider:
    """POST /v1/text-to-speech/{voice_id} (ElevenLabs), sortie opus par défaut.

    La voix est désignée par ID : aucune voix de bibliothèque n'est présumée
    disponible sur un palier donné — l'opérateur choisit et auditionne la
    voix françaises/accent visé dans son compte ElevenLabs.
    """

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        output_format: str = "opus_48000_128",
        voice_settings: dict[str, float] | None = None,
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = (base_url or "https://api.elevenlabs.io").rstrip("/")
        self.voice_id = (voice_id or "").strip()
        self.model_id = (model_id or "eleven_multilingual_v2").strip()
        self.output_format = (output_format or "opus_48000_128").strip().lower()
        self.voice_settings = dict(voice_settings or {})
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    async def synthesize(self, text: str) -> bytes:
        if not self.voice_id:
            raise SpeechError("elevenlabs voice is not configured")
        payload: dict[str, object] = {"text": text, "model_id": self.model_id}
        if self.voice_settings:
            payload["voice_settings"] = self.voice_settings
        headers = {
            "xi-api-key": self.api_key,
            "Content-Type": "application/json",
            "Accept": "audio/*",
        }
        url = f"{self.base_url}/v1/text-to-speech/{quote(self.voice_id, safe='')}"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self._transport
            ) as client:
                response = await client.post(
                    url,
                    params={"output_format": self.output_format},
                    json=payload,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            raise SpeechError("speech service unavailable") from exc
        if response.status_code >= 400:
            raise SpeechError(f"speech service failed ({response.status_code})")
        if not response.content:
            raise SpeechError("speech service returned empty audio")
        return response.content


def build_speech_provider(settings) -> SpeechProvider | None:
    """Construit le provider TTS configuré, ou None si désactivé/non configuré."""
    provider_name = (getattr(settings, "tts_provider", "none") or "").strip().lower()
    if provider_name == "elevenlabs":
        api_key = (
            (getattr(settings, "elevenlabs_api_key", "") or "").strip()
            or (getattr(settings, "tts_api_key", "") or "").strip()
        )
        configured_voice = (getattr(settings, "elevenlabs_voice_id", "") or "").strip()
        fallback_voice = (getattr(settings, "tts_voice", "") or "").strip()
        voice_id = configured_voice or (fallback_voice if fallback_voice != "alloy" else "")
        if not api_key or not voice_id:
            return None
        voice_settings: dict[str, float] = {}
        for field_name, setting_name in (
            ("stability", "elevenlabs_stability"),
            ("similarity_boost", "elevenlabs_similarity_boost"),
            ("style", "elevenlabs_style"),
            ("speed", "elevenlabs_speed"),
        ):
            value = getattr(settings, setting_name, None)
            if value is not None:
                voice_settings[field_name] = float(value)
        return ElevenLabsSpeechProvider(
            api_key=api_key,
            base_url=(getattr(settings, "elevenlabs_base_url", "") or "https://api.elevenlabs.io").strip(),
            voice_id=voice_id,
            model_id=(getattr(settings, "elevenlabs_model_id", "") or "eleven_multilingual_v2").strip(),
            output_format=(
                getattr(settings, "elevenlabs_output_format", "") or "opus_48000_128"
            ).strip(),
            voice_settings=voice_settings,
            timeout_seconds=float(getattr(settings, "tts_timeout_seconds", 60.0) or 60.0),
        )
    if provider_name not in {"openai", "rodium"}:
        return None
    if provider_name == "rodium":
        api_key = (
            (getattr(settings, "tts_api_key", "") or "").strip()
            or (getattr(settings, "rodium_api_key", "") or "").strip()
        )
        base_url = (
            (getattr(settings, "tts_base_url", "") or "").strip()
            or (getattr(settings, "rodium_api_url", "") or "").rstrip("/")
        )
        # La base Rodium par défaut suffit quand tts_base_url garde sa valeur OpenAI.
        if base_url == "https://api.openai.com/v1":
            base_url = (getattr(settings, "rodium_api_url", "") or "").rstrip("/")
    else:
        api_key = (
            (getattr(settings, "tts_api_key", "") or "").strip()
            or (getattr(settings, "transcription_api_key", "") or "").strip()
        )
        base_url = (getattr(settings, "tts_base_url", "") or "").rstrip("/")
    if not api_key or not base_url:
        return None
    return OpenAISpeechProvider(
        api_key=api_key,
        base_url=base_url,
        model=(getattr(settings, "tts_model", "") or "gpt-4o-mini-tts").strip(),
        voice=(getattr(settings, "tts_voice", "") or "alloy").strip(),
        instructions=(getattr(settings, "tts_instructions", "") or "").strip(),
        output_format=(getattr(settings, "tts_output_format", "") or "opus").strip(),
        timeout_seconds=float(getattr(settings, "tts_timeout_seconds", 60.0) or 60.0),
    )


def _speech_ready_text(text: str, *, max_chars: int) -> str:
    """Texte lu à voix haute : espaces normalisés, borné proprement.

    Coupe à la dernière fin de phrase avant la limite quand elle reste
    substantielle ; sinon coupe franche. Le texte affiché, lui, reste intact.
    """
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if max_chars <= 0 or len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[:max_chars]
    sentence_end = max(clipped.rfind(". "), clipped.rfind(" ! "), clipped.rfind(" ? "))
    if sentence_end >= max_chars // 2:
        return clipped[: sentence_end + 1].strip()
    return clipped.strip()


async def synthesize_reply_audio(
    provider: SpeechProvider, text: str, *, max_chars: int = 1200
) -> bytes | None:
    """Synthétise un texte de réponse borné ; None si rien à lire/échec."""
    ready = _speech_ready_text(text, max_chars=max_chars)
    if len(ready) < 2:
        return None
    try:
        return await provider.synthesize(ready)
    except SpeechError:
        return None
