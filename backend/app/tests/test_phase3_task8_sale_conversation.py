"""Task 8 - conversational multi-product sales (MVP).

Every test uses the simulated comprehension provider: no real API call is made.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.ai.sale_extraction import (
    SaleExtractionInvalidResponse,
    SaleExtractionUnavailable,
    SimulatedSaleExtractionProvider,
)
from app.api.deps import get_sale_extraction_provider
from app.api.deps import get_transcription_provider
from app.main import app
from app.models.enums import PendingConfirmationStatus
from app.models.finance import Customer, CustomerReceivable, PendingConfirmation, Transaction
from app.models.merchant import FinancialAccount
from app.models.sales import Sale
from app.tests.conftest import register_user
from app.transcription.simulated import SimulatedTranscriptionProvider


def _sim(client, number: str, text: str | None = None, **extra):
    payload = {"from_number": number, "text": text}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


def _body(response) -> str:
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _product(client, *, name: str, sale_price: int | None, unit: str = "pièce"):
    r = client.post("/api/products", json={"name": name, "unit": unit, "sale_price": sale_price})
    assert r.status_code == 201, r.text
    return r.json()


def _customer(db_session, business_id: str, name: str) -> Customer:
    customer = Customer(business_id=business_id, name=name, normalized_name=name.strip().lower())
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _sales(db_session) -> list[Sale]:
    db_session.expire_all()
    return list(db_session.execute(select(Sale)).scalars().all())


def _transactions(db_session) -> list[Transaction]:
    db_session.expire_all()
    return list(db_session.execute(select(Transaction)).scalars().all())


def _receivables(db_session) -> list[CustomerReceivable]:
    db_session.expire_all()
    return list(db_session.execute(select(CustomerReceivable)).scalars().all())


def _cash_account(db_session, business_id: str) -> FinancialAccount | None:
    db_session.expire_all()
    return db_session.execute(
        select(FinancialAccount).where(
            FinancialAccount.business_id == business_id,
            FinancialAccount.account_type == "cash",
        )
    ).scalars().first()


@pytest.fixture()
def with_sale_provider():
    def _set(provider):
        app.dependency_overrides[get_sale_extraction_provider] = lambda: provider
        return provider

    yield _set
    app.dependency_overrides.pop(get_sale_extraction_provider, None)


@pytest.fixture()
def with_transcription_provider():
    def _set(provider):
        app.dependency_overrides[get_transcription_provider] = lambda: provider
        return provider

    yield _set
    app.dependency_overrides.pop(get_transcription_provider, None)


# 1. One-product sale: recap, explicit confirmation, financial effects
def test_single_product_sale_flow(client, db_session, auth_context):
    product = _product(client, name="Riz", sale_price=18000, unit="sac")
    number = "+22881000001"
    _sim(client, number, "Bonjour")

    r = _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en espèces.")
    recap = _body(r)
    assert "Voici ta vente" in recap
    assert "Riz : 2 × 18 000 FCFA = 36 000 FCFA" in recap
    assert "Total : 36 000 FCFA" in recap
    assert "Reste à payer : 0 FCFA" in recap
    assert r.json()["state"] == "awaiting_sale_confirmation"
    assert _transactions(db_session) == []
    assert _sales(db_session) == []

    confirmed = _body(_sim(client, number, "1"))
    assert "Vente enregistrée ✅" in confirmed
    assert "Total : 36 000 FCFA" in confirmed

    sales = _sales(db_session)
    assert len(sales) == 1
    sale = sales[0]
    assert sale.status.value == "confirmed"
    assert sale.total_amount == 36000
    assert sale.amount_paid == 36000
    assert sale.amount_due == 0
    assert len(sale.lines) == 1
    assert sale.lines[0].product_id == product["id"]
    assert sale.lines[0].unit_price == 18000
    assert Decimal(str(sale.lines[0].quantity)) == Decimal("2")

    txs = _transactions(db_session)
    assert len(txs) == 1
    assert txs[0].sale_id == sale.id
    assert txs[0].amount == 36000
    assert txs[0].type.value == "cash_sale"
    assert _cash_account(db_session, auth_context["business_id"]).current_balance == 36000


# 2. Reference multi-product scenario (partial payment + customer clarification)
def test_multi_product_reference_scenario(client, db_session, auth_context):
    _product(client, name="Riz", sale_price=18000)
    _product(client, name="Huile", sale_price=5000)
    _product(client, name="Sucre", sale_price=1000)
    number = "+22881000002"
    _sim(client, number, "Bonjour")

    r = _sim(
        client,
        number,
        "J'ai vendu deux sacs de riz à 18 000 FCFA, trois bidons d'huile à 5 000 FCFA "
        "et deux kilos de sucre à 1 000 FCFA. Le client a payé 40 000 en espèces.",
    )
    body = _body(r)
    assert "au total" in body and "chacun" in body
    assert r.json()["state"] == "awaiting_sale_clarification"
    assert _sales(db_session) == []

    # Chaque ligne à quantité multiple demande sa base de prix, sans supposer
    # que le montant dicté est unitaire.
    _body(_sim(client, number, "chacun"))
    _body(_sim(client, number, "chacun"))
    body = _body(_sim(client, number, "chacun"))
    assert "13 000 FCFA" in body
    assert "client" in body.lower()
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "Kossi"))
    assert "Riz : 2 × 18 000 FCFA = 36 000 FCFA" in body
    assert "Huile : 3 × 5 000 FCFA = 15 000 FCFA" in body
    assert "Sucre : 2 × 1 000 FCFA = 2 000 FCFA" in body
    assert "Total : 53 000 FCFA" in body
    assert "Payé : 40 000 FCFA" in body
    assert "Reste à payer : 13 000 FCFA" in body
    assert "Client : Kossi" in body

    body = _body(_sim(client, number, "Confirmer"))
    assert "Vente enregistrée ✅" in body
    assert "Reste à récupérer : 13 000 FCFA" in body

    sale = _sales(db_session)[0]
    assert sale.total_amount == 53000
    assert sale.amount_paid == 40000
    assert sale.amount_due == 13000
    assert len(sale.lines) == 3
    assert sale.customer_id is not None

    receivables = _receivables(db_session)
    assert len(receivables) == 1
    assert receivables[0].original_amount == 13000
    assert receivables[0].customer_id == sale.customer_id

    txs = _transactions(db_session)
    assert sum(tx.amount for tx in txs) == 53000
    assert {tx.type.value for tx in txs} == {"cash_sale", "credit_sale"}


# 3. Catalogue matching tolerates close formulations and keeps catalogue link
def test_catalogue_product_matching(client, db_session):
    product = _product(client, name="Riz local 25 kg", sale_price=18000, unit="sac")
    number = "+22881000003"
    _sim(client, number, "Bonjour")

    body = _body(
        _sim(client, number, "J'ai vendu 2 sacs de riz local à 18 000, payé 36 000 en cash.")
    )
    assert "Riz local 25 kg" in body
    _sim(client, number, "1")

    sale = _sales(db_session)[0]
    assert sale.lines[0].product_id == product["id"]
    assert sale.lines[0].description == "Riz local 25 kg"


# 4. Unknown product: kept as a free line, never creates a catalogue entry
def test_unknown_product_is_free_line_and_creates_nothing(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    products_before = client.get("/api/products").json()
    number = "+22881000004"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 cartons de lait à 5 000, payé 10 000 en cash."))
    assert "Voici ta vente" in body
    assert "lait" in body.lower()
    assert "produit libre" in body.lower()
    assert "aucune fiche" not in body.lower()
    assert _sales(db_session) == []
    assert _transactions(db_session) == []
    assert len(client.get("/api/products").json()) == len(products_before)

    body = _body(_sim(client, number, "1"))
    assert "Vente enregistrée ✅" in body
    sale = _sales(db_session)[0]
    assert sale.total_amount == 10000
    assert sale.lines[0].product_id is None
    assert sale.lines[0].description.lower() == "lait"
    assert len(client.get("/api/products").json()) == len(products_before)


# 5. Close product names: explicit disambiguation required
def test_ambiguous_close_product_names(client, db_session):
    _product(client, name="Riz local 25 kg", sale_price=18000, unit="sac")
    _product(client, name="Riz importé 25 kg", sale_price=20000, unit="sac")
    number = "+22881000005"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 1 sac de riz à 18 000, payé 18 000 en cash."))
    assert "plusieurs produits" in body.lower()
    assert "Riz local 25 kg" in body and "Riz importé 25 kg" in body
    assert _sales(db_session) == []

    # The merchant price (18 000) stays authoritative over the catalogue price.
    body = _body(_sim(client, number, "Riz importé"))
    assert "Riz importé 25 kg : 1 × 18 000 FCFA" in body
    assert "Total : 18 000 FCFA" in body
    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.lines[0].description == "Riz importé 25 kg"
    assert sale.lines[0].unit_price == 18000


# 6. Missing quantity: asked before any recap
def test_missing_quantity_is_requested(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000006"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu du riz à 18 000, payé 36 000 en espèces."))
    assert "Quelle quantité" in body
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "2"))
    assert "Total : 36 000 FCFA" in body
    _sim(client, number, "1")
    assert Decimal(str(_sales(db_session)[0].lines[0].quantity)) == Decimal("2")


# 7. Missing price: catalogue price proposed, verified price overrides it
def test_missing_price_uses_catalogue_then_merchant_price(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    _product(client, name="Savon", sale_price=None, unit="pièce")
    number = "+22881000007"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz, payé 36 000 en cash."))
    assert "Prix catalogue utilisés" in body
    assert "36 000 FCFA" in body
    _sim(client, number, "1")
    assert _sales(db_session)[0].lines[0].unit_price == 18000

    # A product without a catalogue price must ask for the price.
    number2 = "+22881000008"
    _sim(client, number2, "Bonjour")
    body = _body(_sim(client, number2, "J'ai vendu 3 savons, payé 1 500 en cash."))
    assert "prix unitaire" in body.lower()
    _sim(client, number2, "500")
    body = _body(_sim(client, number2, "1"))
    assert "enregistrée" in body.lower()
    db_session.expire_all()
    sale = db_session.execute(select(Sale).where(Sale.total_amount == 1500)).scalars().first()
    assert sale is not None and sale.lines[0].unit_price == 500


# 8. Cash sale without customer
def test_cash_sale_without_customer(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000009"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en espèces."))
    assert "Client :" not in body
    assert "Reste à payer : 0 FCFA" in body
    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.customer_id is None
    assert sale.amount_due == 0


# 9. Partial payment: customer required before creating the receivable
def test_partial_payment_requires_customer(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000010"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 30 000 en cash."))
    assert "au total" in body and "chacun" in body
    body = _body(_sim(client, number, "chacun"))
    assert "6 000 FCFA restants" in body
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "Afi"))
    assert "Reste à payer : 6 000 FCFA" in body
    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.amount_due == 6000
    assert _receivables(db_session)[0].outstanding_amount == 6000


# 10. Fully credited sale
def test_full_credit_sale(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000011"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000 à crédit pour Kossi."))
    assert "au total" in body and "chacun" in body
    body = _body(_sim(client, number, "chacun"))
    assert "Payé : 0 FCFA" in body
    assert "Reste à payer : 36 000 FCFA" in body
    assert "Client : Kossi" in body
    _sim(client, number, "1")

    sale = _sales(db_session)[0]
    assert sale.amount_paid == 0
    assert sale.amount_due == 36000
    txs = _transactions(db_session)
    assert len(txs) == 1 and txs[0].type.value == "credit_sale"


# 11. Customer identification request then answer
def test_credit_sale_asks_customer_then_resolves(client, db_session, auth_context):
    _product(client, name="Riz", sale_price=18000)
    existing = _customer(db_session, auth_context["business_id"], "Kossi")
    number = "+22881000012"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000 à crédit."))
    assert "au total" in body and "chacun" in body
    body = _body(_sim(client, number, "chacun"))
    assert "À quel client" in body
    _sim(client, number, "Kossi")
    _sim(client, number, "1")

    sale = _sales(db_session)[0]
    assert sale.customer_id == existing.id
    assert len(_receivables(db_session)) == 1
    db_session.expire_all()
    assert len(db_session.execute(select(Customer)).scalars().all()) == 1


# 12. Two customers with the same name: selection is required
def test_duplicate_customer_names_require_selection(client, db_session, auth_context):
    _product(client, name="Riz", sale_price=18000)
    first = _customer(db_session, auth_context["business_id"], "Kossi")
    second = _customer(db_session, auth_context["business_id"], "Kossi")
    number = "+22881000013"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000 à crédit pour Kossi."))
    assert "au total" in body and "chacun" in body
    body = _body(_sim(client, number, "chacun"))
    assert "Plusieurs clients" in body
    assert "1. Kossi" in body and "2. Kossi" in body
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "2"))
    assert "Client : Kossi" in body
    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.customer_id in {first.id, second.id}
    assert len(_receivables(db_session)) == 1


# 13. Explicit confirmation: no write from the recap message alone
def test_no_financial_write_before_explicit_confirmation(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000014"
    _sim(client, number, "Bonjour")

    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en espèces.")
    assert _sales(db_session) == []
    assert _transactions(db_session) == []
    assert _cash_account(db_session, "any") is None

    # A repeated recap message must not silently replace the pending sale.
    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en espèces."))
    assert "déjà une vente en attente" in body
    assert _sales(db_session) == []

    _sim(client, number, "1")
    assert len(_sales(db_session)) == 1
    assert len(_transactions(db_session)) == 1


# 14. Modifying a pending sale: price, add, remove
def test_modify_pending_sale_price_add_remove(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    _product(client, name="Huile", sale_price=5000)
    number = "+22881000015"
    _sim(client, number, "Bonjour")

    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en cash.")
    body = _body(_sim(client, number, "2"))
    assert "modifier" in body.lower()

    body = _body(_sim(client, number, "modifie le prix du riz à 17 500"))
    assert "dépasse le total" in body  # 2 × 17 500 = 35 000 < 36 000 paid
    body = _body(_sim(client, number, "35 000"))
    assert "Riz : 2 × 17 500 FCFA = 35 000 FCFA" in body
    assert "Total : 35 000 FCFA" in body

    body = _body(_sim(client, number, "ajoute un bidon d'huile à 5 000"))
    assert "5 000 FCFA restants" in body

    body = _body(_sim(client, number, "Kossi"))
    assert "Client : Kossi" in body
    assert "Huile : 1 × 5 000 FCFA = 5 000 FCFA" in body
    assert "Reste à payer : 5 000 FCFA" in body

    _sim(client, number, "2")
    body = _body(_sim(client, number, "supprime l'huile"))
    assert "Reste à payer : 0 FCFA" in body

    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.total_amount == 35000
    assert len(sale.lines) == 1
    assert sale.lines[0].unit_price == 17500


# 15. Cancelling a pending sale writes nothing
def test_cancel_pending_sale(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000016"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en cash.")

    r = _sim(client, number, "3")
    assert "annule" in _body(r).lower()
    assert r.json()["state"] == "idle"
    assert _sales(db_session) == []
    assert _transactions(db_session) == []


# 16. No double accounting after a repeated confirmation
def test_no_double_accounting_on_repeated_confirmation(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000017"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en cash.")
    _sim(client, number, "1")

    assert len(_sales(db_session)) == 1
    assert len(_transactions(db_session)) == 1

    r = _sim(client, number, "1")
    assert r.status_code == 200
    assert len(_sales(db_session)) == 1
    assert len(_transactions(db_session)) == 1


# 17. Expired pending sale cannot be confirmed with an old "1"
def test_expired_sale_pending_cannot_be_confirmed(client, db_session):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000018"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en cash.")

    pending = db_session.execute(
        select(PendingConfirmation).where(PendingConfirmation.kind == "sale_preview")
    ).scalars().first()
    assert pending is not None
    pending.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    body = _body(_sim(client, number, "1"))
    assert "expiré" in body.lower()
    assert _sales(db_session) == []
    assert _transactions(db_session) == []


# 18. AI provider unavailable: controlled error, nothing written
def test_ai_provider_unavailable(client, db_session, with_sale_provider):
    class Unavailable:
        name = "unavailable"

        async def extract_sale(self, text, *, now=None):
            raise SaleExtractionUnavailable("down")

    _product(client, name="Riz", sale_price=18000)
    with_sale_provider(Unavailable())
    number = "+22881000019"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en cash."))
    # Message simple pour le commerçant : aucun jargon technique.
    assert "pas pu traiter ton message" in body.lower()
    assert "rien n'a été enregistré" in body.lower()
    assert _sales(db_session) == []
    assert client.get("/api/pending-confirmations?status=pending").json() == []


# 19. Invalid LLM answer: rejected cleanly, nothing written
def test_invalid_llm_response_is_rejected(client, db_session, with_sale_provider):
    class Invalid:
        name = "invalid"

        async def extract_sale(self, text, *, now=None):
            raise SaleExtractionInvalidResponse("not json")

    _product(client, name="Riz", sale_price=18000)
    with_sale_provider(Invalid())
    number = "+22881000020"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en cash."))
    assert "pas réussi à comprendre" in body.lower()
    assert _sales(db_session) == []
    assert _transactions(db_session) == []


# 20. Business isolation: the other shop's catalogue and ledger stay untouched
def test_business_isolation(client, raw_client, db_session, auth_context):
    _product(client, name="Riz", sale_price=18000)

    other = register_user(
        raw_client,
        email="other@example.com",
        display_name="Other",
        business_name="Autre Boutique",
    )
    other_headers = other["headers"]
    product_b = raw_client.post(
        "/api/products",
        json={"name": "Riz", "unit": "sac", "sale_price": 12000},
        headers=other_headers,
    )
    assert product_b.status_code == 201, product_b.text

    number_b = "+22881000022"
    raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number_b, "text": "Bonjour"},
        headers=other_headers,
    )
    recap = raw_client.post(
        "/api/simulate/whatsapp",
        json={
            "from_number": number_b,
            "text": "J'ai vendu 2 sacs de riz à 12 000, payé 24 000 en cash.",
        },
        headers=other_headers,
    )
    assert "24 000 FCFA" in recap.json()["outbound_messages"][0]["body_text"]
    raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number_b, "text": "1"},
        headers=other_headers,
    )

    db_session.expire_all()
    sales = list(db_session.execute(select(Sale)).scalars().all())
    assert len(sales) == 1
    assert sales[0].business_id == other["business_id"]
    assert sales[0].lines[0].product_id == product_b.json()["id"]
    assert sales[0].lines[0].unit_price == 12000

    # Business A has no sale and no transaction.
    assert client.get("/api/sales").json() == []
    assert client.get("/api/transactions").json() == []


# 21. Existing simple sales still go through the transaction pipeline
def test_existing_simple_sale_still_works(client, db_session):
    number = "+22881000023"
    _sim(client, number, "Bonjour")
    body = _body(_sim(client, number, "J'ai vendu 5000 cash"))
    assert "1. Confirmer" in body

    _sim(client, number, "1")
    txs = _transactions(db_session)
    assert len(txs) == 1
    assert txs[0].amount == 5000
    assert txs[0].sale_id is None
    assert _sales(db_session) == []


# 22. Simulated voice message goes transcription -> sale recap -> confirmation
def test_voice_sale_requires_confirmation(client, db_session, with_transcription_provider):
    _product(client, name="Riz", sale_price=18000)
    with_transcription_provider(
        SimulatedTranscriptionProvider(
            text="J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en espèces."
        )
    )
    number = "+22881000024"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, message_type="audio", media_id="voice-1", media_mime_type="audio/ogg")
    recap = _body(r)
    assert "Voici ta vente" in recap
    assert _sales(db_session) == []
    assert _transactions(db_session) == []

    _sim(client, number, "1")
    assert len(_sales(db_session)) == 1
    assert len(_transactions(db_session)) == 1


# 23. Mobile money payment routes the money to the mobile money account
def test_mobile_money_sale(client, db_session, auth_context):
    _product(client, name="Riz", sale_price=18000)
    number = "+22881000025"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000, payé 36 000 en mobile money.")

    body = _body(_sim(client, number, "1"))
    assert "enregistrée" in body.lower()
    db_session.expire_all()
    account = db_session.execute(
        select(FinancialAccount).where(
            FinancialAccount.business_id == auth_context["business_id"],
            FinancialAccount.account_type == "mobile_money",
        )
    ).scalars().first()
    assert account is not None and account.current_balance == 36000
    tx = _transactions(db_session)[0]
    assert tx.type.value == "mobile_money_sale"
    assert tx.payment_method.value == "mobile_money"
    assert _cash_account(db_session, auth_context["business_id"]) is None


# 24. Decimal quantity keeps FCFA lines exact (no float arithmetic)
def test_decimal_quantity_rounding(client, db_session):
    _product(client, name="Sucre", sale_price=1250, unit="kg")
    number = "+22881000026"
    _sim(client, number, "Bonjour")
    body = _body(_sim(client, number, "J'ai vendu 1,5 kilos de sucre à 1 250, payé 1 875 en cash."))
    assert "1,5 × 1 250 FCFA = 1 875 FCFA" in body
    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.lines[0].line_total == 1875
    assert Decimal(str(sale.lines[0].quantity)) == Decimal("1.5")


# --- Lot A : verrouillage des clarifications/corrections vente + choix client ---


def test_sale_clarification_answer_locks_pending(client, db_session, auth_context, monkeypatch):
    import app.services.sale_conversation_service as scs

    _product(client, name="Riz", sale_price=18000)
    _customer(db_session, auth_context["business_id"], "Kossi")
    number = "+22881000041"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 2 sacs de riz à 18 000 à crédit.")
    _sim(client, number, "chacun")

    calls: list[str] = []
    original = scs.lock_instance

    def spy(db, instance):
        calls.append(instance.id)
        return original(db, instance)

    monkeypatch.setattr(scs, "lock_instance", spy)
    _sim(client, number, "Kossi")
    assert calls, "réponse de clarification vente sans verrou du pending"


def test_sale_correction_locks_pending(client, db_session, monkeypatch):
    import app.services.sale_conversation_service as scs

    _product(client, name="Riz", sale_price=18000)
    number = "+22881000042"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu du riz à 18 000, payé 36 000 en espèces.")
    _sim(client, number, "2")
    _sim(client, number, "2")

    calls: list[str] = []
    original = scs.lock_instance

    def spy(db, instance):
        calls.append(instance.id)
        return original(db, instance)

    monkeypatch.setattr(scs, "lock_instance", spy)
    _sim(client, number, "prix 19000")
    assert calls, "correction vente sans verrou du pending"


def test_customer_choice_invalid_answers_do_not_guess(db_session, auth_context):
    from app.models.merchant import Business
    from app.schemas.sale_extraction import SaleDraftPayload, SaleQuestion
    from app.services.sale_conversation_service import _apply_clarification_answer

    business_id = auth_context["business_id"]
    first = _customer(db_session, business_id, "Kossi")
    second = _customer(db_session, business_id, "Kossi")
    other_business = Business(owner_user_id=auth_context["user"]["id"], name="Autre commerce")
    db_session.add(other_business)
    db_session.flush()
    foreign = _customer(db_session, other_business.id, "Kossi")

    payload = SaleDraftPayload(
        source_text="vente à crédit",
        customer_name="Kossi",
        questions=[SaleQuestion(kind="customer_choice", text="Plusieurs clients")],
    )
    # Numéro hors limites et réponse non numérique : aucun client deviné.
    assert _apply_clarification_answer(db_session, payload, business_id, "9") is False
    assert payload.customer_id is None
    assert _apply_clarification_answer(db_session, payload, business_id, "Kossi") is False
    assert payload.customer_id is None
    # Choix valide : uniquement un client du même commerce.
    assert _apply_clarification_answer(db_session, payload, business_id, "1") is True
    assert payload.customer_id in {first.id, second.id}
    assert payload.customer_id != foreign.id
    assert payload.customer_name == "Kossi"
