import json

from app.models.finance import PendingConfirmation, Transaction
from app.services.message_processor import WELCOME_MESSAGE, welcome_message_for


def send(client, number, text, **kwargs):
    payload = {"from_number": number, "text": text, **kwargs}
    resp = client.post("/api/simulate/whatsapp", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def bootstrap(client, number="+22891000000"):
    data = send(client, number, "Bonjour")
    assert data["outbound_messages"][0]["body_text"] == welcome_message_for("Merchant")
    return data


def test_simple_sale_extraction_and_confirmation(client):
    number = "+22891000001"
    bootstrap(client, number)

    preview = send(client, number, "J'ai vendu 25 000 en cash aujourd'hui")
    assert preview["state"] == "awaiting_transaction_confirmation"
    body = preview["outbound_messages"][0]["body_text"]
    assert "25 000 FCFA" in body
    assert "Vente cash" in body

    confirmed = send(client, number, "1")
    assert confirmed["state"] == "idle"
    assert "enregistré" in confirmed["outbound_messages"][0]["body_text"].lower()

    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 25000
    assert txs[0]["type"] == "cash_sale"
    assert txs[0]["status"] == "confirmed"


def test_multiple_operations_same_message(client):
    number = "+22891000002"
    bootstrap(client, number)

    preview = send(client, number, "J'ai vendu 25 000 en cash et payé 3 000 de transport en cash")
    assert preview["state"] == "awaiting_transaction_confirmation"
    body = preview["outbound_messages"][0]["body_text"]
    assert "1. Vente cash" in body
    assert "2. Dépense" in body or "2. Depense" in body or "Dépense" in body

    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 2
    amounts = sorted([t["amount"] for t in txs])
    assert amounts == [3000, 25000]


def test_expense_with_category(client):
    number = "+22891000003"
    bootstrap(client, number)
    preview = send(client, number, "J'ai payé 3 000 de transport en cash")
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert "transport" in preview["outbound_messages"][0]["body_text"].lower()
    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["type"] == "expense"
    assert txs[0]["category"] == "transport"


def test_supplier_payment(client):
    number = "+22891000004"
    bootstrap(client, number)
    preview = send(client, number, "J'ai payé 50 000 au fournisseur en cash")
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert "Paiement fournisseur" in preview["outbound_messages"][0]["body_text"]
    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert txs[0]["type"] == "supplier_payment"
    assert txs[0]["amount"] == 50000


def test_credit_sale(client):
    number = "+22891000005"
    bootstrap(client, number)
    preview = send(client, number, "Kossi me doit 10 000")
    assert preview["state"] == "awaiting_transaction_confirmation"
    body = preview["outbound_messages"][0]["body_text"]
    assert "Vente à crédit" in body
    assert "Kossi" in body
    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert txs[0]["type"] == "credit_sale"
    assert txs[0]["payment_method"] == "unknown"


def test_customer_repayment(client):
    number = "+22891000006"
    bootstrap(client, number)
    # Phase 3: a repayment must reconcile with an existing receivable, so record the debt first.
    send(client, number, "Kossi me doit 10 000")
    send(client, number, "1")

    preview = send(client, number, "Kossi a remboursé 5 000 en cash")
    assert preview["state"] == "awaiting_transaction_confirmation"
    assert "Remboursement client" in preview["outbound_messages"][0]["body_text"]
    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    repayment = next(tx for tx in txs if tx["type"] == "customer_repayment")
    assert repayment["amount"] == 5000
    assert len([tx for tx in txs if tx["type"] == "credit_sale"]) == 1


def test_ambiguous_message_requests_clarification(client):
    number = "+22891000007"
    bootstrap(client, number)
    resp = send(client, number, "J'ai vendu 25 000 aujourd'hui")
    assert resp["state"] == "awaiting_clarification"
    assert "cash ou en mobile money" in resp["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []


def test_missing_or_invalid_amount(client):
    number = "+22891000008"
    bootstrap(client, number)
    resp = send(client, number, "J'ai payé le transport en cash")
    assert resp["state"] in {"awaiting_clarification", "idle"}
    text = resp["outbound_messages"][0]["body_text"].lower()
    assert "montant" in text or "préciser" in text
    assert client.get("/api/transactions").json() == []


def test_explicit_confirmation_required(client):
    number = "+22891000009"
    bootstrap(client, number)
    send(client, number, "J'ai vendu 25 000 en cash")
    assert client.get("/api/transactions").json() == []
    send(client, number, "1")
    assert len(client.get("/api/transactions").json()) == 1


def test_correction_flow(client):
    number = "+22891000010"
    bootstrap(client, number)
    send(client, number, "J'ai vendu 25 000 en cash")
    mod = send(client, number, "2")
    assert mod["state"] == "awaiting_transaction_correction"
    corrected = send(client, number, "montant 30000")
    assert corrected["state"] == "awaiting_transaction_confirmation"
    assert "30 000 FCFA" in corrected["outbound_messages"][0]["body_text"]
    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 30000


def test_cancellation_flow(client):
    number = "+22891000011"
    bootstrap(client, number)
    send(client, number, "J'ai vendu 25 000 en cash")
    cancelled = send(client, number, "3")
    assert cancelled["state"] == "idle"
    assert "annule" in cancelled["outbound_messages"][0]["body_text"].lower()
    assert client.get("/api/transactions").json() == []


def test_repeated_confirmation_does_not_duplicate(client):
    number = "+22891000012"
    bootstrap(client, number)
    send(client, number, "J'ai vendu 25 000 en cash")
    send(client, number, "1")
    again = send(client, number, "1")
    # After confirmation the conversation returns to IDLE; a repeated "1" must not create another transaction.
    assert again["state"] == "idle"
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1


def test_db_failure_during_recording_rolls_back(client, monkeypatch):
    number = "+22891000013"
    bootstrap(client, number)
    send(client, number, "J'ai vendu 10 000 en cash et payé 2 000 de transport en cash")

    original_apply = __import__("app.services.confirmation_service", fromlist=["apply_operation_to_accounts"]).apply_operation_to_accounts
    calls = {"n": 0}

    def failing_apply(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("simulated db failure")
        return original_apply(*args, **kwargs)

    monkeypatch.setattr("app.services.confirmation_service.apply_operation_to_accounts", failing_apply)

    # Depuis M3, une exception non gérée renvoie une erreur générique 500
    # corrélée par request ID au lieu de propager la trace au client.
    failed = client.post(
        "/api/simulate/whatsapp", json={"from_number": number, "text": "1"}
    )
    assert failed.status_code == 500
    assert failed.json()["detail"] == "Internal server error"
    assert failed.json()["request_id"] == failed.headers["X-Request-ID"]
    assert "simulated db failure" not in failed.text

    assert client.get("/api/transactions").json() == []
    pendings = client.get("/api/pending-confirmations").json()
    assert len(pendings) >= 1
    assert pendings[0]["status"] in {"pending", "expired", "cancelled", "confirmed"}


def test_pending_confirmations_and_transactions_inspection(client):
    number = "+22891000014"
    bootstrap(client, number)
    preview = send(client, number, "J'ai vendu 25 000 en cash")
    conv_id = preview["conversation"]["id"]

    pendings = client.get(f"/api/pending-confirmations?conversation_id={conv_id}").json()
    assert len(pendings) == 1
    assert pendings[0]["status"] == "pending"
    assert "operations" in pendings[0]["payload"]

    send(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    tx_detail = client.get(f"/api/transactions/{txs[0]['id']}")
    assert tx_detail.status_code == 200
    assert tx_detail.json()["amount"] == 25000
