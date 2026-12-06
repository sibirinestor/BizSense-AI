"""PR1 — routage consultation/extraction et sécurité de confirmation.

Scénarios réels (WhatsApp simulé, aucun appel IA payant) :
- une question de consultation pendant une clarification de transaction
  répond aux chiffres et abandonne proprement l'opération en attente
  (régression conversation_id : TypeError au HEAD avant correctif) ;
- une consultation pendant l'aperçu d'une vente n'écrit jamais rien ;
- confirmer deux fois « 1 » n'enregistre la vente qu'une seule fois.
"""

from sqlalchemy import select

from app.models.finance import Transaction
from app.models.sales import Sale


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


def _sales(db_session):
    db_session.expire_all()
    return list(db_session.execute(select(Sale)).scalars().all())


def _transactions(db_session):
    db_session.expire_all()
    return list(db_session.execute(select(Transaction)).scalars().all())


def test_consultation_during_amount_clarification_answers_without_writing(
    client, db_session, auth_context
):
    number = "+22871000011"
    _sim(client, number, "Bonjour")

    # Dépense sans montant : le bot doit d'abord demander le montant.
    first = _sim(client, number, "J'ai payé le transport.")
    first_body = _body(first)
    assert "montant" in first_body.lower(), first_body
    assert _transactions(db_session) == []

    # Pendant cette clarification, une vraie question de consultation
    # abandonne l'opération et répond aux chiffres, sans rien écrire.
    second = _sim(client, number, "Quel est mon solde ?")
    second_body = _body(second)
    assert "solde" in second_body.lower(), second_body
    assert _transactions(db_session) == []


def test_consultation_during_sale_preview_writes_nothing(
    client, db_session, auth_context
):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000012"
    _sim(client, number, "Bonjour")

    recap = _body(
        _sim(
            client,
            number,
            "J'ai vendu 2 sacs de riz à 4 800 FCFA l'unité. Le client a réglé en cash.",
        )
    )
    assert "RÉCAPITULATIF DE LA VENTE" in recap
    assert _sales(db_session) == []

    # Une consultation pendant l'aperçu ne doit rien enregistrer.
    _sim(client, number, "Quel est mon solde ?")
    assert _sales(db_session) == []
    assert _transactions(db_session) == []


def test_double_confirmation_records_sale_exactly_once(client, db_session, auth_context):
    _products(client, name="Riz", price=4800, unit="sac")
    number = "+22871000013"
    _sim(client, number, "Bonjour")

    _sim(
        client,
        number,
        "J'ai vendu 1 sac de riz à 4 800 FCFA l'unité. Le client a réglé en cash.",
    )
    confirmed = _body(_sim(client, number, "1"))
    assert "enregistrée" in confirmed.lower(), confirmed
    assert len(_sales(db_session)) == 1

    # Seconde confirmation (>même geste) : aucune écriture supplémentaire.
    _sim(client, number, "1")
    assert len(_sales(db_session)) == 1
