"""Mission 12 - parcours WhatsApp : une vente soldée ne doit jamais être un crédit.

Le défaut observé en production était le suivant :

    « J'ai vendu un sac de l'eau de 25 kg à 30000 francs. Ça a été payé en cash. »
    -> « À quel client dois-je attribuer les 30 000 FCFA restants ? »

La correction est déterministe et vit côté backend (`apply_payment_semantics`) :
le modèle extrait les faits, le backend décide de leur sens financier. Ces tests
couvrent les huit formulations exigées, le texte comme le vocal transcrit
(le texte transcrit arrive sous la même forme que le texte tapé).
"""

from __future__ import annotations

import itertools

import pytest
from sqlalchemy import select

from app.ai.sale_extraction import (
    SimulatedSaleExtractionProvider,
    apply_payment_semantics,
    apply_unit_price_semantics,
)
from app.schemas.sale_extraction import ExtractedSaleLine, SaleExtractionDraft
from app.api.deps import get_sale_extraction_provider
from app.main import app
from app.models.enums import TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import FinancialAccount
from app.models.sales import Sale

_number = itertools.count(1)


@pytest.fixture()
def sale_provider():
    app.dependency_overrides[get_sale_extraction_provider] = (
        lambda: SimulatedSaleExtractionProvider()
    )
    yield
    app.dependency_overrides.pop(get_sale_extraction_provider, None)


def _sim(client, number: str, text: str | None = None, **extra):
    payload = {"from_number": number, "text": text}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


def _body(response) -> str:
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _conversation(client) -> str:
    number = f"+2288390{next(_number):04d}"
    _body(_sim(client, number, "Bonjour"))
    return number


def _provider() -> SimulatedSaleExtractionProvider:
    return SimulatedSaleExtractionProvider()


async def _semantics(text: str):
    draft = await _provider().extract_sale(text)
    return apply_payment_semantics(text, draft)


# ---------------------------------------------------------------------------
# 1. Règles de lecture du règlement (unitaire, sans base de données)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_cash_mention_settles_the_sale():
    draft = await _semantics("J'ai vendu un sac d'eau à 30 000 FCFA en cash.")
    assert draft.paid_in_full is True
    assert draft.amount_paid is None
    assert draft.payment_method == "cash"


@pytest.mark.anyio
async def test_transcribed_voice_message_settles_the_sale():
    draft = await _semantics(
        "J'ai vendu un sac de l'eau de 25 kg à 30000 francs. Ça a été payé en cash."
    )
    assert draft.paid_in_full is True
    assert draft.payment_method == "cash"
    assert draft.lines and draft.lines[0].unit_price == 30000


@pytest.mark.anyio
async def test_explicit_credit_wins_over_payment_words():
    draft = await _semantics("J'ai vendu 2 sacs de riz à 5 000 à crédit.")
    assert draft.paid_in_full is False
    assert draft.amount_paid == 0


@pytest.mark.anyio
async def test_declared_remaining_amount_sets_the_paid_amount():
    draft = await _semantics(
        "J'ai vendu 2 sacs de riz à 5 000 chacun, le client Kossi doit 4 000."
    )
    assert draft.paid_in_full is False
    assert draft.amount_paid == 6000
    assert draft.customer_name == "Kossi"


@pytest.mark.anyio
async def test_explicit_partial_payment_is_never_rewritten():
    draft = await _semantics("J'ai vendu 2 sacs de riz à 18 000, payé 25 000 en cash.")
    assert draft.paid_in_full is False
    assert draft.amount_paid == 25000


@pytest.mark.anyio
async def test_no_payment_information_is_never_assumed():
    draft = await _semantics("J'ai vendu 2 sacs de riz à 18 000.")
    assert draft.paid_in_full is False
    assert draft.amount_paid is None
    assert draft.payment_method == "unknown"


@pytest.mark.anyio
async def test_settlement_never_exceeds_a_known_total():
    # « payé 25 000 » sur un total de 36 000 reste un paiement partiel.
    draft = await _semantics("J'ai vendu 2 sacs de riz à 18 000, payé 25 000 en espèces.")
    assert draft.paid_in_full is False


@pytest.mark.anyio
async def test_a_standalone_amount_is_never_a_product_line():
    draft = await _semantics("J'ai vendu 30 000, le client me doit encore 10 000.")
    assert all(line.product_text.strip(" .") != "000" for line in draft.lines)


# ---------------------------------------------------------------------------
# 2. Parcours complet, scénario par scénario
# ---------------------------------------------------------------------------


def test_scenario_1_cash_sale_is_paid_in_full(client, db_session, auth_context, sale_provider):
    number = _conversation(client)
    recap = _body(_sim(client, number, "J'ai vendu un sac d'eau à 30 000 FCFA en cash."))

    assert "RÉCAPITULATIF DE LA VENTE" in recap
    assert "Total : 30 000 FCFA" in recap
    assert "Reste à payer : 0 FCFA" in recap
    assert "À quel client" not in recap
    assert "restants" not in recap

    confirmation = _body(_sim(client, number, "1"))
    assert "Vente enregistrée" in confirmation

    db_session.expire_all()
    sales = db_session.execute(select(Sale)).scalars().all()
    assert len(sales) == 1
    assert sales[0].total_amount == 30000
    assert sales[0].amount_paid == 30000
    assert sales[0].amount_due == 0

    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert [tx.type for tx in transactions] == [TransactionType.CASH_SALE]
    assert transactions[0].amount == 30000


def test_scenario_2_global_amount_sale(client, db_session, auth_context, sale_provider):
    number = _conversation(client)
    question = _body(_sim(client, number, "J'ai vendu pour 30 000 aujourd'hui."))
    assert "cash" in question.lower() and "mobile money" in question.lower()

    preview = _body(_sim(client, number, "cash"))
    assert "30 000 FCFA" in preview
    assert "Vente cash" in preview or "vente" in preview.lower()

    _body(_sim(client, number, "1"))
    db_session.expire_all()
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert [tx.type for tx in transactions] == [TransactionType.CASH_SALE]
    assert transactions[0].amount == 30000


def test_scenario_3_sale_with_remaining_amount_is_explained(client, auth_context, sale_provider):
    number = _conversation(client)
    reply = _body(
        _sim(client, number, "J'ai vendu 30 000, le client me doit encore 10 000.")
    )
    # L'assistant a compris l'opération et ne demande pas de tout répéter.
    assert "30 000" in reply and "10 000" in reply
    assert "20 000" in reply
    assert "reste" in reply.lower() or "restent dus" in reply


def test_scenario_4_repayment_is_not_a_sale(client, db_session, auth_context, sale_provider):
    number = _conversation(client)

    # Une vente à crédit crée la créance que le remboursement va solder.
    sale_number = _conversation(client)
    _body(_sim(client, sale_number, "J'ai vendu un sac d'eau à 5 000, le client Kossi doit 4 000."))
    _body(_sim(client, sale_number, "cash"))
    _body(_sim(client, sale_number, "1"))
    db_session.expire_all()
    assert db_session.execute(select(CustomerReceivable)).scalars().one().outstanding_amount == 4000

    reply = _body(_sim(client, number, "Kossi m'a remboursé 4 000 FCFA en cash."))
    assert "remboursement" in reply.lower()
    assert "Kossi" in reply

    _body(_sim(client, number, "1"))

    db_session.expire_all()
    # Aucune nouvelle vente : un remboursement n'est pas une vente.
    assert len(db_session.execute(select(Sale)).scalars().all()) == 1
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.outstanding_amount == 0
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert TransactionType.CUSTOMER_REPAYMENT in {tx.type for tx in transactions}
    assert sum(tx.amount for tx in transactions if tx.type == TransactionType.CUSTOMER_REPAYMENT) == 4000


def test_scenario_5_expense_is_not_a_withdrawal(client, db_session, auth_context, sale_provider):
    number = _conversation(client)
    reply = _body(_sim(client, number, "J'ai dépensé 3 000 FCFA pour le transport."))
    assert "dépense" in reply.lower() or "depense" in reply.lower()

    _body(_sim(client, number, "cash"))
    _body(_sim(client, number, "1"))
    db_session.expire_all()
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert [tx.type for tx in transactions] == [TransactionType.EXPENSE]
    assert transactions[0].amount == 3000


def test_scenario_6_internal_transfer_is_not_revenue(
    client, db_session, auth_context, sale_provider
):
    number = _conversation(client)
    reply = _body(
        _sim(client, number, "J'ai transféré 20 000 FCFA de ma caisse vers Mobile Money.")
    )
    assert "transfert" in reply.lower()

    _body(_sim(client, number, "1"))
    db_session.expire_all()
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert [tx.type for tx in transactions] == [TransactionType.INTERNAL_TRANSFER]
    assert transactions[0].amount == 20000

    accounts = {
        account.account_type: account.current_balance
        for account in db_session.execute(select(FinancialAccount)).scalars().all()
    }
    assert accounts.get("cash") == -20000
    assert accounts.get("mobile_money") == 20000


def test_scenario_7_sales_query(client, auth_context, sale_provider):
    number = _conversation(client)
    reply = _body(_sim(client, number, "Combien ai-je vendu cette semaine ?"))
    assert "cette semaine" in reply.lower()
    assert "FCFA" in reply


def test_scenario_8_balance_query(client, auth_context, sale_provider):
    number = _conversation(client)
    reply = _body(_sim(client, number, "Quel est mon solde actuel ?"))
    assert "solde" in reply.lower() or "caisse" in reply.lower() or "compte" in reply.lower()


# ---------------------------------------------------------------------------
# 3. Vente à crédit réelle : montant vendu, encaissé, reste à recevoir
# ---------------------------------------------------------------------------


def test_credit_sale_tracks_paid_and_due(client, db_session, auth_context, sale_provider):
    r = client.post(
        "/api/products", json={"name": "Riz", "unit": "sac", "sale_price": 5000}
    )
    assert r.status_code == 201, r.text

    number = _conversation(client)
    question = _body(
        _sim(
            client,
            number,
            "J'ai vendu 2 sacs de riz à 5 000 chacun, le client Kossi doit 4 000.",
        )
    )
    # Le moyen de paiement des 6 000 encaissés n'est pas deviné.
    assert "cash" in question.lower() and "mobile money" in question.lower()
    recap = _body(_sim(client, number, "cash"))
    assert "Total : 10 000 FCFA" in recap
    assert "Montant encaissé : 6 000 FCFA" in recap
    assert "Reste à payer : 4 000 FCFA" in recap
    assert "Kossi" in recap

    _body(_sim(client, number, "1"))
    db_session.expire_all()
    sale = db_session.execute(select(Sale)).scalars().one()
    assert sale.total_amount == 10000
    assert sale.amount_paid == 6000
    assert sale.amount_due == 4000

    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.original_amount == 4000
    assert receivable.outstanding_amount == 4000

    customer = db_session.execute(select(Customer)).scalars().one()
    assert customer.name == "Kossi"

    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert {tx.type for tx in transactions} == {
        TransactionType.CASH_SALE,
        TransactionType.CREDIT_SALE,
    }
    assert sum(tx.amount for tx in transactions) == 10000


def test_cancelled_sale_writes_nothing(client, db_session, auth_context, sale_provider):
    number = _conversation(client)
    _body(_sim(client, number, "J'ai vendu un sac d'eau à 30 000 FCFA en cash."))
    reply = _body(_sim(client, number, "3"))
    assert "annul" in reply.lower()

    db_session.expire_all()
    assert db_session.execute(select(Sale)).scalars().all() == []
    assert db_session.execute(select(Transaction)).scalars().all() == []


def test_sale_gate_accepts_attached_quantity():
    """« 4sacs » (sans espace) doit ouvrir le parcours vente IA/déterministe."""
    from app.ai.sale_extraction import looks_like_sale_description

    assert looks_like_sale_description("J'ai vendu 4sacs de riz l'unité est à 4000F en espèces")


def test_unit_price_semantics_fix_llm_total_mislabel():
    """Brouillon modèle incohérent (unit=total=4000, qté=4) : le total de ligne
    est retiré, le prix unitaire explicite fait foi."""
    text = "J'ai vendu 4sacs de riz l'unité est à 4000F en espèces"
    draft = SaleExtractionDraft(
        is_sale=True,
        lines=[
            ExtractedSaleLine(
                product_text="Sacs de riz",
                quantity=4,
                unit="sac",
                unit_price=4000,
                line_total=4000,
                price_ambiguous=True,
            )
        ],
        payment_method="cash",
    )
    fixed = apply_unit_price_semantics(text, draft)
    assert fixed.lines[0].unit_price == 4000
    assert fixed.lines[0].line_total is None
    assert fixed.lines[0].price_ambiguous is False


def test_unit_price_semantics_promotes_total_when_qualified():
    """Montant en total seul + qualificatif unitaire → prix unitaire."""
    text = "J'ai vendu 4sacs de riz l'unité est à 4000F en espèces"
    draft = SaleExtractionDraft(
        is_sale=True,
        lines=[
            ExtractedSaleLine(
                product_text="Sacs de riz",
                quantity=4,
                unit="sac",
                unit_price=None,
                line_total=4000,
            )
        ],
        payment_method="cash",
    )
    fixed = apply_unit_price_semantics(text, draft)
    assert fixed.lines[0].unit_price == 4000
    assert fixed.lines[0].line_total is None
