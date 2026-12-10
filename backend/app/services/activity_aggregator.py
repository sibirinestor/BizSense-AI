"""Agrégation unique des transactions confirmées par type.

Utilisée par le résumé hebdomadaire et par les réponses de consultation afin
d'éviter deux classifications divergentes des mêmes mouvements.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models.enums import TransactionType
from app.models.finance import Transaction

MOBILE_MONEY_FEE_CATEGORIES = {
    "frais_mobile_money",
    "frais mobile money",
    "frais momo",
    "mobile money fee",
    "frais de retrait mobile money",
    "frais de transfert mobile money",
}


def normalize_financial_category(value: str | None) -> str:
    return " ".join((value or "").strip().lower().split())


def is_mobile_money_fee(category: str | None) -> bool:
    normalized = normalize_financial_category(category)
    if normalized in MOBILE_MONEY_FEE_CATEGORIES:
        return True
    compact = normalized.replace("_", " ")
    return "frais" in compact and ("mobile money" in compact or "momo" in compact)


@dataclass
class ActivityTotals:
    transaction_count: int = 0
    cash_sales_total: int = 0
    mobile_money_sales_total: int = 0
    credit_sales_total: int = 0
    repayments_total: int = 0
    expense_total: int = 0
    mobile_money_fee_total: int = 0
    stock_purchase_total: int = 0
    supplier_payment_total: int = 0
    personal_withdrawal_total: int = 0
    owner_contribution_total: int = 0
    internal_transfer_total: int = 0
    inflow_total: int = 0
    outflow_total: int = 0
    # D1 convention: gross sales - accepted returns/reversals = net revenue.
    # CA brut counts commercial value of confirmed sales after discounts,
    # independently of payment method, amount paid or outstanding credit.
    sales_gross: int = 0
    returns: int = 0

    @property
    def sales_total(self) -> int:
        """Compatibility alias for **sales_net** (D1: sales_gross - returns)."""
        return self.sales_gross - self.returns

    @property
    def sales_net(self) -> int:
        return self.sales_total

    @property
    def collected_sales_total(self) -> int:
        return self.cash_sales_total + self.mobile_money_sales_total

    @property
    def operating_expense_total(self) -> int:
        return self.expense_total + self.mobile_money_fee_total

    @property
    def net_treasury_delta(self) -> int:
        return self.inflow_total - self.outflow_total


def aggregate_activity(transactions: list[Transaction]) -> ActivityTotals:
    totals = ActivityTotals()
    for tx in transactions:
        tx_type = TransactionType(tx.type)
        is_reversal = bool(tx.reversal_of_id)
        raw_amount = int(tx.amount)
        # Un reversal conserve le type de l'opération d'origine mais inverse
        # ses effets ; il ne crée pas une nouvelle activité commerciale.
        sign = -1 if is_reversal else 1
        amount = sign * raw_amount
        totals.transaction_count += 1
        if tx_type == TransactionType.CASH_SALE:
            totals.cash_sales_total += amount
            totals.inflow_total += amount
            totals.sales_gross += raw_amount if not is_reversal else 0
            totals.returns += raw_amount if is_reversal else 0
        elif tx_type == TransactionType.MOBILE_MONEY_SALE:
            totals.mobile_money_sales_total += amount
            totals.inflow_total += amount
            totals.sales_gross += raw_amount if not is_reversal else 0
            totals.returns += raw_amount if is_reversal else 0
        elif tx_type == TransactionType.CREDIT_SALE:
            totals.credit_sales_total += amount
            totals.sales_gross += raw_amount if not is_reversal else 0
            totals.returns += raw_amount if is_reversal else 0
        elif tx_type == TransactionType.CUSTOMER_REPAYMENT:
            totals.repayments_total += amount
            totals.inflow_total += amount
        elif tx_type == TransactionType.EXPENSE:
            if normalize_financial_category(tx.category) == "retour_vente":
                # Retour accepté + remboursement : le retour diminue le CA,
                # le remboursement sortant est séparé par l'événement `EXPENSE`.
                # `EXPENSE retour_vente` transporte ici un retour + payback ;
                # ne pas le compter aussi comme dépense opérationnelle.
                totals.returns += raw_amount if not is_reversal else -raw_amount
                totals.outflow_total += amount
            elif is_mobile_money_fee(tx.category):
                totals.mobile_money_fee_total += amount
                totals.outflow_total += amount
            else:
                totals.expense_total += amount
                totals.outflow_total += amount
        elif tx_type == TransactionType.STOCK_PURCHASE:
            totals.stock_purchase_total += amount
            totals.outflow_total += amount
        elif tx_type == TransactionType.SUPPLIER_PAYMENT:
            totals.supplier_payment_total += amount
            totals.outflow_total += amount
        elif tx_type == TransactionType.PERSONAL_WITHDRAWAL:
            totals.personal_withdrawal_total += amount
            totals.outflow_total += amount
        elif tx_type == TransactionType.OWNER_CONTRIBUTION:
            totals.owner_contribution_total += amount
            totals.inflow_total += amount
        elif tx_type == TransactionType.INTERNAL_TRANSFER:
            # Un transfert entre comptes n'est ni un encaissement ni une
            # dépense : il gonflerait les deux totaux sans créer de revenu.
            totals.internal_transfer_total += amount
    return totals
