from datetime import date, datetime, time, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import Business, FinancialAccount
from app.schemas.reconciliation import DailyCloseRead
from app.services.activity_aggregator import aggregate_activity
from app.services.financial_account_service import get_account_balances
from app.services.reconciliation_service import list_closes, ReconciliationServiceError


class WeeklyActivity(BaseModel):
    transaction_count: int = 0
    cash_sales_total: int = 0
    mobile_money_sales_total: int = 0
    credit_sales_total: int = 0
    sales_total: int = 0
    repayments_total: int = 0
    expense_total: int = 0
    stock_purchase_total: int = 0
    supplier_payment_total: int = 0
    personal_withdrawal_total: int = 0
    internal_transfer_total: int = 0
    inflow_total: int = 0
    outflow_total: int = 0
    net_treasury_delta: int = 0


class WeeklyAccount(BaseModel):
    id: str
    name: str
    account_type: str
    currency: str
    opening_balance: int
    theoretical_balance: int
    declared_balance: int | None = None
    difference: int | None = None
    closed_at: datetime | None = None


class WeeklyReceivables(BaseModel):
    open_count: int = 0
    overdue_count: int = 0
    total_outstanding: int = 0


class WeeklyQuality(BaseModel):
    missing_days: list[date] = Field(default_factory=list)
    unassigned_transaction_count: int = 0
    uncategorized_transaction_count: int = 0
    accounts_without_close: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class WeeklySummary(BaseModel):
    business_id: str
    currency: str
    week_start: date
    week_end: date
    balances_as_of: datetime
    activity: WeeklyActivity
    accounts: list[WeeklyAccount] = Field(default_factory=list)
    closes: list[DailyCloseRead] = Field(default_factory=list)
    receivables: WeeklyReceivables
    quality: WeeklyQuality
    statement: str = (
        "Le chiffre d'affaires (ventes, y compris à crédit) n'est pas la trésorerie "
        "encaissée, ni le bénéfice."
    )


_INFLOW_TYPES = {
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.CUSTOMER_REPAYMENT,
}
_OUTFLOW_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
}


def _start_of_day(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


def _end_of_day(value: date) -> datetime:
    return datetime.combine(value, time.max, tzinfo=timezone.utc)


def week_bounds(anchor: date | None = None) -> tuple[date, date]:
    anchor = anchor or datetime.now(timezone.utc).date()
    start = anchor - timedelta(days=anchor.weekday())
    return start, start + timedelta(days=6)


def build_weekly_summary(
    db: Session, *, business_id: str, week_start: date | None = None
) -> WeeklySummary:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    if week_start is None:
        start, end = week_bounds()
    else:
        start = week_start
        end = start + timedelta(days=6)
    if (end - start).days != 6:
        raise ValueError("Période hebdomadaire invalide.")

    period_start = _start_of_day(start)
    period_end = _end_of_day(end)
    transactions = list(
        db.execute(
            select(Transaction)
            .where(
                Transaction.business_id == business_id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.occurred_at >= period_start,
                Transaction.occurred_at <= period_end,
            )
            .order_by(Transaction.occurred_at.asc())
        ).scalars().all()
    )

    totals = aggregate_activity(transactions)
    activity = WeeklyActivity(
        transaction_count=totals.transaction_count,
        cash_sales_total=totals.cash_sales_total,
        mobile_money_sales_total=totals.mobile_money_sales_total,
        credit_sales_total=totals.credit_sales_total,
        sales_total=totals.sales_total,
        repayments_total=totals.repayments_total,
        expense_total=totals.expense_total,
        stock_purchase_total=totals.stock_purchase_total,
        supplier_payment_total=totals.supplier_payment_total,
        personal_withdrawal_total=totals.personal_withdrawal_total,
        internal_transfer_total=totals.internal_transfer_total,
        inflow_total=totals.inflow_total,
        outflow_total=totals.outflow_total,
        net_treasury_delta=totals.net_treasury_delta,
    )
    daily_counts = {start + timedelta(days=i): 0 for i in range(7)}
    uncategorized = 0
    unassigned = 0

    for tx in transactions:
        tx_type = TransactionType(tx.type)
        occurred_at = tx.occurred_at
        day = (
            occurred_at.date()
            if occurred_at.tzinfo
            else occurred_at.replace(tzinfo=timezone.utc).date()
        )
        if day in daily_counts:
            daily_counts[day] += 1
        if not tx.category:
            uncategorized += 1
        if tx_type in _INFLOW_TYPES and not tx.account_id:
            unassigned += 1
        if tx_type in _OUTFLOW_TYPES and not tx.account_id:
            unassigned += 1
        if tx_type == TransactionType.INTERNAL_TRANSFER and not (
            tx.account_id and tx.counter_account_id
        ):
            unassigned += 1

    now = datetime.now(timezone.utc)
    balances_as_of = min(period_end, now)
    balances = get_account_balances(db, business_id, as_of=balances_as_of)
    accounts = list(
        db.execute(
            select(FinancialAccount)
            .where(FinancialAccount.business_id == business_id)
            .order_by(FinancialAccount.created_at.asc())
        ).scalars().all()
    )

    try:
        closes = list_closes(db, business_id=business_id, limit=50)
    except ReconciliationServiceError:
        closes = []
    closes_in_week = [c for c in closes if start <= c.close_date <= end]
    latest_close = {}
    for close in sorted(closes_in_week, key=lambda c: (c.close_date, c.closed_at)):
        latest_close[close.account_id] = close

    weekly_accounts = []
    for account in accounts:
        close = latest_close.get(account.id)
        weekly_accounts.append(
            WeeklyAccount(
                id=account.id,
                name=account.name,
                account_type=account.account_type,
                currency=account.currency,
                opening_balance=int(account.opening_balance),
                theoretical_balance=int(balances.get(account.id, account.opening_balance)),
                declared_balance=int(close.declared_balance) if close else None,
                difference=int(close.difference) if close else None,
                closed_at=close.closed_at if close else None,
            )
        )

    from app.models.finance import CustomerReceivable

    receivables = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id,
                CustomerReceivable.outstanding_amount > 0,
            )
        ).scalars().all()
    )
    overdue = [
        r
        for r in receivables
        if r.due_date is not None
        and (r.due_date if r.due_date.tzinfo else r.due_date.replace(tzinfo=timezone.utc)) < now
    ]

    missing_days = [day for day, count in daily_counts.items() if count == 0]
    warnings: list[str] = []
    if not transactions:
        warnings.append("no_confirmed_transactions")
    if missing_days:
        warnings.append("missing_transaction_days")
    if uncategorized:
        warnings.append("uncategorized_transactions")
    if unassigned:
        warnings.append("unassigned_transactions")
    if end < datetime.now(timezone.utc).date() and len(latest_close) < len(accounts):
        warnings.append("incomplete_weekly_closes")

    closes_read = [
        DailyCloseRead(
            id=c.id,
            business_id=c.business_id,
            account_id=c.account_id,
            account_name=c.account.name if c.account else "",
            account_type=c.account.account_type if c.account else "",
            declaration_id=c.declaration_id,
            close_date=c.close_date,
            theoretical_balance=c.theoretical_balance,
            declared_balance=c.declared_balance,
            difference=c.difference,
            currency=c.currency,
            status=c.status,
            note=c.note,
            closed_by_user_id=c.closed_by_user_id,
            closed_at=c.closed_at,
            created_at=c.created_at,
        )
        for c in closes_in_week
    ]

    return WeeklySummary(
        business_id=business_id,
        currency=business.currency,
        week_start=start,
        week_end=end,
        balances_as_of=balances_as_of,
        activity=activity,
        accounts=weekly_accounts,
        closes=closes_read,
        receivables=WeeklyReceivables(
            open_count=len(receivables),
            overdue_count=len(overdue),
            total_outstanding=sum(int(r.outstanding_amount) for r in receivables),
        ),
        quality=WeeklyQuality(
            missing_days=missing_days,
            unassigned_transaction_count=unassigned,
            uncategorized_transaction_count=uncategorized,
            accounts_without_close=[
                a.name for a in accounts if a.id not in latest_close
            ],
            warnings=warnings,
        ),
    )


def format_fcfa(amount: int) -> str:
    return f"{int(amount):,}".replace(",", " ") + " FCFA"


def summary_as_text(summary: WeeklySummary) -> str:
    a = summary.activity
    lines = [
        f"Résumé de la semaine du {summary.week_start.isoformat()} au {summary.week_end.isoformat()} :",
        f"• Ventes enregistrées : {format_fcfa(a.sales_total)} "
        f"(espèces {format_fcfa(a.cash_sales_total)}, mobile money {format_fcfa(a.mobile_money_sales_total)}, "
        f"crédit {format_fcfa(a.credit_sales_total)}).",
        f"• Encaissements : {format_fcfa(a.inflow_total)} ; décaissements : {format_fcfa(a.outflow_total)} "
        f"; mouvement net : {format_fcfa(a.net_treasury_delta)}.",
        f"• Dépenses : {format_fcfa(a.expense_total)} ; stock : {format_fcfa(a.stock_purchase_total)} ; "
        f"retraits personnels : {format_fcfa(a.personal_withdrawal_total)}.",
        f"• Créances ouvertes : {format_fcfa(summary.receivables.total_outstanding)} "
        f"({summary.receivables.open_count} client(s), dont {summary.receivables.overdue_count} en retard).",
    ]
    for account in summary.accounts:
        if account.declared_balance is None:
            lines.append(
                f"• {account.name} : théorique {format_fcfa(account.theoretical_balance)}, "
                "aucune clôture cette semaine."
            )
        else:
            lines.append(
                f"• {account.name} : théorique {format_fcfa(account.theoretical_balance)}, "
                f"déclaré {format_fcfa(account.declared_balance)}, écart {format_fcfa(account.difference or 0)}."
            )
    if summary.quality.missing_days:
        lines.append(
            "• Jours sans transaction : "
            + ", ".join(d.isoformat() for d in summary.quality.missing_days)
            + "."
        )
    lines.append(
        "Le chiffre d'affaires n'est ni la trésorerie encaissée ni le bénéfice : "
        "les ventes à crédit ne sont pas encore de l'argent reçu."
    )
    return "\n".join(lines)
