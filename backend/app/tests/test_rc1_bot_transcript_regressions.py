"""Régressions du transcript réel du 12-12-2026 (dictée multi-opérations).

- « J'ai vendu 3 sacs de riz l'unité à 8500 francs en espèces. J'ai vendu
  2 boissons l'unité à 200 francs en espèces. J'ai acheté un ticket à 1000
  francs en espèces et il y a Stéphane qui a pris un crédit de 2500. »
- « Bilan du jours » doit ouvrir le résumé du jour, pas un fallback.
- Un nom de client parasite (« Sous-titrage Société Radio-Canada », fond
  sonore transcrit) ne doit jamais devenir un client.
- La description d'aperçu ne doit pas afficher les « Précision: » accumulées.
"""

from datetime import datetime, timezone

from app.models.enums import PaymentMethod, TransactionType
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import build_preview_message


def _sim(client, number: str, text: str):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _body(response) -> str:
    messages = response.json()["outbound_messages"]
    return "\n".join(m["body_text"] for m in messages if m.get("body_text"))


def test_dictated_multi_operation_is_not_swallowed_into_one_credit_sale(client):
    number = "+22876100001"
    _sim(client, number, "Bonjour")
    response = _sim(
        client,
        number,
        "J'ai vendu 3 sacs de riz l'unité à 8500 francs en espèces. "
        "J'ai vendu 2 boissons l'unité à 200 francs en espèces. "
        "J'ai acheté un ticket à 1000 francs en espèces et il y a Stéphane "
        "qui a pris un crédit de 2500.",
    )
    assert response.status_code == 200
    body = _body(response)
    # REG-M4 (lot 2) : « acheté un ticket » demande d'abord la nature
    # (dépense ou achat de stock) — jamais un classement silencieux, et
    # jamais un seul crédit de 25 900 au nom d'un client inventé.
    assert "dépense" in body.lower()
    assert "stock" in body.lower()
    assert "Sous-titrage" not in body
    assert client.get("/api/transactions").json() == []

    nature = _sim(client, number, "dépense")
    assert nature.status_code == 200
    # La nature répondue, le bot demande ensuite le client de la jambe crédit.
    assert "client" in _body(nature).lower()

    answered = _sim(client, number, "Stéphane")
    assert answered.status_code == 200
    preview = _body(answered)
    # Les trois montants de la dictée apparaissent dans l'aperçu complet.
    assert "25 500" in preview or "25500" in preview
    assert "1 000" in preview or "1000" in preview
    assert "2 500" in preview or "2500" in preview
    assert "stephane" in preview.lower()
    assert "Sous-titrage" not in preview
    # Rien n'est écrit avant confirmation explicite.
    assert client.get("/api/transactions").json() == []


def test_garbage_customer_answer_is_rejected_and_asked_again(client):
    number = "+22876100002"
    _sim(client, number, "Bonjour")
    first = _sim(client, number, "J'ai vendu pour 25900 à crédit")
    assert first.status_code == 200
    garbage = _sim(client, number, "Sous-titrage Société Radio-Canada")
    garbage_body = _body(garbage)
    assert "Sous-titrage" not in garbage_body
    assert client.get("/api/transactions").json() == []

    answered = _sim(client, number, "Stéphane")
    assert answered.status_code == 200
    answered_body = _body(answered)
    assert "stephane" in answered_body.lower()
    assert "Sous-titrage" not in answered_body
    assert client.get("/api/transactions").json() == []


def test_bilan_du_jours_opens_day_summary(client):
    number = "+22876100003"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "Bilan du jours")
    assert response.status_code == 200
    body = _body(response)
    assert "Je n'ai pas bien compris" not in body
    assert "FCFA" in body


def test_preview_description_strips_accumulated_precisions():
    payload = PendingConfirmationPayload(
        source_text="J'ai acheté un ticket",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.STOCK_PURCHASE,
                amount=3000,
                category="stock",
                payment_method=PaymentMethod.CASH,
                description="stock. Précision: 3000. Précision: Cash",
                occurred_at=datetime.now(timezone.utc),
            )
        ],
    )
    preview = build_preview_message(payload)
    assert "Précision" not in preview
    assert "Description : stock" in preview
