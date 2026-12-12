"""Langue de réponse et préférence utilisateur du copilote.

Le français est la seule langue dont le parcours financier complet est validé.
L'anglais est une fondation partielle. L'Éwé (`ewe`) et le Mina (`mina`) sont
deux langues distinctes : elles peuvent être enregistrées comme préférence,
mais ne sont jamais présentées comme opérationnelles sans validation par des
locuteurs natifs.

Ce module ne contient aucune règle financière et n'écrit jamais de transaction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.merchant import User
from app.services.audit_service import record_audit

FRENCH = "fr"
ENGLISH = "en"
MINA = "mina"
EWE = "ewe"

# Langues dont le parcours est réellement utilisable aujourd'hui.
VALIDATED_LOCALES = frozenset({FRENCH})
# Langues reconnues, mais dont la compréhension/génération financière n'est pas
# encore validée. On peut enregistrer la préférence, jamais annoncer que tout
# le parcours fonctionne.
FOUNDATION_LOCALES = frozenset({ENGLISH})
# Éwé et Mina sont deux langues distinctes : toutes deux reconnues comme
# demande possible, mais aucune n'est opérationnelle sans corpus et validation
# de locuteurs natifs.
UNAVAILABLE_LOCALES = frozenset({MINA, EWE})
RECOGNIZED_LOCALES = frozenset({FRENCH, ENGLISH, MINA, EWE})

_LOCALE_ALIASES = {
    "fr": FRENCH,
    "fr-fr": FRENCH,
    "francais": FRENCH,
    "français": FRENCH,
    "french": FRENCH,
    "en": ENGLISH,
    "en-us": ENGLISH,
    "en-gb": ENGLISH,
    "anglais": ENGLISH,
    "english": ENGLISH,
    "mina": MINA,
    "min": MINA,
    "gen": MINA,  # parfois utilisé pour le gen/mina, reconnu mais non validé
    "gé": MINA,
    "gé-mina": MINA,
    "ewe": EWE,
    "éwé": EWE,
    "eve": EWE,
    "évé": EWE,
}

_LANGUAGE_WORD = (
    r"fran[cç]ais|french|anglais|english|mina|"
    r"[ée]w[ée]|[ée]v[ée]|gen|g[ée]"
)
_FRENCH_COMMAND_RE = re.compile(
    rf"^\s*(?:parle(?:-| )?moi|r[ée]ponds(?:-| )?moi|reponds(?:-| )?moi|"
    rf"[ée]cris(?:-| )?moi|continue|passe|change(?: de langue)?)"
    rf"(?:\s+(?:en|vers|pour))?\s+(?:le\s+|la\s+|l['’])?({_LANGUAGE_WORD})"
    rf"\s*[.!]?\s*$",
    re.IGNORECASE,
)
_ENGLISH_COMMAND_RE = re.compile(
    rf"^\s*(?:speak|reply|respond|write|talk|switch|change)(?:\s+to\s+me)?"
    rf"\s+(?:in|to)\s+(?:the\s+)?({_LANGUAGE_WORD})\s*[.!]?\s*$",
    re.IGNORECASE,
)
_EXPLICIT_SETTING_RE = re.compile(
    rf"^\s*(?:langue|language)\s*[:=]\s*({_LANGUAGE_WORD})\s*[.!]?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LanguageCommand:
    requested: str
    locale: str
    status: str


def normalize_locale(value: str | None) -> str | None:
    """Normalise un code ou un nom de langue, ou retourne ``None``."""
    cleaned = (value or "").strip().lower().replace("_", "-")
    if not cleaned:
        return None
    return _LOCALE_ALIASES.get(cleaned)


# Contrat unique d'indice de langue pour la transcription (STT) : seuls
# ``fr``/``en`` sont envoyés aux fournisseurs. ``mina``/``ewe`` restent une
# préférence utilisateur enregistrée, jamais un code STT : ils retombent
# sur le français, comme toute locale inconnue.
TRANSCRIPTION_LANGUAGE_HINTS = frozenset({FRENCH, ENGLISH})


def transcription_language_hint(value: str | None) -> str:
    """Indice STT effectif pour un fournisseur : ``fr`` ou ``en`` uniquement."""
    normalized = normalize_locale(value)
    return normalized if normalized in TRANSCRIPTION_LANGUAGE_HINTS else FRENCH


def normalize_preferred_locale(value: str | None) -> str | None:
    """Normalise une préférence API en code court, sans accepter l'inconnu."""
    normalized = normalize_locale(value)
    if normalized is None:
        return None
    if normalized in {FRENCH, ENGLISH, MINA, EWE}:
        return normalized
    return None


def locale_status(locale: str | None) -> str:
    normalized = normalize_locale(locale)
    if normalized in VALIDATED_LOCALES:
        return "validated"
    if normalized in FOUNDATION_LOCALES:
        return "foundation"
    if normalized in UNAVAILABLE_LOCALES:
        return "not_validated"
    return "default_french"


def detect_language_command(text: str | None) -> LanguageCommand | None:
    """Détecte une commande de langue sur le message entier uniquement.

    Une phrase contenant aussi un montant ou une opération ne doit jamais être
    détournée : seules les commandes courtes et explicites changent la langue.
    """
    cleaned = (text or "").strip()
    if not cleaned or len(cleaned) > 80:
        return None
    for pattern in (_FRENCH_COMMAND_RE, _ENGLISH_COMMAND_RE, _EXPLICIT_SETTING_RE):
        match = pattern.fullmatch(cleaned)
        if match is None:
            continue
        locale = normalize_locale(match.group(1))
        if locale is None:
            return None
        return LanguageCommand(requested=match.group(1), locale=locale, status=locale_status(locale))
    return None


_LANGUAGE_DISPLAY = {
    FRENCH: "français",
    ENGLISH: "English",
    MINA: "Mina (Gen)",
    EWE: "Éwé",
}


def language_change_reply(command: LanguageCommand) -> str:
    """Réponse honnête sur le niveau réel de prise en charge."""
    if command.locale == FRENCH:
        return (
            "D'accord, je te réponds en français. "
            "Tes montants restent ceux de tes opérations enregistrées, "
            "et rien n'est enregistré sans ta confirmation."
        )
    if command.locale == ENGLISH:
        return (
            "English preference saved. I can use English for help and simple guidance, "
            "but financial previews and confirmations remain in French until English "
            "is fully validated. No transaction was recorded."
        )
    requested = _LANGUAGE_DISPLAY.get(command.locale, command.requested)
    return (
        f"J'ai bien noté votre préférence pour {requested}. "
        "Cette langue n'est pas encore prise en charge : je ne peux pas la comprendre "
        "ou la générer de façon fiable pour l'instant. "
        "Je continue en français pour éviter une erreur sur un montant ou un terme financier. "
        "Vous pouvez aussi utiliser l'anglais pour l'aide simple. Aucune opération n'a été enregistrée."
    )


def handle_language_command(
    db: Session, *, user: User | None, text: str | None
) -> str | None:
    """Persiste la préférence et retourne la réponse, sans toucher aux opérations."""
    command = detect_language_command(text)
    if command is None:
        return None
    if user is None:
        return language_change_reply(command)
    previous = user.preferred_locale
    user.preferred_locale = command.locale
    if previous != command.locale:
        record_audit(
            db,
            action="assistant.language.changed",
            resource_type="user",
            resource_id=user.id,
            actor=user,
            status="success",
            metadata={
                "from": previous or "unset",
                "to": command.locale,
                "support": command.status,
                "source": "whatsapp",
            },
        )
    db.flush()
    return language_change_reply(command)
