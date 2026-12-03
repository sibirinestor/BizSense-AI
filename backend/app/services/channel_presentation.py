"""Présentation par canal pour le moteur conversationnel partagé.

Le moteur métier (``message_processor``, ``confirmation_service``,
``sale_conversation_service``) produit des messages pensés pour WhatsApp. Le
canal ``web_voice`` réutilise exactement les mêmes règles ; seule la
formulation de transport s'adapte (« Dis » au lieu de « Écris », suppression
des menus numérotés déjà représentés par les boutons de l'interface).

Toute transformation doit être l'identité stricte pour ``whatsapp`` et ses
variantes : les tests de non-régression comparent le texte WhatsApp octet par
octet.
"""

from __future__ import annotations

import re

WEB_VOICE_CHANNEL = "web_voice"
WHATSAPP_CHANNEL = "whatsapp"

# Remplacements de surface, appliqués dans l'ordre. Chaque paire est
# (motif, remplacement) ; le motif est une expression régulière.
_TRANSPORT_REWRITES: list[tuple[str, str]] = [
    (r"Écris « menu »", "Dis « menu »"),
    (r"écris « menu »", "dis « menu »"),
    (r"Écris « aide »", "Dis « aide »"),
    (r"écris « aide »", "dis « aide »"),
    (r"Écris ta question", "Dis ta question"),
    (r"Écris-moi", "Parle-moi"),
    (r"Écris le montant", "Dis le montant"),
    (r"Réponds avec le numéro du bon client", "Dis le numéro du bon client"),
    (r"Réponds avec le numéro", "Dis le numéro"),
    (r"Réponds avec un numéro", "Dis le numéro"),
    (r"Réponds avec :", "Dis :"),
    (r"écris-le simplement", "dis-le simplement"),
    (r"en texte", "à l'oral"),
]


def is_voice_channel(channel: str | None) -> bool:
    return (channel or "").strip().lower() == WEB_VOICE_CHANNEL


def adapt_transport_hints(body: str, channel: str | None) -> str:
    """Adapte la formulation d'un message au canal, sans toucher WhatsApp."""
    if not body or not is_voice_channel(channel):
        return body
    out = body
    # Supprime les blocs de menu numéroté déjà représentés par les boutons.
    out = re.sub(
        r"\nRéponds avec :\n(?:\d+\. .*\n?)+",
        "\n",
        out,
    )
    for pattern, replacement in _TRANSPORT_REWRITES:
        out = re.sub(pattern, replacement, out)
    return out


def unsupported_audio_message(channel: str | None) -> str:
    """Message renvoyé quand la transcription n'est pas disponible."""
    if is_voice_channel(channel):
        return (
            "La transcription vocale n'est pas disponible sur ce serveur. "
            "Réessaie plus tard ou utilise le mode classique."
        )
    return (
        "La transcription vocale n'est pas disponible. "
        "Envoie ton message en texte."
    )
