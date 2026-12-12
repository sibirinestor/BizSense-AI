"""Contrats de données de la passerelle IA.

Les fonctions d'extraction ne lisent que des champs scalaires connus
(``usage``, ``x-request-id``). Elles ne journalisent ni le prompt, ni la
réponse brute, ni les en-têtes d'authentification.

Formats pris en charge :

- OpenAI / compatible : ``prompt_tokens``, ``completion_tokens``,
  ``total_tokens`` et ``prompt_tokens_details.cached_tokens``.
- Anthropic : ``input_tokens``, ``output_tokens``, ``cache_read_input_tokens``
  et ``cache_creation_input_tokens`` ; ``total_tokens`` est alors recalculé.
- Coût déclaré par le fournisseur (facultatif) : ``cost``, ``total_cost``,
  ``cost_usd`` ou ``total_cost_usd``. Il n'est jamais inventé : absent, le coût
  reste estimé (tarif local) ou indisponible.

Aucun tarif n'est codé en dur ici : les prix viennent de la table ``ai_prices``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

CALL_TYPE_LLM = "llm"
CALL_TYPE_STT = "stt"
CALL_TYPE_TTS = "tts"

FEATURE_UNDERSTAND_MESSAGE = "understand_message"
FEATURE_EXTRACT_SALE = "extract_sale"
FEATURE_ANALYZE_FINANCIAL_SNAPSHOT = "analyze_financial_snapshot"
FEATURE_TRANSCRIBE_AUDIO = "transcribe_audio"
FEATURE_CONVERSATION_PLAN = "conversation_plan"
FEATURE_CONVERSATION_COMPOSE = "conversation_compose"

# Heuristique documentée : ~4 caractères par token. Elle ne sert qu'en dernier
# recours, jamais pour remplacer un compteur déclaré par le fournisseur.
_CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class UsageMetadata:
    """Compteurs renvoyés par le fournisseur, ou ``None`` s'il n'en donne pas.

    ``tokens_are_estimated`` distingue les compteurs déclarés par le
    fournisseur d'une estimation locale : elle pilote ``token_measurement``
    dans la table d'usage. Le contenu de la réponse n'est jamais conservé ici.

    ``reported_cost`` est un montant de facturation explicitement fourni par le
    fournisseur (et non un tarif local). Il permet d'écrire un coût ``actual``
    sans jamais l'inventer.
    """

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_tokens: int | None = None
    tokens_are_estimated: bool = False
    reported_cost: Decimal | None = None
    reported_cost_currency: str | None = None
    # Durée audio déclarée par le fournisseur STT (secondes), utilisée par les
    # tarifs ``per_minute_audio``. ``None`` = non déclarée, jamais inventée.
    audio_duration_seconds: float | None = None


def _as_token_count(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _as_money(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return amount


def _as_duration(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        seconds = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if seconds != seconds or seconds in (float("inf"), float("-inf")) or seconds < 0:
        return None
    return seconds


def _nested_dict(container: dict, key: str) -> dict:
    value = container.get(key)
    return value if isinstance(value, dict) else {}


def parse_usage_payload(usage: dict) -> UsageMetadata:
    """Convertit un bloc ``usage`` hétérogène en compteurs normalisés.

    Aucune valeur n'est déduite du contenu du prompt : seuls les champs
    numériques connus sont lus. Les formats OpenAI et Anthropic peuvent
    cohabiter dans une même réponse compatible.
    """
    prompt = _as_token_count(usage.get("prompt_tokens"))
    completion = _as_token_count(usage.get("completion_tokens"))
    anthropic_input = _as_token_count(usage.get("input_tokens"))
    anthropic_output = _as_token_count(usage.get("output_tokens"))
    total = _as_token_count(usage.get("total_tokens"))

    cached = _as_token_count(usage.get("cached_tokens"))
    for details_key in ("prompt_tokens_details", "input_tokens_details"):
        details = _nested_dict(usage, details_key)
        if cached is None:
            cached = _as_token_count(details.get("cached_tokens"))

    cache_read = _as_token_count(usage.get("cache_read_input_tokens"))
    cache_creation = _as_token_count(usage.get("cache_creation_input_tokens"))

    # Priorité au format natif réellement présent. Anthropic exclut les tokens
    # de cache de ``input_tokens`` : on les réintègre pour obtenir l'entrée
    # totale, puis ``estimate_cost`` isole la part facturée au tarif cache.
    input_tokens = anthropic_input if anthropic_input is not None else prompt
    output_tokens = anthropic_output if anthropic_output is not None else completion
    if input_tokens is not None and (cache_read is not None or cache_creation is not None):
        input_tokens += (cache_read or 0) + (cache_creation or 0)
        cached = cache_read if cache_read is not None else cached

    if total is None and input_tokens is not None and output_tokens is not None:
        total = input_tokens + output_tokens

    reported_cost = _as_money(usage.get("cost"))
    currency = usage.get("currency")
    if reported_cost is None:
        reported_cost = _as_money(usage.get("total_cost"))
    if reported_cost is None:
        reported_cost = _as_money(usage.get("cost_usd"))
        if reported_cost is not None:
            currency = "USD"
    if reported_cost is None:
        reported_cost = _as_money(usage.get("total_cost_usd"))
        if reported_cost is not None:
            currency = "USD"
    currency_code = (
        str(currency).strip().upper()[:8] if currency is not None else None
    ) or None

    return UsageMetadata(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total,
        cached_tokens=cached,
        reported_cost=reported_cost,
        reported_cost_currency=currency_code if reported_cost is not None else None,
    )


def has_reported_tokens(usage: UsageMetadata) -> bool:
    """Vrai si le fournisseur a déclaré au moins un compteur de tokens."""
    return any(
        value is not None
        for value in (usage.input_tokens, usage.output_tokens, usage.total_tokens)
    )


def _usage_dict(data: Any) -> dict | None:
    if not isinstance(data, dict):
        return None
    usage = data.get("usage")
    if isinstance(usage, dict):
        return usage
    # Certains agrégateurs enveloppent la réponse métier.
    inner = data.get("data")
    if isinstance(inner, dict) and isinstance(inner.get("usage"), dict):
        return inner["usage"]
    return None


def extract_audio_duration(response: httpx.Response, *, extract_usage: bool = True) -> float | None:
    """Durée audio déclarée par le fournisseur STT, si elle est présente.

    Lue au niveau racine (``duration``) ou dans le bloc ``usage`` : certains
    fournisseurs de transcription la renvoient à l'un ou l'autre endroit.
    ``None`` quand elle est absente — la durée n'est jamais déduite du contenu.
    """
    if not extract_usage:
        return None
    try:
        data = response.json()
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    duration = _as_duration(data.get("duration"))
    if duration is not None:
        return duration
    usage = _usage_dict(data)
    if isinstance(usage, dict):
        return _as_duration(usage.get("duration"))
    return None


def extract_usage_metadata(response: httpx.Response, *, extract_usage: bool = True) -> UsageMetadata:
    """Extrait uniquement le bloc ``usage`` d'une réponse fournisseur."""
    if not extract_usage:
        return UsageMetadata()
    try:
        data = response.json()
    except (ValueError, TypeError):
        return UsageMetadata()
    usage = _usage_dict(data)
    parsed = parse_usage_payload(usage) if usage is not None else UsageMetadata()
    duration = extract_audio_duration(response, extract_usage=True)
    if duration is None:
        return parsed
    return replace(parsed, audio_duration_seconds=duration)


def _content_text(data: Any) -> str:
    """Texte de sortie d'une réponse chat, sans exposer le reste du corps."""
    if not isinstance(data, dict):
        return ""
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        # Blocs de texte (Anthropic / compatibles).
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    return ""


def _text_from_payload(payload: Any) -> str:
    """Concatène les chaînes d'une requête JSON, sans les fichiers binaires."""
    if payload is None:
        return ""
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        return " ".join(_text_from_payload(value) for value in payload.values())
    if isinstance(payload, (list, tuple)):
        return " ".join(_text_from_payload(value) for value in payload)
    if isinstance(payload, (bytes, bytearray)):
        return ""
    return str(payload)


def estimate_input_tokens(json_payload: Any = None, data: Any = None) -> int | None:
    """Estime l'entrée à partir du texte réellement envoyé.

    Les fichiers audio ne sont pas du texte : ils sont ignorés (le STT est
    mesuré par sa durée, pas par des tokens). Retourne ``None`` si aucun texte
    exploitable n'est présent, afin de ne pas inventer un compteur nul.
    """
    text_parts = [_text_from_payload(json_payload)]
    if isinstance(data, dict):
        text_parts.extend(
            _text_from_payload(value)
            for value in data.values()
            if not isinstance(value, (bytes, bytearray))
        )
    text = " ".join(part for part in text_parts if part).strip()
    if not text:
        return None
    return max(1, (len(text) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN)


def estimate_tokens_from_response(response: httpx.Response, *, extract_usage: bool = True) -> UsageMetadata:
    """Estime les tokens de sortie quand le fournisseur n'en donne pas.

    Heuristique documentée : environ 4 caractères par token sur le texte de
    sortie uniquement (aucune lecture du prompt, des fichiers ou d'autres
    champs de la réponse). Si un ``usage`` réel est présent, il est renvoyé
    tel quel et aucune estimation n'est effectuée. Le contenu n'est jamais
    journalisé ni stocké : seuls les compteurs scalaires sont retournés et
    ``tokens_are_estimated`` est positionné.
    """
    if not extract_usage:
        return UsageMetadata()
    reported = extract_usage_metadata(response, extract_usage=True)
    if has_reported_tokens(reported):
        return reported
    try:
        data = response.json()
    except (ValueError, TypeError):
        return UsageMetadata()
    content = _content_text(data)
    if not content:
        # STT sans compteurs mais avec durée déclarée : la durée seule permet
        # un coût par minute, sans inventer de tokens.
        return UsageMetadata(audio_duration_seconds=reported.audio_duration_seconds)
    output_tokens = max(1, (len(content) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN)
    return UsageMetadata(
        output_tokens=output_tokens,
        total_tokens=output_tokens,
        tokens_are_estimated=True,
        audio_duration_seconds=reported.audio_duration_seconds,
    )


def complete_usage_metadata(
    response: httpx.Response,
    *,
    json_payload: Any = None,
    data: Any = None,
    extract_usage: bool = True,
) -> UsageMetadata:
    """Complète les compteurs manquants sans jamais écraser une mesure réelle.

    - entrée absente -> estimation depuis la requête envoyée ;
    - sortie absente -> estimation depuis le texte de réponse ;
    - total absent -> somme des deux lorsqu'ils sont connus.

    ``tokens_are_estimated`` reste vrai dès qu'au moins une valeur est estimée,
    ce qui interdit de présenter le total comme une mesure déclarée.
    """
    if not extract_usage:
        return UsageMetadata()
    usage = extract_usage_metadata(response, extract_usage=True)
    estimated = False

    input_tokens = usage.input_tokens
    if input_tokens is None:
        input_tokens = estimate_input_tokens(json_payload, data)
        estimated = estimated or input_tokens is not None

    output_tokens = usage.output_tokens
    if output_tokens is None:
        try:
            payload = response.json()
        except (ValueError, TypeError):
            payload = None
        content = _content_text(payload)
        if content:
            output_tokens = max(1, (len(content) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN)
            estimated = True

    total_tokens = usage.total_tokens
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
        estimated = True

    if not estimated:
        return usage
    return replace(
        usage,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        tokens_are_estimated=True,
    )


def extract_request_id(response: httpx.Response) -> str | None:
    """Retourne l'identifiant fournisseur s'il est présent.

    Variantes connues des passerelles compatibles : ``X-Request-Id``
    (cas mixte insensible via httpx), ``x-requestid`` et ``request-id``.
    """
    value = None
    for header in ("x-request-id", "x-requestid", "request-id"):
        value = response.headers.get(header)
        if value:
            break
    if not value:
        return None
    # Valeur scalaire courte : jamais un corps ni un en-tête sensible.
    return value.strip()[:128] or None


__all__ = [
    "UsageMetadata",
    "complete_usage_metadata",
    "estimate_input_tokens",
    "extract_audio_duration",
    "estimate_tokens_from_response",
    "extract_request_id",
    "extract_usage_metadata",
    "has_reported_tokens",
    "parse_usage_payload",
]
