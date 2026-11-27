"""Construction du bilan de rapprochement (argent attendu vs argent réel).

Ce module produit :

- l'argent attendu par compte (formule documentée dans ``expected_balance_service``) ;
- le solde réel déclaré par compte (déclarations existantes, jamais écrites) ;
- l'écart par compte : solde réel déclaré − argent attendu ;
- l'écart total ;
- le statut de complétude et les raisons explicites (``completeness_rules``).

Les calculs restent déterministes et le backend reste la seule source de vérité.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import AccountBalanceDeclaration
from app.models.enums import TransactionStatus
from app.models.finance import Transaction
from app.models.merchant import Business, FinancialAccount
from app.schemas.reconciliation import AccountReconciliation, ReconciliationReport
from app.services.completeness_rules import assess_completeness
from app.services.expected_balance_service import compute_expected_balances
from app.services.financial_account_service import get_account_balances

PERIOD_DAYS = 7


def _start_of_day(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


def _end_of_day(value: date) -> datetime:
    return datetime.combine(value, time.max, tzinfo=timezone.utc)


def build_reconciliation_report(
    db: Session,
    business_id: str,
    *,
    as_of: datetime | None = None,
) -> ReconciliationReport:
    """Construit le bilan de rapprochement pour la période de ``PERIOD_DAYS`` jours."""
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business not found")

    as_of = as_of or datetime.now(timezone.utc)
    period_end = as_of.date()
    period_start = period_end - timedelta(days=PERIOD_DAYS - 1)

    accounts = list(
        db.execute(
            select(FinancialAccount)
            .where(FinancialAccount.business_id == business_id)
            .order_by(FinancialAccount.created_at.asc())
        ).scalars().all()
    )

    # Soldes attendus (argent attendu) — déterministe, depuis le backend.
    expected = compute_expected_balances(db, business_id, as_of=as_of)

    # Soldes déclarés (factuels, fournis par le commerçant) : dernière déclaration
    # antérieure à as_of, par compte.
    declarations = list(
        db.execute(
            select(AccountBalanceDeclaration)
            .where(
                AccountBalanceDeclaration.business_id == business_id,
                AccountBalanceDeclaration.declared_at <= as_of,
            )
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

    period_start_at = _start_of_day(period_start)
    period_dates = [period_start + timedelta(days=i) for i in range(PERIOD_DAYS)]
    period_end_at = _end_of_day(period_end)

    transactions = list(
        db.execute(
            select(Transaction)
            .where(
                Transaction.business_id == business_id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.occurred_at >= period_start_at,
                Transaction.occurred_at <= period_end_at,
            )
        ).scalars().all()
    )
    days_with_transactions = {
        (
            tx.occurred_at.astimezone(timezone.utc)
            if tx.occurred_at.tzinfo
            else tx.occurred_at.replace(tzinfo=timezone.utc)
        ).date()
        for tx in transactions
    }
    missing_days = [day for day in period_dates if day not in days_with_transactions]

    account_rows: list[AccountReconciliation] = []
    expected_total = 0
    declared_rows: list[int] = []
    total_gap_parts: list[int] = []
    for account in accounts:
        expected_balance = int(expected.get(account.id, account.opening_balance))
        expected_total += expected_balance
        declaration = latest_by_account.get(account.id)
        declared_balance = int(declaration.declared_balance) if declaration else None
        if declared_balance is not None:
            declared_rows.append(declared_balance)
        gap = declared_balance - expected_balance if declared_balance is not None else None
        if gap is not None:
            total_gap_parts.append(gap)
        account_rows.append(
            AccountReconciliation(
                account_id=account.id,
                account_name=account.name,
                account_type=account.account_type,
                opening_balance=int(account.opening_balance),
                expected_balance=expected_balance,
                declared_balance=declared_balance,
                declared_at=declaration.declared_at if declaration else None,
                gap=gap,
            )
        )

    status, reasons = assess_completeness(
        period_dates=period_dates,
        transaction_count=len(transactions),
        accounts=[
            {
                "name": row.account_name,
                "expected_balance": row.expected_balance,
                "declared_balance": row.declared_balance,
            }
            for row in account_rows
        ],
        missing_days=missing_days,
        unassigned_transaction_count=sum(
            1 for tx in transactions if tx.account_id is None
        ),
    )

    return ReconciliationReport(
        business_id=business_id,
        currency=business.currency,
        period_start=period_start,
        period_end=period_end,
        accounts=account_rows,
        expected_total=expected_total,
        declared_total=sum(declared_rows) if declared_rows else None,
        total_gap=sum(total_gap_parts) if total_gap_parts else None,
        transaction_count=len(transactions),
        completeness_status=status,
        completeness_reasons=reasons,
    )
