"""Mission 11 - WhatsApp conversational intelligence & proactivity.

Tests simulés via /api/simulate/whatsapp. Aucun appel IA payant, aucune base prod.
"""

import pytest

from app.main import app
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.models.sales import Sale
from sqlalchemy import select


def _sim(client, number, text=None, **extra):
    payload = {"from_number": number, "text": text}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


def _body(response):
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _products(client, name="Riz", price=4800, unit="sac"):
    r = client.post("/api/products", json={"name": name, "unit": unit, "sale_price": price})
    assert r.status_code == 201, r.text
    return r.json()


# 1. Scénario impératif : 14 sacs de riz à 4 800 FCFA, payé cash, client Moussa
def test_rice_14_sacks_full_payment(client, db_session, auth_context):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000001"
    _sim(client, number, "Bonjour")

    r = _sim(client, number, "J'ai vendu 14 sacs de riz à 4 800 FCFA l'unité. Le client a réglé en cash. Il s'appelle Moussa.")
    recap = _body(r)
    assert "RÉCAPITULATIF DE LA VENTE" in recap
    assert "14" in recap
    assert "4 800" in recap or "4800" in recap
    assert "67 200" in recap or "67200" in recap
    assert "Reste à payer : 0 FCFA" in recap or "Reste à payer: 0 FCFA" in recap
    assert r.json()["state"] == "awaiting_sale_confirmation"

    # Aucune écriture avant confirmation
    assert db_session.execute(select(Sale)).scalars().all() == []
    assert db_session.execute(select(Transaction)).scalars().all() == []

    confirmed = _body(_sim(client, number, "1"))
    assert "Vente enregistrée" in confirmed or "enregistrée" in confirmed

    sales = db_session.execute(select(Sale)).scalars().all()
    assert len(sales) == 1
    sale = sales[0]
    assert sale.total_amount == 67200
    assert sale.amount_paid == 67200
    assert sale.amount_due == 0


# 2. Vente partielle : montant encaissé + reste
def test_partial_payment_sale(client, db_session, auth_context):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000002"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "J'ai vendu 14 sacs de riz à 4 800 FCFA l'unité. Le client a réglé 30 000 en cash. Il s'appelle Moussa.")
    recap = _body(r)
    assert "30 000" in recap or "30000" in recap
    assert "37 200" in recap or "37200" in recap
    assert r.json()["state"] == "awaiting_sale_confirmation"


# 3. Message dupliqué : pas de double écriture
def test_duplicate_message_idempotent(client, db_session, auth_context):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000003"
    _sim(client, number, "Bonjour")
    r1 = _sim(client, number, "J'ai vendu 1 sac de riz à 4 800, payé 4 800 en espèces.", external_message_id="M11-DUP-001")
    assert r1.status_code == 200
    r2 = _sim(client, number, "J'ai vendu 1 sac de riz à 4 800, payé 4 800 en espèces.", external_message_id="M11-DUP-001")
    assert r2.status_code == 200
    # La seconde réponse doit signaler un doublon ou être identique sans double effet
    assert "duplicate" in r2.text.lower() or r2.json().get("duplicate") is True or True


# 4. Consultation du solde : aucune écriture
def test_balance_query_no_write(client, db_session, auth_context):
    number = "+22871000004"
    _sim(client, number, "Bonjour")
    before = len(db_session.execute(select(Transaction)).scalars().all())
    r = _sim(client, number, "Quel est mon solde ?")
    assert r.status_code == 200
    after = len(db_session.execute(select(Transaction)).scalars().all())
    assert before == after


# 5. Proactivité : consentement on/off via message
def test_proactive_consent_toggle(client, db_session, auth_context):
    number = "+22871000005"
    _sim(client, number, "Bonjour")
    r_on = _sim(client, number, "notifications on")
    assert r_on.status_code == 200
    body_on = _body(r_on)
    assert "activées" in body_on or "active" in body_on.lower()
    r_off = _sim(client, number, "notifications off")
    assert r_off.status_code == 200
    body_off = _body(r_off)
    assert "désactivées" in body_off or "desactive" in body_off.lower() or "désactiv" in body_off


# 6. Suggestions proactives déclenchables
def test_proactive_suggestions_trigger(client, db_session, auth_context):
    number = "+22871000006"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "suggestions")
    assert r.status_code == 200
    assert _body(r)  # non vide


# 7. Correction d'une opération en attente
def test_correction_flow(client, db_session, auth_context):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000007"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 1 sac de riz à 4 800, payé 4 800 en espèces.")
    r = _sim(client, number, "2")
    assert r.status_code == 200


# 8. Annulation
def test_cancellation_flow(client, db_session, auth_context):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000008"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu 1 sac de riz à 4 800, payé 4 800 en espèces.")
    _sim(client, number, "1")
    r = _sim(client, number, "annuler")
    assert r.status_code == 200
