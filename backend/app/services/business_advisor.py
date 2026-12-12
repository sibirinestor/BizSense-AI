"""Conseil commercial déterministe, fondé sur les données confirmées.

Aucun LLM, aucun appel réseau. Les faits viennent des transactions, ventes,
créances et stocks du backend. Les hypothèses sont toujours présentées comme
des pistes à vérifier, jamais comme des causes certaines.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.conversation_context import detect_period
from app.models.accounting import AccountBalanceDeclaration
from app.models.enums import SaleStatus, TransactionStatus, TransactionType
from app.models.finance import CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount
from app.models.sales import Sale, SaleLine
from app.services.activity_aggregator import aggregate_activity
from app.services.business_intelligence_service import build_daily_report
from app.services.financial_calendar import (
    business_today,
    end_of_day,
    start_of_day,
    week_bounds,
)
from app.services.financial_account_service import get_account_balances
from app.services.receivable_rules import (
    OPEN_RECEIVABLE_STATUSES,
    is_open_receivable,
    receivable_remaining,
    sum_open_receivables,
)
from app.services.sale_conversation_service import format_quantity
from app.services.weekly_summary_service import build_weekly_summary, format_fcfa


@dataclass
class PeriodActivity:
    start: date
    end: date
    sales: int
    cash_sales: int
    mobile_sales: int
    credit_sales: int
    repayments: int
    # Legacy field (unchanged semantics): expense_total + MoMo fees.
    # Prefer the named FIN-D4 buckets below in new code.
    expenses: int
    stock: int
    supplier: int
    withdrawals: int
    inflow: int
    outflow: int
    transactions: int
    # D1: CA brut - retours acceptés = CA net. `sales` remains alias of sales_net.
    sales_gross: int = 0
    returns: int = 0
    sales_net: int = 0
    # FIN-D4 named buckets from the canonical aggregator (additive).
    operating_expenses: int = 0
    mobile_money_fees: int = 0
    outgoing_refunds: int = 0
    accepted_returns: int = 0

    @property
    def sorties_professionnelles(self) -> int:
        return (
            self.operating_expenses
            + self.mobile_money_fees
            + self.stock
            + self.supplier
            + self.outgoing_refunds
            + self.accepted_returns
        )

    @property
    def sorties_totales_tresorerie(self) -> int:
        return self.sorties_professionnelles + self.withdrawals

    @property
    def collected_sales(self) -> int:
        """Ventes réellement encaissées, hors apports et transferts internes."""
        return self.cash_sales + self.mobile_sales + self.repayments


@dataclass
class Trend:
    current: int
    previous: int
    delta: int
    percent: float | None
    note: str


@dataclass
class NegativeAccountAlert:
    account: FinancialAccount
    theoretical_balance: int
    declared_balance: int | None
    gap: int | None


def _period_activity(
    db: Session, *, business: Business, start: date, end: date
) -> PeriodActivity:
    rows = list(
        db.execute(
            select(Transaction).where(
                Transaction.business_id == business.id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.occurred_at >= start_of_day(start, business),
                Transaction.occurred_at <= end_of_day(end, business),
            )
        ).scalars().all()
    )
    totals = aggregate_activity(rows)
    return PeriodActivity(
        start=start,
        end=end,
        sales=totals.sales_total,
        cash_sales=totals.cash_sales_total,
        mobile_sales=totals.mobile_money_sales_total,
        credit_sales=totals.credit_sales_total,
        repayments=totals.repayments_total,
        expenses=totals.expense_total + totals.mobile_money_fee_total,
        stock=totals.stock_purchase_total,
        supplier=totals.supplier_payment_total,
        withdrawals=totals.personal_withdrawal_total,
        inflow=totals.inflow_total,
        outflow=totals.outflow_total,
        transactions=totals.transaction_count,
        sales_gross=totals.sales_gross,
        returns=totals.returns,
        sales_net=totals.sales_total,
        operating_expenses=totals.operating_expenses,
        mobile_money_fees=totals.mobile_money_fee_total,
        outgoing_refunds=totals.outgoing_refunds,
        accepted_returns=totals.accepted_returns,
    )


def _trend(current: int, previous: int) -> Trend:
    delta = current - previous
    if previous == 0:
        return Trend(
            current=current,
            previous=previous,
            delta=delta,
            percent=None,
            note="pourcentage non calculable : la période de référence est à zéro",
        )
    return Trend(
        current=current,
        previous=previous,
        delta=delta,
        percent=round(delta / previous * 100, 1),
        note="",
    )


def _month_last_day(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def _comparison_pair(
    period: str, today: date, *, custom: tuple[date, date] | None = None
) -> tuple[date, date, date, date, str, str]:
    if custom is not None:
        start, end = custom
        length = (end - start).days + 1
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=length - 1)
        return start, end, previous_start, previous_end, "période demandée", "période précédente de même durée"

    if period == "yesterday":
        current_start = current_end = today - timedelta(days=1)
        previous_start = previous_end = today - timedelta(days=2)
        return current_start, current_end, previous_start, previous_end, "hier", "avant-hier"

    if period == "last_week":
        start, _ = week_bounds(today)
        current_start = start - timedelta(days=7)
        current_end = start - timedelta(days=1)
        previous_start = current_start - timedelta(days=7)
        previous_end = current_start - timedelta(days=1)
        return current_start, current_end, previous_start, previous_end, "semaine passée", "semaine précédente"

    if period == "last_month":
        first_current = today.replace(day=1)
        last_previous = first_current - timedelta(days=1)
        current_start = last_previous.replace(day=1)
        current_end = last_previous
        before = current_start - timedelta(days=1)
        previous_start = before.replace(day=1)
        previous_end = before
        return current_start, current_end, previous_start, previous_end, "mois dernier", "mois précédent"

    if period == "month":
        current_start = today.replace(day=1)
        current_end = today
        previous_month_end = current_start - timedelta(days=1)
        previous_start = previous_month_end.replace(day=1)
        same_day = min(today.day, previous_month_end.day)
        previous_end = previous_start.replace(day=same_day)
        return current_start, current_end, previous_start, previous_end, "ce mois", "même période du mois précédent"

    if period == "today":
        current_start = current_end = today
        previous_start = previous_end = today - timedelta(days=1)
        return current_start, current_end, previous_start, previous_end, "aujourd'hui", "hier"

    # Semaine en cours : comparaison à durée égale, même jour de la semaine.
    current_start, _ = week_bounds(today)
    current_end = today
    previous_start = current_start - timedelta(days=7)
    previous_end = current_end - timedelta(days=7)
    return current_start, current_end, previous_start, previous_end, "cette semaine", "même période de la semaine précédente"


_CUSTOM_PERIOD_RE = re.compile(
    r"\bdu\s+(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\s+au\s+(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b",
    re.IGNORECASE,
)


def _custom_period(text: str, today: date) -> tuple[date, date] | None:
    match = _CUSTOM_PERIOD_RE.search(text or "")
    if not match:
        return None
    d1, m1, y1, d2, m2, y2 = match.groups()
    year1 = int(y1) if y1 else today.year
    year2 = int(y2) if y2 else today.year
    if year1 < 100:
        year1 += 2000
    if year2 < 100:
        year2 += 2000
    try:
        start = date(year1, int(m1), int(d1))
        end = date(year2, int(m2), int(d2))
    except ValueError:
        return None
    if end < start:
        return None
    return start, end


def _format_period(start: date, end: date) -> str:
    return f"le {start.isoformat()}" if start == end else f"du {start.isoformat()} au {end.isoformat()}"


def _trend_line(label: str, current: int, previous: int) -> str:
    trend = _trend(current, previous)
    if trend.percent is None:
        return f"• {label} : {format_fcfa(current)} contre {format_fcfa(previous)} ; {trend.note}."
    direction = "hausse" if trend.delta > 0 else "baisse" if trend.delta < 0 else "stable"
    return (
        f"• {label} : {format_fcfa(current)} contre {format_fcfa(previous)} "
        f"({direction} de {format_fcfa(abs(trend.delta))}, {trend.percent:+.1f} %)."
    )


def _sales_lines(
    db: Session, *, business: Business, start: date, end: date, limit: int = 5
) -> list[tuple[str, Decimal, int]]:
    rows = db.execute(
        select(
            SaleLine.description.label("product"),
            func.sum(SaleLine.quantity).label("quantity"),
            func.sum(SaleLine.line_total).label("revenue"),
        )
        .join(Sale, Sale.id == SaleLine.sale_id)
        .where(
            SaleLine.business_id == business.id,
            Sale.business_id == business.id,
            Sale.status == SaleStatus.CONFIRMED,
            Sale.sale_date >= start_of_day(start, business),
            Sale.sale_date <= end_of_day(end, business),
        )
        .group_by(SaleLine.description)
        .order_by(func.sum(SaleLine.line_total).desc(), SaleLine.description.asc())
        .limit(limit)
    ).all()
    return [(row.product, Decimal(str(row.quantity or 0)), int(row.revenue or 0)) for row in rows]


def _expense_categories(
    db: Session, *, business: Business, start: date, end: date, limit: int = 5
) -> list[tuple[str, int]]:
    rows = list(
        db.execute(
            select(Transaction).where(
                Transaction.business_id == business.id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.type.in_(
                    [
                        TransactionType.EXPENSE,
                        TransactionType.STOCK_PURCHASE,
                        TransactionType.SUPPLIER_PAYMENT,
                    ]
                ),
                Transaction.occurred_at >= start_of_day(start, business),
                Transaction.occurred_at <= end_of_day(end, business),
            )
        ).scalars().all()
    )
    totals: dict[str, int] = {}
    for tx in rows:
        label = (tx.category or "non catégorisé").strip() or "non catégorisé"
        # Une dépense annulée inverse son effet : sa catégorie ne doit pas
        # continuer à peser dans le classement.
        sign = -1 if tx.reversal_of_id else 1
        totals[label] = totals.get(label, 0) + sign * int(tx.amount)
    return sorted(
        ((label, amount) for label, amount in totals.items() if amount > 0),
        key=lambda item: (-item[1], item[0]),
    )[:limit]


def _receivables(db: Session, *, business_id: str, limit: int = 5) -> tuple[int, list[CustomerReceivable]]:
    # Le helper central décide de l'ouverture et du montant canonique. On ne
    # filtre pas en SQL sur ``outstanding_amount > 0`` avant le helper : une
    # ligne legacy incohérente doit être exclue par la règle, pas par un
    # prédicat SQL qui la rendrait invisible au diagnostic.
    rows = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id,
                CustomerReceivable.status.in_(OPEN_RECEIVABLE_STATUSES),
            )
        ).scalars().all()
    )
    open_rows = [row for row in rows if is_open_receivable(row)]
    open_rows.sort(key=lambda row: receivable_remaining(row), reverse=True)
    return sum_open_receivables(open_rows), open_rows[:limit]


def _cash_movement(
    db: Session, *, business: Business, start: date, end: date
) -> tuple[int, int, int]:
    cash_ids = list(
        db.execute(
            select(FinancialAccount.id).where(
                FinancialAccount.business_id == business.id,
                FinancialAccount.account_type == "cash",
            )
        ).scalars().all()
    )
    if not cash_ids:
        return 0, 0, 0
    rows = list(
        db.execute(
            select(Transaction).where(
                Transaction.business_id == business.id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.account_id.in_(cash_ids),
                Transaction.occurred_at >= start_of_day(start, business),
                Transaction.occurred_at <= end_of_day(end, business),
            )
        ).scalars().all()
    )
    totals = aggregate_activity(rows)
    return totals.inflow_total, totals.outflow_total, totals.inflow_total - totals.outflow_total


def _limits(report) -> list[str]:
    limits: list[str] = []
    if report.data_quality.missing:
        limits.append("données manquantes : " + ", ".join(report.data_quality.missing))
    if report.stock.missing_cost_count:
        limits.append(
            f"{report.stock.missing_cost_count} ligne(s) sans coût d'achat : marge brute non calculable"
        )
    limits.append("le bénéfice net n'est pas calculé sans coûts complets, charges fixes et impôts")
    return limits


def _negative_accounts(
    db: Session, business: Business
) -> list[NegativeAccountAlert]:
    """Comptes au solde théorique négatif, avec le dernier solde physique déclaré."""
    balances = get_account_balances(db, business.id)
    accounts = list(
        db.execute(
            select(FinancialAccount)
            .where(FinancialAccount.business_id == business.id)
            .order_by(FinancialAccount.created_at.asc())
        ).scalars().all()
    )
    declarations = list(
        db.execute(
            select(AccountBalanceDeclaration)
            .where(AccountBalanceDeclaration.business_id == business.id)
            .order_by(
                AccountBalanceDeclaration.account_id.asc(),
                AccountBalanceDeclaration.declared_at.desc(),
                AccountBalanceDeclaration.created_at.desc(),
            )
        ).scalars().all()
    )
    latest_by_account: dict[str, AccountBalanceDeclaration] = {}
    for declaration in declarations:
        latest_by_account.setdefault(declaration.account_id, declaration)

    rows: list[NegativeAccountAlert] = []
    for account in accounts:
        balance = int(balances.get(account.id, account.opening_balance))
        if balance >= 0:
            continue
        declaration = latest_by_account.get(account.id)
        declared = int(declaration.declared_balance) if declaration else None
        rows.append(
            NegativeAccountAlert(
                account=account,
                theoretical_balance=balance,
                declared_balance=declared,
                gap=(declared - balance) if declared is not None else None,
            )
        )
    return rows


def _answer_health(db: Session, business: Business, today: date) -> str:
    current_start, current_end, previous_start, previous_end, label, previous_label = _comparison_pair("week", today)
    current = _period_activity(db, business=business, start=current_start, end=current_end)
    previous = _period_activity(db, business=business, start=previous_start, end=previous_end)
    report = build_daily_report(db, business_id=business.id, report_date=today)
    total_receivables, _ = _receivables(db, business_id=business.id)
    negative_accounts = _negative_accounts(db, business)
    low_stock = report.stock.low_stock
    # FIN-D4 : le total comparé est nommé (sorties professionnelles), pas un
    # « dépenses et achats » de composition maison.
    current_expenses = current.sorties_professionnelles
    previous_expenses = previous.sorties_professionnelles
    lines = [
        f"📊 *Ton commerce ({label}, {_format_period(current_start, current_end)})*",
        "",
        "Ce que je vois :",
        f"• Ventes : {format_fcfa(current.sales)}.",
        f"• Argent reçu : {format_fcfa(current.collected_sales)} ; ventes à crédit : {format_fcfa(current.credit_sales)}.",
        f"• Sorties professionnelles : {format_fcfa(current_expenses)} "
        f"(fonctionnement {format_fcfa(current.operating_expenses)} ; frais Mobile Money {format_fcfa(current.mobile_money_fees)} ; "
        f"stock {format_fcfa(current.stock)} ; fournisseurs {format_fcfa(current.supplier)} ; "
        f"remboursements sortants {format_fcfa(current.outgoing_refunds)} ; retours acceptés {format_fcfa(current.accepted_returns)}).",
        f"• Clients qui te doivent encore : {format_fcfa(total_receivables)}.",
    ]
    if negative_accounts:
        lines.extend(["", "⚠️ Argent attendu négatif :"])
        for alert in negative_accounts:
            kind = "caisse" if alert.account.account_type == "cash" else "Mobile Money"
            label = (
                alert.account.name
                if alert.account.name.strip().lower() == kind.lower()
                else f"{alert.account.name} ({kind})"
            )
            lines.append(
                f"• {label} : argent attendu "
                f"{format_fcfa(alert.theoretical_balance)}."
            )
            if alert.declared_balance is None:
                lines.append(
                    "  Argent réel compté : non déclaré pour l'instant."
                )
            else:
                lines.append(
                    f"  Argent réel déclaré : {format_fcfa(alert.declared_balance)} ; "
                    f"différence : {format_fcfa(alert.gap or 0)}."
                )
        lines.extend(
            [
                "• Compare les mouvements enregistrés sur ce compte avec ton comptage réel.",
                "• L'argent attendu n'est pas l'argent réellement compté : je n'affirme ni vol ni perte.",
            ]
        )
    lines.extend(["", "Évolution par rapport à la période précédente :"])
    if previous.transactions == 0:
        lines.append("• Pas encore de période précédente pour comparer.")
    else:
        lines.append(_trend_line("Ventes", current.sales, previous.sales))
        lines.append(
            _trend_line("Sorties professionnelles", current_expenses, previous_expenses)
        )
    lines.append("")
    lines.append("Causes possibles (à vérifier) :")
    if current.credit_sales:
        lines.append("• Une partie des ventes est à crédit : elle compte dans le chiffre d'affaires mais pas dans les encaissements.")
    if current_expenses > previous_expenses:
        lines.append("• La hausse des dépenses peut venir d'un achat de stock, d'un paiement fournisseur ou d'une dépense exceptionnelle ; les catégories sont à vérifier.")
    if current.sales < previous.sales:
        lines.append("• La baisse des ventes peut être liée à une période plus courte, à un jour férié ou à des ventes non enregistrées ; ce n'est pas une cause prouvée.")
    if not current.transactions:
        lines.append("• Aucune opération confirmée sur la période : je ne peux pas conclure sur une tendance.")
    lines.extend(["", "Prudence :"])
    lines.extend(f"• {item}." for item in _limits(report))
    lines.extend(["", "À surveiller :"])
    if negative_accounts:
        lines.append("• Un argent attendu négatif demande une vérification de tes mouvements.")
    if low_stock:
        lines.append("• Stock faible : " + ", ".join(item.name for item in low_stock[:4]) + ".")
    if total_receivables:
        lines.append("• Des crédits clients restent à recouvrer ; leur suivi est nécessaire.")
    if current_expenses > previous_expenses and previous_expenses:
        lines.append("• La hausse des dépenses mérite une vérification par catégorie.")
    if (
        not negative_accounts
        and not low_stock
        and not total_receivables
        and not (current_expenses > previous_expenses)
    ):
        lines.append("• Aucun signal majeur détecté dans les données disponibles.")
    lines.extend(["", "À faire :"])
    if negative_accounts:
        names = ", ".join(alert.account.name for alert in negative_accounts)
        lines.append(
            f"• Consulter les mouvements de {names} et comparer avec le solde physique compté."
        )
    if total_receivables:
        lines.append("• Relancer les clients dont la créance est échue.")
    if low_stock:
        lines.append("• Vérifier le stock des produits signalés avant de décider un réapprovisionnement.")
    lines.append("• Continue d'enregistrer tes ventes et dépenses du jour : tes prochains bilans seront plus fiables.")
    return "\n".join(lines)


def _answer_top_products(db: Session, business: Business, today: date, text: str) -> str:
    period = detect_period(text) or "week"
    start, end, _, _, label, _ = _comparison_pair(period, today)
    rows = _sales_lines(db, business=business, start=start, end=end)
    if not rows:
        return (
            f"Je ne vois aucune ligne de vente confirmée {label}. "
            "Je ne peux pas classer les produits sans données de ventes."
        )
    lines = [f"Produits qui se vendent le mieux ({label}, {_format_period(start, end)}) :"]
    for index, (product, quantity, revenue) in enumerate(rows, start=1):
        lines.append(
            f"{index}. {product} : {format_fcfa(revenue)} "
            f"({_format_product_quantity(quantity)})"
        )
    lines.extend(
        [
            "",
            "Prudence : classement basé uniquement sur les ventes confirmées, et un produit sans vente peut simplement ne pas avoir été vendu.",
            "À faire : vérifier le stock des produits en tête avant de réapprovisionner.",
        ]
    )
    return "\n".join(lines)


def _format_product_quantity(quantity: Decimal) -> str:
    unit = "unité" if quantity == 1 else "unités"
    return f"{format_quantity(quantity)} {unit}"


def _answer_top_expenses(db: Session, business: Business, today: date, text: str) -> str:
    period = detect_period(text) or "week"
    start, end, _, _, label, _ = _comparison_pair(period, today)
    rows = _expense_categories(db, business=business, start=start, end=end)
    if not rows:
        return f"Aucune dépense catégorisée {label}. Je ne peux pas identifier de poste principal."
    lines = [f"Principales dépenses ({label}, {_format_period(start, end)}) :"]
    for category, amount in rows:
        lines.append(f"• {category} : {format_fcfa(amount)}")
    lines.extend(
        [
            "",
            "Prudence : les catégories absentes ou mal renseignées ne sont pas interprétées.",
            "À faire : vérifier les justificatifs des deux premiers postes et corriger les catégories manquantes.",
        ]
    )
    return "\n".join(lines)


def _answer_trend(db: Session, business: Business, today: date, text: str, *, metric: str) -> str:
    custom = _custom_period(text, today)
    period = "custom" if custom else (detect_period(text) or "week")
    current_start, current_end, previous_start, previous_end, label, previous_label = _comparison_pair(period, today, custom=custom)
    current = _period_activity(db, business=business, start=current_start, end=current_end)
    previous = _period_activity(db, business=business, start=previous_start, end=previous_end)
    if metric == "expenses":
        current_value = current.sorties_professionnelles
        previous_value = previous.sorties_professionnelles
        metric_label = "sorties professionnelles"
    else:
        current_value = current.sales
        previous_value = previous.sales
        metric_label = "ventes"
    trend = _trend(current_value, previous_value)
    lines = [
        f"Évolution des {metric_label} ({label} contre {previous_label}) :",
        f"• Période actuelle : {format_fcfa(current_value)}.",
        f"• Période de référence : {format_fcfa(previous_value)}.",
    ]
    if trend.percent is None:
        lines.append(f"• Écart : {format_fcfa(trend.delta)} ; {trend.note}.")
    else:
        direction = "hausse" if trend.delta > 0 else "baisse" if trend.delta < 0 else "stabilité"
        lines.append(f"• Écart : {format_fcfa(abs(trend.delta))} ({direction}, {trend.percent:+.1f} %).")
    lines.extend(
        [
            "",
            "Prudence : ce sont des mouvements enregistrés, pas un bénéfice net.",
            "À faire : comparer avec les catégories ou produits concernés avant de conclure à une cause.",
        ]
    )
    return "\n".join(lines)


def _answer_receivables(db: Session, business: Business) -> str:
    total, rows = _receivables(db, business_id=business.id)
    if not rows:
        return "Aucune créance client ouverte dans les données disponibles."
    lines = [f"👥 *Qui te doit encore ?* Total : {format_fcfa(total)}.", "Principaux soldes :"]
    for row in rows:
        name = row.customer_name or "Client"
        due = f" échéance {row.due_date.date().isoformat()}" if row.due_date else " sans échéance"
        lines.append(f"• {name} : {format_fcfa(receivable_remaining(row))}{due}.")
    lines.extend(
        [
            "",
            "Prudence : un client peut avoir plusieurs créances ; le total est la somme de ses soldes ouverts.",
            "À faire : relancer en priorité les créances échues, sans modifier le montant dû.",
        ]
    )
    return "\n".join(lines)


def _answer_stock(db: Session, business: Business, today: date) -> str:
    report = build_daily_report(db, business_id=business.id, report_date=today)
    if not report.stock.low_stock:
        return "Aucun produit à stock faible détecté dans les données disponibles."
    lines = ["Produits à surveiller :"]
    for item in report.stock.low_stock:
        cover = f", couverture {item.days_of_cover} jour(s)" if item.days_of_cover is not None else ""
        lines.append(f"• {item.name} : {item.quantity} {item.unit}{cover}.")
    lines.extend(
        [
            "",
            "Prudence : une alerte de stock ne prouve pas qu'un réapprovisionnement est nécessaire tout de suite.",
            "À faire : vérifier les ventes récentes et la quantité réellement disponible avant de commander.",
        ]
    )
    return "\n".join(lines)


def _answer_weekly_changes(db: Session, business: Business, today: date) -> str:
    current_start, current_end, previous_start, previous_end, _, _ = _comparison_pair("week", today)
    current = _period_activity(db, business=business, start=current_start, end=current_end)
    previous = _period_activity(db, business=business, start=previous_start, end=previous_end)
    report = build_daily_report(db, business_id=business.id, report_date=today)
    lines = [
        f"Changements importants cette semaine ({_format_period(current_start, current_end)}) :",
        _trend_line("Ventes", current.sales, previous.sales),
        _trend_line("Sorties professionnelles", current.sorties_professionnelles, previous.sorties_professionnelles),
        _trend_line("Encaissements", current.collected_sales, previous.collected_sales),
        "",
        "À surveiller :",
    ]
    if report.stock.low_stock:
        lines.append("• Stock faible : " + ", ".join(item.name for item in report.stock.low_stock[:4]) + ".")
    total_receivables, _ = _receivables(db, business_id=business.id)
    if total_receivables:
        lines.append(f"• Créances ouvertes : {format_fcfa(total_receivables)}.")
    if not report.stock.low_stock and not total_receivables:
        lines.append("• Aucun signal majeur dans les données disponibles.")
    lines.append("")
    lines.append("Prudence : une variation n'est pas une cause ; vérifie les opérations et les périodes concernées.")
    return "\n".join(lines)


def _answer_cash_drop(db: Session, business: Business, today: date) -> str:
    current_start, current_end, previous_start, previous_end, label, previous_label = _comparison_pair("week", today)
    inflow, outflow, net = _cash_movement(db, business=business, start=current_start, end=current_end)
    prev_inflow, prev_outflow, prev_net = _cash_movement(db, business=business, start=previous_start, end=previous_end)
    balances = get_account_balances(db, business.id)
    cash_accounts = list(
        db.execute(
            select(FinancialAccount).where(
                FinancialAccount.business_id == business.id,
                FinancialAccount.account_type == "cash",
            )
        ).scalars().all()
    )
    cash_balance = sum(int(balances.get(account.id, account.opening_balance)) for account in cash_accounts)
    lines = [
        f"💰 Argent attendu en caisse : {format_fcfa(cash_balance)}.",
        f"Mouvements de caisse {label} : entrées {format_fcfa(inflow)}, sorties {format_fcfa(outflow)}, net {format_fcfa(net)}.",
        f"Référence {previous_label} : net {format_fcfa(prev_net)}.",
        "",
        "Causes possibles, à vérifier :",
        "• Des dépenses, achats de stock ou retraits pour toi peuvent avoir réduit la caisse.",
        "• Une vente à crédit n'entre pas en caisse tant qu'elle n'est pas encaissée.",
        "• Une opération oubliée ou mal classée peut fausser l'argent attendu.",
        "",
        "Prudence : l'argent attendu n'est pas l'argent réel compté lors d'une clôture.",
        "À faire : comparer avec ton comptage réel et vérifier les sorties de la période.",
    ]
    return "\n".join(lines)


def _answer_data_quality(db: Session, business: Business, today: date) -> str:
    report = build_daily_report(db, business_id=business.id, report_date=today)
    summary = build_weekly_summary(db, business_id=business.id)
    lines = ["Informations à mieux enregistrer :"]
    if report.data_quality.missing:
        lines.append("• Données manquantes du jour : " + ", ".join(report.data_quality.missing) + ".")
    if summary.quality.missing_days:
        lines.append("• Jours sans clôture ou sans données : " + ", ".join(day.isoformat() for day in summary.quality.missing_days[:7]) + ".")
    if summary.quality.uncategorized_transaction_count:
        lines.append(f"• {summary.quality.uncategorized_transaction_count} opération(s) sans catégorie.")
    if report.stock.missing_cost_count:
        lines.append(f"• {report.stock.missing_cost_count} ligne(s) vendue(s) sans coût d'achat : la marge ne peut pas être calculée.")
    if not lines[1:]:
        lines.append("• Les données disponibles semblent suffisantes ; continuez à enregistrer chaque vente et dépense.")
    lines.extend(
        [
            "",
            "Pourquoi c'est utile : sans coût d'achat, la marge reste inconnue ; sans catégorie, les dépenses sont difficiles à expliquer.",
            "À faire : renseigner les coûts d'achat et les catégories des prochaines opérations.",
        ]
    )
    return "\n".join(lines)


_TOPIC_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("health", re.compile(r"\bcomment (?:va|se porte)\b|\bsant[ée] de mon commerce\b|\bsituation de mon commerce\b|\bpoint sur mon commerce\b|\bça va\b|\bca va\b", re.I)),
    ("top_products", re.compile(r"\bmeilleurs? produits?\b|\btop produits?\b|\bproduits? .*mieux\b|\bproduits? .*marchent\b|\bproduit .*se vend\b|\barticle .*se vend\b", re.I)),
    ("top_expenses", re.compile(r"\bprincipales? d[ée]penses?\b|\bpostes? de d[ée]pense\b|\bd[ée]penses? .*p[èe]sent\b|\bd[ée]penses? .*plus\b|\bo[ùu] part mon argent\b", re.I)),
    ("sales_trend", re.compile(r"\bventes? .*(?:augment|progress|grimp|[ée]volu)|\b[ée]volution des ventes\b", re.I)),
    ("expenses_trend", re.compile(r"\bd[ée]penses? .*(?:augment|progress|grimp|[ée]volu)|\b[ée]volution des d[ée]penses\b", re.I)),
    ("receivables", re.compile(r"\bclients? .*doivent|\bclients? .*dettes?\b|\bqui me doit\b|\bcr[ée]ances?\b|\bdettes? clients?\b|\bimpay[ée]s?\b", re.I)),
    ("stock", re.compile(r"\bproduits? .*surveiller|\bproduits? .*attention\b|\bstock faible\b|\brupture\b|\bmanque de stock\b|\bplus de stock\b", re.I)),
    ("weekly_changes", re.compile(r"\bchangements? importants?\b|\bmouvements? importants?\b|\bqu'est-ce qui a chang[ée]\b", re.I)),
    ("cash_drop", re.compile(r"\bsolde de caisse\b.*diminu|\bcaisse\b.*baiss", re.I)),
    ("data_quality", re.compile(r"\binformations? .*(?:mieux enregistrer|manqu|compl[ée]ter)|\bdonn[ée]es? .*(?:manqu|compl[ée]ter)", re.I)),
)


def detect_business_topic(text: str | None) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    for topic, pattern in _TOPIC_PATTERNS:
        if pattern.search(cleaned):
            return topic
    return None


def answer_business_intelligence(
    db: Session, *, business_id: str, text: str, today: date | None = None
) -> str | None:
    business = db.get(Business, business_id)
    if business is None:
        return None
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    today = today or business_today(business)
    # Les questions de diagnostic (« pourquoi ma caisse baisse », « écart de
    # caisse », « créances en retard ») reçoivent une lecture structurée :
    # observation, preuves, causes possibles, confiance, limites et action.
    # Import local : le moteur de diagnostic s'appuie lui-même sur ce module.
    from app.services.business_reasoning_service import (
        build_diagnostic,
        detect_diagnostic_kind,
    )

    diagnostic_kind = detect_diagnostic_kind(cleaned)
    if diagnostic_kind is not None:
        diagnostic = build_diagnostic(
            db, business_id=business_id, kind=diagnostic_kind, today=today
        )
        if diagnostic is not None:
            return diagnostic.as_message()

    topic = detect_business_topic(cleaned)
    if topic == "health":
        return _answer_health(db, business, today)
    if topic == "top_products":
        return _answer_top_products(db, business, today, cleaned)
    if topic == "top_expenses":
        return _answer_top_expenses(db, business, today, cleaned)
    if topic == "sales_trend":
        return _answer_trend(db, business, today, cleaned, metric="sales")
    if topic == "expenses_trend":
        return _answer_trend(db, business, today, cleaned, metric="expenses")
    if topic == "receivables":
        return _answer_receivables(db, business)
    if topic == "stock":
        return _answer_stock(db, business, today)
    if topic == "weekly_changes":
        return _answer_weekly_changes(db, business, today)
    if topic == "cash_drop":
        return _answer_cash_drop(db, business, today)
    if topic == "data_quality":
        return _answer_data_quality(db, business, today)
    return None


# --- API publique pour le planificateur conversationnel ---------------------
# Ces fonctions exposent les calculs déterministes déjà utilisés par le conseil
# métier, sans en réécrire la logique. Elles sont en lecture seule et exigent
# toujours un ``business_id`` résolu côté serveur.


def period_activity(
    db: Session, *, business_id: str, start: date, end: date
) -> PeriodActivity:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    return _period_activity(db, business=business, start=start, end=end)


def comparison_pair(
    period: str, today: date, *, custom: tuple[date, date] | None = None
) -> tuple[date, date, date, date, str, str]:
    return _comparison_pair(period, today, custom=custom)


def sales_breakdown(
    db: Session, *, business_id: str, start: date, end: date, limit: int = 5
) -> list[tuple[str, Decimal, int]]:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    return _sales_lines(db, business=business, start=start, end=end, limit=limit)


def expense_breakdown(
    db: Session, *, business_id: str, start: date, end: date, limit: int = 5
) -> list[tuple[str, int]]:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    return _expense_categories(db, business=business, start=start, end=end, limit=limit)


def open_receivables(
    db: Session, *, business_id: str, limit: int = 5
) -> tuple[int, list[CustomerReceivable]]:
    return _receivables(db, business_id=business_id, limit=limit)


def negative_balance_accounts(
    db: Session, *, business_id: str
) -> list[NegativeAccountAlert]:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    return _negative_accounts(db, business=business)


def cash_movement(
    db: Session, *, business_id: str, start: date, end: date
) -> tuple[int, int, int]:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    return _cash_movement(db, business=business, start=start, end=end)
