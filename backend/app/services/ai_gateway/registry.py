"""Registre des modèles et liste blanche de la passerelle IA.

La liste blanche vient de ``AI_GATEWAY_ALLOWED_MODELS`` (``provider_access:model``
séparés par des virgules, modèle épinglé). Elle est **obligatoire** : sans
entrée explicite, tout appel est refusé avant le réseau (échec fermé). Un
modèle doit en outre figurer dans le catalogue vérifié ci-dessous.

Le catalogue ne contient que les identifiants vérifiés en M5-0.7 ; aucun
modèle n'est activé automatiquement et ``resolve_model`` renvoie ``None``
tant qu'un modèle n'est pas à la fois vérifié et explicitement autorisé.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.services.ai_gateway.contracts import (
    CALL_TYPE_LLM,
    CALL_TYPE_STT,
    FEATURE_ANALYZE_FINANCIAL_SNAPSHOT,
    FEATURE_CONVERSATION_COMPOSE,
    FEATURE_CONVERSATION_PLAN,
    FEATURE_EXTRACT_SALE,
    FEATURE_TRANSCRIBE_AUDIO,
    FEATURE_UNDERSTAND_MESSAGE,
)

# Identifiants exacts vérifiés dans le catalogue public RodiumAI le 2026-11-30
# (docs/M5_07_ARCHITECTURE_RODIUMAI.md §3.2). Métadonnées documentaires seulement :
# leur présence ici ne constitue pas une activation.
_VERIFIED_MODELS: dict[str, dict[str, object]] = {
    "google/gemini-3.8-flash": {
        "publisher": "Google",
        "call_type": CALL_TYPE_LLM,
        "features": frozenset(
            {
                FEATURE_UNDERSTAND_MESSAGE,
                FEATURE_EXTRACT_SALE,
                FEATURE_ANALYZE_FINANCIAL_SNAPSHOT,
            }
        ),
        "status": "available",
        "tier": "standard",
    },
    "anthropic/claude-haiku-5-5": {
        "publisher": "Anthropic",
        "call_type": CALL_TYPE_LLM,
        "features": frozenset(
            {
                FEATURE_UNDERSTAND_MESSAGE,
                FEATURE_ANALYZE_FINANCIAL_SNAPSHOT,
                FEATURE_CONVERSATION_PLAN,
                FEATURE_CONVERSATION_COMPOSE,
            }
        ),
        "status": "available",
        "tier": "specialized",
    },
    "google/gemini-3.5-transcribe": {
        "publisher": "Google",
        "call_type": CALL_TYPE_STT,
        "features": frozenset({FEATURE_TRANSCRIBE_AUDIO}),
        "status": "available",
        "tier": "standard",
    },
    "openai/gpt-transcribe": {
        "publisher": "OpenAI",
        "call_type": CALL_TYPE_STT,
        "features": frozenset({FEATURE_TRANSCRIBE_AUDIO}),
        "status": "available",
        "tier": "standard",
    },
    "openai/gpt-4o-mini-transcribe": {
        "publisher": "OpenAI",
        "call_type": CALL_TYPE_STT,
        "features": frozenset({FEATURE_TRANSCRIBE_AUDIO}),
        "status": "available",
        "tier": "standard",
    },
    # Modèle public Groq (API OpenAI-compatible), identifiant nu attendu par
    # l'endpoint ``/openai/v1/audio/transcriptions``. Ne pas préfixer ``groq/``.
    "whisper-large-v3": {
        "publisher": "OpenAI",
        "call_type": CALL_TYPE_STT,
        "features": frozenset({FEATURE_TRANSCRIBE_AUDIO}),
        "status": "available",
        "tier": "standard",
    },
    "google/gemini-3.5-flash-lite": {
        "publisher": "Google",
        "call_type": CALL_TYPE_LLM,
        "features": frozenset({FEATURE_UNDERSTAND_MESSAGE, FEATURE_EXTRACT_SALE}),
        "status": "available",
        "tier": "fast",
    },
    "mistral/voxtral-mini-3b-2507": {
        "publisher": "Mistral",
        "call_type": CALL_TYPE_STT,
        "features": frozenset({FEATURE_TRANSCRIBE_AUDIO}),
        "status": "available",
        "tier": "fast",
    },
    # Vérifié mais explicitement exclu : connexion temps réel non offerte.
    "google/gemini-3.5-transcribe-live": {
        "publisher": "Google",
        "call_type": CALL_TYPE_STT,
        "features": frozenset(),
        "status": "unavailable",
        "tier": "standard",
    },
}


def get_allowlist() -> tuple[tuple[str, str], ...]:
    """Liste ordonnée des paires ``(provider_access, model)`` autorisées."""
    settings = get_settings()
    raw = getattr(settings, "ai_gateway_allowed_models", "") or ""
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw.split(","):
        entry = item.strip()
        if not entry or ":" not in entry:
            continue
        access, model = entry.split(":", 1)
        pair = (access.strip().lower(), model.strip())
        if pair[0] and pair[1] and pair not in seen:
            seen.add(pair)
            pairs.append(pair)
    return tuple(pairs)


def model_is_verified(model: str) -> bool:
    """Vrai seulement pour un identifiant vérifié et disponible en M5-0.7."""
    info = _VERIFIED_MODELS.get((model or "").strip())
    return bool(info and info.get("status") == "available")


def model_is_allowed(provider: str, model: str) -> bool:
    """Autorise uniquement un modèle vérifié ET présent dans la liste blanche.

    Une liste blanche absente, vide ou mal formée ne désactive jamais la
    politique : elle refuse l'appel (échec fermé). Ce comportement est
    volontaire afin qu'une variable d'environnement oubliée ne puisse pas
    réactiver silencieusement un modèle non validé en production.
    """
    candidate = (model or "").strip()
    if not candidate or not model_is_verified(candidate):
        return False
    allowlist = get_allowlist()
    if not allowlist:
        return False
    pair = ((provider or "").strip().lower(), candidate)
    return pair in allowlist


def model_features(model: str) -> frozenset[str] | None:
    """Fonctionnalités déclarées pour un modèle, ``None`` si non déclaré."""
    info = _VERIFIED_MODELS.get((model or "").strip())
    if info is None or "features" not in info:
        return None
    declared = info.get("features") or frozenset()
    return frozenset(str(item) for item in declared)


def model_allowed_for_feature(model: str, feature: str | None) -> bool:
    """Contrôle par fonctionnalité, fail-closed (REG-M32).

    Sans déclaration ``features`` pour le modèle (inconnu ou entrée du
    catalogue sans clé), refus : un modèle ne doit jamais obtenir une
    fonctionnalité par omission. Tous les modèles vérifiés du catalogue
    déclarent explicitement leurs fonctionnalités ; la liste blanche
    vérifiée reste appliquée séparément par :func:`model_is_allowed`.
    """
    declared = model_features(model)
    if declared is None:
        return False
    return (feature or "").strip() in declared


def model_publisher(model: str) -> str | None:
    """Éditeur du modèle vérifié, ou ``None`` si le modèle n'est pas connu."""
    info = _VERIFIED_MODELS.get((model or "").strip())
    if not info:
        return None
    value = info.get("publisher")
    return str(value) if value is not None else None


def is_allowlist_configured() -> bool:
    """Vrai si au moins une paire explicite est configurée."""
    return bool(get_allowlist())


def describe_policy() -> dict[str, object]:
    """Vue non sensible de la politique, destinée au Super Admin.

    Aucun secret, aucune clé : uniquement les identifiants de modèles, leur
    statut de vérification et les paires réellement autorisées.
    """
    allowlist = get_allowlist()
    models = []
    for model, info in sorted(_VERIFIED_MODELS.items()):
        models.append(
            {
                "model": model,
                "publisher": info.get("publisher"),
                "call_type": info.get("call_type"),
                "tier": info.get("tier"),
                "status": info.get("status"),
                "features": sorted(info.get("features") or ()),
                "allowed": (any(m == model for _access, m in allowlist) if allowlist else False),
            }
        )
    return {
        "allowlist_configured": bool(allowlist),
        "allowed_pairs": [
            {"provider": access, "model": model} for access, model in allowlist
        ],
        "models": models,
    }


def resolve_model(feature: str, complexity: str = "default") -> tuple[str, str] | None:
    """Résout un modèle vérifié et autorisé pour une fonctionnalité.

    Sans liste blanche explicite, aucune activation n'a lieu : la fonction
    renvoie ``None``. Les modèles non vérifiés ou ``unavailable`` sont ignorés.
    """
    allowlist = get_allowlist()
    if not allowlist:
        return None

    wanted = (feature or "").strip()
    level = (complexity or "default").strip().lower()
    if level in {"fast", "cheap", "lite", "light"}:
        tier_order = ("fast", "standard", "specialized")
    elif level in {"strong", "specialized", "advanced"}:
        tier_order = ("specialized", "standard", "fast")
    else:
        tier_order = ("standard", "fast", "specialized")

    candidates: list[tuple[int, str, str]] = []
    for access, model in allowlist:
        info = _VERIFIED_MODELS.get(model)
        if not info or info.get("status") != "available":
            continue
        if wanted not in (info.get("features") or frozenset()):
            continue
        tier = info.get("tier")
        try:
            rank = tier_order.index(tier)
        except ValueError:
            rank = len(tier_order)
        candidates.append((rank, access, model))

    if not candidates:
        return None
    _, access, model = min(candidates, key=lambda item: item[0])
    return access, model
