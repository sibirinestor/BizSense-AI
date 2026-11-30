"""Abstraction du fournisseur d'analyse financière.

Cette couche ne calcule aucun montant et n'écrit jamais en base. Elle reçoit un
snapshot déjà construit par le backend, le minimise, puis délègue l'appel au
fournisseur configuré. Le futur service d'orchestration ne dépendra que de cette
interface, jamais d'un fournisseur concret.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.schemas.financial_analysis import FinancialSnapshot


class FinancialAnalysisError(RuntimeError):
    """Erreur contrôlée de la couche d'analyse financière."""

    code = "financial_analysis_error"


class FinancialAnalysisUnavailable(FinancialAnalysisError):
    """Le fournisseur est désactivé, mal configuré ou temporairement indisponible."""

    code = "provider_unavailable"


class FinancialAnalysisConfigurationError(FinancialAnalysisUnavailable):
    """Configuration incomplète ou invalide, sans jamais exposer de secret."""

    code = "configuration_error"


class FinancialAnalysisDisabled(FinancialAnalysisUnavailable):
    """Aucun fournisseur externe n'est activé."""

    code = "provider_disabled"


class FinancialAnalysisAuthenticationError(FinancialAnalysisUnavailable):
    """Le fournisseur a refusé l'authentification."""

    code = "authentication_error"


class FinancialAnalysisRateLimited(FinancialAnalysisUnavailable):
    """Le fournisseur impose une limite de débit."""

    code = "rate_limited"


class FinancialAnalysisPaymentRequired(FinancialAnalysisUnavailable):
    """Le solde ou le moyen de paiement du fournisseur est insuffisant."""

    code = "payment_required"


class FinancialAnalysisTimeout(FinancialAnalysisUnavailable):
    """Le fournisseur n'a pas répondu dans le délai configuré."""

    code = "timeout"


class FinancialAnalysisInvalidResponse(FinancialAnalysisError):
    """La réponse du fournisseur n'est pas un objet JSON exploitable."""

    code = "invalid_response"


@dataclass(frozen=True)
class FinancialAnalysisResult:
    """Sortie brute validée comme objet JSON, avant validation métier B3."""

    provider: str
    model: str
    payload: dict[str, Any]
    provider_request_id: str | None = None
    usage: dict[str, Any] | None = None
    routing: dict[str, Any] | None = None
    fallback_used: bool = False


class FinancialAnalysisProvider(Protocol):
    """Interface commune à tous les fournisseurs d'analyse financière."""

    name: str

    async def analyze(self, snapshot: FinancialSnapshot) -> FinancialAnalysisResult:
        """Analyse un snapshot financier sans modifier les données métier."""
        ...


def minimize_snapshot_for_provider(snapshot: FinancialSnapshot) -> dict[str, Any]:
    """Construit la seule vue du snapshot autorisée vers un fournisseur externe.

    Sont exclus : identifiants internes, noms de comptes, identités clients,
    coordonnées, notes libres, catégories et descriptions de transactions, ainsi
    que le détail des transactions. Le fournisseur ne reçoit que les agrégats,
    les soldes et les références globales calculés par le backend.
    """

    period = {
        "start_date": snapshot.period.start_date.isoformat(),
        "end_date": snapshot.period.end_date.isoformat(),
        "days": snapshot.period.days,
        "timezone": snapshot.period.timezone,
    }
    close = {
        "close_date": snapshot.close.close_date.isoformat(),
        "account_type": snapshot.close.account_type,
        "theoretical_balance": snapshot.close.theoretical_balance,
        "declared_balance": snapshot.close.declared_balance,
        "difference": snapshot.close.difference,
        "difference_definition": snapshot.close.difference_definition,
        "currency": snapshot.close.currency,
        "status": snapshot.close.status,
    }
    accounts = [
        {
            "account_type": account.account_type,
            "currency": account.currency,
            "opening_balance": account.opening_balance,
            "theoretical_balance": account.theoretical_balance,
            "declared_balance": account.declared_balance,
            "difference": account.difference,
            "declared_at": (
                account.declared_at.isoformat() if account.declared_at is not None else None
            ),
        }
        for account in snapshot.accounts
    ]
    activity = {
        "transaction_count": snapshot.activity.transaction_count,
        "cash_sales_total": snapshot.activity.cash_sales_total,
        "mobile_money_sales_total": snapshot.activity.mobile_money_sales_total,
        "credit_sales_total": snapshot.activity.credit_sales_total,
        "sales_total": snapshot.activity.sales_total,
        "repayments_total": snapshot.activity.repayments_total,
        "expense_total": snapshot.activity.expense_total,
        "stock_purchase_total": snapshot.activity.stock_purchase_total,
        "supplier_payment_total": snapshot.activity.supplier_payment_total,
        "personal_withdrawal_total": snapshot.activity.personal_withdrawal_total,
        "internal_transfer_total": snapshot.activity.internal_transfer_total,
        "inflow_total": snapshot.activity.inflow_total,
        "outflow_total": snapshot.activity.outflow_total,
        "net_treasury_delta": snapshot.activity.net_treasury_delta,
        "by_type": [
            aggregate.model_dump(mode="json") for aggregate in snapshot.activity.by_type
        ],
        "daily": [day.model_dump(mode="json") for day in snapshot.activity.daily],
        # Le détail des transactions est volontairement absent : les agrégats
        # suffisent à l'analyse et évitent d'envoyer des textes libres.
    }
    safe_references = {
        key: value
        for key, value in snapshot.references.items()
        if key.startswith(("close.", "period.", "receivables."))
    }

    return {
        "schema_version": snapshot.schema_version,
        "currency": snapshot.currency,
        "timezone": snapshot.timezone,
        "period": period,
        "close": close,
        "accounts": accounts,
        "activity": activity,
        "receivables": snapshot.receivables.model_dump(mode="json"),
        "quality": snapshot.quality.model_dump(mode="json"),
        "references": dict(sorted(safe_references.items())),
    }
