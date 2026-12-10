"""Rédaction centrale des métadonnées d’audit pour TOUTES les routes de lecture.

Aucune donnée historique n’est modifiée en base : la rédaction est appliquée
uniquement aux réponses API.
"""
from __future__ import annotations

import json
import re
from typing import Any

from app.services.admin_pii import mask_phone_value, redact_sensitive_text

_SENSITIVE_KEY = re.compile(r"token|secret|password|hash|payload|authorization|email", re.I)

# Noms normalisés (casse, tirets, underscores et espaces ignorés).
_SENSITIVE_NAMES = frozenset(
    {
        "waid",
        "waide164",
        "whatsappid",
        "phonenumberid",
        "displayphonenumber",
        "phonenumber",
        "phonee164",
        "phone",
        "e164",
        "msisdn",
        "sender",
        "participant",
        "channeluserid",
        "wanumber",
        "whatsappuser",
    }
)


def _normalized_key(key: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _is_sensitive_key(key: object) -> bool:
    text = str(key)
    if _SENSITIVE_KEY.search(text):
        return True
    normalized = _normalized_key(key)
    if not normalized:
        return False
    return any(
        normalized == name or normalized.endswith(name) or normalized.startswith(name)
        for name in _SENSITIVE_NAMES
    )


def _sanitize_key(key: object) -> str:
    """Ne réécrit que les clés qui contiennent réellement un numéro.

    Les noms sensibles connus (`wa_id`, etc.) sont conservés pour que la
    supervision reste lisible ; seule leur valeur est masquée.
    """
    return str(redact_sensitive_text(str(key)))


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            _sanitize_key(key): mask_phone_value(item)
            if _is_sensitive_key(key) and item is not None
            else _sanitize(item)
            for key, item in value.items()
        }
    # Défense en profondeur (Lot A2) : toute adresse e-mail en clair dans une
    # valeur libre (p. ex. `"email": "x@y.z"` imbriquée) est masquée, sans jamais
    # réécrire le journal historique en base (rédaction à la lecture seulement).
    if isinstance(value, str) and "@" in value and " " not in value.strip():
        text = value.strip()
        local, _, domain = text.partition("@")
        if local and "." in domain:
            return f"{local[:1]}***@{domain}"
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize(item) for item in value)
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value


def sanitize_audit_metadata(raw: str | dict | None) -> dict[str, Any]:
    """Parse et rédaitre les métadonnées d’un AuditLog pour une réponse API."""
    if isinstance(raw, dict):
        data = raw
    else:
        try:
            data = json.loads(raw or "{}")
        except (TypeError, ValueError):
            return {}
    if not isinstance(data, dict):
        return {}
    sanitized = _sanitize(data)
    return sanitized if isinstance(sanitized, dict) else {}
