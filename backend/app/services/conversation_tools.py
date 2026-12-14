"""Catalogue fermé d'outils métier en lecture seule.

Le planificateur conversationnel ne reçoit jamais d'accès direct aux données :
il choisit un nom d'outil dans ce catalogue et fournit des arguments validés.
L'exécution est déterministe, côté backend, avec un ``business_id`` injecté
depuis la session authentifiée. Aucun outil d'écriture financière n'est exposé.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.merchant import Business, FinancialAccount
from app.services import business_advisor as advisor
from app.services.financial_account_service import get_account_balances
from app.services.financial_calendar import business_today
from app.services.receivable_rules import receivable_remaining
from app.services.stock_service import is_low_stock

logger = logging.getLogger(__name__)

PeriodName = Literal[
    "today",
    "yesterday",
    "current_week",
    "last_week",
    "current_month",
    "last_month",
]

_PERIOD_TO_ADVISOR = {
    "today": "today",
    "yesterday": "yesterday",
    "current_week": "week",
    "last_week": "last_week",
    "current_month": "month",
    "last_month": "last_month",
}


class ToolValidationError(ValueError):
    """Arguments d'outil invalides ou plan hors contrat."""


class UnknownToolError(ToolValidationError):
    """Nom d'outil absent du catalogue fermé."""


class ToolCall(BaseModel):
    """Appel d'outil demandé par le planificateur (jamais de business_id)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class PeriodArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: PeriodName = "current_week"


class PeriodLimitArgs(PeriodArgs):
    limit: int = Field(default=5, ge=1, le=10)


class LimitArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=5, ge=1, le=10)


class ReceivablesArgs(LimitArgs):
    """Créances clients : filtre OPTIONNEL par nom de client.

    ``customer`` absent (ou vide) = liste de tous les débiteurs. Renseigné
    (ex. « Combien doit Thandi ? ») = solde de ce seul client. Le nom vient
    du message de l'utilisateur ; il n'ouvre aucun accès hors du commerce
    (``business_id`` reste injecté par le serveur).
    """

    customer: str | None = Field(default=None, max_length=80)

    @field_validator("customer", mode="before")
    @classmethod
    def _single_line_customer(cls, value):
        """Un nom = une ligne : les sauts de ligne/controles sont neutralisés.

        Le nom est réaffiché tel quel dans la réponse (« Je ne trouve pas de
        client nommé « X » ») : sans ce nettoyage, un nom multi-lignes
        pourrait simuler des lignes de réponse supplémentaires.
        """
        if value is None or not isinstance(value, str):
            return value
        cleaned = re.sub(r"\s+", " ", value)
        cleaned = "".join(char for char in cleaned if char.isprintable())
        return cleaned.strip() or None


class CompareArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: Literal["sales", "expenses", "cash_flow"] = "sales"
    period: PeriodName = "current_week"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[Session, str, BaseModel], dict[str, Any]]


def _business(db: Session, business_id: str) -> Business:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    return business


def _period_bounds(
    db: Session, business_id: str, period: str
) -> tuple[date, date, str]:
    business = _business(db, business_id)
    today = business_today(business)
    start, end, _prev_start, _prev_end, label, _prev_label = advisor.comparison_pair(
        _PERIOD_TO_ADVISOR.get(period, "week"), today
    )
    return start, end, label


def _activity_dict(activity: advisor.PeriodActivity) -> dict[str, Any]:
    return {
        "start": activity.start.isoformat(),
        "end": activity.end.isoformat(),
        "sales": activity.sales,
        "cash_sales": activity.cash_sales,
        "mobile_sales": activity.mobile_sales,
        "credit_sales": activity.credit_sales,
        "repayments": activity.repayments,
        "expenses": activity.expenses,
        "stock_purchases": activity.stock,
        "supplier_payments": activity.supplier,
        "personal_withdrawals": activity.withdrawals,
        "inflow": activity.inflow,
        "outflow": activity.outflow,
        "transactions": activity.transactions,
    }


def _sales_summary(db: Session, business_id: str, args: PeriodArgs) -> dict[str, Any]:
    start, end, label = _period_bounds(db, business_id, args.period)
    activity = advisor.period_activity(
        db, business_id=business_id, start=start, end=end
    )
    return {"period": label, **_activity_dict(activity)}


def _expenses_summary(db: Session, business_id: str, args: PeriodArgs) -> dict[str, Any]:
    start, end, label = _period_bounds(db, business_id, args.period)
    activity = advisor.period_activity(
        db, business_id=business_id, start=start, end=end
    )
    total = activity.expenses + activity.stock + activity.supplier
    return {
        "period": label,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "operating_expenses": activity.expenses,
        "stock_purchases": activity.stock,
        "supplier_payments": activity.supplier,
        "personal_withdrawals": activity.withdrawals,
        "total_expenses": total,
    }


def _cash_flow(db: Session, business_id: str, args: PeriodArgs) -> dict[str, Any]:
    start, end, label = _period_bounds(db, business_id, args.period)
    inflow, outflow, net = advisor.cash_movement(
        db, business_id=business_id, start=start, end=end
    )
    return {
        "period": label,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "inflow": inflow,
        "outflow": outflow,
        "net": net,
    }


def _account_balances(db: Session, business_id: str, _args: BaseModel) -> dict[str, Any]:
    balances = get_account_balances(db, business_id)
    accounts = list(
        db.execute(
            select(FinancialAccount)
            .where(FinancialAccount.business_id == business_id)
            .order_by(FinancialAccount.created_at.asc())
        )
        .scalars()
        .all()
    )
    rows = [
        {
            "name": account.name,
            "type": account.account_type,
            "balance": int(balances.get(account.id, account.opening_balance)),
        }
        for account in accounts
    ]
    return {
        "total": sum(row["balance"] for row in rows),
        "accounts": rows,
        "note": "Soldes théoriques calculés depuis tes opérations confirmées, pas un comptage physique.",
    }


def _receivables(
    db: Session, business_id: str, args: ReceivablesArgs
) -> dict[str, Any]:
    """Crédits ouverts agrégés PAR CLIENT (une ligne par débiteur).

    Contrat figé pour le rédacteur :
    - ``total_outstanding`` = total de TOUTES les créances ouvertes du
      commerce (jamais le seul montant filtré) ;
    - ``debtor_count`` = nombre de clients qui doivent encore de l'argent ;
    - avec ``customer`` : ``customer_found`` distingue client connu sans
      solde (``customer_outstanding`` = 0) et nom inconnu (False — ne jamais
      affirmer 0 pour ce nom) ; ``customer_ambiguous`` = nom partiel
      correspondant à plusieurs clients (chaque line reste séparément nommée) ;
    - ``items`` ne contient que les lignes affichables (tronquées à
      ``limit``), ``truncated`` dit si la liste continue.
    """
    customer_query = (args.customer or "").strip() or None
    overview = advisor.receivables_by_customer(
        db,
        business_id=business_id,
        customer_query=customer_query,
        limit=args.limit,
    )
    items = [
        {
            "customer": debt.customer_name,
            "outstanding": debt.outstanding,
            "overdue": debt.overdue_amount > 0,
            "overdue_amount": debt.overdue_amount,
            "receivable_count": debt.receivable_count,
            "nearest_due_date": (
                debt.nearest_due_date.isoformat() if debt.nearest_due_date else None
            ),
        }
        for debt in overview.debts
    ]
    result: dict[str, Any] = {
        "total_outstanding": overview.total_outstanding,
        "debtor_count": overview.debtor_count,
        "count_top": len(items),
        "truncated": overview.truncated,
        "items": items,
    }
    if customer_query is not None:
        result["queried_customer"] = customer_query
        result["customer_found"] = bool(overview.customer_found)
        result["customer_outstanding"] = overview.customer_outstanding
        result["customer_ambiguous"] = overview.customer_ambiguous
        result["customer_count"] = overview.matched_count
        if overview.matched_customers:
            result["matched_customers"] = list(overview.matched_customers)
        if overview.zero_balance_customers:
            result["zero_balance_customers"] = list(overview.zero_balance_customers)
        if overview.matched_customer_name:
            result["matched_customer"] = overview.matched_customer_name
    return result


def _top_products(db: Session, business_id: str, args: PeriodLimitArgs) -> dict[str, Any]:
    start, end, label = _period_bounds(db, business_id, args.period)
    rows = advisor.sales_breakdown(
        db, business_id=business_id, start=start, end=end, limit=args.limit
    )
    return {
        "period": label,
        "products": [
            {
                "product": name,
                "quantity": float(quantity),
                "revenue": int(revenue),
            }
            for name, quantity, revenue in rows
        ],
    }


def _top_expenses(db: Session, business_id: str, args: PeriodLimitArgs) -> dict[str, Any]:
    start, end, label = _period_bounds(db, business_id, args.period)
    rows = advisor.expense_breakdown(
        db, business_id=business_id, start=start, end=end, limit=args.limit
    )
    return {
        "period": label,
        "categories": [{"category": name, "amount": int(amount)} for name, amount in rows],
    }


def _compare_periods(db: Session, business_id: str, args: CompareArgs) -> dict[str, Any]:
    business = _business(db, business_id)
    today = business_today(business)
    (
        current_start,
        current_end,
        previous_start,
        previous_end,
        current_label,
        previous_label,
    ) = advisor.comparison_pair(_PERIOD_TO_ADVISOR.get(args.period, "week"), today)

    current = advisor.period_activity(
        db, business_id=business_id, start=current_start, end=current_end
    )
    previous = advisor.period_activity(
        db, business_id=business_id, start=previous_start, end=previous_end
    )
    if args.metric == "expenses":
        current_value = current.expenses + current.stock + current.supplier
        previous_value = previous.expenses + previous.stock + previous.supplier
    elif args.metric == "cash_flow":
        current_value = current.inflow - current.outflow
        previous_value = previous.inflow - previous.outflow
    else:
        current_value = current.sales
        previous_value = previous.sales

    delta = current_value - previous_value
    percent = round(delta / previous_value * 100, 1) if previous_value else None
    return {
        "metric": args.metric,
        "current_period": current_label,
        "previous_period": previous_label,
        "current_value": current_value,
        "previous_value": previous_value,
        "delta": delta,
        "percent": percent,
    }


def _stock_alerts(db: Session, business_id: str, args: LimitArgs) -> dict[str, Any]:
    products = list(
        db.execute(
            select(Product)
            .where(Product.business_id == business_id, Product.is_active.is_(True))
            .order_by(Product.name.asc())
        )
        .scalars()
        .all()
    )
    alerts = [
        {
            "product": product.name,
            "quantity": float(product.quantity or 0),
            "unit": product.unit,
            "threshold": float(product.low_stock_threshold or 0),
        }
        for product in products
        if is_low_stock(product)
    ][: args.limit]
    return {"low_stock": alerts, "count": len(alerts)}


def _data_quality(db: Session, business_id: str, args: PeriodArgs) -> dict[str, Any]:
    from app.services.business_intelligence_service import build_daily_report
    from app.services.weekly_summary_service import build_weekly_summary

    business = _business(db, business_id)
    today = business_today(business)
    report = build_daily_report(db, business_id=business_id, report_date=today)
    summary = build_weekly_summary(db, business_id=business_id)
    return {
        "missing_daily_fields": list(report.data_quality.missing),
        "missing_cost_count": int(report.stock.missing_cost_count),
        "missing_days": [day.isoformat() for day in summary.quality.missing_days[:7]],
        "uncategorized_transaction_count": int(
            summary.quality.uncategorized_transaction_count
        ),
    }


def _cash_gap(db: Session, business_id: str, _args: BaseModel) -> dict[str, Any]:
    rows = advisor.negative_balance_accounts(db, business_id=business_id)
    return {
        "negative_accounts": [
            {
                "account": row.account.name,
                "type": row.account.account_type,
                "theoretical_balance": int(row.theoretical_balance),
                "declared_balance": (
                    int(row.declared_balance) if row.declared_balance is not None else None
                ),
                "gap": int(row.gap) if row.gap is not None else None,
            }
            for row in rows
        ]
    }


def _business_health(db: Session, business_id: str, args: PeriodArgs) -> dict[str, Any]:
    start, end, label = _period_bounds(db, business_id, args.period)
    activity = advisor.period_activity(
        db, business_id=business_id, start=start, end=end
    )
    receivables_total, _rows = advisor.open_receivables(db, business_id=business_id)
    negative = advisor.negative_balance_accounts(db, business_id=business_id)
    return {
        "period": label,
        **_activity_dict(activity),
        "total_expenses": activity.expenses + activity.stock + activity.supplier,
        "receivables_outstanding": receivables_total,
        "negative_accounts_count": len(negative),
    }


TOOL_SPECS: dict[str, ToolSpec] = {
    "get_sales_summary": ToolSpec(
        name="get_sales_summary",
        description="Ventes, encaissements, ventes à crédit et remboursements sur une période.",
        args_model=PeriodArgs,
        handler=_sales_summary,
    ),
    "get_expenses_summary": ToolSpec(
        name="get_expenses_summary",
        description="Dépenses courantes, achats de stock, paiements fournisseurs et retraits.",
        args_model=PeriodArgs,
        handler=_expenses_summary,
    ),
    "get_cash_flow": ToolSpec(
        name="get_cash_flow",
        description="Entrées, sorties et mouvement net de trésorerie sur une période.",
        args_model=PeriodArgs,
        handler=_cash_flow,
    ),
    "get_account_balances": ToolSpec(
        name="get_account_balances",
        description="Soldes théoriques par compte (caisse, mobile money) et total.",
        args_model=LimitArgs,
        handler=_account_balances,
    ),
    "get_receivables": ToolSpec(
        name="get_receivables",
        description=(
            "Crédits clients encore dus, agrégés par client : qui doit combien, "
            "total et nombre de débiteurs. Argument optionnel customer (nom du "
            "client) pour la dette d'une personne précise, ex. « Combien doit "
            "Thandi ? » → customer=\"Thandi\"."
        ),
        args_model=ReceivablesArgs,
        handler=_receivables,
    ),
    "get_top_products": ToolSpec(
        name="get_top_products",
        description="Produits les plus vendus (quantité et chiffre d'affaires) sur une période.",
        args_model=PeriodLimitArgs,
        handler=_top_products,
    ),
    "get_top_expenses": ToolSpec(
        name="get_top_expenses",
        description="Principales catégories de dépenses sur une période.",
        args_model=PeriodLimitArgs,
        handler=_top_expenses,
    ),
    "compare_periods": ToolSpec(
        name="compare_periods",
        description="Compare les ventes, les dépenses ou la trésorerie avec la période précédente.",
        args_model=CompareArgs,
        handler=_compare_periods,
    ),
    "get_stock_alerts": ToolSpec(
        name="get_stock_alerts",
        description="Produits à stock faible ou proches de la rupture.",
        args_model=LimitArgs,
        handler=_stock_alerts,
    ),
    "get_data_quality": ToolSpec(
        name="get_data_quality",
        description="Données manquantes, opérations non catégorisées et coûts d'achat absents.",
        args_model=PeriodArgs,
        handler=_data_quality,
    ),
    "get_cash_gap": ToolSpec(
        name="get_cash_gap",
        description="Comptes au solde théorique négatif et écarts avec le solde déclaré.",
        args_model=LimitArgs,
        handler=_cash_gap,
    ),
    "get_business_health": ToolSpec(
        name="get_business_health",
        description="Vue d'ensemble : ventes, dépenses, créances et comptes négatifs.",
        args_model=PeriodArgs,
        handler=_business_health,
    ),
}


def catalog_for_prompt() -> list[dict[str, Any]]:
    """Représentation compacte du catalogue, sans logique exécutable."""
    catalog: list[dict[str, Any]] = []
    for spec in TOOL_SPECS.values():
        fields: dict[str, Any] = {}
        for name, field in spec.args_model.model_fields.items():
            description: dict[str, Any] = {"type": "string"}
            annotation = field.annotation
            if annotation is int:
                description = {"type": "integer"}
            choices = getattr(annotation, "__args__", None)
            # Enum seulement pour un Literal de chaînes : une annotation
            # optionnelle (str | None) exposerait str et NoneType, non
            # sérialisables en JSON — le catalogue casserait le planificateur.
            if choices and all(isinstance(choice, str) for choice in choices):
                description = {"type": "string", "enum": list(choices)}
            if field.default is not None:
                description["default"] = field.default
            fields[name] = description
        catalog.append(
            {
                "name": spec.name,
                "description": spec.description,
                "arguments": fields,
            }
        )
    return catalog


def execute_tool_calls(
    db: Session,
    *,
    business_id: str,
    calls: list[ToolCall],
    max_calls: int = 4,
) -> list[dict[str, Any]]:
    """Exécute les appels validés. ``business_id`` vient toujours du serveur."""
    if len(calls) > max_calls:
        raise ToolValidationError(
            f"Trop d'appels d'outils ({len(calls)} > {max_calls})."
        )
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for call in calls:
        spec = TOOL_SPECS.get(call.name)
        if spec is None:
            raise UnknownToolError(f"Outil inconnu : {call.name}")
        try:
            args = spec.args_model.model_validate(call.arguments)
        except ValidationError as exc:
            raise ToolValidationError(
                f"Arguments invalides pour {call.name}."
            ) from exc
        dedup_key = (call.name, args.model_dump_json())
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        try:
            data = spec.handler(db, business_id, args)
        except Exception as exc:  # noqa: BLE001 - un outil ne casse pas le tour
            logger.warning("Outil %s indisponible (%s)", call.name, type(exc).__name__)
            results.append(
                {"tool": call.name, "ok": False, "error": type(exc).__name__}
            )
            continue
        results.append({"tool": call.name, "ok": True, "data": data})
    return results
