"""Règles explicites de complétude des bilans de rapprochement.

Les règles sont documentées dans ``docs/FINANCIAL_RULES.md`` (Section « Règles
de complétude des bilans »). Elles sont implémentées ici de manière explicite
et documentée — sans seuil arbitraire.
"""

from __future__ import annotations

from datetime import date

from app.models.enums import ReconciliationCompleteness


def _has_data(accounts: list[dict]) -> bool:
    return any(row["declared_balance"] is not None for row in accounts)


def assess_completeness(
    *,
    period_dates: list[date],
    transaction_count: int,
    accounts: list[dict],
    missing_days: list[date],
    unassigned_transaction_count: int,
) -> tuple[ReconciliationCompleteness, list[str]]:
    """Évalue le statut de complétude d'un bilan.

    Règles explicites (voir docs/FINANCIAL_RULES.md) :

    1. INSUFFISANT si : aucune opération confirmée dans la période, ou tous les
       soldes attendus sont nuls, ou aucune donnée déclarée n'est disponible.
    2. PARTIEL si : certaines opérations manquent (jours sans opération
       confirmée, opérations non confirmées) ou certains comptes n'ont pas de
       déclaration dans la période.
    3. COMPLET sinon : toutes les opérations de la période sont confirmées,
       chaque compte a une déclaration et il n'y a ni jour sans opération ni
       opération non confirmée.
    """
    if transaction_count == 0:
        return (
            ReconciliationCompleteness.INSUFFICIENT,
            ["Aucune opération confirmée n'a été enregistrée dans cette période."],
        )

    all_expected_zero = all(row["expected_balance"] == 0 for row in accounts)
    if all_expected_zero:
        return (
            ReconciliationCompleteness.INSUFFICIENT,
            ["Tous les soldes attendus sont nuls : les opérations n'écartent rien."],
        )

    if not _has_data(accounts):
        return (
            ReconciliationCompleteness.INSUFFICIENT,
            [
                "Aucun solde réel n'a encore été déclaré : "
                "déclarez les soldes sur l'écran « Rapprochement » pour obtenir un bilan."
            ],
        )

    missing_days = [day for day in missing_days if day in set(period_dates)]
    accounts_without_declaration = [row["name"] for row in accounts if row["declared_balance"] is None]
    reasons: list[str] = []
    if missing_days:
        reasons.append(
            "Jour(s) sans opération confirmée : "
            + ", ".join(day.isoformat() for day in sorted(missing_days)) + "."
        )
    if unassigned_transaction_count:
        reasons.append(
            f"{unassigned_transaction_count} opération(s) sans compte associé : "
            "leur effet n'est pas affecté à un compte."
        )
    if accounts_without_declaration:
        reasons.append(
            "Compte(s) sans solde réel déclaré : " + ", ".join(accounts_without_declaration) + "."
        )

    if reasons:
        return ReconciliationCompleteness.PARTIAL, reasons
    return ReconciliationCompleteness.COMPLETE, []
