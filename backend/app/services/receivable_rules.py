"""Règles pures de lecture des créances clients (P0-1 / D3).

Ce module est volontairement sans accès base de données et sans effet de
bord : il classe des lignes déjà chargées (`CustomerReceivable`) ou des
valeurs brutes, et ne modifie jamais la source. La vérité du montant restant
est `outstanding_amount` ; `Sale.amount_due` n’est jamais consulté ici.

Statuts canoniques ouverts : ``open`` et ``partially_paid``.
``partial`` est conservé uniquement comme alias legacy de lecture (G1) :
aucun code ne doit l’écrire.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

CANONICAL_OPEN_RECEIVABLE_STATUSES = ("open", "partially_paid")
LEGACY_OPEN_RECEIVABLE_STATUSES = ("partial",)
OPEN_RECEIVABLE_STATUSES = CANONICAL_OPEN_RECEIVABLE_STATUSES + LEGACY_OPEN_RECEIVABLE_STATUSES
SETTLED_RECEIVABLE_STATUS = "settled"

_KNOWN_STATUSES = frozenset(OPEN_RECEIVABLE_STATUSES + (SETTLED_RECEIVABLE_STATUS,))

_MISSING = object()


@dataclass(frozen=True)
class ReceivableAssessment:
    """Diagnostic de lecture d’une créance, sans aucune écriture."""

    status: str | None
    source_outstanding_amount: int | None
    canonical_remaining_amount: int
    is_open: bool
    is_settled: bool
    is_inconsistent: bool
    reason: str


def normalize_receivable_status(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized or None


def _coerce_outstanding_amount(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else None
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    return None


def assess_receivable_state(status: Any, outstanding_amount: Any) -> ReceivableAssessment:
    """Classe une créance depuis son statut et son montant restant bruts.

    Un montant absent ou non interprétable n’est jamais remplacé par une
    valeur inventée : `source_outstanding_amount` reste `None` et la
    contribution canonique est nulle (exclusion), avec un motif explicite.
    """
    normalized_status = normalize_receivable_status(status)
    source_amount = _coerce_outstanding_amount(outstanding_amount)

    def done(
        *,
        is_open: bool,
        is_settled: bool,
        is_inconsistent: bool,
        reason: str,
        canonical: int = 0,
    ) -> ReceivableAssessment:
        return ReceivableAssessment(
            status=normalized_status,
            source_outstanding_amount=source_amount,
            canonical_remaining_amount=canonical,
            is_open=is_open,
            is_settled=is_settled,
            is_inconsistent=is_inconsistent,
            reason=reason,
        )

    if source_amount is None:
        return done(
            is_open=False,
            is_settled=normalized_status == SETTLED_RECEIVABLE_STATUS,
            is_inconsistent=True,
            reason="missing_or_invalid_outstanding_amount",
        )
    if source_amount < 0:
        return done(
            is_open=False,
            is_settled=normalized_status == SETTLED_RECEIVABLE_STATUS,
            is_inconsistent=True,
            reason="negative_outstanding_amount",
        )
    if normalized_status is None:
        return done(
            is_open=False,
            is_settled=False,
            is_inconsistent=True,
            reason="missing_or_invalid_status",
        )
    if normalized_status in OPEN_RECEIVABLE_STATUSES:
        if source_amount > 0:
            return done(
                is_open=True,
                is_settled=False,
                is_inconsistent=False,
                reason=(
                    "open_legacy_alias"
                    if normalized_status in LEGACY_OPEN_RECEIVABLE_STATUSES
                    else "open_canonical"
                ),
                canonical=source_amount,
            )
        return done(
            is_open=False,
            is_settled=False,
            is_inconsistent=True,
            reason="open_status_with_zero_outstanding",
        )
    if normalized_status == SETTLED_RECEIVABLE_STATUS:
        if source_amount == 0:
            return done(
                is_open=False,
                is_settled=True,
                is_inconsistent=False,
                reason="settled_zero",
            )
        return done(
            is_open=False,
            is_settled=True,
            is_inconsistent=True,
            reason="settled_with_positive_outstanding",
        )
    return done(
        is_open=False,
        is_settled=False,
        is_inconsistent=True,
        reason="unknown_status",
    )


def _row_value(row: Any, field: str) -> Any:
    if isinstance(row, Mapping):
        return row.get(field, _MISSING)
    return getattr(row, field, _MISSING)


def assess_receivable(row: Any) -> ReceivableAssessment:
    """Classe une ligne de créance (ORM ou mapping équivalent), en lecture seule."""
    status = _row_value(row, "status")
    outstanding = _row_value(row, "outstanding_amount")
    return assess_receivable_state(
        None if status is _MISSING else status,
        None if outstanding is _MISSING else outstanding,
    )


def is_open_receivable(row: Any) -> bool:
    return assess_receivable(row).is_open


def receivable_remaining(row: Any) -> int:
    """Contribution canonique au reste à recouvrer (0 si fermée/incohérente)."""
    return assess_receivable(row).canonical_remaining_amount


def has_inconsistent_receivable_state(row: Any) -> bool:
    """Diagnostic technique des combinaisons exclues des encours (G3)."""
    return assess_receivable(row).is_inconsistent


def sum_open_receivables(rows: Any) -> int:
    return sum(receivable_remaining(row) for row in rows)


# ---------------------------------------------------------------------------
# Échéances (FIN-DATE/FIN-D5, recommandation PROPOSÉE du registre produit).
#
# Convention unique, en dates du commerce (``business_today`` fourni par
# l'appelant via les helpers de ``financial_calendar``) :
#   * en retard  <=> due_date présente et due_date < business_today ;
#   * dû aujourd'hui <=> due_date == business_today ;
#   * les deux ensembles sont disjoints, et une créance sans échéance
#     n'est ni l'un ni l'autre.
# La comparaison porte sur la date (pas sur l'instant) afin qu'une échéance
# de ce jour ne soit jamais comptée « en retard » dès le matin.
# ---------------------------------------------------------------------------


def receivable_due_date(row: Any) -> date | None:
    """Date d'échéance d'une ligne (ORM ou mapping), ou ``None`` si absente."""
    value = _row_value(row, "due_date")
    if value is _MISSING or value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).date()
        return value.date()
    if isinstance(value, date):
        return value
    return None


def receivable_due_bucket(row: Any, business_today_date: date) -> str:
    """``overdue`` | ``due_today`` | ``upcoming`` | ``no_due_date``."""
    due = receivable_due_date(row)
    if due is None:
        return "no_due_date"
    if due < business_today_date:
        return "overdue"
    if due == business_today_date:
        return "due_today"
    return "upcoming"


def is_overdue_receivable(row: Any, business_today_date: date) -> bool:
    return receivable_due_bucket(row, business_today_date) == "overdue"


def is_due_today_receivable(row: Any, business_today_date: date) -> bool:
    return receivable_due_bucket(row, business_today_date) == "due_today"
