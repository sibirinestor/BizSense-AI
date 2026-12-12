"""Construction du snapshot financier déterministe destiné à l'analyse IA.

Ce module est strictement en lecture seule. Il agrège la clôture, les sept jours
glissants et les créances ouvertes à la date de clôture. Aucun montant n'est
calculé par l'IA : le snapshot et son hash sont la seule source de vérité.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time_utils import as_utc
from app.models.accounting import AccountBalanceDeclaration, DailyAccountClose
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount
from app.services.activity_aggregator import aggregate_activity
from app.schemas.financial_analysis import (
    FinancialSnapshot,
    SnapshotAccount,
    SnapshotActivity,
    SnapshotClose,
    SnapshotDay,
    SnapshotPeriod,
    SnapshotQuality,
    SnapshotReceivables,
    SnapshotTransaction,
    SnapshotTransactionTypeAggregate,
)
from app.services.financial_account_service import get_account_balances
from app.services.financial_calendar import end_of_day, start_of_day
from app.services.receivable_rules import is_overdue_receivable
from app.services.reconciliation_service import ReconciliationServiceError, get_close

SNAPSHOT_VERSION = "p0b-1"
PERIOD_DAYS = 7
MAX_TRANSACTION_DETAILS = 200
MAX_DESCRIPTION_LENGTH = 160
MAX_CATEGORY_LENGTH = 120
MAX_ACCOUNT_NAME_LENGTH = 120
_MAX_DETAIL_TEXT_LENGTH = 300
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")

_INFLOW_TYPES = {
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.CUSTOMER_REPAYMENT,
    TransactionType.OWNER_CONTRIBUTION,
}
_OUTFLOW_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
}
_NON_RECONCILABLE_TYPES = {
    TransactionType.CASH_BALANCE_DECLARATION,
    TransactionType.MOBILE_MONEY_BALANCE_DECLARATION,
}


class FinancialSnapshotError(ValueError):
    """Erreur contrôlée de construction du snapshot."""

    def __init__(self, message: str, *, status_code: int = 404) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _clean_text(value: str | None, limit: int) -> str | None:
    """Normalise un texte libre : espaces, caractères de contrôle, longueur."""
    if value is None:
        return None
    cleaned = " ".join(str(value).replace("\x00", " ").split())
    if not cleaned:
        return None
    return cleaned[:limit].strip() or None


def _sanitize_description(value: str | None) -> str | None:
    """Retire les coordonnées les plus évidentes avant tout envoi au provider."""
    cleaned = _clean_text(value, _MAX_DETAIL_TEXT_LENGTH)
    if cleaned is None:
        return None
    cleaned = _EMAIL_RE.sub("[email]", cleaned)
    cleaned = _PHONE_RE.sub("[numéro]", cleaned)
    return _clean_text(cleaned, MAX_DESCRIPTION_LENGTH)


def _transaction_impact(
    transaction: Transaction,
) -> tuple[int, int, int, int]:
    """Retourne (entrée trésorerie, sortie trésorerie, non affectée, non rapprochable)."""
    sign = -1 if transaction.reversal_of_id else 1
    amount = sign * int(transaction.amount)  # montant signé, pour les flux
    tx_type = TransactionType(transaction.type)
    if tx_type == TransactionType.INTERNAL_TRANSFER:
        # Mouvement entre comptes du même commerce : neutre sur la trésorerie
        # consolidée, jamais un encaissement ni une dépense.
        if transaction.account_id and transaction.counter_account_id:
            return 0, 0, 0, 0
        return 0, 0, 1, 0
    if tx_type in _INFLOW_TYPES:
        if transaction.account_id:
            return amount, 0, 0, 0
        return 0, 0, 1, 0
    if tx_type in _OUTFLOW_TYPES:
        if transaction.account_id:
            return 0, amount, 0, 0
        return 0, 0, 1, 0
    if tx_type == TransactionType.CREDIT_SALE:
        return 0, 0, 0, 0
    if tx_type in _NON_RECONCILABLE_TYPES:
        return 0, 0, 1, 1
    # Tout type inconnu est signalé, jamais supposé neutre.
    return 0, 0, 1, 1


def _build_accounts(
    db: Session,
    *,
    business_id: str,
    close: DailyAccountClose,
    close_end: datetime,
) -> tuple[list[SnapshotAccount], bool]:
    accounts = list(
        db.execute(
            select(FinancialAccount)
            .where(
                FinancialAccount.business_id == business_id,
                FinancialAccount.created_at <= close_end,
            )
            .order_by(FinancialAccount.id.asc())
        )
        .scalars()
        .all()
    )
    accounts_by_id = {account.id: account for account in accounts}
    if close.account is not None and close.account.id not in accounts_by_id:
        # Une clôture doit toujours avoir son compte, même si l'horodatage de
        # création est incohérent. Le compte reste scopé au même commerce.
        accounts_by_id[close.account.id] = close.account
        accounts.append(close.account)
    accounts.sort(key=lambda account: account.id)

    declaration_rows = list(
        db.execute(
            select(AccountBalanceDeclaration)
            .where(
                AccountBalanceDeclaration.business_id == business_id,
                AccountBalanceDeclaration.declared_at <= close_end,
            )
            .order_by(
                AccountBalanceDeclaration.declared_at.desc(),
                AccountBalanceDeclaration.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    latest_declaration: dict[str, AccountBalanceDeclaration] = {}
    for declaration in declaration_rows:
        latest_declaration.setdefault(declaration.account_id, declaration)

    balances = get_account_balances(db, business_id, as_of=close_end)
    result: list[SnapshotAccount] = []
    close_theoretical: int | None = None

    for account in accounts:
        theoretical = balances.get(account.id, account.opening_balance)
        if account.id == close.account_id:
            close_theoretical = theoretical
            declared: int | None = close.declared_balance
            # Le snapshot expose le théorique recalculé à la clôture. Si la
            # clôture a dérivé, l'écart est recalculé et signalé, tandis que
            # les valeurs figées restent disponibles dans snapshot.close.
            difference: int | None = close.declared_balance - theoretical
            declared_at = as_utc(close.closed_at)
        else:
            declaration = latest_declaration.get(account.id)
            declared = declaration.declared_balance if declaration else None
            difference = declared - theoretical if declared is not None else None
            declared_at = as_utc(declaration.declared_at) if declaration else None

        result.append(
            SnapshotAccount(
                id=account.id,
                name=_clean_text(account.name, MAX_ACCOUNT_NAME_LENGTH) or "",
                account_type=account.account_type,
                currency=account.currency,
                opening_balance=int(account.opening_balance),
                theoretical_balance=int(theoretical),
                declared_balance=declared,
                difference=difference,
                declared_at=declared_at,
            )
        )

    mismatch = close_theoretical is not None and close_theoretical != close.theoretical_balance
    return result, mismatch


def _build_activity(
    transactions: list[Transaction],
    *,
    period_dates: list[date],
) -> tuple[SnapshotActivity, int, int, int, list[date], bool]:
    daily_counts: dict[date, int] = {day: 0 for day in period_dates}
    daily_inflow: dict[date, int] = {day: 0 for day in period_dates}
    daily_outflow: dict[date, int] = {day: 0 for day in period_dates}
    type_stats: dict[TransactionType, dict[str, int]] = defaultdict(
        lambda: {
            "count": 0,
            "gross_amount": 0,
            "inflow_total": 0,
            "outflow_total": 0,
            "unassigned_count": 0,
            "non_reconcilable_count": 0,
        }
    )

    cash_sales_total = 0
    mobile_money_sales_total = 0
    credit_sales_total = 0
    repayments_total = 0
    expense_total = 0
    stock_purchase_total = 0
    supplier_payment_total = 0
    personal_withdrawal_total = 0
    internal_transfer_total = 0
    inflow_total = 0
    outflow_total = 0
    uncategorized_count = 0
    unassigned_count = 0
    non_reconcilable_count = 0

    all_details: list[SnapshotTransaction] = []
    for transaction in transactions:
        tx_type = TransactionType(transaction.type)
        amount = int(transaction.amount)
        signed_amount = -amount if transaction.reversal_of_id else amount
        inflow, outflow, unassigned, non_reconcilable = _transaction_impact(transaction)

        category = _clean_text(transaction.category, MAX_CATEGORY_LENGTH)
        occurred_at = as_utc(transaction.occurred_at)
        if occurred_at is None:
            raise FinancialSnapshotError(
                "Transaction sans date de mouvement.", status_code=409
            )
        day = occurred_at.date()
        if day not in daily_counts:
            # Les bornes SQL sont inclusives ; cette garde couvre les fuseaux
            # et empêche une transaction hors période d'entrer dans le détail.
            continue
        if category is None:
            uncategorized_count += 1

        daily_counts[day] += 1
        daily_inflow[day] += inflow
        daily_outflow[day] += outflow
        stats = type_stats[tx_type]
        stats["count"] += 1
        stats["gross_amount"] += amount
        stats["inflow_total"] += inflow
        stats["outflow_total"] += outflow
        stats["unassigned_count"] += unassigned
        stats["non_reconcilable_count"] += non_reconcilable

        if tx_type == TransactionType.CASH_SALE:
            cash_sales_total += signed_amount
        elif tx_type == TransactionType.MOBILE_MONEY_SALE:
            mobile_money_sales_total += signed_amount
        elif tx_type == TransactionType.CREDIT_SALE:
            credit_sales_total += signed_amount
        elif tx_type == TransactionType.CUSTOMER_REPAYMENT:
            repayments_total += signed_amount
        elif tx_type == TransactionType.EXPENSE:
            # FIN-D4 : pas de masse EXPENSE propre au snapshot. Les seaux
            # dépense/frais/retour viennent de l'agrégateur canonique
            # (``d1_totals`` ci-dessous) ; cette boucle ne sert plus qu'au
            # détail quotidien/par type et aux flux trésorerie.
            pass
        elif tx_type == TransactionType.STOCK_PURCHASE:
            stock_purchase_total += signed_amount
        elif tx_type == TransactionType.SUPPLIER_PAYMENT:
            supplier_payment_total += signed_amount
        elif tx_type == TransactionType.PERSONAL_WITHDRAWAL:
            personal_withdrawal_total += signed_amount
        elif tx_type == TransactionType.OWNER_CONTRIBUTION:
            # FIN-D4 : repris de l'agrégateur canonique (d1_totals ci-dessous).
            pass
        elif tx_type == TransactionType.INTERNAL_TRANSFER:
            internal_transfer_total += signed_amount

        inflow_total += inflow
        outflow_total += outflow
        unassigned_count += unassigned
        non_reconcilable_count += non_reconcilable
        all_details.append(
            SnapshotTransaction(
                id=transaction.id,
                type=tx_type,
                amount=amount,
                currency=transaction.currency,
                occurred_at=occurred_at,
                account_id=transaction.account_id,
                counter_account_id=transaction.counter_account_id,
                payment_method=transaction.payment_method or PaymentMethod.UNKNOWN,
                category=category,
                description=_sanitize_description(transaction.description),
            )
        )

    # Les agrégats portent sur toute la période. Seul le détail transmis au
    # provider est plafonné, pour limiter les données et le coût du prompt.
    transactions_truncated = len(all_details) > MAX_TRANSACTION_DETAILS
    details = (
        all_details[-MAX_TRANSACTION_DETAILS:] if transactions_truncated else all_details
    )

    days_without = [day for day in period_dates if daily_counts[day] == 0]
    d1_totals = aggregate_activity(transactions)
    # FIN-D4 : les seaux EXPENSE (fonctionnement legacy ``expense_total``,
    # frais Mobile Money reconnus) viennent de l'agrégateur canonique, pas
    # d'un cumul local « tout EXPENSE ». ``expense_total`` garde sa
    # sémantique historique (fonctionnement + remboursements sortants).
    expense_total = d1_totals.expense_total
    activity = SnapshotActivity(
        transaction_count=len(all_details),
        cash_sales_total=cash_sales_total,
        mobile_money_sales_total=mobile_money_sales_total,
        credit_sales_total=credit_sales_total,
        # FIN-D4/D1 : ``sales_total`` est l'alias de ``sales_net`` pour que
        # le snapshot soit internement cohérent
        # (sales_total == sales_gross - returns == sales_net).
        sales_total=d1_totals.sales_total,
        sales_gross=d1_totals.sales_gross,
        returns=d1_totals.returns,
        sales_net=d1_totals.sales_total,
        repayments_total=repayments_total,
        expense_total=expense_total,
        mobile_money_fee_total=d1_totals.mobile_money_fee_total,
        # FIN-D4 : seaux canoniques de l'agrégateur (partition disjointe des
        # sorties) + totaux nommés ; apport propriétaire repris du même
        # agrégateur (valeur identique au cumul local historique).
        operating_expenses=d1_totals.operating_expenses,
        outgoing_refunds=d1_totals.outgoing_refunds,
        accepted_returns=d1_totals.accepted_returns,
        sorties_professionnelles=d1_totals.sorties_professionnelles,
        sorties_totales_tresorerie=d1_totals.sorties_totales_tresorerie,
        stock_purchase_total=stock_purchase_total,
        supplier_payment_total=supplier_payment_total,
        personal_withdrawal_total=personal_withdrawal_total,
        owner_contribution_total=d1_totals.owner_contribution_total,
        internal_transfer_total=internal_transfer_total,
        inflow_total=inflow_total,
        outflow_total=outflow_total,
        net_treasury_delta=inflow_total - outflow_total,
        by_type=[
            SnapshotTransactionTypeAggregate(type=tx_type, **type_stats[tx_type])
            for tx_type in sorted(type_stats, key=lambda item: item.value)
        ],
        daily=[
            SnapshotDay(
                date=day,
                transaction_count=daily_counts[day],
                inflow_total=daily_inflow[day],
                outflow_total=daily_outflow[day],
                net_treasury_delta=daily_inflow[day] - daily_outflow[day],
            )
            for day in period_dates
        ],
        transactions=details,
    )
    return (
        activity,
        unassigned_count,
        non_reconcilable_count,
        uncategorized_count,
        days_without,
        transactions_truncated,
    )


def _build_receivables(
    db: Session,
    *,
    business_id: str,
    close_date: date,
    close_end: datetime,
    period_transactions: list[Transaction],
    business=None,
) -> tuple[SnapshotReceivables, bool, int]:
    """Reconstruit les créances ouvertes à la date de clôture.

    La table des créances porte le solde courant. Pour un snapshot historique,
    on ajoute les remboursements confirmés postérieurs à la clôture afin de
    retrouver le solde tel qu'il était ce jour-là, sans jamais modifier la base.
    """
    receivables = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id,
                CustomerReceivable.created_at <= close_end,
            )
        )
        .scalars()
        .all()
    )
    after_close_repayments = list(
        db.execute(
            select(Transaction).where(
                Transaction.business_id == business_id,
                Transaction.type == TransactionType.CUSTOMER_REPAYMENT,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.occurred_at > close_end,
            )
        )
        .scalars()
        .all()
    )

    repayments_after: dict[str, int] = defaultdict(int)
    unlinked_repayment_count = 0
    for transaction in after_close_repayments:
        # Un reversal de remboursement annule le remboursement : il doit
        # réduire le montant rajouté pour reconstituer le solde historique.
        sign = -1 if transaction.reversal_of_id else 1
        if transaction.related_receivable_id:
            repayments_after[transaction.related_receivable_id] += sign * int(
                transaction.amount
            )
        elif not transaction.reversal_of_id:
            unlinked_repayment_count += 1

    open_count = 0
    overdue_count = 0
    overdue_total = 0
    total_outstanding = 0
    without_due_date_count = 0
    history_inconsistent = False

    for receivable in receivables:
        outstanding = int(receivable.outstanding_amount) + repayments_after.get(receivable.id, 0)
        if outstanding < 0 or outstanding > int(receivable.original_amount):
            history_inconsistent = True
            outstanding = max(0, min(outstanding, int(receivable.original_amount)))
        if outstanding <= 0:
            continue

        open_count += 1
        total_outstanding += outstanding
        if receivable.due_date is None:
            without_due_date_count += 1
            continue
        # FIN-DATE : helper unique — en retard ssi due_date < date du
        # commerce (ici la date de clôture) ; dû ce jour-là = pas en retard.
        if is_overdue_receivable(receivable, close_date):
            overdue_count += 1
            overdue_total += outstanding

    period_repayments = [
        transaction
        for transaction in period_transactions
        if transaction.type == TransactionType.CUSTOMER_REPAYMENT
    ]
    reversed_repayment_ids = {
        transaction.reversal_of_id
        for transaction in period_repayments
        if transaction.reversal_of_id
    }
    effective_repayments = [
        transaction
        for transaction in period_repayments
        if not transaction.reversal_of_id
        and transaction.id not in reversed_repayment_ids
    ]
    result = SnapshotReceivables(
        as_of_date=close_date,
        open_count=open_count,
        overdue_count=overdue_count,
        overdue_total=overdue_total,
        total_outstanding=total_outstanding,
        without_due_date_count=without_due_date_count,
        repayments_count=len(effective_repayments),
        # Le total est net des annulations : un remboursement annulé ne doit
        # pas rester compté comme argent reçu.
        repayments_total=sum(
            (-1 if transaction.reversal_of_id else 1) * int(transaction.amount)
            for transaction in period_repayments
        ),
        unlinked_repayment_count=unlinked_repayment_count,
    )
    return result, history_inconsistent, unlinked_repayment_count


def _build_references(
    *,
    close: DailyAccountClose,
    activity: SnapshotActivity,
    accounts: list[SnapshotAccount],
    receivables: SnapshotReceivables,
) -> dict[str, int]:
    references: dict[str, int] = {
        "close.theoretical_balance": close.theoretical_balance,
        "close.declared_balance": close.declared_balance,
        "close.difference": close.difference,
        "period.transaction_count": activity.transaction_count,
        "period.sales_total": activity.sales_total,
        "period.cash_sales_total": activity.cash_sales_total,
        "period.mobile_money_sales_total": activity.mobile_money_sales_total,
        "period.credit_sales_total": activity.credit_sales_total,
        "period.repayments_total": activity.repayments_total,
        "period.expense_total": activity.expense_total,
        "period.mobile_money_fee_total": activity.mobile_money_fee_total,
        "period.operating_expenses": activity.operating_expenses,
        "period.outgoing_refunds": activity.outgoing_refunds,
        "period.accepted_returns": activity.accepted_returns,
        "period.sorties_professionnelles": activity.sorties_professionnelles,
        "period.sorties_totales_tresorerie": activity.sorties_totales_tresorerie,
        "period.owner_contribution_total": activity.owner_contribution_total,
        "period.stock_purchase_total": activity.stock_purchase_total,
        "period.supplier_payment_total": activity.supplier_payment_total,
        "period.personal_withdrawal_total": activity.personal_withdrawal_total,
        "period.internal_transfer_total": activity.internal_transfer_total,
        "period.inflow_total": activity.inflow_total,
        "period.outflow_total": activity.outflow_total,
        "period.net_treasury_delta": activity.net_treasury_delta,
        "receivables.open_count": receivables.open_count,
        "receivables.overdue_count": receivables.overdue_count,
        "receivables.overdue_total": receivables.overdue_total,
        "receivables.total_outstanding": receivables.total_outstanding,
        "receivables.without_due_date_count": receivables.without_due_date_count,
        "receivables.repayments_count": receivables.repayments_count,
        "receivables.repayments_total": receivables.repayments_total,
        "receivables.unlinked_repayment_count": receivables.unlinked_repayment_count,
    }
    for account in accounts:
        prefix = f"accounts.{account.id}"
        references[f"{prefix}.opening_balance"] = account.opening_balance
        references[f"{prefix}.theoretical_balance"] = account.theoretical_balance
        if account.declared_balance is not None:
            references[f"{prefix}.declared_balance"] = account.declared_balance
        if account.difference is not None:
            references[f"{prefix}.difference"] = account.difference
    return dict(sorted(references.items()))


def build_reconciliation_snapshot(
    db: Session,
    *,
    business_id: str,
    close_id: str,
) -> FinancialSnapshot:
    """Construit un snapshot déterministe, sans aucune écriture en base."""
    business = db.get(Business, business_id)
    if business is None:
        raise FinancialSnapshotError("Business introuvable.", status_code=404)
    try:
        close = get_close(db, business_id=business_id, close_id=close_id)
    except ReconciliationServiceError as exc:
        raise FinancialSnapshotError(exc.message, status_code=exc.status_code) from exc

    if close.account is None:
        raise FinancialSnapshotError(
            "Compte de clôture introuvable.", status_code=409
        )
    if close.difference != close.declared_balance - close.theoretical_balance:
        raise FinancialSnapshotError(
            "Incohérence dans la clôture : différence invalide.", status_code=409
        )

    close_end = end_of_day(close.close_date, business)
    period_start = close.close_date - timedelta(days=PERIOD_DAYS - 1)
    period_start_at = start_of_day(period_start, business)
    period_dates = [period_start + timedelta(days=offset) for offset in range(PERIOD_DAYS)]

    accounts, close_theoretical_mismatch = _build_accounts(
        db, business_id=business_id, close=close, close_end=close_end
    )

    period_transactions = list(
        db.execute(
            select(Transaction)
            .where(
                Transaction.business_id == business_id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.occurred_at >= period_start_at,
                Transaction.occurred_at <= close_end,
            )
            .order_by(Transaction.occurred_at.asc(), Transaction.id.asc())
        )
        .scalars()
        .all()
    )
    (
        activity,
        unassigned_count,
        non_reconcilable_count,
        uncategorized_count,
        days_without,
        transactions_truncated,
    ) = _build_activity(period_transactions, period_dates=period_dates)
    receivables, receivable_history_inconsistent, unlinked_repayment_count = _build_receivables(
        db,
        business_id=business_id,
        close_date=close.close_date,
        close_end=close_end,
        period_transactions=period_transactions,
        business=business,
    )

    warnings: set[str] = set()
    if activity.transaction_count == 0:
        warnings.add("no_transactions_in_period")
    elif days_without:
        warnings.add("missing_transaction_days")
    if unassigned_count:
        warnings.add("unassigned_transactions")
    if uncategorized_count:
        warnings.add("uncategorized_transactions")
    if transactions_truncated:
        warnings.add("transaction_details_truncated")
    if close_theoretical_mismatch:
        warnings.add("close_theoretical_balance_mismatch")
    if business.currency != close.currency:
        warnings.add("currency_mismatch")
    if receivables.without_due_date_count:
        warnings.add("receivables_without_due_date")
    if unlinked_repayment_count:
        warnings.add("unlinked_receivable_repayments")
    if receivable_history_inconsistent:
        warnings.add("receivable_history_inconsistent")
    if non_reconcilable_count:
        warnings.add("non_reconcilable_transactions")

    nonzero_balances = any(
        account.opening_balance != 0
        or account.theoretical_balance != 0
        or (account.declared_balance or 0) != 0
        for account in accounts
    )
    has_receivables = receivables.open_count > 0
    has_transactions = activity.transaction_count > 0
    sufficient = has_transactions or nonzero_balances or has_receivables
    insufficiency_reasons: list[str] = []
    if not sufficient:
        if not has_transactions:
            insufficiency_reasons.append("no_confirmed_transactions")
        if not nonzero_balances:
            insufficiency_reasons.append("no_non_zero_account_balances")
        if not has_receivables:
            insufficiency_reasons.append("no_open_receivables")

    quality = SnapshotQuality(
        sufficient_for_analysis=sufficient,
        insufficiency_reasons=sorted(insufficiency_reasons),
        warnings=sorted(warnings),
        days_without_transactions=days_without,
        unassigned_transaction_count=unassigned_count,
        uncategorized_transaction_count=uncategorized_count,
        non_reconcilable_transaction_count=non_reconcilable_count,
        transactions_truncated=transactions_truncated,
        close_theoretical_mismatch=close_theoretical_mismatch,
        receivable_history_inconsistent=receivable_history_inconsistent,
    )
    references = _build_references(
        close=close, activity=activity, accounts=accounts, receivables=receivables
    )

    return FinancialSnapshot(
        schema_version=SNAPSHOT_VERSION,
        currency=business.currency,
        timezone=business.timezone,
        period=SnapshotPeriod(
            start_date=period_start,
            end_date=close.close_date,
            days=PERIOD_DAYS,
            timezone=business.timezone,
        ),
        close=SnapshotClose(
            id=close.id,
            account_id=close.account_id,
            account_name=_clean_text(close.account.name, MAX_ACCOUNT_NAME_LENGTH) or "",
            account_type=close.account.account_type,
            close_date=close.close_date,
            theoretical_balance=close.theoretical_balance,
            declared_balance=close.declared_balance,
            difference=close.difference,
            currency=close.currency,
            status=close.status,
        ),
        accounts=accounts,
        activity=activity,
        receivables=receivables,
        quality=quality,
        references=references,
    )


def canonical_snapshot_json(snapshot: FinancialSnapshot) -> str:
    """Sérialisation canonique : clés triées, séparateurs stables, UTF-8."""
    return json.dumps(
        snapshot.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def compute_snapshot_hash(snapshot: FinancialSnapshot) -> str:
    """SHA-256 du snapshot canonique, utilisé pour la traçabilité."""
    return hashlib.sha256(canonical_snapshot_json(snapshot).encode("utf-8")).hexdigest()
