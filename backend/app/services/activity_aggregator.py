"""Agrégation unique des transactions confirmées par type.

Utilisée par le résumé hebdomadaire et par les réponses de consultation afin
d'éviter deux classifications divergentes des mêmes mouvements.

FIN-D4 (recommandation du registre de décisions produit, statut PROPOSÉE —
non approuvée à ce jour) : cette fonction est le classifieur canonique des
sorties. Elle expose des seaux nommés et disjoints :

* ``operating_expenses`` — dépenses de fonctionnement (EXPENSE hors frais
  Mobile Money reconnus, hors ``retour_vente`` et hors
  ``remboursement_sortant``) ;
* ``mobile_money_fees`` — frais Mobile Money reconnus (alias de
  ``mobile_money_fee_total``) ;
* ``stock_purchases`` — achats de stock (alias de ``stock_purchase_total``) ;
* ``supplier_payments`` — paiements fournisseurs (alias de
  ``supplier_payment_total``) ;
* ``outgoing_refunds`` — remboursements sortants hors retour
  (``EXPENSE``/``remboursement_sortant``) ;
* ``accepted_returns`` — retours acceptés remboursés comptabilisés en
  sortie de trésorerie (``EXPENSE``/``retour_vente``). À ne pas confondre
  avec ``returns`` (convention D1 du CA), qui inclut en plus les reversals
  de ventes : un reversal de vente n'est pas une sortie ``outflow_total``
  (il passe par un encaissement négatif), donc il n'entre pas dans
  ``accepted_returns`` afin que la partition de ``outflow_total`` soit exacte ;
* ``personal_withdrawals`` — retraits personnels (alias de
  ``personal_withdrawal_total``) ;
* ``owner_contributions`` — apports du propriétaire (alias de
  ``owner_contribution_total``), en entrée.

Totaux dérivés nommés (toujours la somme de leurs seaux) :

* ``sorties_professionnelles`` = operating + frais + stock + fournisseurs
  + remboursements sortants + retours acceptés ;
* ``sorties_totales_tresorerie`` = sorties professionnelles + retraits
  personnels. C'est exactement ``outflow_total``.

Alias historiques conservés à sémantique inchangée (compatibilité des
consommateurs et des tests existants) :

* ``expense_total`` = operating_expenses + outgoing_refunds (tout EXPENSE
  hors frais reconnus et hors ``retour_vente``) ;
* ``operating_expense_total`` = expense_total + mobile_money_fee_total
  (= operating + remboursements sortants + frais) ;
* ``returns`` / ``sales_total`` / ``sales_net`` : convention D1 inchangée.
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


def is_outgoing_refund(category: str | None) -> bool:
    """Remboursement sortant hors retour accepté (catégorie canonique FIN-D4)."""
    return normalize_financial_category(category) == "remboursement_sortant"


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
    # FIN-D4 named buckets (disjoint partition of EXPENSE outflows).
    # ``operating_expenses``/``outgoing_refunds``/``accepted_returns`` are
    # accumulated directly; ``expense_total`` (legacy = operating +
    # outgoing) is also accumulated for backward compatibility.
    operating_expenses: int = 0
    outgoing_refunds: int = 0
    accepted_returns: int = 0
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
        # Legacy alias (unchanged semantics): expense_total (operating +
        # outgoing refunds) + recognized MoMo fees. Prefer the named
        # FIN-D4 buckets (``operating_expenses``, ``mobile_money_fees``,
        # ``outgoing_refunds``) in new code.
        return self.expense_total + self.mobile_money_fee_total

    # --- FIN-D4 named bucket aliases (same values as the *_total fields) ---
    @property
    def mobile_money_fees(self) -> int:
        return self.mobile_money_fee_total

    @property
    def stock_purchases(self) -> int:
        return self.stock_purchase_total

    @property
    def supplier_payments(self) -> int:
        return self.supplier_payment_total

    @property
    def personal_withdrawals(self) -> int:
        return self.personal_withdrawal_total

    @property
    def owner_contributions(self) -> int:
        return self.owner_contribution_total

    @property
    def sorties_professionnelles(self) -> int:
        """Operating + fees + stock + supplier + outgoing refunds + accepted returns."""
        return (
            self.operating_expenses
            + self.mobile_money_fee_total
            + self.stock_purchase_total
            + self.supplier_payment_total
            + self.outgoing_refunds
            + self.accepted_returns
        )

    @property
    def sorties_totales_tresorerie(self) -> int:
        """Professional outflows + personal withdrawals (== ``outflow_total``)."""
        return self.sorties_professionnelles + self.personal_withdrawal_total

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
                # FIN-D4 : c'est le seau ``accepted_returns`` (sortie cash),
                # distinct de ``returns`` (D1, inclut les reversals de vente).
                totals.returns += raw_amount if not is_reversal else -raw_amount
                totals.accepted_returns += amount
                totals.outflow_total += amount
            elif is_mobile_money_fee(tx.category):
                totals.mobile_money_fee_total += amount
                totals.outflow_total += amount
            elif is_outgoing_refund(tx.category):
                # FIN-D4 : remboursement sortant hors retour — ni dépense de
                # fonctionnement, ni retour. Il reste inclus dans l'alias
                # historique ``expense_total`` (sémantique inchangée).
                totals.outgoing_refunds += amount
                totals.expense_total += amount
                totals.outflow_total += amount
            else:
                totals.operating_expenses += amount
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
