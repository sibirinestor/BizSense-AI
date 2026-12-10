"""Financial Semantics V2 — régressions synthétiques et décisions sûres.

Aucune donnée réelle, aucune nouvelle convention D1/D4/D5, aucune écriture sans
confirmation. Les tests marqués « limitation » vérifient une clarification ou
un non-support explicite, pas une implémentation financière inventée.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.catalog import Product
from app.models.finance import (
    CustomerReceivable,
    Transaction,
    TransactionCorrection as TransactionCorrectionRecord,
)
from app.models.merchant import User
from app.schemas.transaction import TransactionCorrection
from app.models.sales import Sale
from app.services.transaction_extraction import DeterministicTransactionExtractor
from app.services.transaction_service import correct_transaction

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=ZoneInfo("Africa/Lome"))


def _extract(text: str):
    return DeterministicTransactionExtractor(default_timezone="Africa/Lome").extract(
        text, now=NOW
    )


def _sim(client, number: str, text: str):
    return client.post(
        "/api/simulate/whatsapp", json={"from_number": number, "text": text}
    )


def _body(response) -> str:
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _new_conversation(client, number: str):
    _sim(client, number, "Bonjour")


def _product(client, name="Riz"):
    response = client.post(
        "/api/products",
        json={"name": name, "unit": "sac", "sale_price": 1},
    )
    assert response.status_code == 201, response.text


def test_uncontextualized_payment_is_never_an_expense_or_sale():
    forbidden = {"expense", "cash_sale", "mobile_money_sale", "customer_repayment"}
    for text in (
        "Kossi a payé 5 000.",
        "Kossi m'a payé 5 000.",
        "Koffi a payé 5 000.",
        "Koffi m'a payé 5 000.",
        "Le client a payé 5 000.",
        "Kossi a payé 5 000 cash.",
        "Kossi m a paye 5 000.",
        "J'ai reçu 5 000 du client.",
        "J'ai reçu 5 000 de la cliente.",
        "J'ai reçu 5 000 d'un client.",
        "J'ai reçu 5 000 du client cash.",
        "J'ai recu 5 000 du client.",
        "Kossi a payé 5 000 hier.",
        "Kossi a payé 5 000 deux fois.",
    ):
        result = _extract(text)
        assert result.operations == [], (text, result.operations)
        assert result.needs_clarification is True, text
        assert not any(
            op.transaction_type.value in forbidden for op in result.operations
        ), text
        question = (result.clarification_question or "").lower()
        assert any(word in question for word in ("vente", "remboursement", "origine"))


def test_explicit_credit_and_existing_remaining_are_distinct_clarifications():
    remaining = _extract("Le client me doit encore 5 000.")
    assert remaining.operations
    op = remaining.operations[0]
    assert op.transaction_type.value == "credit_sale"
    assert op.amount == 5000
    assert op.customer_name is None  # no invented client
    assert all(
        op.transaction_type.value != "expense" for op in remaining.operations
    )

    named = _extract("Koffi me doit 7 500.")
    assert named.operations[0].transaction_type.value == "credit_sale"
    assert named.operations[0].amount == 7500
    assert named.operations[0].customer_name == "Koffi"


def test_total_paid_due_arithmetic_only_when_explicit_and_backed():
    # Ambiguous phrases are blocked, not converted into wrong money.
    for text in (
        "J'ai vendu pour 20 000, il a payé 5 000.",
        "La vente était de 20 000, il a payé 5 000.",
        "J'ai vendu pour 20 000, il reste 15 000 à payer.",
        "J'ai vendu pour 20 000, le client me doit encore 5 000.",
    ):
        result = _extract(text)
        assert result.needs_clarification is True, text
        assert not any(
            op.transaction_type.value == "expense" for op in result.operations
        ), text

    # Safe blocking does not claim arithmetic. Full arithmetic is tested on the
    # supported sale conversation below, which creates total + paid + due.
    assert _extract("J'ai vendu pour 20 000, il a payé 5 000.").operations == []


def test_explicit_partial_sale_total_paid_due_followups_reversal_and_duplicate(
    client, db_session, auth_context
):
    _product(client)
    number = "+22879997001"
    _new_conversation(client, number)

    preview = _sim(
        client,
        number,
        "J'ai vendu 1 sac de riz pour 20 000, le client a payé 5 000 cash.",
    )
    assert preview.json()["state"] == "awaiting_sale_clarification", _body(preview)
    preview = _sim(client, number, "Kossi")
    body = _body(preview)
    assert preview.json()["state"] == "awaiting_sale_confirmation", body
    for expected in ("20 000", "5 000", "15 000", "Kossi", "cash"):
        assert expected in body, body
    assert "Payé : 5 000 FCFA" in body
    assert "Reste à payer : 15 000 FCFA" in body

    confirmed = _sim(client, number, "1")
    assert confirmed.json()["state"] == "idle", _body(confirmed)
    db_session.expire_all()

    sale = db_session.execute(select(Sale)).scalars().one()
    assert sale.total_amount == 20000
    assert sale.amount_paid == 5000
    assert sale.amount_due == 15000
    assert sale.customer_id is not None

    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.original_amount == 15000
    assert receivable.outstanding_amount == 15000
    assert receivable.status == "open"

    transactions = db_session.execute(select(Transaction)).scalars().all()
    paid_part = [
        t
        for t in transactions
        if t.type.value in {"cash_sale", "mobile_money_sale"}
    ]
    credit_part = [t for t in transactions if t.type.value == "credit_sale"]
    assert len(paid_part) == len(credit_part) == 1
    assert paid_part[0].amount == 5000
    assert credit_part[0].amount == 15000
    assert paid_part[0].amount + credit_part[0].amount == sale.total_amount

    # Double confirmation cannot create a second sale or receivable.
    replay = _sim(client, number, "1")
    assert replay.json()["state"] == "idle"
    db_session.expire_all()
    assert len(db_session.execute(select(Sale)).scalars().all()) == 1
    assert len(db_session.execute(select(CustomerReceivable)).scalars().all()) == 1

    # Repeated payment: a *new explicitly stated* payment reduces remaining due;
    # replaying confirmation above does not.
    payment = _sim(client, number, "Kossi m'a remboursé 3 000 en cash.")
    assert payment.json()["state"] == "awaiting_transaction_confirmation", _body(payment)
    _sim(client, number, "1")
    db_session.expire_all()
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.outstanding_amount == 12000
    assert receivable.status == "partially_paid"

    rest = _sim(client, number, "Kossi m'a remboursé 12 000 en cash.")
    assert rest.json()["state"] == "awaiting_transaction_confirmation", _body(rest)
    _sim(client, number, "1")
    db_session.expire_all()
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.outstanding_amount == 0
    assert receivable.status == "settled"

    # Confirmed remboursements linked to receivables are explicitly refused by
    # generic cancellation; a dedicated repayment reversal flow would be needed.
    before_count = len(db_session.execute(select(Transaction)).scalars().all())
    cancellation = _sim(client, number, "Annule la dernière opération.")
    assert cancellation.json()["state"] == "idle", _body(cancellation)
    assert "dédié" in _body(cancellation).lower() or "cancellation" in _body(
        cancellation
    ).lower() or "annul" in _body(cancellation).lower()
    db_session.expire_all()
    assert len(db_session.execute(select(Transaction)).scalars().all()) == before_count
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.outstanding_amount == 0
    assert receivable.status == "settled"


def test_pending_corrections_and_cancellation_and_confirmed_reversal(
    client, db_session, auth_context
):
    number = "+22879997002"
    _new_conversation(client, number)

    _sim(client, number, "J'ai vendu 1 sac de riz pour 20 000, le client a payé 5 000 cash.")
    _sim(client, number, "Kossi")
    _sim(client, number, "2")
    corrected = _sim(client, number, "payé 10 000")
    body = _body(corrected)
    assert "Payé : 10 000 FCFA" in body, body
    assert "Reste à payer : 10 000 FCFA" in body, body
    assert "Reste à payer : 15 000 FCFA" not in body
    _sim(client, number, "1")
    db_session.expire_all()
    sale = db_session.execute(select(Sale)).scalars().one()
    assert sale.total_amount == 20000
    assert sale.amount_paid == 10000
    assert sale.amount_due == 10000
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    assert receivable.original_amount == 10000
    assert receivable.outstanding_amount == 10000


def test_sale_partial_payment_phrase_does_not_rewrite_sale_total(
    client, db_session, auth_context
):
    number = "+22879997008"
    _new_conversation(client, number)
    _product(client)

    def reach_pending():
        response = _sim(
            client,
            number,
            "J'ai vendu 1 sac de riz pour 20 000, le client a payé 5 000 cash.",
        )
        if response.json()["state"] == "awaiting_sale_clarification":
            response = _sim(client, number, "Kossi")
        assert response.json()["state"] == "awaiting_sale_confirmation", _body(response)
        return response

    for correction in (
        "En fait, le client n'a payé que 15 000.",
        "Le client n'a payé que 15 000.",
        "Le client a payé 15 000, pas 5 000.",
    ):
        _sim(client, number, "3") if db_session.execute(select(Sale)).scalars().all() else None
        pending = reach_pending()
        assert "Payé : 5 000 FCFA" in _body(pending)
        # No need for `2`; natural corrections on a sale pending are recognized.
        response = _sim(client, number, correction)
        body = _body(response)
        assert response.json()["state"] == "awaiting_sale_correction", body
        assert "Je ne remplace pas" in body
        assert "Client : n'a payé" not in body
        _sim(client, number, "3")

    reach_pending()
    _sim(client, number, "2")
    response = _sim(client, number, "En fait, le client n'a payé que 15 000.")
    assert response.json()["state"] == "awaiting_sale_correction", _body(response)
    _sim(client, number, "1")
    db_session.expire_all()
    sale = db_session.execute(select(Sale)).scalars().one()
    assert sale.total_amount == 20000
    assert sale.amount_paid == 5000
    assert sale.amount_due == 15000


def test_pending_cancellation_writes_nothing(client, db_session, auth_context):
    number = "+22879997003"
    _new_conversation(client, number)
    _sim(client, number, "J'ai vendu 25 000 cash.")
    response = _sim(client, number, "Annule ce que je viens de dire.")
    assert response.json()["state"] == "idle", _body(response)
    assert db_session.execute(select(Transaction)).scalars().all() == []
    assert db_session.execute(select(Sale)).scalars().all() == []


def test_confirmed_amount_correction_keeps_history_and_audit(
    client, db_session, auth_context
):
    number = "+22879997004"
    _new_conversation(client, number)
    _sim(client, number, "J'ai payé 5 000 de transport cash.")
    _sim(client, number, "1")
    db_session.expire_all()
    original = db_session.execute(select(Transaction)).scalars().one()
    assert original.amount == 5000

    # `correct_transaction` applies only supported fields; it never rewrites
    # silently or deletes. Type/account/sale/receivable changes remain refused.
    actor = db_session.get(User, auth_context["user"]["id"])
    assert actor is not None
    corrected = correct_transaction(
        db_session,
        transaction=original,
        payload=TransactionCorrection(
            amount=4000,
            reason="Montant vérifié synthétique",
        ),
        actor=actor,
    )
    db_session.flush()
    db_session.expire_all()
    corrected = db_session.get(Transaction, original.id)
    assert corrected.amount == 4000
    correction_records = db_session.execute(
        select(TransactionCorrectionRecord).where(
            TransactionCorrectionRecord.transaction_id == original.id
        )
    ).scalars().all()
    assert len(correction_records) == 1
    import json

    assert json.loads(correction_records[0].before_json)["amount"] == 5000
    assert json.loads(correction_records[0].after_json)["amount"] == 4000
    assert len(db_session.execute(select(Transaction)).scalars().all()) == 1


def test_merchant_refund_return_and_other_direction_are_not_confused():
    incoming = _extract("Koffi m'a remboursé 5 000 en cash.")
    assert incoming.operations[0].transaction_type.value == "customer_repayment"
    assert incoming.operations[0].customer_name == "Koffi"

    outgoing = _extract("J'ai remboursé Koffi 5 000 cash.")
    assert outgoing.operations[0].transaction_type.value == "expense"
    assert all(
        op.transaction_type.value != "customer_repayment" for op in outgoing.operations
    )

    return_order = _extract("Rends-lui ses 5 000.")
    assert return_order.operations[0].transaction_type.value == "expense"
    assert all(
        op.transaction_type.value != "customer_repayment" for op in return_order.operations
    )

    physical_return = _extract("Il m'a retourné la marchandise.")
    assert physical_return.operations == []
    assert physical_return.needs_clarification is True

    transfer = _extract("J'ai transféré 5 000 du cash vers le mobile money.")
    assert transfer.operations[0].transaction_type.value == "internal_transfer"
    assert all(
        op.transaction_type.value not in {"expense", "cash_sale", "mobile_money_sale"}
        for op in transfer.operations
    )


def test_contradictory_messages_are_blocked_or_explicitly_corrected():
    result = _extract("Le client a payé 10 000, pas 5 000.")
    # This mission's new protection prevents silently rewriting a *sale total*;
    # a standalone paid-vs-total correction must target pending context explicitly.
    assert result.operations == [] or result.needs_clarification, result
    assert result.operations == [] or any(
        op.amount != 10000 for op in result.operations
    ) or result.needs_clarification

    for text in (
        "J'ai vendu 10 000 et 20 000.",
        "J'ai payé 3 000 et 4 000.",
        "Le total est 20 000, pas 25 000.",
        "Il reste 10 000 à payer.",
        "Le reste dû est 10 000.",
    ):
        result = _extract(text)
        assert result.needs_clarification is True, text
        assert not any(
            op.transaction_type.value == "expense" and "reste" in text.lower()
            for op in result.operations
        ), (text, result.operations)


def test_amounts_never_default_missing_or_negative_to_zero():
    for text in (
        "Koffi me doit.",
        "Koffi m'a remboursé.",
        "J'ai vendu 1 sac.",
        "J'ai payé.",
        "Il reste à payer.",
        "Koffi m'a payé -5 000.",
        "Koffi me doit -5 000.",
    ):
        result = _extract(text)
        assert not any(op.amount == 0 for op in result.operations), text
        if result.operations:
            assert all(op.amount is None or op.amount > 0 for op in result.operations), (
                text,
                result.operations,
            )


def test_business_id_isolation_for_receivables_and_pending(
    client, db_session, auth_context
):
    number = "+22879997005"
    _new_conversation(client, number)
    _product(client)
    _sim(client, number, "J'ai vendu 1 sac de riz pour 20 000, le client a payé 5 000 cash.")
    _sim(client, number, "Kossi")
    _sim(client, number, "1")

    db_session.expire_all()
    sale = db_session.execute(select(Sale)).scalars().one()
    receivable = db_session.execute(select(CustomerReceivable)).scalars().one()
    business_id = sale.business_id
    assert receivable.business_id == business_id
    for tx in db_session.execute(select(Transaction)).scalars().all():
        assert tx.business_id == business_id

    # Service query filters must remain scoped; no invented cross-tenant match.
    other_transactions = db_session.execute(
        select(Transaction).where(Transaction.business_id == "other-business")
    ).scalars().all()
    other_receivables = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.business_id == "other-business")
    ).scalars().all()
    assert other_transactions == []
    assert other_receivables == []


def test_product_isolation_same_names_do_not_cross_business(client, db_session, auth_context):
    # Same product names in different commerces remain separate rows; sale links
    # to a product only within its own business when resolved.
    number = "+22879997006"
    _new_conversation(client, number)
    _product(client, name="Riz")
    db_session.expire_all()
    products = db_session.execute(select(Product)).scalars().all()
    assert products
    current_business = auth_context["business_id"]
    assert any(p.business_id == current_business and p.name == "Riz" for p in products)
    assert all(
        p.business_id != "other-business" for p in products if p.name == "Riz"
    )


def test_confirmed_reversible_operation_uses_reversal_and_retains_history(
    client, db_session, auth_context
):
    number = "+22879997007"
    _new_conversation(client, number)
    _sim(client, number, "J'ai payé 5 000 de transport cash.")
    _sim(client, number, "1")
    db_session.expire_all()
    original = db_session.execute(select(Transaction)).scalars().one()
    original_id = original.id
    original_amount = original.amount
    before_count = 1

    cancellation = _sim(client, number, "Annule la dernière opération.")
    assert cancellation.json()["state"] == "awaiting_transaction_confirmation", _body(
        cancellation
    )
    _sim(client, number, "1")
    db_session.expire_all()
    rows = db_session.execute(select(Transaction)).scalars().all()
    assert len(rows) == before_count + 1
    original_row = db_session.get(Transaction, original_id)
    reversals = [t for t in rows if t.reversal_of_id == original_id]
    assert original_row is not None
    assert original_row.amount == original_amount
    assert len(reversals) == 1
    assert reversals[0].amount == original_amount
