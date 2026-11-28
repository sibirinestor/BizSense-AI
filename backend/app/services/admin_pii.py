from __future__ import annotations

import re

# Numéros togolais (+228 ...) et numéros internationaux E.164. Les montants
# (« 12 500 FCFA ») et les dates ne correspondent pas à ces motifs.
_PHONE_PATTERN = re.compile(
    r"(?:\+?228[\s.\-]?\d{2}(?:[\s.\-]?\d{2}){3})|(?:\+\d{8,15})"
)
_OTP_PATTERN = re.compile(
    r"\b(code|otp|verification|verif|mot de passe|passcode)\s*[:#=-]?\s*(\d{4,8})\b",
    re.I,
)

_PLACEHOLDER_REASONS = frozenset(
    {
        "test",
        "testing",
        "aaaaa",
        "raison",
        "reason",
        "ok",
        "n/a",
        "na",
        "none",
        "123456",
        "test test",
        "admin",
        "check",
        "verification",
        "controle",
        "contrôle",
    }
)


class InvalidReason(ValueError):
    """Motif de consultation absent ou manifestement artificiel."""


def mask_last(value: object | None, visible: int = 4) -> str | None:
    """Masque un identifiant en ne laissant voir que ses derniers caractères."""
    if value is None:
        return None
    text = str(value)
    if not text:
        return None
    if len(text) <= visible:
        return "•" * len(text)
    return f"{'•' * (len(text) - visible)}{text[-visible:]}"


def mask_phone(value: object | None) -> str | None:
    """Masque un numéro : seuls les 4 derniers chiffres restent visibles."""
    if value is None:
        return None
    text = str(value)
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    if len(digits) <= 4:
        return "•" * len(text)
    prefix = "+" if text.strip().startswith("+") else ""
    return f"{prefix}{'•' * (len(digits) - 4)}{digits[-4:]}"


def mask_phone_value(value: object | None) -> object | None:
    """Version sûre pour les valeurs de métadonnées d’audit."""
    if isinstance(value, (str, int)):
        return mask_last(value)
    return "[REDACTED]"


def clean_reason(reason: str | None) -> str:
    """Nettoie et valide un motif de consultation sensible.

    La longueur seule ne suffit pas : les espaces, les répétitions et les
    placeholders courants sont refusés côté serveur.
    """
    if not isinstance(reason, str):
        raise InvalidReason("Motif obligatoire")
    value = reason.strip()
    if len(value) < 15:
        raise InvalidReason("Le motif doit contenir au moins 15 caractères utiles")
    normalized = value.lower()
    if normalized in _PLACEHOLDER_REASONS:
        raise InvalidReason("Ce motif n’est pas recevable")
    compact = re.sub(r"\s+", "", normalized)
    if not any(char.isalpha() for char in compact):
        raise InvalidReason("Le motif doit contenir du texte explicite")
    if len(set(compact)) <= 3:
        raise InvalidReason("Le motif est manifestement artificiel")
    dominant = max((compact.count(char) for char in set(compact)), default=0)
    if dominant > len(compact) * 0.6:
        raise InvalidReason("Le motif est manifestement artificiel")
    return value


def redact_sensitive_text(value: object | None) -> object | None:
    """Masque numéros et OTP dans un texte libre, sans toucher aux montants."""
    if not isinstance(value, str) or not value:
        return value

    def _mask_phone(match: re.Match[str]) -> str:
        return mask_phone(match.group(0)) or "[NUMERO_MASQUE]"

    redacted = _PHONE_PATTERN.sub(_mask_phone, value)
    redacted = _OTP_PATTERN.sub(
        lambda match: f"{match.group(1)} ••••",
        redacted,
    )
    return redacted
