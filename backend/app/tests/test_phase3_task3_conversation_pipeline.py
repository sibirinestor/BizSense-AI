from app.services.confirmation_service import confirm_pending
from app.models.enums import PendingConfirmationStatus
from app.models.finance import PendingConfirmation


def _sim(client, number, text, headers=None):
    payload = {"from_number": number, "text": text}
    kwargs = {"json": payload}
    if headers is not None:
        kwargs["headers"] = headers
    return client.post("/api/simulate/whatsapp", **kwargs)


def test_simple_message_valid_operation(client):
    number = "+22870000001"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "J'ai vendu 5000 cash")
    assert r.status_code == 200
    body = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "confirmer" in body
    r2 = _sim(client, number, "1")
    assert r2.status_code == 200
    assert "enregistr" in r2.json()["outbound_messages"][0]["body_text"].lower()

    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["type"] == "cash_sale"
    assert txs[0]["amount"] == 5000
    assert txs[0]["status"] == "confirmed"


def test_missing_information_then_clarification_then_confirmation(client):
    number = "+22870000002"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "J'ai vendu 25000 aujourd'hui")
    msg = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "cash" in msg or "mobile money" in msg or "crédit" in msg

    r2 = _sim(client, number, "En espèces")
    msg2 = r2.json()["outbound_messages"][0]["body_text"].lower()
    assert "25 000" in msg2 or "25000" in msg2
    assert "confirmer" in msg2

    r3 = _sim(client, number, "1")
    assert "enregistr" in r3.json()["outbound_messages"][0]["body_text"].lower()
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 25000
    assert txs[0]["payment_method"] == "cash"


def test_cancellation(client):
    number = "+22870000003"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Dépense 3000 transport cash")
    r = _sim(client, number, "3")
    msg = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "annul" in msg
    txs = client.get("/api/transactions").json()
    assert txs == []


def test_correction_before_confirmation(client):
    number = "+22870000004"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Dépense 5000 transport cash")
    r = _sim(client, number, "2")
    assert "modifier" in r.json()["outbound_messages"][0]["body_text"].lower() or "montant" in r.json()["outbound_messages"][0]["body_text"].lower()
    r2 = _sim(client, number, "montant 3000")
    msg2 = r2.json()["outbound_messages"][0]["body_text"].lower()
    assert "3 000" in msg2 or "3000" in msg2
    _sim(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 3000


def test_repeated_confirmation_is_idempotent(client):
    number = "+22870000005"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 4000 cash")
    r1 = _sim(client, number, "1")
    assert "enregistr" in r1.json()["outbound_messages"][0]["body_text"].lower()
    r2 = _sim(client, number, "1")
    msg2 = r2.json()["outbound_messages"][0]["body_text"].lower()
    # no new transaction created
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert "déjà" in msg2 or "aucune opération" in msg2 or "enregistr" in msg2


def test_interrupted_conversation_can_resume(client):
    number = "+22870000006"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 7000 cash")
    # simulate interruption by sending unrelated greeting in new conversation? no, same conversation.
    # Interruption: user comes back later and confirms
    r = _sim(client, number, "1")
    assert "enregistr" in r.json()["outbound_messages"][0]["body_text"].lower()
    # resume with new operation
    r2 = _sim(client, number, "Dépense 1000 transport cash")
    assert "confirmer" in r2.json()["outbound_messages"][0]["body_text"].lower()
    _sim(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 2


def test_multiple_pending_operations_handled_safely(client):
    number = "+22870000007"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 2000 cash")
    # While pending, user sends another financial op - should be asked to resolve first
    r = _sim(client, number, "Dépense 500 transport cash")
    msg = r.json()["outbound_messages"][0]["body_text"].lower()
    assert "attente" in msg or "confirmer" in msg
    # original pending still there
    pendings = client.get("/api/pending-confirmations?status=pending").json()
    assert len(pendings) == 1
    # resolve it
    _sim(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 2000


def test_isolation_between_two_businesses(raw_client):
    from app.tests.conftest import register_user
    a = register_user(raw_client, email="pipe-a@example.com", password="Password123!")
    b = register_user(raw_client, email="pipe-b@example.com", password="Password123!")

    _sim(raw_client, "+22871000001", "Bonjour", headers=a["headers"])
    _sim(raw_client, "+22871000001", "Vente 9000 cash", headers=a["headers"])
    _sim(raw_client, "+22871000001", "1", headers=a["headers"])

    txs_a = raw_client.get("/api/transactions", headers=a["headers"]).json()
    txs_b = raw_client.get("/api/transactions", headers=b["headers"]).json()
    assert len(txs_a) == 1
    assert len(txs_b) == 0


def test_recording_failure_does_not_persist_partial_data(client, monkeypatch):
    number = "+22870000008"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 6000 cash")

    import app.services.confirmation_service as cs
    original = cs.apply_operation_to_accounts

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(cs, "apply_operation_to_accounts", boom)
    # Depuis M3, l'erreur non gérée est convertie en 500 générique et corrélée.
    failed = client.post(
        "/api/simulate/whatsapp", json={"from_number": number, "text": "1"}
    )
    assert failed.status_code == 500
    assert failed.json()["detail"] == "Internal server error"
    assert failed.json()["request_id"] == failed.headers["X-Request-ID"]
    assert "boom" not in failed.text

    monkeypatch.setattr(cs, "apply_operation_to_accounts", original)
    txs = client.get("/api/transactions").json()
    assert txs == []


def test_balance_consistency_after_confirmation(client):
    number = "+22870000009"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 10000 cash")
    _sim(client, number, "1")
    _sim(client, number, "Dépense 2000 transport cash")
    _sim(client, number, "1")

    txs = client.get("/api/transactions").json()
    assert len(txs) == 2
    amounts = sorted([(t["type"], t["amount"]) for t in txs])
    assert ("cash_sale", 10000) in amounts
    assert ("expense", 2000) in amounts

    # Verify via DB balances
    from app.db.session import SessionLocal
    from app.models.merchant import FinancialAccount
    db = SessionLocal()
    try:
        acc = db.query(FinancialAccount).filter_by(account_type="cash").first()
        assert acc is not None
        assert acc.current_balance == 8000
    finally:
        db.close()


def test_confirmation_idempotence_db_level(client, db_session):
    # create and confirm via API, then check repeated confirm_pending is safe
    number = "+22870000010"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 3000 cash")
    pendings = client.get("/api/pending-confirmations?status=pending").json()
    assert len(pendings) == 1
    pending_id = pendings[0]["id"]
    _sim(client, number, "1")
    assert len(client.get("/api/transactions").json()) == 1

    # Confirming again at service level should not create duplicate
    pending = db_session.get(PendingConfirmation, pending_id)
    result = confirm_pending(db_session, pending=pending)
    db_session.commit()
    assert result.ok is False
    assert len(client.get("/api/transactions").json()) == 1


def test_non_financial_message(client):
    number = "+22870000011"
    _sim(client, number, "Bonjour")
    r = _sim(client, number, "Comment ça va ?")
    msg = r.json()["outbound_messages"][0]["body_text"]
    assert len(msg) > 0
    assert client.get("/api/transactions").json() == []


def test_multiple_pending_records_in_db_are_handled(client, db_session):
    """Two pending confirmations may exist in DB; the system resolves the active one safely."""
    from datetime import datetime, timedelta, timezone
    from app.models.finance import PendingConfirmation
    from app.models.enums import PendingConfirmationStatus
    import json

    number = "+22870000012"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Vente 1000 cash")
    pendings = client.get("/api/pending-confirmations?status=pending").json()
    assert len(pendings) == 1
    first_id = pendings[0]["id"]

    # Inject a second pending record for same conversation/business (simulating legacy/multi-source)
    first = db_session.get(PendingConfirmation, first_id)
    second = PendingConfirmation(
        business_id=first.business_id,
        conversation_id=first.conversation_id,
        kind="transaction_preview",
        status=PendingConfirmationStatus.PENDING,
        payload=first.payload,
        confirmation_prompt=first.confirmation_prompt,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db_session.add(second)
    db_session.commit()

    pendings2 = client.get("/api/pending-confirmations?status=pending").json()
    assert len(pendings2) == 2

    # Confirming via conversation resolves the active (most recent) pending
    r = _sim(client, number, "1")
    assert r.status_code == 200
    txs = client.get("/api/transactions").json()
    assert len(txs) >= 1
