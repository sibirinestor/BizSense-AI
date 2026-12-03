"""Phase H — finalisation de l'assistant vocal.

Tous les scénarios utilisent les providers simulés/déterministes : aucun appel
STT, LLM, TTS ou fournisseur de paiement réel n'est effectué.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.ai.sale_extraction import SimulatedSaleExtractionProvider
from app.models.enums import SaleStatus, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.sales import Sale, SaleLine
from app.services.assistant_insights import answer_business_question
from app.services.french_numbers import find_word_amounts, parse_french_number
from app.services.transaction_extraction import DeterministicTransactionExtractor


def _sim(client, number: str, text: str, **extra):
    payload = {"from_number": number, "text": text}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


def _body(response) -> str:
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _product(client, *, name: str, sale_price: int, unit: str = "pièce"):
    response = client.post(
        "/api/products", json={"name": name, "unit": unit, "sale_price": sale_price}
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Nombres en lettres
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("quinze mille", 15000),
        ("deux mille cinq cents", 2500),
        ("dix mille", 10000),
        ("vingt mille", 20000),
        ("quatre-vingt-dix-neuf", 99),
        ("cent cinquante", 150),
    ],
)
def test_french_number_words(words, expected):
    assert parse_french_number(words) == expected


def test_word_amounts_ignore_quantities_without_money_context():
    # « trois » ne doit pas devenir un montant : seul le prix compte.
    amounts = find_word_amounts("J'ai vendu trois sacs de riz à cinq mille chacun.")
    assert [item.amount for item in amounts] == [5000]


def test_deterministic_extractor_understands_spoken_amounts():
    extractor = DeterministicTransactionExtractor()
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)

    sale = extractor.extract(
        "J'ai vendu pour quinze mille francs aujourd'hui.", now=now
    )
    assert sale.operations[0].amount == 15000

    expense = extractor.extract(
        "J'ai dépensé cinq mille francs pour le transport.", now=now
    )
    assert expense.operations[0].amount == 5000
    assert expense.operations[0].category == "transport"

    mobile = extractor.extract("J'ai reçu dix mille francs par Flooz.", now=now)
    assert mobile.success is True
    assert mobile.operations[0].amount == 10000
    assert mobile.operations[0].payment_method.value == "mobile_money"


def test_simulated_sale_provider_understands_spoken_prices_and_client_prefix():
    provider = SimulatedSaleExtractionProvider()

    import asyncio

    draft = asyncio.run(
        provider.extract_sale("J'ai vendu trois sacs de riz à cinq mille chacun.")
    )
    assert draft.is_sale is True
    assert draft.lines[0].product_text == "riz"
    assert draft.lines[0].quantity == Decimal("3")
    assert draft.lines[0].unit_price == 5000

    draft = asyncio.run(
        provider.extract_sale(
            "Le client Ama a pris deux sacs de riz à cinq mille chacun."
        )
    )
    assert draft.is_sale is True
    assert draft.customer_name == "Ama"
    assert draft.lines[0].product_text == "riz"
    assert draft.lines[0].unit_price == 5000


# ---------------------------------------------------------------------------
# Consultations : bilan journalier et top produits
# ---------------------------------------------------------------------------


@pytest.fixture()
def seeded_sale(db_session, auth_context):
    now = datetime.now(timezone.utc)
    sale = Sale(
        business_id=auth_context["business_id"],
        status=SaleStatus.CONFIRMED,
        sale_date=now,
        subtotal=15000,
        total_amount=15000,
        amount_paid=15000,
        amount_due=0,
        payment_method="cash",
    )
    db_session.add(sale)
    db_session.flush()
    db_session.add(
        SaleLine(
            business_id=auth_context["business_id"],
            sale_id=sale.id,
            description="Riz",
            quantity=Decimal("3"),
            unit="sac",
            unit_price=5000,
            line_total=15000,
        )
    )
    db_session.add(
        Transaction(
            business_id=auth_context["business_id"],
            type=TransactionType.CASH_SALE,
            status=TransactionStatus.CONFIRMED,
            amount=15000,
            currency="XOF",
            category="vente",
            description="vente riz",
            occurred_at=now,
        )
    )
    db_session.commit()
    return sale


def test_daily_summary_is_not_the_weekly_summary(db_session, auth_context, seeded_sale):
    answer = answer_business_question(
        db_session,
        business_id=auth_context["business_id"],
        text="Fais-moi le bilan de la journée.",
    )
    assert answer is not None
    assert "Bilan de la journée" in answer
    assert "15 000 FCFA" in answer
    assert "semaine" not in answer.lower()


def test_top_products_query_uses_confirmed_sale_lines(
    db_session, auth_context, seeded_sale
):
    answer = answer_business_question(
        db_session,
        business_id=auth_context["business_id"],
        text="Quels sont mes produits qui se vendent le mieux ?",
    )
    assert answer is not None
    assert "Riz" in answer
    assert "15 000 FCFA" in answer
    assert "3 unités" in answer


# ---------------------------------------------------------------------------
# Scénarios conversationnels de bout en bout (canal simulé, base SQLite)
# ---------------------------------------------------------------------------


def test_e2e_cash_sale_with_amount_in_words(client, db_session):
    _product(client, name="Riz", sale_price=5000, unit="sac")
    number = "+22885000001"
    _sim(client, number, "Bonjour")

    recap = _body(
        _sim(
            client,
            number,
            "J'ai vendu trois sacs de riz à cinq mille chacun, payé quinze mille cash.",
        )
    )
    assert "RÉCAPITULATIF DE LA VENTE" in recap
    assert "15 000 FCFA" in recap

    confirmed = _body(_sim(client, number, "1"))
    assert "Vente enregistrée avec succès" in confirmed

    sales = list(db_session.execute(select(Sale)).scalars().all())
    assert len(sales) == 1
    assert sales[0].total_amount == 15000
    assert sales[0].status == SaleStatus.CONFIRMED


def test_e2e_expense_with_amount_in_words(client, db_session):
    number = "+22885000002"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai dépensé cinq mille francs pour le transport."))
    assert "cash" in body.lower() and "mobile money" in body.lower()

    body = _body(_sim(client, number, "cash"))
    assert "5 000 FCFA" in body
    assert "Confirme" in body or "confirmer" in body.lower()
    _body(_sim(client, number, "1"))

    db_session.expire_all()
    transactions = list(
        db_session.execute(
            select(Transaction).where(Transaction.type == TransactionType.EXPENSE)
        ).scalars().all()
    )
    assert len(transactions) == 1
    assert transactions[0].amount == 5000
    assert transactions[0].category == "transport"


def test_e2e_mobile_money_sale_with_amount_in_words(client, db_session):
    _product(client, name="Riz", sale_price=5000, unit="sac")
    number = "+22885000004"
    _sim(client, number, "Bonjour")

    recap = _body(
        _sim(
            client,
            number,
            "J'ai vendu deux sacs de riz à cinq mille chacun, payé dix mille par Flooz.",
        )
    )
    assert "10 000 FCFA" in recap
    _body(_sim(client, number, "1"))

    db_session.expire_all()
    transactions = list(db_session.execute(select(Transaction)).scalars().all())
    assert len(transactions) == 1
    assert transactions[0].type == TransactionType.MOBILE_MONEY_SALE
    assert transactions[0].amount == 10000


def test_e2e_credit_sale_asks_missing_price_then_customer(client, db_session):
    _product(client, name="Riz", sale_price=5000, unit="sac")
    number = "+22885000005"
    _sim(client, number, "Bonjour")

    body = _body(
        _sim(client, number, "Un client vient de prendre deux sacs de riz à crédit.")
    )
    # Le prix catalogue (5 000) est repris, mais l'identité du client manque.
    assert "client" in body.lower()
    assert "10 000 FCFA" in body

    body = _body(_sim(client, number, "Kofi"))
    assert "10 000 FCFA" in body
    _body(_sim(client, number, "1"))

    db_session.expire_all()
    sales = list(db_session.execute(select(Sale)).scalars().all())
    assert len(sales) == 1
    assert sales[0].total_amount == 10000
    assert sales[0].amount_paid == 0
    assert sales[0].amount_due == 10000
    assert sales[0].customer_id is not None


def test_e2e_generic_correction_accepts_word_amount(client, db_session):
    number = "+22885000006"
    _sim(client, number, "Bonjour")
    _body(_sim(client, number, "J'ai dépensé cinq mille francs pour le transport."))
    _body(_sim(client, number, "cash"))

    _body(_sim(client, number, "2"))
    corrected = _body(_sim(client, number, "Non, je voulais dire vingt mille."))
    assert "20 000 FCFA" in corrected
    _body(_sim(client, number, "1"))

    db_session.expire_all()
    transactions = list(
        db_session.execute(
            select(Transaction).where(Transaction.type == TransactionType.EXPENSE)
        ).scalars().all()
    )
    assert len(transactions) == 1
    assert transactions[0].amount == 20000


def test_e2e_sale_price_correction_accepts_word_amount(client, db_session):
    _product(client, name="Riz", sale_price=5000, unit="sac")
    number = "+22885000012"
    _sim(client, number, "Bonjour")
    _body(
        _sim(
            client,
            number,
            "J'ai vendu deux sacs de riz à cinq mille chacun, payé dix mille cash.",
        )
    )
    _body(_sim(client, number, "2"))
    corrected = _body(_sim(client, number, "prix du riz à six mille"))
    assert "2 000 FCFA" in corrected  # 12 000 dus, 10 000 déjà payés
    preview = _body(_sim(client, number, "Kofi"))
    assert "12 000 FCFA" in preview
    _body(_sim(client, number, "1"))

    db_session.expire_all()
    sales = list(db_session.execute(select(Sale)).scalars().all())
    assert len(sales) == 1
    assert sales[0].total_amount == 12000


def test_e2e_unknown_question_writes_nothing(client, db_session):
    number = "+22885000007"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Quelle est la capitale du Togo ?")

    db_session.expire_all()
    assert list(db_session.execute(select(Transaction)).scalars().all()) == []
    assert list(db_session.execute(select(Sale)).scalars().all()) == []


def test_e2e_daily_summary_through_chat(client, db_session, seeded_sale):
    number = "+22885000008"
    _sim(client, number, "Bonjour")
    body = _body(_sim(client, number, "Fais-moi le bilan de la journée."))
    assert "Bilan de la journée" in body
    assert "15 000 FCFA" in body


def test_e2e_top_products_through_chat(client, db_session, seeded_sale):
    number = "+22885000009"
    _sim(client, number, "Bonjour")
    body = _body(
        _sim(client, number, "Quels sont mes produits qui se vendent le mieux ?")
    )
    assert "Riz" in body
    assert "15 000 FCFA" in body


def test_e2e_duplicate_webhook_message_is_not_reprocessed(client, db_session):
    _product(client, name="Riz", sale_price=5000, unit="sac")
    number = "+22885000010"
    _sim(client, number, "Bonjour")
    payload = {
        "from_number": number,
        "text": "J'ai vendu trois sacs de riz à cinq mille chacun, payé quinze mille cash.",
        "external_message_id": "phase-h-duplicate-1",
    }
    first = _sim(client, number, payload["text"], external_message_id=payload["external_message_id"])
    _body(first)
    second = _sim(client, number, payload["text"], external_message_id=payload["external_message_id"])
    assert second.json()["outbound_messages"] == []
    assert second.json()["state"] == first.json()["state"]


@pytest.mark.parametrize(
    "message",
    [
        "J'ai vendu pour quinze mille francs aujourd'hui.",
        "J'ai dépensé cinq mille francs pour le transport.",
    ],
)
def test_e2e_word_amounts_never_create_before_confirmation(client, db_session, message):
    number = "+22885000011"
    _sim(client, number, "Bonjour")
    _sim(client, number, message)
    db_session.expire_all()
    assert list(db_session.execute(select(Transaction)).scalars().all()) == []
    assert list(db_session.execute(select(Sale)).scalars().all()) == []


def test_e2e_duplicate_confirmation_does_not_double_write(client, db_session):
    _product(client, name="Savon", sale_price=500, unit="pièce")
    number = "+22885000003"
    _sim(client, number, "Bonjour")
    _body(
        _sim(
            client,
            number,
            "J'ai vendu deux savons à cinq cents cash, payé mille cash.",
        )
    )
    _body(_sim(client, number, "1"))

    # Un second « 1 » ne doit jamais recréer la vente déjà confirmée.
    _sim(client, number, "1")

    db_session.expire_all()
    sales = list(db_session.execute(select(Sale)).scalars().all())
    transactions = list(db_session.execute(select(Transaction)).scalars().all())
    assert len(sales) == 1
    assert len(transactions) == 1
    assert transactions[0].amount == 1000
