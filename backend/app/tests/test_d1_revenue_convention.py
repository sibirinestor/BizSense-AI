"""D1 human convention — CA brut / retours acceptés / CA net.

CA brut = commercial value of confirmed sales after discounts, regardless of
payment or amount paid. CA net = CA brut - accepted returns. No retroactive
rewrite. Reversals add returns for sale reversals; incoming remboursement,
transfers, owner contributions, expenses and supplier payments are excluded.
Synthetic only; no D4/D5 changes.
"""

from __future__ import annotations

from app.models.enums import TransactionType
from app.models.finance import Transaction
from app.services.activity_aggregator import aggregate_activity


def _tx(
    tx_type: TransactionType,
    amount: int,
    *,
    reversal_of_id: str | None = None,
    category: str | None = None,
) -> Transaction:
    return Transaction(
        type=tx_type,
        amount=amount,
        reversal_of_id=reversal_of_id,
        category=category,
        currency="XOF",
        description="synthetic D1 test",
    )


def test_d1_gross_returns_net_and_invariant():
    result = aggregate_activity(
        [
            _tx(TransactionType.CASH_SALE, 10000),
            _tx(TransactionType.CASH_SALE, 3000, reversal_of_id="original-sale"),
            _tx(TransactionType.EXPENSE, 5000, category="remboursement_sortant"),
            _tx(TransactionType.CUSTOMER_REPAYMENT, 4000),
            _tx(TransactionType.INTERNAL_TRANSFER, 2000),
        ]
    )
    assert result.sales_gross == 10000
    assert result.returns == 3000
    assert result.sales_net == result.sales_total == result.sales_gross - result.returns
    assert result.sales_net == 7000
    # Remboursement sortant / remboursement reçu / transfert ne touchent pas CA.
    assert result.expense_total == 5000
    assert result.repayments_total == 4000
    assert result.internal_transfer_total == 2000


def test_d1_cash_mobile_credit_sales_count_fully_before_returns():
    result = aggregate_activity(
        [
            _tx(TransactionType.CASH_SALE, 5000),
            _tx(TransactionType.MOBILE_MONEY_SALE, 7000),
            _tx(TransactionType.CREDIT_SALE, 11000),
        ]
    )
    assert result.sales_gross == result.sales_net == result.sales_total == 23000
    assert result.returns == 0
    # Paid vs outstanding credit is not read from `CUSTOMER_REPAYMENT`; a credit
    # sale already contributes its full commercial value to CA brut.
    assert result.repayments_total == 0


def test_d1_partial_and_full_return_are_counted_once():
    partial = aggregate_activity(
        [
            _tx(TransactionType.MOBILE_MONEY_SALE, 20000),
            _tx(TransactionType.MOBILE_MONEY_SALE, 5000, reversal_of_id="sale"),
        ]
    )
    assert partial.sales_gross == 20000
    assert partial.returns == 5000
    assert partial.sales_net == 15000

    full = aggregate_activity(
        [
            _tx(TransactionType.CREDIT_SALE, 20000),
            _tx(TransactionType.CREDIT_SALE, 20000, reversal_of_id="sale"),
        ]
    )
    assert full.sales_gross == 20000
    assert full.returns == 20000
    assert full.sales_net == 0


def test_d1_excludes_money_movement_and_returned_credit_reduction_from_revenue():
    result = aggregate_activity(
        [
            _tx(TransactionType.CUSTOMER_REPAYMENT, 5000),
            _tx(TransactionType.SUPPLIER_PAYMENT, 5000),
            _tx(TransactionType.PERSONAL_WITHDRAWAL, 5000),
            _tx(TransactionType.OWNER_CONTRIBUTION, 5000),
            _tx(TransactionType.INTERNAL_TRANSFER, 5000),
            _tx(TransactionType.EXPENSE, 5000, category="remboursement_sortant"),
            _tx(TransactionType.EXPENSE, 5000, category="transport"),
        ]
    )
    assert result.sales_gross == result.returns == result.sales_net == 0
    # Simple remboursement output and other expenses do not reduce CA net.
    assert result.sales_total == 0
    assert result.expense_total == 10000


def test_d1_correction_source_and_no_double_count():
    corrected = aggregate_activity([_tx(TransactionType.CASH_SALE, 8000)])
    assert corrected.sales_gross == corrected.sales_net == 8000
    # No reversal + replacement was implicitly created. No duplicate count.
    assert corrected.sales_total == corrected.sales_gross - corrected.returns


def test_d1_confirmed_amount_correction_adjusts_ca_once_with_audit(
    client, db_session, auth_context
):
    from sqlalchemy import select

    from app.models.merchant import User
    from app.schemas.transaction import TransactionCorrection
    from app.services.transaction_service import correct_transaction

    number = "+22879998101"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "J'ai vendu 10 000 cash."},
    )
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "1"})
    db_session.expire_all()
    original = db_session.execute(select(Transaction)).scalars().one()
    assert original.type == TransactionType.CASH_SALE

    actor = db_session.get(User, auth_context["user"]["id"])
    assert actor is not None
    correct_transaction(
        db_session,
        transaction=original,
        payload=TransactionCorrection(amount=8000, reason="Correction D1 synthétique"),
        actor=actor,
    )
    db_session.flush()
    db_session.expire_all()
    rows = db_session.execute(select(Transaction)).scalars().all()
    assert len(rows) == 1  # no reversal + replacement, no duplicate
    totals = aggregate_activity(rows)
    assert totals.sales_gross == totals.sales_net == 8000
    assert totals.returns == 0


def test_d1_business_intelligence_split_sale_and_transaction_without_double_count():
    from app.models.sales import Sale
    from app.services.business_intelligence_service import _revenue_split

    sale = Sale(id="sale-1", business_id="business-1", total_amount=10000)
    txs = [
        # Sale-linked paid + credit split: `Sale.total_amount` already counted.
        _tx(TransactionType.CASH_SALE, 4000),
    ]
    txs[0].sale_id = "sale-1"
    credit = _tx(TransactionType.CREDIT_SALE, 6000)
    credit.sale_id = "sale-1"
    txs.append(credit)
    txs.append(_tx(TransactionType.CASH_SALE, 3000))  # standalone sale
    reversal = _tx(TransactionType.CASH_SALE, 2000, reversal_of_id="sale-1")
    txs.append(reversal)

    assert _revenue_split([sale], txs) == (13000, 2000, 11000)


def test_d1_business_intelligence_excludes_repayments_refunds_transfers_and_apports():
    from app.models.sales import Sale
    from app.services.business_intelligence_service import _revenue_split

    sale = Sale(id="sale-1", business_id="business-1", total_amount=10000)
    txs = [
        _tx(TransactionType.CUSTOMER_REPAYMENT, 4000),
        _tx(TransactionType.EXPENSE, 4000, category="remboursement_sortant"),
        _tx(TransactionType.INTERNAL_TRANSFER, 4000),
        _tx(TransactionType.OWNER_CONTRIBUTION, 4000),
        _tx(TransactionType.SUPPLIER_PAYMENT, 4000),
    ]
    assert _revenue_split([sale], txs) == (10000, 0, 10000)


def test_d1_accepted_return_expense_category_reduces_revenue_but_is_not_operating_expense():
    result = aggregate_activity(
        [
            _tx(TransactionType.CASH_SALE, 10000),
            _tx(TransactionType.EXPENSE, 3000, category="retour_vente"),
        ]
    )
    assert result.sales_gross == 10000
    assert result.returns == 3000
    assert result.sales_net == 7000
    assert result.expense_total == 0
    assert result.returns + result.expense_total + result.sales_gross - result.sales_gross == 3000
    # Payout itself is tracked in `outflow_total`, not mislabeled as a second
    # operating expense. No remboursement separate + return double count unless
    # a separate payment event is actually recorded.
    assert result.outflow_total == 3000
