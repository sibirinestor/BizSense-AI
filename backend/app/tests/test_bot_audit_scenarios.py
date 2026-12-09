"""Scénarios exacts de l'audit bot WhatsApp (transferts, crédit, corrections).

Ces cas complètent les suites existantes aux montants et formulations exacts
du cahier des charges : transfert caisse vers Flooz confirmé, crédit client
de 15 000 remboursé de 5 000 avec reste dû de 10 000 vérifié en base, et
corrections naturelles d'un aperçu.
"""

from sqlalchemy import select

from app.models.finance import CustomerReceivable, Transaction
from app.models.merchant import FinancialAccount
from app.models.sales import Sale
from app.services.message_processor import welcome_message_for


def send(client, number, text):
    resp = client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})
    assert resp.status_code == 200, resp.text
    return resp.json()


def bootstrap(client, number):
    data = send(client, number, "Bonjour")
    assert data["outbound_messages"][0]["body_text"] == welcome_message_for("Merchant")
    return data


def body(data) -> str:
    return data["outbound_messages"][0]["body_text"]


def test_transfer_cash_to_flooz_confirmed_is_internal(client, db_session):
    number = "+22891001001"
    bootstrap(client, number)

    preview = send(client, number, "J'ai transféré 10 000 FCFA de ma caisse vers Flooz")
    assert preview["state"] == "awaiting_transaction_confirmation"
    text = body(preview)
    assert "Transfert interne" in text
    assert "ni une vente ni une dépense" in text

    send(client, number, "1")
    db_session.expire_all()
    txs = list(db_session.execute(select(Transaction)).scalars().all())
    assert len(txs) == 1
    assert txs[0].type.value == "internal_transfer"
    assert txs[0].amount == 10000

    accounts = {
        account.account_type: account
        for account in db_session.execute(select(FinancialAccount)).scalars().all()
    }
    assert accounts["cash"].current_balance == -10000
    assert accounts["mobile_money"].current_balance == 10000


def test_credit_15000_then_repayment_5000_leaves_10000(client, db_session):
    number = "+22891001002"
    bootstrap(client, number)

    preview = send(client, number, "Afi me doit 15 000")
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert "Vente à crédit" in body(preview)
    assert "15 000" in body(preview)
    send(client, number, "1")

    preview = send(client, number, "Afi a remboursé 5 000 en cash")
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert "Remboursement client" in body(preview)
    send(client, number, "1")

    db_session.expire_all()
    receivables = list(db_session.execute(select(CustomerReceivable)).scalars().all())
    assert len(receivables) == 1
    assert receivables[0].original_amount == 15000
    assert receivables[0].outstanding_amount == 10000


def test_correction_type_and_category_in_natural_phrase(client, db_session):
    number = "+22891001003"
    bootstrap(client, number)

    send(client, number, "J'ai vendu 25 000 en cash")
    send(client, number, "2")
    corrected = send(client, number, "C'était une dépense de transport")
    assert corrected["state"] == "awaiting_transaction_confirmation"
    text = body(corrected)
    assert "Dépense" in text
    assert "Catégorie : Transport" in text

    send(client, number, "1")
    db_session.expire_all()
    txs = list(db_session.execute(select(Transaction)).scalars().all())
    assert len(txs) == 1
    assert txs[0].type.value == "expense"
    assert txs[0].category == "transport"
    assert txs[0].amount == 25000


def test_keyword_corrections_stay_available_after_first_correction(client, db_session):
    number = "+22891001004"
    bootstrap(client, number)

    send(client, number, "J'ai vendu 25 000 en cash")
    corrected = send(client, number, "montant 30 000")
    assert "30 000" in body(corrected)

    corrected = send(client, number, "catégorie transport")
    assert "Catégorie : Transport" in body(corrected)

    send(client, number, "3")
    db_session.expire_all()
    assert list(db_session.execute(select(Transaction)).scalars().all()) == []


def test_sale_correction_payment_phrase_without_amount(client, db_session):
    number = "+22891001005"
    bootstrap(client, number)

    preview = send(client, number, "J'ai vendu 2 sacs de riz à 4 800, payé 9 600 en cash")
    assert preview["state"] == "awaiting_sale_confirmation"

    corrected = send(client, number, "Je voulais dire Flooz, pas espèces")
    assert corrected["state"] == "awaiting_sale_confirmation"
    assert "Paiement : mobile money" in body(corrected)

    send(client, number, "3")
    db_session.expire_all()
    assert list(db_session.execute(select(Sale)).scalars().all()) == []
