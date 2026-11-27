from datetime import datetime
from zoneinfo import ZoneInfo

from app.models.enums import PaymentMethod, TransactionType
from app.services.transaction_extraction import DeterministicTransactionExtractor


TZ = ZoneInfo("Africa/Lome")


def _extract(text: str):
    extractor = DeterministicTransactionExtractor(default_timezone="Africa/Lome")
    return extractor.extract(text, now=datetime(2026, 4, 10, 10, 0, tzinfo=TZ))


def test_extract_simple_cash_sale():
    result = _extract("J'ai vendu 25 000 en cash aujourd'hui")
    assert result.success is True
    assert result.needs_clarification is False
    assert len(result.operations) == 1
    op = result.operations[0]
    assert op.transaction_type == TransactionType.CASH_SALE
    assert op.amount == 25000
    assert op.payment_method == PaymentMethod.CASH
    assert op.currency == "XOF"


def test_extract_multiple_operations_same_message():
    result = _extract("J'ai vendu 25 000 en cash et payé 3 000 de transport en cash")
    assert result.success is True
    assert result.needs_clarification is False
    assert len(result.operations) == 2
    assert result.operations[0].transaction_type == TransactionType.CASH_SALE
    assert result.operations[0].amount == 25000
    assert result.operations[1].transaction_type == TransactionType.EXPENSE
    assert result.operations[1].amount == 3000
    assert result.operations[1].category == "transport"


def test_extract_expense_with_category():
    result = _extract("J'ai payé 3 000 de transport en cash")
    assert result.success is True
    op = result.operations[0]
    assert op.transaction_type == TransactionType.EXPENSE
    assert op.amount == 3000
    assert op.category == "transport"
    assert op.payment_method == PaymentMethod.CASH


def test_extract_supplier_payment():
    result = _extract("J'ai payé 50 000 au fournisseur en cash")
    assert result.success is True
    op = result.operations[0]
    assert op.transaction_type == TransactionType.SUPPLIER_PAYMENT
    assert op.amount == 50000
    assert op.payment_method == PaymentMethod.CASH


def test_extract_credit_sale():
    result = _extract("Kossi me doit 10 000")
    assert result.success is True
    op = result.operations[0]
    assert op.transaction_type == TransactionType.CREDIT_SALE
    assert op.amount == 10000
    assert op.customer_name == "Kossi"
    assert op.payment_method in {PaymentMethod.UNKNOWN, PaymentMethod.CASH, PaymentMethod.MOBILE_MONEY}


def test_extract_customer_repayment():
    result = _extract("Kossi a remboursé 5 000 en cash")
    assert result.success is True
    op = result.operations[0]
    assert op.transaction_type == TransactionType.CUSTOMER_REPAYMENT
    assert op.amount == 5000
    assert op.customer_name == "Kossi"
    assert op.payment_method == PaymentMethod.CASH


def test_extract_ambiguous_message_needs_clarification():
    result = _extract("J'ai vendu 25 000 aujourd'hui")
    assert result.success is False
    assert result.needs_clarification is True
    assert result.clarification_question
    assert len(result.operations) == 1
    assert result.operations[0].needs_clarification is True


def test_extract_missing_amount_needs_clarification():
    result = _extract("J'ai payé le transport en cash")
    assert result.success is False
    assert result.needs_clarification is True
    assert "montant" in (result.clarification_question or "").lower()


def test_extract_invalid_or_non_financial_message():
    result = _extract("Bonjour")
    assert result.success is False
    assert result.needs_clarification is False
    assert result.operations == []
