"""Calcul des soldes attendus (« argent attendu ») par compte.

La formule est documentée dans ``docs/FINANCIAL_RULES.md`` (Section « Argent
attendu ») :

.. code-block:: text

    argent attendu(compte) =
        solde de départ
        + ventes encaissées
        + remboursements reçus
        - dépenses (dont frais Mobile Money)
        - retraits personnels

Pour le total, on summe les soldes attendus des comptes (Cash + Mobile Money).
Les transferts internes ne changent pas le total des liquidités.

Ce module ne recompute pas les soldes depuis zéro : il délègue le calcul
déterministe à ``financial_integrity.compute_account_balances``, qui reste la
seule source de vérité pour les soldes théoriques, et ajoute ici les parties
liées au rapprochement (total attendu, écart par compte, écart total).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.merchant import FinancialAccount
from app.services.financial_integrity import compute_account_balances


def compute_expected_balances(
    db: Session,
    business_id: str,
    *,
    as_of: datetime | None = None,
) -> dict[str, int]:
    """Soldes attendus par compte (formule documentée ci-dessus).

    ``as_of`` borne supérieure (inclusive) sur ``occurred_at`` pour les
    opérations confirmées. Sans ``as_of``, toutes les opérations confirmées
    sont prises en compte.
    """
    return compute_account_balances(db, business_id, as_of=as_of)[0]


def compute_expected_total(
    db: Session,
    business_id: str,
    *,
    as_of: datetime | None = None,
) -> int:
    """Somme des soldes attendus des comptes de trésorerie."""
    accounts = db.execute(
        select(FinancialAccount).where(FinancialAccount.business_id == business_id)
    ).scalars().all()
    expected = compute_expected_balances(db, business_id, as_of=as_of)
    return sum(int(expected.get(account.id, account.opening_balance)) for account in accounts)
