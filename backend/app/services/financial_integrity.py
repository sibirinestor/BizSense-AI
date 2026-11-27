"""Read-only reconciliation between recorded movements and stored balances.

The audit is intentionally independent from the write path: it recomputes the expected
balance of every financial account from confirmed transactions, so tests (and a future
admin check) can detect drift instead of trusting ``current_balance``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount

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


@dataclass
class BusinessBalanceAudit:
    theoretical: dict[str, int] = field(default_factory=dict)
    recorded: dict[str, int] = field(default_factory=dict)
    differences: dict[str, int] = field(default_factory=dict)
    unassigned_transactions: int = 0

    @property
    def consistent(self) -> bool:
        return self.unassigned_transactions == 0 and all(
            difference == 0 for difference in self.differences.values()
        )


def compute_account_balances(
    db: Session, business_id: str, *, as_of: datetime | None = None
) -> tuple[dict[str, int], int]:
    """Recompute each account balance from its opening balance and confirmed flows.

    Returns balances keyed by account id, plus the number of movements that could
    not be reconciled. ``as_of`` enables historical views and daily closes.
    """
    accounts = {
        account.id: account
        for account in db.execute(
            select(FinancialAccount).where(FinancialAccount.business_id == business_id)
        ).scalars().all()
    }
    balances: dict[str, int] = {
        account_id: account.opening_balance for account_id, account in accounts.items()
    }
    unassigned = 0

    stmt = select(Transaction).where(
        Transaction.business_id == business_id,
        Transaction.status == TransactionStatus.CONFIRMED,
    )
    if as_of is not None:
        stmt = stmt.where(Transaction.occurred_at <= as_of)
    transactions = db.execute(stmt).scalars().all()

    def _add(account_id: str | None, delta: int) -> bool:
        if not account_id or account_id not in accounts:
            return False
        balances[account_id] = balances.get(account_id, 0) + delta
        return True

    for tx in transactions:
        if tx.type == TransactionType.CREDIT_SALE:
            continue
        if tx.type == TransactionType.INTERNAL_TRANSFER:
            if not (_add(tx.account_id, -tx.amount) and _add(tx.counter_account_id, tx.amount)):
                unassigned += 1
            continue
        if tx.type in _INFLOW_TYPES:
            if not _add(tx.account_id, tx.amount):
                unassigned += 1
            continue
        if tx.type in _OUTFLOW_TYPES:
            if not _add(tx.account_id, -tx.amount):
                unassigned += 1
            continue
        # Unknown movement types are not assumed to be neutral.
        unassigned += 1

    return balances, unassigned


def compute_theoretical_balances(
    db: Session, business_id: str, *, as_of: datetime | None = None
) -> tuple[dict[str, int], int]:
    """Return expected balances by account type and non-reconcilable transactions."""
    accounts = db.execute(
        select(FinancialAccount).where(FinancialAccount.business_id == business_id)
    ).scalars().all()
    balances, unassigned = compute_account_balances(db, business_id, as_of=as_of)
    theoretical: dict[str, int] = {}
    for account in accounts:
        theoretical[account.account_type] = (
            theoretical.get(account.account_type, 0) + balances.get(account.id, 0)
        )
    return theoretical, unassigned


def audit_business_balances(db: Session, business_id: str) -> BusinessBalanceAudit:
    theoretical, unassigned = compute_theoretical_balances(db, business_id)
    accounts = db.execute(
        select(FinancialAccount).where(FinancialAccount.business_id == business_id)
    ).scalars().all()
    recorded: dict[str, int] = {}
    for account in accounts:
        recorded[account.account_type] = recorded.get(account.account_type, 0) + account.current_balance
    differences = {
        account_type: recorded.get(account_type, 0) - theoretical.get(account_type, 0)
        for account_type in set(recorded) | set(theoretical)
    }
    return BusinessBalanceAudit(
        theoretical=theoretical,
        recorded=recorded,
        differences=differences,
        unassigned_transactions=unassigned,
    )
