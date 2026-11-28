from datetime import datetime
from zoneinfo import ZoneInfo

from app.models.enums import PaymentMethod, TransactionType
from app.schemas.transaction import TransactionOperationDraft
from app.services.financial_rules import evaluate_operation, validate_operations


TZ = ZoneInfo("Africa/Lome")
NOW = datetime(2026, 4, 10, 12, 0, tzinfo=TZ)


def draft(**kwargs):
    base = dict(
        operation_index=1,
        transaction_type=TransactionType.CASH_SALE,
        amount=1000,
        currency="XOF",
        category="vente",
        payment_method=PaymentMethod.CASH,
        description="test",
        occurred_at=NOW,
    )
    base.update(kwargs)
    return TransactionOperationDraft(**base)


def test_cash_sale_impacts():
    impact = evaluate_operation(draft(transaction_type=TransactionType.CASH_SALE, amount=25000, payment_method=PaymentMethod.CASH))
    assert impact.sales_delta == 25000
    assert impact.cash_delta == 25000
    assert impact.mobile_money_delta == 0
    assert impact.receivable_delta == 0
    assert impact.consolidated_treasury_delta == 25000
    assert impact.creates_sale is True
    assert impact.creates_encaissement is True


def test_mobile_money_sale_impacts():
    impact = evaluate_operation(draft(transaction_type=TransactionType.MOBILE_MONEY_SALE, amount=15000, payment_method=PaymentMethod.MOBILE_MONEY))
    assert impact.sales_delta == 15000
    assert impact.cash_delta == 0
    assert impact.mobile_money_delta == 15000
    assert impact.consolidated_treasury_delta == 15000
    assert impact.creates_encaissement is True


def test_credit_sale_creates_receivable_not_treasury():
    impact = evaluate_operation(
        draft(transaction_type=TransactionType.CREDIT_SALE, amount=10000, payment_method=PaymentMethod.UNKNOWN, customer_name="Kossi")
    )
    assert impact.sales_delta == 10000
    assert impact.receivable_delta == 10000
    assert impact.cash_delta == 0
    assert impact.mobile_money_delta == 0
    assert impact.consolidated_treasury_delta == 0
    assert impact.creates_sale is True
    assert impact.creates_encaissement is False
    assert impact.affects_consolidated_treasury is False


def test_customer_repayment_reduces_receivable_and_increases_funds():
    impact = evaluate_operation(
        draft(
            transaction_type=TransactionType.CUSTOMER_REPAYMENT,
            amount=5000,
            payment_method=PaymentMethod.CASH,
            customer_name="Kossi",
        )
    )
    assert impact.sales_delta == 0
    assert impact.creates_sale is False
    assert impact.receivable_delta == -5000
    assert impact.cash_delta == 5000
    assert impact.consolidated_treasury_delta == 5000
    assert impact.creates_encaissement is True


def test_supplier_payment_is_outflow():
    impact = evaluate_operation(
        draft(transaction_type=TransactionType.SUPPLIER_PAYMENT, amount=50000, payment_method=PaymentMethod.CASH)
    )
    assert impact.cash_delta == -50000
    assert impact.consolidated_treasury_delta == -50000
    assert impact.professional_expense_delta == 0
    assert impact.stock_purchase_delta == 0


def test_stock_purchase_distinct_from_expense():
    stock = evaluate_operation(
        draft(transaction_type=TransactionType.STOCK_PURCHASE, amount=20000, payment_method=PaymentMethod.CASH)
    )
    expense = evaluate_operation(
        draft(transaction_type=TransactionType.EXPENSE, amount=20000, payment_method=PaymentMethod.CASH)
    )
    assert stock.stock_purchase_delta == 20000
    assert stock.professional_expense_delta == 0
    assert expense.professional_expense_delta == 20000
    assert expense.stock_purchase_delta == 0
    assert stock.cash_delta == -20000
    assert expense.cash_delta == -20000


def test_personal_withdrawal_not_professional_expense():
    impact = evaluate_operation(
        draft(transaction_type=TransactionType.PERSONAL_WITHDRAWAL, amount=7000, payment_method=PaymentMethod.MOBILE_MONEY)
    )
    assert impact.personal_withdrawal_delta == 7000
    assert impact.professional_expense_delta == 0
    assert impact.mobile_money_delta == -7000
    assert impact.consolidated_treasury_delta == -7000


def test_internal_transfer_neutral_consolidated_treasury():
    impact = evaluate_operation(
        draft(
            transaction_type=TransactionType.INTERNAL_TRANSFER,
            amount=10000,
            payment_method=PaymentMethod.UNKNOWN,
            source_account="cash",
            destination_account="mobile_money",
        )
    )
    assert impact.cash_delta == -10000
    assert impact.mobile_money_delta == 10000
    assert impact.consolidated_treasury_delta == 0
    assert impact.affects_consolidated_treasury is False


def test_net_profit_not_computed():
    result = validate_operations([draft(transaction_type=TransactionType.CASH_SALE, amount=25000, payment_method=PaymentMethod.CASH)])
    assert result.ok is True
    assert result.can_compute_net_profit is False
    assert result.net_profit_reason


def test_validation_requires_payment_method_for_expense():
    result = validate_operations(
        [draft(transaction_type=TransactionType.EXPENSE, amount=3000, payment_method=PaymentMethod.UNKNOWN)]
    )
    assert result.ok is False
    assert any("payment_method_required" in e for e in result.errors)
