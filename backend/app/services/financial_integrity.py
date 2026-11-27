"""Read-only reconciliation between recorded movements and stored balances.

The audit is intentionally independent from the write path: it recomputes the expected
balance of every financial account from confirmed transactions, so tests (and a future
admin check) can detect drift instead of trusting ``current_balance``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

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


def _as_utc(value: datetime | None) -> datetime | None:
    """Normalise une date lue depuis SQLite (naïve) ou PostgreSQL (aware)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _opening_balance_at(account: FinancialAccount, as_of: datetime | None) -> int:
    """Solde initial applicable à la date demandée.

    ``NULL`` reste le comportement historique : le solde initial s'applique à
    tout l'historique. Une date d'effet explicite n'inclut le solde initial
    qu'à partir de cette date (incluse).
    """
    effective_at = _as_utc(account.opening_balance_effective_at)
    if effective_at is None:
        return int(account.opening_balance)
    cutoff = _as_utc(as_of) or datetime.now(timezone.utc)
    return int(account.opening_balance) if cutoff >= effective_at else 0


def _movement_applies(account: FinancialAccount, occurred_at: datetime) -> bool:
    """Une opération antérieure à la date d'effet est déjà incluse dans le solde initial."""
    effective_at = _as_utc(account.opening_balance_effective_at)
    if effective_at is None:
        return True
    occurred = _as_utc(occurred_at)
    if occurred is None:
        return True
    return occurred >= effective_at


def compute_account_balances(
    db: Session, business_id: str, *, as_of: datetime | None = None
) -> tuple[dict[str, int], int]:
    """Recompute each account balance from its opening balance and confirmed flows.

    Returns balances keyed by account id, plus the number of movements that could
    not be reconciled. ``as_of`` enables historical views and daily closes.

    Le solde initial d'un compte n'est compté qu'à partir de sa date d'effet.
    Les opérations antérieures à cette date sont ignorées pour ce compte : elles
    sont déjà reflétées dans le solde initial déclaré à cette date.
    """
    accounts = {
        account.id: account
        for account in db.execute(
            select(FinancialAccount).where(FinancialAccount.business_id == business_id)
        ).scalars().all()
    }
    balances: dict[str, int] = {
        account_id: _opening_balance_at(account, as_of)
        for account_id, account in accounts.items()
    }
    unassigned = 0

    stmt = select(Transaction).where(
        Transaction.business_id == business_id,
        Transaction.status == TransactionStatus.CONFIRMED,
    )
    if as_of is not None:
        stmt = stmt.where(Transaction.occurred_at <= as_of)
    transactions = db.execute(stmt).scalars().all()

    for tx in transactions:
        if tx.type == TransactionType.CREDIT_SALE:
            continue
        if tx.type == TransactionType.INTERNAL_TRANSFER:
            source = accounts.get(tx.account_id) if tx.account_id else None
            target = accounts.get(tx.counter_account_id) if tx.counter_account_id else None
            if source is None or target is None:
                unassigned += 1
                continue
            # Un transfert interne n'est compté que si ses deux comptes sont
            # déjà entrés en vigueur à la date de l'opération.
            if not (
                _movement_applies(source, tx.occurred_at)
                and _movement_applies(target, tx.occurred_at)
            ):
                continue
            balances[source.id] -= int(tx.amount)
            balances[target.id] += int(tx.amount)
            continue
        if tx.type in _INFLOW_TYPES or tx.type in _OUTFLOW_TYPES:
            account = accounts.get(tx.account_id) if tx.account_id else None
            if account is None:
                unassigned += 1
                continue
            if not _movement_applies(account, tx.occurred_at):
                continue
            delta = int(tx.amount) if tx.type in _INFLOW_TYPES else -int(tx.amount)
            balances[account.id] += delta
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
