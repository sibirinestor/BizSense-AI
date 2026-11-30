"""Bornes de pagination communes aux listes marchandes.

Les réponses restent des listes JSON : la compatibilité des clients existants
est conservée. Les paramètres sont optionnels, avec une taille par défaut
raisonnable et un plafond strict pour éviter qu'un historique ancien ne charge
des milliers de lignes en mémoire.
"""

from __future__ import annotations

from fastapi import Query

DEFAULT_PAGE_SIZE = 200
MAX_PAGE_SIZE = 500


def page_limit(
    limit: int = Query(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
        description="Nombre maximal d'éléments retournés.",
    ),
) -> int:
    return limit


def page_offset(
    offset: int = Query(
        default=0,
        ge=0,
        description="Nombre d'éléments à ignorer.",
    ),
) -> int:
    return offset


__all__ = ["DEFAULT_PAGE_SIZE", "MAX_PAGE_SIZE", "page_limit", "page_offset"]
