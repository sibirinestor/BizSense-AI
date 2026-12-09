"""Fiabilité des montants dictés et des messages à opérations multiples.

Ces tests figent les cas critiques de la mission de finalisation :
- « 30 mille » ne doit jamais devenir 1 000 ou 30 ;
- un montant numérique ne doit pas être dupliqué par le lecteur de mots ;
- un message contenant plusieurs opérations de natures différentes doit
  produire une opération par événement, avec les dates et les montants exacts.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.models.enums import PaymentMethod, TransactionType
from app.services.french_numbers import find_word_amounts, parse_french_number
from app.services.transaction_extraction import DeterministicTransactionExtractor

TZ = ZoneInfo("Africa/Lome")
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=TZ)


def _extract(text: str):
    extractor = DeterministicTransactionExtractor(default_timezone="Africa/Lome")
    return extractor.extract(text, now=NOW)


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("trente mille", 30000),
        ("deux mille", 2000),
        ("cinq mille", 5000),
        ("dix mille", 10000),
        ("cinquante mille", 50000),
        ("cent mille", 100000),
        ("un million", 1000000),
        ("deux millions cinq cent mille", 2500000),
        ("deux mille cinq cents", 2500),
        ("trente-cinq mille", 35000),
        ("quatre-vingt mille", 80000),
    ],
)
def test_spoken_amounts_are_exact(words: str, expected: int):
    assert parse_french_number(words) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("30 mille", [30000]),
        ("J'ai vendu 30 mille", [30000]),
        ("J'ai vendu 50 mille francs", [50000]),
        ("J'ai vendu 100 mille", [100000]),
        ("J'ai vendu 30 mille 500", [30500]),
        # Les nombres purement numériques restent lus par AMOUNT_TOKEN_RE.
        ("J'ai vendu 30 000", []),
        ("J'ai vendu 30 000 francs", []),
        ("J'ai vendu 2 sacs à 1500", []),
        ("J'ai vendu trois sacs à cinq mille chacun", [5000]),
    ],
)
def test_word_amounts_read_mixed_digit_scale_without_duplicate(text, expected):
    assert [item.amount for item in find_word_amounts(text)] == expected


def test_mission_example_with_explicit_payment_methods_extracts_three_operations():
    result = _extract(
        "Hier j'ai vendu 30 mille cash, payé 2 mille de transport cash "
        "et Koffi m'a remis 5 mille cash sur sa dette."
    )

    assert len(result.operations) == 3
    sale, expense, repayment = result.operations
    assert sale.transaction_type == TransactionType.CASH_SALE
    assert sale.amount == 30000
    assert sale.payment_method == PaymentMethod.CASH
    assert expense.transaction_type == TransactionType.EXPENSE
    assert expense.amount == 2000
    assert expense.category == "transport"
    assert repayment.transaction_type == TransactionType.CUSTOMER_REPAYMENT
    assert repayment.amount == 5000
    assert repayment.customer_name == "Koffi"
    assert {op.occurred_at.date() for op in result.operations} == {NOW.date().replace(day=8)}
    assert result.success is True
    assert result.needs_clarification is False


def test_mission_example_without_payment_methods_still_detects_all_operations():
    result = _extract(
        "Hier j'ai vendu 30 mille, payé 2 mille de transport "
        "et Koffi m'a remis 5 mille sur sa dette."
    )

    assert [op.transaction_type for op in result.operations] == [
        TransactionType.CASH_SALE,
        TransactionType.EXPENSE,
        TransactionType.CUSTOMER_REPAYMENT,
    ]
    assert [op.amount for op in result.operations] == [30000, 2000, 5000]
    assert result.operations[2].customer_name == "Koffi"
    # Sans moyen de paiement, aucun aperçu ne doit être confirmable en l'état.
    assert result.needs_clarification is True


def test_payment_precision_is_not_split_into_a_second_expense():
    result = _extract("J'ai acheté 10 sacs à 4000 et payé 40 000 en cash")

    assert len(result.operations) == 1
    assert result.operations[0].transaction_type == TransactionType.STOCK_PURCHASE
    assert result.operations[0].amount == 40000
    assert result.operations[0].payment_method == PaymentMethod.CASH


def test_explicit_future_word_demain_never_becomes_today():
    result = _extract("J'ai vendu 5000 cash demain")

    assert result.operations[0].needs_clarification is True
    assert "futur" in (result.clarification_question or "").lower()
