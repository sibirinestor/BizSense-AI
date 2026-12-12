from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import (
    ReconciliationCompleteness,
    TransactionStatus,
    TransactionType,
)
from app.models.finance import CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount
from app.schemas.reconciliation import DailyCloseRead
from app.services.activity_aggregator import ActivityTotals, aggregate_activity
from app.services.completeness_rules import assess_completeness
from app.services.expected_balance_service import compute_expected_balances
from app.services.financial_calendar import (
    business_now,
    business_today,
    end_of_day as calendar_end_of_day,
    start_of_day as calendar_start_of_day,
    week_bounds as calendar_week_bounds,
)
from app.services.reconciliation_service import ReconciliationServiceError, list_closes
from app.services.receivable_rules import (
    is_open_receivable,
    is_overdue_receivable,
    receivable_remaining,
)

CompletenessStatus = Literal["COMPLET", "PARTIEL", "INSUFFISANT"]


class WeeklyActivity(BaseModel):
    transaction_count: int = 0
    cash_sales_total: int = 0
    mobile_money_sales_total: int = 0
    credit_sales_total: int = 0
    sales_total: int = 0
    # D1 aliases and explicit split: sales_total == sales_net.
    sales_gross: int = 0
    returns: int = 0
    sales_net: int = 0
    collected_sales_total: int = 0
    repayments_total: int = 0
    # Legacy alias (unchanged semantics): operating + outgoing refunds.
    expense_total: int = 0
    mobile_money_fee_total: int = 0
    stock_purchase_total: int = 0
    supplier_payment_total: int = 0
    personal_withdrawal_total: int = 0
    owner_contribution_total: int = 0
    internal_transfer_total: int = 0
    inflow_total: int = 0
    outflow_total: int = 0
    net_treasury_delta: int = 0
    # FIN-D4 named buckets (additive; from the canonical aggregator).
    operating_expenses: int = 0
    outgoing_refunds: int = 0
    accepted_returns: int = 0
    sorties_professionnelles: int = 0
    sorties_totales_tresorerie: int = 0


class WeeklyAccount(BaseModel):
    """État d'un compte dans le bilan hebdomadaire.

    Contrat canonique MVP :
    - ``expected_balance`` : argent attendu par le backend (solde théorique).
    - ``gap`` : écart = solde réel déclaré − argent attendu.

    ``theoretical_balance`` et ``difference`` sont des alias historiques
    conservés pour compatibilité ; ils doivent toujours refléter les mêmes
    valeurs que ``expected_balance`` et ``gap``.
    """

    id: str
    name: str
    account_type: str
    currency: str
    opening_balance: int
    theoretical_balance: int
    expected_balance: int = 0
    declared_balance: int | None = None
    difference: int | None = None
    gap: int | None = None
    closed_at: datetime | None = None




class WeeklyReceivables(BaseModel):
    open_count: int = 0
    overdue_count: int = 0
    total_outstanding: int = 0


class WeeklyQuality(BaseModel):
    status: CompletenessStatus = "INSUFFISANT"
    missing_days: list[date] = Field(default_factory=list)
    unassigned_transaction_count: int = 0
    uncategorized_transaction_count: int = 0
    accounts_without_close: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    explanation: str = ""


class WeeklyGap(BaseModel):
    account_id: str
    account_name: str
    account_type: str
    opening_balance: int
    expected_balance: int
    declared_balance: int | None = None
    gap: int | None = None
    declared_at: datetime | None = None


class WeeklySummary(BaseModel):
    business_id: str
    currency: str
    week_start: date
    week_end: date
    balances_as_of: datetime
    opening_balance_total: int = 0
    collected_sales_total: int = 0
    repayments_received_total: int = 0
    # Deprecated legacy alias (kept for API compatibility): expense_total
    # (operating + outgoing refunds) + stock + supplier. Prefer the named
    # FIN-D4 buckets in ``activity`` and ``sorties_professionnelles`` /
    # ``sorties_totales_tresorerie`` below.
    expenses_total: int = 0
    sorties_professionnelles: int = 0
    sorties_totales_tresorerie: int = 0
    mobile_money_fees_total: int = 0
    personal_withdrawals_total: int = 0
    expected_cash_total: int = 0
    # Variation nette de la période ; expected_cash_total reste le solde cumulé.
    expected_cash_period_delta: int = 0
    declared_cash_total: int | None = None
    gap_total: int | None = None
    activity: WeeklyActivity
    accounts: list[WeeklyAccount] = Field(default_factory=list)
    account_gaps: list[WeeklyGap] = Field(default_factory=list)
    closes: list[DailyCloseRead] = Field(default_factory=list)
    receivables: WeeklyReceivables
    quality: WeeklyQuality
    possible_causes: list[str] = Field(default_factory=list)
    control_questions: list[str] = Field(default_factory=list)
    statement: str = (
        "Rappel : les ventes à crédit ne sont pas de l'argent reçu, "
        "et ce n'est pas un bénéfice."
    )


def _start_of_day(value: date, business=None) -> datetime:
    return calendar_start_of_day(value, business)


def _end_of_day(value: date, business=None) -> datetime:
    return calendar_end_of_day(value, business)


def week_bounds(anchor: date | None = None, business=None) -> tuple[date, date]:
    return calendar_week_bounds(anchor, business)


def _account_ids_by_type(accounts: list[FinancialAccount]) -> dict[str, set[str]]:
    ids: dict[str, set[str]] = {}
    for account in accounts:
        ids.setdefault(account.account_type, set()).add(account.id)
    return ids


COMPLETENESS_LABELS = {
    ReconciliationCompleteness.COMPLETE: "COMPLET",
    ReconciliationCompleteness.PARTIAL: "PARTIEL",
    ReconciliationCompleteness.INSUFFICIENT: "INSUFFISANT",
}

COMPLETENESS_EXPLANATIONS = {
    "COMPLET": (
        "Tout est là pour comparer : opérations, comptes et soldes déclarés sont complets sur la période."
    ),
    "PARTIEL": (
        "Bilan partiel : il manque des opérations ou des déclarations ; l'écart ci-dessous peut ne pas refléter ta situation réelle."
    ),
    "INSUFFISANT": (
        "Il manque trop d'opérations ou de soldes réels déclarés pour fiabiliser l'écart."
    ),
}


def _completeness_for_period(
    *,
    period_dates: list[date],
    transactions: list[Transaction],
    missing_days: list[date],
    unassigned: int,
    accounts: list[FinancialAccount],
    expected_by_account: dict[str, int],
    declared_by_account: dict[str, int | None],
) -> tuple[CompletenessStatus, list[str], str]:
    """Réutilise la règle de complétude canonique du backend.

    Les seuils ne sont pas redéfinis ici : ``assess_completeness`` reste la
    source unique, documentée dans ``docs/FINANCIAL_RULES.md``.
    """
    status, reasons = assess_completeness(
        period_dates=period_dates,
        transaction_count=len(transactions),
        accounts=[
            {
                "name": account.name,
                "expected_balance": int(
                    expected_by_account.get(account.id, account.opening_balance)
                ),
                "declared_balance": declared_by_account.get(account.id),
            }
            for account in accounts
        ],
        missing_days=missing_days,
        unassigned_transaction_count=unassigned,
    )
    label = COMPLETENESS_LABELS[status]
    explanation = COMPLETENESS_EXPLANATIONS[label]
    if reasons:
        explanation = explanation + " " + " ".join(reasons)
    return label, reasons, explanation


_NET_TOTAL_FIELDS = (
    "cash_sales_total",
    "mobile_money_sales_total",
    "credit_sales_total",
    "repayments_total",
    "expense_total",
    "stock_purchase_total",
    "supplier_payment_total",
    "personal_withdrawal_total",
    "internal_transfer_total",
)


def _has_negative_net_total(activity: ActivityTotals) -> bool:
    """Vrai si un total net est négatif, signe d’une annulation inter-périodes."""
    return any(getattr(activity, field) < 0 for field in _NET_TOTAL_FIELDS)


def _possible_causes_and_questions(
    *,
    gap_total: int | None,
    completeness: CompletenessStatus,
    mobile_money_fee_total: int,
    uncategorized: int,
    has_negative_net_total: bool = False,
) -> tuple[list[str], list[str]]:
    causes: list[str] = []
    questions: list[str] = []

    if has_negative_net_total:
        # Un total négatif est mathématiquement correct quand une opération
        # antérieure est annulée sur la période : il faut l'expliquer pour ne
        # pas le présenter comme une « vente négative ».
        causes.insert(
            0,
            "Une annulation de cette période concerne une opération antérieure : "
            "un total peut donc passer en négatif, ce n'est pas une vente négative.",
        )
        questions.insert(
            0,
            "Une opération antérieure a-t-elle été annulée cette semaine ?",
        )

    if completeness != "COMPLET":
        causes.append("Des opérations ou des déclarations peuvent manquer sur la période.")
        questions.append("As-tu bien enregistré les opérations de chaque jour ?")
    if gap_total is None:
        questions.append("Peux-tu déclarer le solde réel de chaque compte pour calculer la différence ?")
    elif gap_total < 0:
        causes.append("Une dépense, un retrait pour toi ou des frais Mobile Money n'ont peut-être pas été enregistrés.")
        causes.append("Une vente payée a peut-être été oubliée ou mal saisie.")
        questions.append("As-tu oublié une dépense, un retrait ou des frais Mobile Money ?")
        questions.append("Toutes les ventes payées en espèces et en Mobile Money sont-elles saisies ?")
    elif gap_total > 0:
        causes.append("Une vente ou un remboursement reçu a peut-être été omis.")
        causes.append("Le solde déclaré pourrait aussi comporter une erreur de saisie.")
        questions.append("As-tu reçu un paiement non enregistré ?")
        questions.append("Le montant déclaré correspond-il bien à ton comptage réel ?")
    else:
        causes.append(
            "Les soldes déclarés correspondent aux mouvements enregistrés sur la période, "
            "mais cela ne garantit pas que toutes les opérations ont été saisies."
        )
        questions.append("Veux-tu vérifier les crédits clients encore en attente ?")

    if mobile_money_fee_total > 0 and gap_total is not None and gap_total < 0:
        questions.append("As-tu enregistré tous les frais Mobile Money prélevés par l'opérateur ?")
    if uncategorized > 0:
        questions.append("Peux-tu préciser la catégorie des opérations sans catégorie ?")

    # Garder 1-2 éléments, comme demandé par la spec.
    dedup_causes = list(dict.fromkeys(causes))
    dedup_questions = list(dict.fromkeys(questions))
    return dedup_causes[:2], dedup_questions[:2]


def build_weekly_summary(
    db: Session, *, business_id: str, week_start: date | None = None
) -> WeeklySummary:
    business = db.get(Business, business_id)
    if business is None:
        raise ValueError("Business introuvable.")
    if week_start is None:
        start, end = week_bounds(business=business)
    else:
        start = week_start
        end = start + timedelta(days=6)
    if (end - start).days != 6:
        raise ValueError("Période hebdomadaire invalide.")

    period_start = _start_of_day(start, business)
    period_end = _end_of_day(end, business)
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
        )
        .scalars()
        .all()
    )

    totals = aggregate_activity(transactions)
    activity = WeeklyActivity(
        transaction_count=totals.transaction_count,
        cash_sales_total=totals.cash_sales_total,
        mobile_money_sales_total=totals.mobile_money_sales_total,
        credit_sales_total=totals.credit_sales_total,
        sales_total=totals.sales_total,
        sales_gross=totals.sales_gross,
        returns=totals.returns,
        sales_net=totals.sales_total,
        collected_sales_total=totals.collected_sales_total,
        repayments_total=totals.repayments_total,
        expense_total=totals.expense_total,
        mobile_money_fee_total=totals.mobile_money_fee_total,
        stock_purchase_total=totals.stock_purchase_total,
        supplier_payment_total=totals.supplier_payment_total,
        personal_withdrawal_total=totals.personal_withdrawal_total,
        owner_contribution_total=totals.owner_contribution_total,
        internal_transfer_total=totals.internal_transfer_total,
        inflow_total=totals.inflow_total,
        outflow_total=totals.outflow_total,
        net_treasury_delta=totals.net_treasury_delta,
        operating_expenses=totals.operating_expenses,
        outgoing_refunds=totals.outgoing_refunds,
        accepted_returns=totals.accepted_returns,
        sorties_professionnelles=totals.sorties_professionnelles,
        sorties_totales_tresorerie=totals.sorties_totales_tresorerie,
    )

    daily_counts = {start + timedelta(days=i): 0 for i in range(7)}
    uncategorized = 0
    unassigned = 0
    _inflow = {
        TransactionType.CASH_SALE,
        TransactionType.MOBILE_MONEY_SALE,
        TransactionType.CUSTOMER_REPAYMENT,
        TransactionType.OWNER_CONTRIBUTION,
    }
    _outflow = {
        TransactionType.EXPENSE,
        TransactionType.STOCK_PURCHASE,
        TransactionType.SUPPLIER_PAYMENT,
        TransactionType.PERSONAL_WITHDRAWAL,
    }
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
        if tx_type in _inflow and not tx.account_id:
            unassigned += 1
        if tx_type in _outflow and not tx.account_id:
            unassigned += 1
        if tx_type == TransactionType.INTERNAL_TRANSFER and not (
            tx.account_id and tx.counter_account_id
        ):
            unassigned += 1

    now = business_now(business)
    balances_as_of = min(period_end, now)
    accounts = list(
        db.execute(
            select(FinancialAccount)
            .where(FinancialAccount.business_id == business_id)
            .order_by(FinancialAccount.created_at.asc())
        )
        .scalars()
        .all()
    )
    starting_balances = compute_expected_balances(
        db, business_id, as_of=period_start - timedelta(microseconds=1)
    )
    expected_by_account = compute_expected_balances(
        db, business_id, as_of=balances_as_of
    )

    try:
        closes = list_closes(db, business_id=business_id, limit=200)
    except ReconciliationServiceError:
        closes = []
    closes_in_week = [c for c in closes if start <= c.close_date <= end]
    latest_close: dict[str, object] = {}
    for close in sorted(closes_in_week, key=lambda c: (c.close_date, c.closed_at)):
        latest_close[close.account_id] = close

    weekly_accounts: list[WeeklyAccount] = []
    account_gaps: list[WeeklyGap] = []
    declared_by_account: dict[str, int | None] = {}
    declared_total = 0
    all_declared = True
    for account in accounts:
        close = latest_close.get(account.id)
        expected_balance = int(expected_by_account.get(account.id, account.opening_balance))
        declared_balance = int(close.declared_balance) if close else None
        declared_by_account[account.id] = declared_balance
        gap = (declared_balance - expected_balance) if declared_balance is not None else None
        if declared_balance is None:
            all_declared = False
        else:
            declared_total += declared_balance
        weekly_accounts.append(
            WeeklyAccount(
                id=account.id,
                name=account.name,
                account_type=account.account_type,
                currency=account.currency,
                opening_balance=int(account.opening_balance),
                theoretical_balance=expected_balance,
                expected_balance=expected_balance,
                declared_balance=declared_balance,
                difference=gap,
                gap=gap,
                closed_at=close.closed_at if close else None,
            )
        )
        account_gaps.append(
            WeeklyGap(
                account_id=account.id,
                account_name=account.name,
                account_type=account.account_type,
                opening_balance=int(account.opening_balance),
                expected_balance=expected_balance,
                declared_balance=declared_balance,
                gap=gap,
                declared_at=close.closed_at if close else None,
            )
        )

    opening_balance_total = sum(
        int(starting_balances.get(a.id, a.opening_balance)) for a in accounts
    )
    expected_cash_total = sum(expected_by_account.values())
    expected_cash_period_delta = expected_cash_total - opening_balance_total
    declared_cash_total = declared_total if all_declared and accounts else None
    gap_total = (
        (declared_cash_total - expected_cash_total)
        if declared_cash_total is not None
        else None
    )

    receivables = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id,
                CustomerReceivable.outstanding_amount > 0,
            )
        )
        .scalars()
        .all()
    )
    # D3 : l’ouverture est décidée par le helper central (statut canonique ou
    # alias legacy + reste > 0) ; le prédicat temporel reste inchangé (D5).
    open_receivables = [r for r in receivables if is_open_receivable(r)]
    # FIN-DATE : helper unique en dates du commerce (dû aujourd'hui n'est
    # plus compté en retard).
    overdue = [
        r for r in open_receivables if is_overdue_receivable(r, business_today(business))
    ]

    missing_days = [day for day, count in daily_counts.items() if count == 0]
    completeness, completeness_reasons, completeness_explanation = _completeness_for_period(
        period_dates=[start + timedelta(days=i) for i in range(7)],
        transactions=transactions,
        missing_days=missing_days,
        unassigned=unassigned,
        accounts=accounts,
        expected_by_account=expected_by_account,
        declared_by_account=declared_by_account,
    )
    possible_causes, control_questions = _possible_causes_and_questions(
        gap_total=gap_total,
        completeness=completeness,
        mobile_money_fee_total=totals.mobile_money_fee_total,
        uncategorized=uncategorized,
        has_negative_net_total=_has_negative_net_total(totals),
    )

    warnings: list[str] = []
    if not transactions:
        warnings.append("no_confirmed_transactions")
    if missing_days:
        warnings.append("missing_transaction_days")
    if uncategorized:
        warnings.append("uncategorized_transactions")
    if unassigned:
        warnings.append("unassigned_transactions")
    if end < business_today(business) and len(latest_close) < len(accounts):
        warnings.append("incomplete_account_declarations")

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
        opening_balance_total=opening_balance_total,
        collected_sales_total=totals.collected_sales_total,
        repayments_received_total=totals.repayments_total,
        expenses_total=totals.expense_total + totals.stock_purchase_total + totals.supplier_payment_total,
        sorties_professionnelles=totals.sorties_professionnelles,
        sorties_totales_tresorerie=totals.sorties_totales_tresorerie,
        mobile_money_fees_total=totals.mobile_money_fee_total,
        personal_withdrawals_total=totals.personal_withdrawal_total,
        expected_cash_total=expected_cash_total,
        expected_cash_period_delta=expected_cash_period_delta,
        declared_cash_total=declared_cash_total,
        gap_total=gap_total,
        activity=activity,
        accounts=weekly_accounts,
        account_gaps=account_gaps,
        closes=closes_read,
        receivables=WeeklyReceivables(
            open_count=len(open_receivables),
            overdue_count=len(overdue),
            total_outstanding=sum(receivable_remaining(r) for r in open_receivables),
        ),
        quality=WeeklyQuality(
            status=completeness,
            missing_days=missing_days,
            unassigned_transaction_count=unassigned,
            uncategorized_transaction_count=uncategorized,
            accounts_without_close=[a.name for a in accounts if a.id not in latest_close],
            warnings=warnings,
            reasons=completeness_reasons,
            explanation=completeness_explanation,
        ),
        possible_causes=possible_causes,
        control_questions=control_questions,
    )


def format_fcfa(amount: int) -> str:
    return f"{int(amount):,}".replace(",", " ") + " FCFA"


def summary_as_text(summary: WeeklySummary) -> str:
    a = summary.activity
    lines = [
        f"📅 *Ta semaine du {summary.week_start.isoformat()} au {summary.week_end.isoformat()}*",
        f"• Complet ? {summary.quality.status}. {summary.quality.explanation}",
        f"• Argent de départ : {format_fcfa(summary.opening_balance_total)}.",
        f"• CA brut : {format_fcfa(a.sales_gross)} ; retours : {format_fcfa(a.returns)} ; CA net : {format_fcfa(a.sales_net)}.",
        f"• Ventes payées : {format_fcfa(summary.collected_sales_total)} ; ventes à crédit (pas encore reçues) : {format_fcfa(a.credit_sales_total)}.",
        f"• Remboursements reçus : {format_fcfa(summary.repayments_received_total)}.",
        f"• Sorties professionnelles : {format_fcfa(a.sorties_professionnelles)} "
        f"(fonctionnement {format_fcfa(a.operating_expenses)} ; frais Mobile Money {format_fcfa(a.mobile_money_fee_total)} ; "
        f"achats de stock {format_fcfa(a.stock_purchase_total)} ; fournisseurs {format_fcfa(a.supplier_payment_total)} ; "
        f"remboursements sortants {format_fcfa(a.outgoing_refunds)} ; retours acceptés {format_fcfa(a.accepted_returns)}) ; "
        f"retraits pour toi : {format_fcfa(summary.personal_withdrawals_total)} ; "
        f"sorties totales de trésorerie : {format_fcfa(a.sorties_totales_tresorerie)}.",
        f"• Argent que tu devrais avoir : {format_fcfa(summary.expected_cash_total)}.",
    ]
    if summary.declared_cash_total is not None and summary.gap_total is not None:
        lines.append(
            f"• Argent réel déclaré : {format_fcfa(summary.declared_cash_total)} ; différence : {format_fcfa(summary.gap_total)}."
        )
    else:
        lines.append("• Argent réel déclaré : incomplet ; différence impossible à calculer proprement.")
    lines.append(
        f"• Clients qui te doivent encore : {format_fcfa(summary.receivables.total_outstanding)} "
        f"({summary.receivables.open_count} créance(s), dont {summary.receivables.overdue_count} en retard)."
    )
    for gap in summary.account_gaps:
        if gap.declared_balance is None or gap.gap is None:
            lines.append(
                f"• {gap.account_name} : attendu {format_fcfa(gap.expected_balance)}, réel non déclaré."
            )
        else:
            lines.append(
                f"• {gap.account_name} : attendu {format_fcfa(gap.expected_balance)}, "
                f"déclaré {format_fcfa(gap.declared_balance)}, différence {format_fcfa(gap.gap)}."
            )
    if summary.possible_causes:
        lines.append("• Pistes à vérifier : " + " ; ".join(summary.possible_causes) + ".")
    if summary.control_questions:
        lines.append("• À vérifier : " + " ; ".join(summary.control_questions) + ".")
    lines.append(summary.statement)
    return "\n".join(lines)
