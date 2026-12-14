from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Product
from app.models.finance import CustomerReceivable, Transaction
from app.models.sales import Sale
from app.models.merchant import Business, FinancialAccount
from app.models.accounting import DailyAccountClose
from app.schemas.intelligence import (
    CategoryAmount,
    CollectionReport,
    DailyAdvice,
    DailyReport,
    DataQualityReport,
    ExpenseReport,
    FinancialReport,
    LowStockAlert,
    PeriodReport,
    ProductAmount,
    ReceivableReport,
    SalesReport,
    StockReport,
)
from app.services.activity_aggregator import aggregate_activity
from app.services.financial_account_service import get_account_balances
from app.services.financial_calendar import (
    business_now,
    business_today,
    end_of_day,
    start_of_day,
)
from app.services.notification_service import create_notification
from app.services.receivable_rules import (
    is_due_today_receivable,
    is_open_receivable,
    is_overdue_receivable,
    receivable_remaining,
)
from app.services.weekly_summary_service import build_weekly_summary, summary_as_text


def _business(db: Session, business_id: str) -> Business:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Commerce introuvable.")
    return business


def _transactions(db: Session, business_id: str, start: datetime, end: datetime) -> list[Transaction]:
    return list(
        db.execute(
            select(Transaction).where(
                Transaction.business_id == business_id,
                Transaction.status == "confirmed",
                Transaction.occurred_at >= start,
                Transaction.occurred_at <= end,
            )
        ).scalars().all()
    )


def _sales(db: Session, business_id: str, start: datetime, end: datetime) -> list[Sale]:
    return list(
        db.execute(
            select(Sale)
            .options(selectinload(Sale.lines))
            .where(
                Sale.business_id == business_id,
                Sale.status == "confirmed",
                Sale.sale_date >= start,
                Sale.sale_date <= end,
            )
        ).scalars().all()
    )


def _sales_totals(sales: list[Sale]) -> tuple[int, int, int, int, int]:
    revenue = sum(int(s.total_amount or 0) for s in sales)
    cash = sum(int(s.amount_paid or 0) for s in sales if s.payment_method == "cash")
    mobile = sum(int(s.amount_paid or 0) for s in sales if s.payment_method == "mobile_money")
    credit = sum(int(s.amount_due or 0) for s in sales)
    collected = cash + mobile
    return revenue, cash, mobile, credit, collected


_SALE_TRANSACTION_TYPES = {
    "cash_sale",
    "mobile_money_sale",
    "credit_sale",
}

def _revenue_split(
    sales: list[Sale], transactions: list[Transaction]
) -> tuple[int, int, int]:
    """Return D1 `(sales_gross, returns, sales_net)` without double counting.

    `Sale` rows and transactions sharing `sale_id` are one commercial sale.
    Confirmed `Sale` totals already reflect discounts. Standalone sale
    transactions without `sale_id` are counted separately. Only sale reversals
    add to `returns`; remboursement, transfers, owner contributions, expenses,
    supplier payments and receivable-only movements never do.
    """
    sale_ids = {sale.id for sale in sales}
    sales_gross = sum(int(sale.total_amount or 0) for sale in sales)
    returns = 0
    for tx in transactions:
        raw_type = tx.type
        tx_type_value = raw_type.value if hasattr(raw_type, "value") else str(raw_type)
        raw_amount = int(tx.amount)
        normalized_category = (tx.category or "").strip().lower().replace(" ", "_")
        if tx_type_value == "expense" and normalized_category == "retour_vente":
            # Accepted return + payback event in this codebase uses
            # `EXPENSE retour_vente`; it reduces CA net once and is not an
            # operating `remboursement_sortant`. Reversal removes the return.
            returns += raw_amount if not tx.reversal_of_id else -raw_amount
            continue
        if tx_type_value not in _SALE_TRANSACTION_TYPES:
            continue
        if tx.reversal_of_id:
            returns += raw_amount
        elif getattr(tx, "sale_id", None) and str(tx.sale_id) in sale_ids:
            continue
        elif getattr(tx, "sale_id", None):
            # A sale-linked transaction whose `Sale` row is outside this period
            # or not loaded must not be counted as a standalone sale in-period.
            continue
        else:
            sales_gross += raw_amount
    sales_net = sales_gross - returns
    return sales_gross, returns, sales_net


def _pct(current: int, previous: int | None) -> float | None:
    if previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def _top_products(sales: list[Sale]) -> list[ProductAmount]:
    buckets: dict[str, dict[str, Any]] = defaultdict(lambda: {"quantity": Decimal("0"), "revenue": 0})
    for sale in sales:
        for line in sale.lines:
            key = line.description or "Produit"
            buckets[key]["quantity"] += Decimal(str(line.quantity or 0))
            buckets[key]["revenue"] += int(line.line_total or 0)
    result = [
        ProductAmount(description=name, quantity=data["quantity"], revenue=data["revenue"])
        for name, data in buckets.items()
    ]
    result.sort(key=lambda item: item.revenue, reverse=True)
    return result[:8]


def _missing_cost_count(sales: list[Sale]) -> int:
    count = 0
    for sale in sales:
        for line in sale.lines:
            if line.cost_price_snapshot is None:
                count += 1
    return count


def _gross_margin(sales: list[Sale]) -> tuple[int | None, int]:
    revenue = sum(int(s.total_amount or 0) for s in sales)
    cogs = 0
    missing = 0
    line_count = 0
    for sale in sales:
        for line in sale.lines:
            line_count += 1
            if line.cost_price_snapshot is None:
                missing += 1
            else:
                cogs += int(Decimal(str(line.cost_price_snapshot)) * Decimal(str(line.quantity or 0)))
    if line_count == 0:
        # Aucune ligne vendue : le coût d'achat est inconnu. Afficher 0
        # affirmerait une marge nulle à partir d'une donnée absente.
        return None, 0
    if missing > 0:
        return None, missing
    return revenue - cogs, 0


def _receivables_summary(db: Session, business_id: str, now: datetime) -> tuple[int, int, int, int, int]:
    receivables = list(
        db.execute(
            select(CustomerReceivable).where(CustomerReceivable.business_id == business_id)
        ).scalars().all()
    )
    # D3 : seul le helper central décide de l’ouverture (statut canonique ou
    # alias legacy en lecture + outstanding_amount > 0). Les prédicats
    # temporels ci-dessous restent ceux de D5, inchangés.
    open_rows = [r for r in receivables if is_open_receivable(r)]
    outstanding = sum(receivable_remaining(r) for r in open_rows)
    # SQLite relit les dates sans fuseau, PostgreSQL les relit avec fuseau.
    # Sans normalisation, comparer une échéance naïve à ``now`` aware lève
    # une TypeError et prive tout le bilan de ses créances.
    # FIN-DATE : helper unique en dates du commerce. ``now`` est fourni par
    # les appelants via ``business_now`` ; sa date est donc la date du
    # commerce. En retard et dû aujourd'hui sont disjoints (avant, une
    # échéance de ce jour déjà passée en heure comptait dans les deux).
    today = now.date()
    due_rows = [row for row in open_rows if receivable_remaining(row) > 0]
    overdue = [row for row in due_rows if is_overdue_receivable(row, today)]
    due_today = [row for row in due_rows if is_due_today_receivable(row, today)]
    return (
        len(overdue),
        sum(receivable_remaining(r) for r in overdue),
        len(due_today),
        sum(receivable_remaining(r) for r in due_today),
        outstanding,
    )


def _money(amount, currency: str) -> str:
    """Montant lisible avec séparateur de milliers, ex. « 22 500 XOF »."""
    return f"{int(amount):,}".replace(",", " ") + f" {currency}"


def _low_stock_alerts(db: Session, business_id: str, business: Business, now: datetime) -> list[LowStockAlert]:
    products = list(
        db.execute(
            select(Product).where(
                Product.business_id == business_id,
                Product.is_active.is_(True),
                Product.track_stock.is_(True),
            )
        ).scalars().all()
    )
    start = start_of_day(business_today(business) - timedelta(days=6), business)
    sales = _sales(db, business_id, start, end_of_day(business_today(business), business))
    sold: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for sale in sales:
        for line in sale.lines:
            if line.product_id:
                sold[line.product_id] += Decimal(str(line.quantity or 0))
    alerts: list[LowStockAlert] = []
    for product in products:
        sold_qty = sold.get(product.id, Decimal("0"))
        daily_rate = sold_qty / Decimal("7") if sold_qty > 0 else Decimal("0")
        days_of_cover = (Decimal(str(product.quantity)) / daily_rate) if daily_rate > 0 else None
        threshold = product.low_stock_threshold
        is_risk = False
        if Decimal(str(product.quantity)) <= 0:
            is_risk = True
        elif threshold is not None and Decimal(str(product.quantity)) <= Decimal(str(threshold)):
            is_risk = True
        elif daily_rate > 0 and days_of_cover is not None and days_of_cover <= 7:
            is_risk = True
        if is_risk:
            alerts.append(
                LowStockAlert(
                    product_id=product.id,
                    name=product.name,
                    quantity=Decimal(str(product.quantity)),
                    unit=product.unit,
                    threshold=Decimal(str(threshold)) if threshold is not None else None,
                    sold_last_7_days=sold_qty,
                    days_of_cover=days_of_cover,
                )
            )
    alerts.sort(key=lambda item: (item.quantity <= 0, item.days_of_cover or Decimal("999")))
    return alerts


def _daily_close_declared(db: Session, business_id: str, report_date: date) -> tuple[int | None, int, bool]:
    accounts = list(
        db.execute(
            select(FinancialAccount).where(FinancialAccount.business_id == business_id)
        ).scalars().all()
    )
    closes = list(
        db.execute(
            select(DailyAccountClose).where(
                DailyAccountClose.business_id == business_id,
                DailyAccountClose.close_date == report_date,
            )
        ).scalars().all()
    )
    by_account = {c.account_id: c for c in closes}
    if not accounts:
        return None, 0, True
    declared = 0
    all_declared = True
    for account in accounts:
        close = by_account.get(account.id)
        if close is None:
            all_declared = False
        else:
            declared += int(close.declared_balance)
    if not all_declared:
        return None, len(by_account), False
    return declared, len(by_account), True


def build_daily_report(
    db: Session,
    business_id: str,
    report_date: date | None = None,
    now: datetime | None = None,
) -> DailyReport:
    business = _business(db, business_id)
    if report_date is None:
        report_date = business_today(business)
    if now is None:
        now = business_now(business)
    start = start_of_day(report_date, business)
    end = end_of_day(report_date, business)

    transactions = _transactions(db, business_id, start, end)
    totals = aggregate_activity(transactions)
    sales = _sales(db, business_id, start, end)
    revenue, cash, mobile, credit, collected = _sales_totals(sales)
    sales_gross, returns, sales_net = _revenue_split(sales, transactions)
    revenue = sales_net

    prev_date = report_date - timedelta(days=1)
    prev_start = start_of_day(prev_date, business)
    prev_end = end_of_day(prev_date, business)
    prev_sales = _sales(db, business_id, prev_start, prev_end)
    prev_transactions = _transactions(db, business_id, prev_start, prev_end)
    prev_revenue = _revenue_split(prev_sales, prev_transactions)[2]
    prev_totals = aggregate_activity(prev_transactions)

    same_weekday_date = report_date - timedelta(days=7)
    same_start = start_of_day(same_weekday_date, business)
    same_end = end_of_day(same_weekday_date, business)
    same_sales = _sales(db, business_id, same_start, same_end)
    same_transactions = _transactions(db, business_id, same_start, same_end)
    same_revenue = _revenue_split(same_sales, same_transactions)[2]

    # Expenses by category.
    expense_by_category: dict[str, int] = defaultdict(int)
    for tx in transactions:
        if tx.type == "expense":
            if tx.category and tx.category.strip():
                # Une dépense annulée ne doit pas rester dans le classement
                # des postes de sortie.
                sign = -1 if tx.reversal_of_id else 1
                expense_by_category[tx.category.strip()] += sign * int(tx.amount)
    expense_categories = [
        CategoryAmount(category=name, amount=amount)
        for name, amount in sorted(expense_by_category.items(), key=lambda item: item[1], reverse=True)
        if amount > 0
    ]

    overdue_count, overdue_amount, due_today_count, due_today_amount, outstanding = _receivables_summary(
        db, business_id, now
    )
    new_credit = credit
    repayments_received = totals.repayments_total

    tracked_count = int(
        db.execute(
            select(func.count(Product.id)).where(
                Product.business_id == business_id,
                Product.is_active.is_(True),
                Product.track_stock.is_(True),
            )
        ).scalar()
        or 0
    )
    low_stock = _low_stock_alerts(db, business_id, business, now)
    top_products = _top_products(sales)
    missing_cost = _missing_cost_count(sales)
    margin, _ = _gross_margin(sales)

    theoretical = None
    declared = None
    all_declared = False
    try:
        balances = get_account_balances(db, business_id, as_of=now)
        theoretical = sum(int(v) for v in balances.values())
    except Exception:
        theoretical = None
    declared, _, all_declared = _daily_close_declared(db, business_id, report_date)
    cash_gap = (declared - theoretical) if (all_declared and declared is not None and theoretical is not None) else None
    if all_declared and declared is not None and theoretical is not None:
        cash_gap_note = "Écart = soldes réels déclarés − argent attendu."
    elif declared is not None:
        cash_gap_note = "Déclaration partielle : écart non calculable de façon fiable."
    else:
        cash_gap_note = "Aucun solde réel déclaré pour la journée : écart non calculable."

    margin_note = (
        "Marge brute estimée = ventes − coût d'achat des lignes vendues."
        if margin is not None
        else "Coût d'achat manquant pour au moins une ligne vendue : marge brute non calculable."
    )
    if not sales:
        margin_note = "Aucune vente sur la période : marge brute non applicable."

    missing: list[str] = []
    notes: list[str] = []
    if not sales:
        missing.append("ventes")
    if not transactions:
        missing.append("opérations")
    if tracked_count == 0:
        missing.append("stock suivi")
    if missing_cost > 0:
        notes.append(f"{missing_cost} ligne(s) vendue(s) sans coût d'achat.")
    if not missing and not notes:
        notes.append("Données disponibles pour la journée.")

    positive = None
    attention = None
    tomorrow = None
    if revenue > 0:
        positive = f"Ventes du jour : {revenue} {business.currency}."
    if low_stock:
        attention = "Stock faible : " + ", ".join(item.name for item in low_stock[:4]) + "."
    elif overdue_count > 0:
        attention = f"{overdue_count} créance(s) client(s) en retard pour {overdue_amount} {business.currency}."
    elif cash_gap is not None and cash_gap != 0:
        attention = f"Écart de caisse de {cash_gap} {business.currency} à expliquer."
    if overdue_count > 0 or due_today_count > 0:
        tomorrow = "Suivre les créances clients et relancer si nécessaire."
    elif low_stock:
        tomorrow = "Réapprovisionner les produits à stock faible."
    else:
        tomorrow = "Continuer l'enregistrement des ventes et dépenses du jour."

    text_lines = [
        f"Bilan du {report_date.isoformat()} ({business.timezone}) :",
        f"• Ventes : {len(sales)} vente(s).",
        f"• CA brut : {sales_gross} {business.currency} ; retours : {returns} {business.currency} ; CA net : {sales_net} {business.currency}.",
        f"  Payé : espèces {cash}, Mobile Money {mobile}, à crédit {credit} (pas encore reçu) ; total payé {collected}.",
        # FIN-D4 : seaux nommés de l'agrégateur canonique, jamais un total
        # « Dépenses » nu de composition différente selon les surfaces.
        f"• Sorties professionnelles : {totals.sorties_professionnelles} {business.currency} "
        f"(fonctionnement {totals.operating_expenses}, frais Mobile Money {totals.mobile_money_fee_total}, "
        f"stock {totals.stock_purchase_total}, fournisseurs {totals.supplier_payment_total}, "
        f"remboursements sortants {totals.outgoing_refunds}, retours acceptés {totals.accepted_returns}).",
        f"• Entrées totales : {totals.inflow_total} {business.currency}; sorties {totals.outflow_total} {business.currency}.",
        f"• Créances : nouveau crédit {new_credit}, remboursements reçus {repayments_received}, reste à recouvrer {outstanding}.",
        f"• Stock : {tracked_count} produit(s) suivi(s), {len(low_stock)} alerte(s) de stock faible.",
    ]
    if margin is not None:
        text_lines.append(f"• Marge brute estimée : {margin} {business.currency}.")
    else:
        text_lines.append(f"• Marge brute : non calculable ({margin_note}).")
    if cash_gap is not None:
        text_lines.append(f"• Écart de caisse : {cash_gap} {business.currency}.")
    else:
        text_lines.append(f"• Écart de caisse : {cash_gap_note}")
    if missing:
        text_lines.append("• Données manquantes : " + ", ".join(missing) + ".")
    if positive:
        text_lines.append("• Point positif : " + positive)
    if attention:
        text_lines.append("• Attention : " + attention)
    if tomorrow:
        text_lines.append("• Demain : " + tomorrow)
    text_lines.append(
        "Rappel : les ventes à crédit ne sont pas de l'argent reçu, et ce n'est pas un bénéfice."
    )
    text = "\n".join(text_lines)

    report = DailyReport(
        business_id=business_id,
        report_date=report_date,
        timezone=business.timezone,
        currency=business.currency,
        generated_at=now,
        sales=SalesReport(
            count=len(sales),
            revenue=revenue,
            sales_gross=sales_gross,
            returns=returns,
            sales_net=sales_net,
            cash=cash,
            mobile_money=mobile,
            credit=credit,
            collected=collected,
            previous_day_revenue=prev_revenue if prev_sales or prev_transactions else None,
            same_weekday_revenue=same_revenue if (same_sales or same_transactions) else None,
            change_vs_previous_day_pct=_pct(revenue, prev_revenue if (prev_sales or prev_transactions) else None),
            change_vs_same_weekday_pct=_pct(revenue, same_revenue if (same_sales or same_transactions) else None),
        ),
        expenses=ExpenseReport(
            count=sum(1 for tx in transactions if tx.type == "expense"),
            # Legacy fields kept for API compatibility (schema unchanged):
            # ``total`` = expense_total + fees + stock + supplier,
            # ``operating`` = expense_total + fees. New surfaces must use
            # the named FIN-D4 buckets of the aggregator (see text above).
            total=totals.expense_total + totals.mobile_money_fee_total + totals.stock_purchase_total + totals.supplier_payment_total,
            operating=totals.expense_total + totals.mobile_money_fee_total,
            stock=totals.stock_purchase_total,
            supplier=totals.supplier_payment_total,
            by_category=expense_categories,
            previous_day_total=(
                prev_totals.expense_total + prev_totals.mobile_money_fee_total + prev_totals.stock_purchase_total + prev_totals.supplier_payment_total
            ) if (prev_transactions) else None,
            change_vs_previous_day_pct=_pct(
                totals.expense_total + totals.mobile_money_fee_total + totals.stock_purchase_total + totals.supplier_payment_total,
                (prev_totals.expense_total + prev_totals.mobile_money_fee_total + prev_totals.stock_purchase_total + prev_totals.supplier_payment_total) if prev_transactions else None,
            ),
        ),
        collections=CollectionReport(
            cash=totals.cash_sales_total,
            mobile_money=totals.mobile_money_sales_total,
            repayments=totals.repayments_total,
            total=totals.inflow_total,
        ),
        receivables=ReceivableReport(
            new_credit=new_credit,
            repayments_received=repayments_received,
            outstanding=outstanding,
            overdue_count=overdue_count,
            overdue_amount=overdue_amount,
            due_today_count=due_today_count,
            due_today_amount=due_today_amount,
        ),
        stock=StockReport(
            tracked_count=tracked_count,
            low_stock=low_stock,
            top_products=top_products,
            missing_cost_count=missing_cost,
        ),
        financial=FinancialReport(
            revenue=revenue,
            expenses=totals.expense_total + totals.mobile_money_fee_total + totals.stock_purchase_total + totals.supplier_payment_total,
            gross_margin_estimate=margin,
            gross_margin_note=margin_note,
            theoretical_cash_total=theoretical,
            cash_gap=cash_gap,
            cash_gap_note=cash_gap_note,
        ),
        data_quality=DataQualityReport(
            has_sales=bool(sales),
            has_expenses=any(tx.type == "expense" for tx in transactions),
            missing=missing,
            notes=notes,
        ),
        advice=DailyAdvice(positive=positive, attention=attention, tomorrow=tomorrow),
        text=text,
    )
    return report


def build_period_report(
    db: Session,
    business_id: str,
    report_type: str,
    period_start: date | None = None,
    now: datetime | None = None,
) -> PeriodReport:
    business = _business(db, business_id)
    if now is None:
        now = business_now(business)
    if report_type == "weekly":
        if period_start is None:
            start, end = None, None
            summary = build_weekly_summary(db, business_id=business_id)
        else:
            summary = build_weekly_summary(db, business_id=business_id, week_start=period_start)
        start, end = summary.week_start, summary.week_end
        facts = summary.model_dump(mode="json")
        text = summary_as_text(summary)
    elif report_type == "monthly":
        if period_start is None:
            today = business_today(business)
            start = today.replace(day=1)
        else:
            start = period_start.replace(day=1)
        # last day of month
        if start.month == 12:
            next_month = start.replace(year=start.year + 1, month=1, day=1)
        else:
            next_month = start.replace(month=start.month + 1, day=1)
        end = next_month - timedelta(days=1)
        s = start_of_day(start, business)
        e = end_of_day(end, business)
        transactions = _transactions(db, business_id, s, e)
        totals = aggregate_activity(transactions)
        sales = _sales(db, business_id, s, e)
        revenue, cash, mobile, credit, collected = _sales_totals(sales)
        sales_gross, returns, sales_net = _revenue_split(sales, transactions)
        revenue = sales_net
        missing_cost = _missing_cost_count(sales)
        margin, _ = _gross_margin(sales)
        overdue_count, overdue_amount, due_today_count, due_today_amount, outstanding = _receivables_summary(db, business_id, now)
        low_stock = _low_stock_alerts(db, business_id, business, now)
        # Liste des débiteurs du mois : même agrégation par client que
        # l'assistant (import paresseux : business_advisor importe ce module).
        from app.services.business_advisor import receivables_by_customer

        overview = receivables_by_customer(db, business_id=business_id, limit=10)
        facts = {
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "sales_count": len(sales),
            "revenue": revenue,
            "sales_gross": sales_gross,
            "returns": returns,
            "sales_net": sales_net,
            "cash": cash,
            "mobile_money": mobile,
            "credit": credit,
            "collected": collected,
            # Legacy key kept for compatibility; named FIN-D4 buckets added.
            "expenses": totals.expense_total + totals.mobile_money_fee_total + totals.stock_purchase_total + totals.supplier_payment_total,
            "operating_expenses": totals.operating_expenses,
            "mobile_money_fees": totals.mobile_money_fee_total,
            "stock_purchases": totals.stock_purchase_total,
            "supplier_payments": totals.supplier_payment_total,
            "outgoing_refunds": totals.outgoing_refunds,
            "accepted_returns": totals.accepted_returns,
            "sorties_professionnelles": totals.sorties_professionnelles,
            "sorties_totales_tresorerie": totals.sorties_totales_tresorerie,
            "inflow": totals.inflow_total,
            "outflow": totals.outflow_total,
            "repayments": totals.repayments_total,
            "outstanding_receivables": outstanding,
            "overdue_count": overdue_count,
            "overdue_amount": overdue_amount,
            "gross_margin_estimate": margin,
            "missing_cost_count": missing_cost,
            "low_stock": [item.model_dump(mode="json") for item in low_stock],
            "top_products": [item.model_dump(mode="json") for item in _top_products(sales)],
            "receivables_by_customer": [
                {
                    "customer": debt.customer_name,
                    "outstanding": debt.outstanding,
                    "overdue_amount": debt.overdue_amount,
                }
                for debt in overview.debts
            ],
            "debtor_count": overview.debtor_count,
        }
        currency = business.currency
        text_lines = [
            f"Bilan mensuel du {start.isoformat()} au {end.isoformat()} :",
            f"• Ventes : {len(sales)} vente(s). CA brut : {sales_gross} {currency} ; retours : {returns} {currency} ; CA net : {sales_net} {currency}.",
            f"• Payé : {collected} {currency}; à crédit {credit} {currency}.",
            f"• Sorties professionnelles : {facts['sorties_professionnelles']} {currency} "
            f"(fonctionnement {facts['operating_expenses']}, frais Mobile Money {facts['mobile_money_fees']}, "
            f"stock {facts['stock_purchases']}, fournisseurs {facts['supplier_payments']}, "
            f"remboursements sortants {facts['outgoing_refunds']}, retours acceptés {facts['accepted_returns']}).",
            f"• Entrées totales : {totals.inflow_total} {currency}; sorties {totals.outflow_total} {currency}.",
        ]
        if overview.debts:
            text_lines.append("• Clients qui te doivent encore de l'argent :")
            for debt in overview.debts:
                line = f"  • {debt.customer_name} : {_money(debt.outstanding, currency)}"
                if debt.overdue_amount > 0:
                    line += f" (dont {_money(debt.overdue_amount, currency)} en retard)"
                text_lines.append(line)
            client_word = "client" if overview.debtor_count == 1 else "clients"
            text_lines.append(
                f"  Total à recouvrer : {_money(overview.total_outstanding, currency)} "
                f"({overview.debtor_count} {client_word})."
            )
            if overview.truncated:
                remaining = overview.debtor_count - len(overview.debts)
                if remaining > 0:
                    text_lines.append(
                        f"  Et {remaining} autre{'s' if remaining != 1 else ''} client"
                        f"{'s' if remaining != 1 else ''} : le total ci-dessus "
                        "les inclut tous."
                    )
        else:
            text_lines.append(
                f"• Clients qui te doivent de l'argent : personne pour le moment "
                f"({_money(0, currency)})."
            )
        text_lines.append(f"• Stock : {len(low_stock)} alerte(s) de stock faible.")
        if margin is not None:
            text_lines.append(f"• Marge brute estimée : {margin} {currency}.")
        text_lines.append(
            "Rappel : les ventes à crédit ne sont pas de l'argent reçu, et ce n'est pas un bénéfice."
        )
        text = "\n".join(text_lines)
        text = "\n".join(text_lines)
    else:
        raise ValueError("Type de bilan inconnu.")
    return PeriodReport(
        business_id=business_id,
        report_type=report_type,
        period_start=start,
        period_end=end,
        timezone=business.timezone,
        currency=business.currency,
        generated_at=now,
        facts=facts,
        text=text,
    )


def _store_report(db: Session, business_id: str, report_type: str, period_start: date, period_end: date, payload: dict[str, Any], text: str, generated_at: datetime) -> None:
    from app.models.intelligence import BusinessReport

    existing = db.execute(
        select(BusinessReport).where(
            BusinessReport.business_id == business_id,
            BusinessReport.report_type == report_type,
            BusinessReport.period_start == period_start,
        )
    ).scalars().first()
    if existing is not None:
        return
    db.add(
        BusinessReport(
            business_id=business_id,
            report_type=report_type,
            period_start=period_start,
            period_end=period_end,
            generated_at=generated_at,
            payload_json=json.dumps(payload, default=str, ensure_ascii=False),
            text=text,
            status="generated",
        )
    )
    db.commit()


def get_daily_report(db: Session, business_id: str, report_date: date | None = None, now: datetime | None = None) -> DailyReport:
    business = _business(db, business_id)
    if report_date is None:
        report_date = business_today(business)
    if now is None:
        now = business_now(business)
    report = build_daily_report(db, business_id, report_date, now)
    _store_report(
        db,
        business_id,
        "daily",
        report.report_date,
        report.report_date,
        report.model_dump(mode="json"),
        report.text,
        report.generated_at,
    )
    return report


def generate_daily_report(db: Session, business_id: str, report_date: date | None = None, now: datetime | None = None) -> DailyReport:
    business = _business(db, business_id)
    if report_date is None:
        report_date = business_today(business)
    if now is None:
        now = business_now(business)
    report = build_daily_report(db, business_id, report_date, now)
    from app.models.intelligence import BusinessReport

    existing = db.execute(
        select(BusinessReport).where(
            BusinessReport.business_id == business_id,
            BusinessReport.report_type == "daily",
            BusinessReport.period_start == report.report_date,
        )
    ).scalars().first()
    is_new = existing is None
    _store_report(
        db,
        business_id,
        "daily",
        report.report_date,
        report.report_date,
        report.model_dump(mode="json"),
        report.text,
        report.generated_at,
    )
    if is_new:
        create_notification(
            db,
            business_id,
            category="report",
            priority="normal",
            title="Bilan du jour",
            body=report.text,
            data={"report_type": "daily", "report_date": report.report_date.isoformat()},
            dedup_key=f"daily_report:{report.report_date.isoformat()}",
            now=now,
        )
    return report


def get_weekly_report(db: Session, business_id: str, week_start: date | None = None, now: datetime | None = None) -> PeriodReport:
    business = _business(db, business_id)
    if now is None:
        now = business_now(business)
    report = build_period_report(db, business_id, "weekly", week_start, now)
    _store_report(
        db,
        business_id,
        "weekly",
        report.period_start,
        report.period_end,
        report.model_dump(mode="json"),
        report.text,
        report.generated_at,
    )
    return report


def generate_weekly_report(db: Session, business_id: str, week_start: date | None = None, now: datetime | None = None) -> PeriodReport:
    business = _business(db, business_id)
    if now is None:
        now = business_now(business)
    report = build_period_report(db, business_id, "weekly", week_start, now)
    from app.models.intelligence import BusinessReport

    existing = db.execute(
        select(BusinessReport).where(
            BusinessReport.business_id == business_id,
            BusinessReport.report_type == "weekly",
            BusinessReport.period_start == report.period_start,
        )
    ).scalars().first()
    is_new = existing is None
    _store_report(db, business_id, "weekly", report.period_start, report.period_end, report.model_dump(mode="json"), report.text, report.generated_at)
    if is_new:
        create_notification(db, business_id, category="report", priority="normal", title="Bilan hebdomadaire", body=report.text, data={"report_type": "weekly", "period_start": report.period_start.isoformat()}, dedup_key=f"weekly_report:{report.period_start.isoformat()}", now=now)
    return report


def get_monthly_report(db: Session, business_id: str, month: date | None = None, now: datetime | None = None) -> PeriodReport:
    business = _business(db, business_id)
    if now is None:
        now = business_now(business)
    report = build_period_report(db, business_id, "monthly", month, now)
    _store_report(db, business_id, "monthly", report.period_start, report.period_end, report.model_dump(mode="json"), report.text, report.generated_at)
    return report


def generate_monthly_report(db: Session, business_id: str, month: date | None = None, now: datetime | None = None) -> PeriodReport:
    business = _business(db, business_id)
    if now is None:
        now = business_now(business)
    report = build_period_report(db, business_id, "monthly", month, now)
    from app.models.intelligence import BusinessReport

    existing = db.execute(
        select(BusinessReport).where(
            BusinessReport.business_id == business_id,
            BusinessReport.report_type == "monthly",
            BusinessReport.period_start == report.period_start,
        )
    ).scalars().first()
    is_new = existing is None
    _store_report(db, business_id, "monthly", report.period_start, report.period_end, report.model_dump(mode="json"), report.text, report.generated_at)
    if is_new:
        create_notification(db, business_id, category="report", priority="normal", title="Bilan mensuel", body=report.text, data={"report_type": "monthly", "period_start": report.period_start.isoformat()}, dedup_key=f"monthly_report:{report.period_start.isoformat()}", now=now)
    return report


def generate_alerts(db: Session, business_id: str, report_date: date | None = None, now: datetime | None = None) -> list[str]:
    business = _business(db, business_id)
    if report_date is None:
        report_date = business_today(business)
    if now is None:
        now = business_now(business)
    report = build_daily_report(db, business_id, report_date, now)
    created: list[str] = []

    if report.stock.low_stock:
        names = ", ".join(item.name for item in report.stock.low_stock[:5])
        n = create_notification(
            db,
            business_id,
            category="stock",
            priority="high" if any(item.quantity <= 0 for item in report.stock.low_stock) else "normal",
            title="Stock faible",
            body=f"Produits à surveiller : {names}.",
            data={"products": [item.model_dump(mode="json") for item in report.stock.low_stock]},
            dedup_key=f"stock_low:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)

    if report.receivables.overdue_count > 0:
        n = create_notification(
            db,
            business_id,
            category="receivables",
            priority="high",
            title="Créances en retard",
            body=f"{report.receivables.overdue_count} créance(s) en retard pour {report.receivables.overdue_amount} {business.currency}.",
            data={"overdue_count": report.receivables.overdue_count, "overdue_amount": report.receivables.overdue_amount},
            dedup_key=f"receivables_overdue:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)
    elif report.receivables.due_today_count > 0:
        n = create_notification(
            db,
            business_id,
            category="receivables",
            priority="normal",
            title="Créances à encaisser aujourd'hui",
            body=f"{report.receivables.due_today_count} créance(s) arrivent à échéance aujourd'hui pour {report.receivables.due_today_amount} {business.currency}.",
            data={"due_today_count": report.receivables.due_today_count},
            dedup_key=f"receivables_due_today:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)

    if report.sales.same_weekday_revenue not in (None, 0) and report.sales.revenue < report.sales.same_weekday_revenue * 0.7:
        n = create_notification(
            db,
            business_id,
            category="sales",
            priority="high" if report.sales.revenue == 0 else "normal",
            title="Baisse des ventes",
            body=f"Ventes du jour ({report.sales.revenue}) en baisse par rapport au même jour la semaine précédente ({report.sales.same_weekday_revenue}).",
            data={"revenue": report.sales.revenue, "same_weekday_revenue": report.sales.same_weekday_revenue},
            dedup_key=f"sales_drop:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)

    if report.expenses.previous_day_total not in (None, 0) and report.expenses.total > report.expenses.previous_day_total * 1.3:
        n = create_notification(
            db,
            business_id,
            category="expenses",
            priority="normal",
            title="Dépenses élevées",
            body=f"Dépenses du jour ({report.expenses.total}) supérieures à 1,3 fois celles d'hier ({report.expenses.previous_day_total}).",
            data={"expenses": report.expenses.total, "previous": report.expenses.previous_day_total},
            dedup_key=f"expenses_high:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)

    if report.financial.cash_gap is not None and abs(report.financial.cash_gap) > 0:
        n = create_notification(
            db,
            business_id,
            category="cash",
            priority="high",
            title="Écart de caisse",
            body=f"Écart de caisse de {report.financial.cash_gap} {business.currency} à expliquer.",
            data={"cash_gap": report.financial.cash_gap},
            dedup_key=f"cash_gap:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)

    if report.data_quality.missing:
        n = create_notification(
            db,
            business_id,
            category="report",
            priority="low",
            title="Données manquantes",
            body="Données manquantes pour le bilan : " + ", ".join(report.data_quality.missing) + ".",
            data={"missing": report.data_quality.missing},
            dedup_key=f"data_quality:{report_date.isoformat()}",
            now=now,
        )
        if n is not None:
            created.append(n.id)

    return created


def list_stored_reports(db: Session, business_id: str, report_type: str | None = None, limit: int = 50):
    from app.models.intelligence import BusinessReport

    stmt = select(BusinessReport).where(BusinessReport.business_id == business_id)
    if report_type:
        stmt = stmt.where(BusinessReport.report_type == report_type)
    stmt = stmt.order_by(BusinessReport.generated_at.desc()).limit(limit)
    return list(db.execute(stmt).scalars().all())
