"""Contrat des boutons/lists interactifs WhatsApp (extrait de message_processor).

Responsabilité unique : les identifiants d'action et leur construction.
Aucune logique d'état ici — le processeur vérifie l'appartenance au pending
actif avant d'agir. Les identifiants sont volontairement namespacés : une
ancienne ligne de menu ou un ancien bouton ne doit jamais pouvoir confirmer
l'aperçu courant. Les chiffres tapés au clavier gardent leur sens historique
(1 = confirmer, 2 = modifier, 3 = annuler).
"""

from __future__ import annotations

import re

MENU_ROWS = [
    {"id": "menu:1", "title": "Enregistrer une vente", "description": "Ex. « J'ai vendu 5 000 cash »"},
    {"id": "menu:2", "title": "Enregistrer une dépense", "description": "Ex. « Transport 1 500 cash »"},
    {"id": "menu:3", "title": "Noter un crédit client", "description": "Ex. « Kossi me doit 10 000 »"},
    {"id": "menu:4", "title": "Noter un remboursement", "description": "Ex. « Kossi m'a remboursé 5 000 »"},
    {"id": "menu:5", "title": "Voir mes chiffres", "description": "Solde, ventes, dépenses, crédits"},
    {"id": "menu:6", "title": "Annuler la dernière", "description": "Je confirme avec toi avant"},
    {"id": "menu:7", "title": "Aide et exemples", "description": "Ce que je sais faire"},
    {"id": "menu:8", "title": "Conseils et alertes", "description": "Stock, créances, dépenses"},
    {"id": "menu:9", "title": "Langue / Language", "description": "Français, English, Mina, Éwé"},
    {"id": "menu:10", "title": "Rappels et notifications", "description": "Bilans et alertes WhatsApp"},
]

# Sous-menus à boutons/listes : identifiants namespacés comme les lignes de
# menu, jamais réutilisés pendant un aperçu (garde-fou « menu obsolète »).
MENU_BACK_ROW = {"id": "menu:back", "title": "Retour au menu", "description": "Voir toutes les options"}

LANGUAGE_MENU_ROWS = [
    {"id": "lang:fr", "title": "Français", "description": "Langue actuelle"},
    {"id": "lang:en", "title": "English", "description": "Aide en anglais"},
    {"id": "lang:mina", "title": "Mina (Gen)", "description": "Bientôt disponible"},
    {"id": "lang:ewe", "title": "Éwé", "description": "Bientôt disponible"},
]


# Les boutons de confirmation sont liés à l'aperçu courant. Un ancien bouton
# resté dans l'historique WhatsApp ne doit jamais agir sur une opération plus
# récente : son identifiant contient donc l'identifiant du pending.
def build_confirmation_buttons(pending_id: str) -> list[dict]:
    return [
        {"id": f"confirm:{pending_id}:confirm", "title": "Confirmer"},
        {"id": f"confirm:{pending_id}:modify", "title": "Modifier"},
        {"id": f"confirm:{pending_id}:cancel", "title": "Annuler"},
    ]


def build_cancellation_buttons(pending_id: str) -> list[dict]:
    return [
        {"id": f"cancel:{pending_id}:confirm", "title": "Confirmer"},
        {"id": f"cancel:{pending_id}:cancel", "title": "Annuler"},
    ]


# Boutons liés à un pending : « prefix:pending_id:action ». L'action est
# ramenée aux chiffres historiques 1/2/3 une fois l'appartenance vérifiée.
_INTERACTIVE_ACTION_RE = re.compile(
    r"^\s*(confirm|cancel):([^:\s]+):(confirm|modify|cancel)[\s!.,?]*$",
    re.IGNORECASE,
)
_LEGACY_INTERACTIVE_ACTION_IDS = frozenset({"confirm", "modify", "cancel"})
_ACTION_TO_TEXT = {"confirm": "1", "modify": "2", "cancel": "3"}


def _interactive_action(text: str) -> tuple[str, str] | None:
    match = _INTERACTIVE_ACTION_RE.fullmatch(text or "")
    if match is None:
        return None
    return match.group(2), _ACTION_TO_TEXT[match.group(3).lower()]
