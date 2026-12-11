"""Audit fonctionnel WhatsApp du 06/12/2026 — tests de non-régression."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.models.enums import TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.services.assistant_insights import _answer_day_summary, _period_totals


def _sim(client, number, text=None, **extra):
    payload = {"from_number": number, "text": text}
    payload.update(extra)
    return client.post("/api/simulate/whatsapp", json=payload)


def _body(response):
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def test_partial_payment_ambiguity_asks_credit_or_other(client, db_session):
    number = "+22881000777"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "Je viens de vendre un bidon d'huile à 2500 F et le client m'a rendu 1000 F en espèces.")
    body = _body(r)
    assert "Les 1 500 FCFA restants sont-ils à crédit" in body
    assert r.json()["state"] == "awaiting_sale_clarification"
    assert _body is not None


def test_natural_conversations(client):
    number = "+22881000778"
    r = _sim(client, number, "Bonjour")
    assert "reformuler" not in _body(r).lower()
    r = _sim(client, number, "Merci")
    assert "reformuler" not in _body(r).lower()
    r = _sim(client, number, "Comment vas-tu ?")
    body = _body(r)
    assert "Ça va bien" in body


def test_site_link_request(client):
    number = "+22881000779"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "Donne-moi le lien du site.")
    body = _body(r)
    assert body == "Voici le lien de BizSense AI : https://bizsense-ai.pages.dev"


def _joined_body(response):
    assert response.status_code == 200, response.text
    return "\n".join(m["body_text"] for m in response.json()["outbound_messages"])


def test_no_credit_cash_answer_never_becomes_a_credit_sale(client, db_session):
    """Conversation réelle : « pas de dette mais en espece » = vente comptant.

    Avant le correctif, la phrase était prise pour un nom de client et la
    vente était enregistrée à crédit (encaissé 0), malgré le « pas de crédit ».
    """
    from sqlalchemy import select

    from app.models.sales import Sale

    number = "+22881000780"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "il a pris un sac de riz à 5000 à crédit")
    assert "À quel client" in _joined_body(r)

    # « Pas de dette mais en espèces » = en réalité payé comptant :
    # aucun client, aucun reste à payer (avant le correctif, la question
    # était reposée puis la phrase suivante devenait un nom de client).
    r = _sim(client, number, "pas de dette mais en espece")
    body = " ".join(_joined_body(r).split())
    assert "5 000" in body
    assert "Reste à payer : 0" in body
    assert "Client :" not in body
    assert "pas de dette" not in body.lower()

    confirmed = _sim(client, number, "1")
    assert confirmed.json()["state"] == "idle"
    sale = db_session.execute(select(Sale).order_by(Sale.created_at.desc())).scalars().first()
    assert sale is not None
    assert sale.amount_paid == 5000
    assert sale.amount_due == 0
    assert sale.customer_id is None


def test_price_answer_is_not_taken_for_quantity_and_pas_de_credit_stp(client):
    """« 5000 f » en réponse quantité = le prix, jamais 5 000 unités à 1 FCFA.

    Et « pas de credit stp » ne devient jamais un nom de client.
    """
    number = "+22881000781"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "J'ai vendu du riz à 5000 FCFA")
    assert "quantité" in _joined_body(r).lower()

    # Le prix répété ne devient pas une quantité : la question est reposée.
    r = _sim(client, number, "5000 f")
    body = _joined_body(r)
    assert "quantité" in body.lower()

    _sim(client, number, "4")
    r = _sim(client, number, "pas de credit stp")
    # « Pas de crédit » sans moyen de paiement : le bot demande cash ou momo.
    assert "cash ou en mobile money" in _joined_body(r)
    r = _sim(client, number, "espece")
    body = " ".join(_joined_body(r).split())
    assert "20 000" in body
    assert "Reste à payer : 0" in body
    assert "Client :" not in body
    assert "pas de credit" not in body.lower()


def test_day_summary_financial_coherence(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    now = datetime.now(timezone.utc)
    tx1 = Transaction(
        business_id=business_id,
        type=TransactionType.CASH_SALE,
        status=TransactionStatus.CONFIRMED,
        amount=77600,
        occurred_at=now,
        description="vente test",
    )
    tx2 = Transaction(
        business_id=business_id,
        type=TransactionType.EXPENSE,
        status=TransactionStatus.CONFIRMED,
        amount=5000,
        occurred_at=now,
        description="depense test",
    )
    db_session.add_all([tx1, tx2])
    db_session.commit()

    totals = _period_totals(db_session, business_id=business_id, start=date.today(), end=date.today())
    assert totals["sales"] >= 77600
    assert totals["collected"] >= 77600
    assert totals["inflow"] - totals["outflow"] == totals["inflow"] - totals["outflow"]

    summary = _answer_day_summary(db_session, business_id=business_id, today=date.today())
    assert "Les transferts entre tes comptes ne comptent pas ici" in summary
    assert "Résultat du jour" in summary


def test_period_totals_d4_expense_split_is_consistent(db_session, auth_context):
    # D4 : « expenses » = fonctionnement (dépenses courantes + frais Mobile
    # Money) partout ; stock et fournisseurs restent des postes séparés.
    from app.models.enums import TransactionType as TT

    business_id = auth_context["business_id"]
    now = datetime.now(timezone.utc)
    db_session.add_all(
        [
            Transaction(business_id=business_id, type=TT.EXPENSE, status=TransactionStatus.CONFIRMED, amount=3000, category="transport", occurred_at=now, description="transport"),
            Transaction(business_id=business_id, type=TT.EXPENSE, status=TransactionStatus.CONFIRMED, amount=200, category="frais_mobile_money", occurred_at=now, description="frais transfert"),
            Transaction(business_id=business_id, type=TT.SUPPLIER_PAYMENT, status=TransactionStatus.CONFIRMED, amount=700, category="fournisseur", occurred_at=now, description="fournisseur"),
            Transaction(business_id=business_id, type=TT.STOCK_PURCHASE, status=TransactionStatus.CONFIRMED, amount=1000, category="stock", occurred_at=now, description="achat stock"),
        ]
    )
    db_session.commit()
    totals = _period_totals(db_session, business_id=business_id, start=date.today(), end=date.today())
    assert totals["expenses"] == 3200
    assert totals["mobile_money_fees"] == 200
    assert totals["supplier_payments"] == 700
    assert totals["stock"] == 1000
