"""Paramètres plateforme réellement appliqués au runtime.

Le Super Admin écrit dans ``platform_settings`` ; ce module est le seul point de
lecture utilisé par l'application. Les valeurs stockées priment sur les valeurs
par défaut issues de l'environnement, avec un cache mémoire très court pour
éviter une requête SQL par appel.

Aucun secret n'est concerné : les clés autorisées ne contiennent que des
informations d'affichage et des valeurs par défaut. Les secrets restent
exclusivement dans les variables d'environnement du déploiement.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.admin import PlatformSetting

# Cache par processus. Multi-instance : convergence au plus tard après ce délai.
_CACHE_TTL_SECONDS = 30.0

ALLOWED_KEYS: dict[str, type] = {
    "platform.name": str,
    "support.email": str,
    "support.phone": str,
    "default.currency": str,
    "default.timezone": str,
    "default.locale": str,
    "privacy.contact_email": str,
    "terms.version": str,
    "maintenance.enabled": bool,
    "billing.plans": list,
    "content.announcements": list,
}

# ``terms.version`` est une donnée de preuve de consentement : elle ne doit pas
# être modifiable depuis l'interface, sous peine de fausser les consentements
# déjà enregistrés. Elle reste exposée en lecture.
READ_ONLY_KEYS = frozenset({"terms.version"})

# Indique à l'interface si la clé agit réellement sur le runtime.
KEY_SCOPES: dict[str, str] = {
    "platform.name": "runtime",
    "support.email": "runtime",
    "support.phone": "runtime",
    "default.currency": "runtime",
    "default.timezone": "runtime",
    "default.locale": "runtime",
    "privacy.contact_email": "runtime",
    "terms.version": "read_only",
    "maintenance.enabled": "runtime",
    "billing.plans": "runtime",
    "content.announcements": "runtime",
}

_cache_lock = threading.Lock()
_cache_value: dict[str, Any] | None = None
_cache_expires_at = 0.0


def default_settings() -> dict[str, Any]:
    """Valeurs par défaut issues de l'environnement (jamais un secret)."""
    settings = get_settings()
    from app.core.consent import CONSENT_VERSION

    return {
        "platform.name": settings.app_name,
        "support.email": settings.privacy_contact_email or "",
        "support.phone": settings.support_phone or "",
        "default.currency": settings.default_currency,
        "default.timezone": settings.default_timezone,
        "default.locale": "fr",
        "privacy.contact_email": settings.privacy_contact_email or "",
        "terms.version": CONSENT_VERSION,
        "maintenance.enabled": False,
        "billing.plans": [],
        "content.announcements": [],
    }


def read_settings(db: Session) -> dict[str, Any]:
    """Fusionne les valeurs stockées et les valeurs par défaut.

    Une valeur illisible ou d'un type inattendu est ignorée : une ligne
    corrompue ne doit jamais empêcher l'application de démarrer.
    """
    values = default_settings()
    rows = db.execute(select(PlatformSetting)).scalars()
    for row in rows:
        if row.key not in ALLOWED_KEYS:
            continue
        try:
            decoded = json.loads(row.value_json)
        except (TypeError, ValueError):
            continue
        if isinstance(decoded, ALLOWED_KEYS[row.key]):
            values[row.key] = decoded
    return values


def invalidate_cache() -> None:
    """Force la prochaine lecture à interroger la base."""
    global _cache_value, _cache_expires_at
    with _cache_lock:
        _cache_value = None
        _cache_expires_at = 0.0


def get_runtime_settings() -> dict[str, Any]:
    """Paramètres applicatifs, mis en cache brièvement.

    En cas d'indisponibilité de la base, retourne les valeurs d'environnement :
    la maintenance ne doit pas bloquer l'application à cause d'une panne de
    lecture de configuration.
    """
    global _cache_value, _cache_expires_at
    now = time.monotonic()
    with _cache_lock:
        if _cache_value is not None and now < _cache_expires_at:
            return dict(_cache_value)

    try:
        from app.db.session import SessionLocal

        with SessionLocal() as db:
            values = read_settings(db)
    except Exception:  # pragma: no cover - dépend de l'état de la base
        values = default_settings()

    with _cache_lock:
        _cache_value = dict(values)
        _cache_expires_at = time.monotonic() + _CACHE_TTL_SECONDS
    return values


def get_setting(key: str, default: Any = None) -> Any:
    values = get_runtime_settings()
    return values.get(key, default)


def maintenance_enabled() -> bool:
    return bool(get_runtime_settings().get("maintenance.enabled"))


def describe_settings() -> dict[str, Any]:
    """Métadonnées d'interface : portée et caractère modifiable."""
    return {
        "allowed_keys": sorted(ALLOWED_KEYS),
        "read_only_keys": sorted(READ_ONLY_KEYS),
        "scopes": dict(KEY_SCOPES),
    }


__all__ = [
    "ALLOWED_KEYS",
    "KEY_SCOPES",
    "READ_ONLY_KEYS",
    "default_settings",
    "describe_settings",
    "get_runtime_settings",
    "get_setting",
    "invalidate_cache",
    "maintenance_enabled",
    "read_settings",
]
