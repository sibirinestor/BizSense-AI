"""RC1 Lot 4 (borné) — REG-M19 / REG-M16 / REG-M17.

* REG-M19 : ``supplier_name`` extrait par le bot doit être persisté à la
  confirmation (get-or-create ``Supplier`` scopé business), sans inventer
  de dette fournisseur structurée.
* REG-M16 : une créance legacy ``partial`` (comptée ouverte partout par
  ``receivable_rules.is_open_receivable``) doit être payable via l'API
  remboursement, avec les mêmes plafonds/idempotence ; ``settled`` et le
  sur-paiement restent refusés.
* REG-M17 : ``CustomerReceivable.is_overdue`` suit la règle date du helper
  canonique (``due_date < today``) : dû aujourd'hui = pas en retard,
  dû hier = en retard — jamais la comparaison à l'instant.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, TransactionType
from app.models.finance import CustomerReceivable, Transaction
from app.models.merchant import Business, User
from app.models.suppliers import Supplier, SupplierDebt
from app.services.receivable_rules import is_overdue_receivable

UTC = timezone.utc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# REG-M19 — fournisseur persisté à la confirmation bot
# ---------------------------------------------------------------------------


def _supplier_seed(db_session):
    user = User(phone_number="+22890000419", display_name="RC1 M19")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz RC1 M19")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id,
        channel="whatsapp_simulated",
        channel_user_id="+22890000419",
    )
    db_session.add(conversation)
    db_session.commit()
    return business, conversation


def _confirm_op(db_session, business, conversation, *, tx_type, amount, supplier_name):
    from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
    from app.services.confirmation_service import confirm_pending, create_pending_confirmation

    op = TransactionOperationDraft(
        operation_index=1,
        transaction_type=tx_type,
        amount=amount,
        currency="XOF",
        category="achat_stock" if tx_type == TransactionType.STOCK_PURCHASE else "fournisseur",
        payment_method=PaymentMethod.CASH,
        description="Achat marchandises",
        occurred_at=NOW,
        supplier_name=supplier_name,
    )
    payload = PendingConfirmationPayload(source_text="achat", operations=[op])
    pending = create_pending_confirmation(
        db_session,
        business_id=business.id,
        conversation_id=conversation.id,
        payload=payload,
        now=NOW,
    )
    db_session.commit()
    result = confirm_pending(db_session, pending=pending, now=NOW)
    db_session.commit()
    return result


def test_reg_m19_supplier_name_persisted_on_confirmation(db_session):
    business, conversation = _supplier_seed(db_session)

    result = _confirm_op(
        db_session,
        business,
        conversation,
        tx_type=TransactionType.STOCK_PURCHASE,
        amount=4000,
        supplier_name="  Fournisseur   Kossi ",
    )

    assert result.ok is True, result.message
    assert len(result.transactions) == 1
    db_session.expire_all()
    suppliers = list(
        db_session.execute(
            select(Supplier).where(Supplier.business_id == business.id)
        ).scalars().all()
    )
    assert len(suppliers) == 1
    assert suppliers[0].normalized_name == "fournisseur kossi"
    assert suppliers[0].name == "Fournisseur   Kossi"
    # Aucune dette structurée inventée pour un achat comptant.
    assert (
        db_session.query(SupplierDebt)
        .filter(SupplierDebt.business_id == business.id)
        .count()
        == 0
    )


def test_reg_m19_supplier_get_or_create_reuses_normalized_name(db_session):
    business, conversation = _supplier_seed(db_session)

    first = _confirm_op(
        db_session,
        business,
        conversation,
        tx_type=TransactionType.STOCK_PURCHASE,
        amount=4000,
        supplier_name="Ali Grossiste",
    )
    assert first.ok is True, first.message
    second = _confirm_op(
        db_session,
        business,
        conversation,
        tx_type=TransactionType.SUPPLIER_PAYMENT,
        amount=1500,
        supplier_name="  ALI   grossiste",
    )
    assert second.ok is True, second.message

    db_session.expire_all()
    suppliers = list(
        db_session.execute(
            select(Supplier).where(Supplier.business_id == business.id)
        ).scalars().all()
    )
    assert len(suppliers) == 1
    assert suppliers[0].normalized_name == "ali grossiste"


def test_reg_m19_no_supplier_created_without_supplier_name(db_session):
    business, conversation = _supplier_seed(db_session)

    result = _confirm_op(
        db_session,
        business,
        conversation,
        tx_type=TransactionType.STOCK_PURCHASE,
        amount=4000,
        supplier_name=None,
    )

    assert result.ok is True, result.message
    db_session.expire_all()
    assert (
        db_session.query(Supplier)
        .filter(Supplier.business_id == business.id)
        .count()
        == 0
    )


# ---------------------------------------------------------------------------
# REG-M16 — créance legacy « partial » payable via l'API remboursement
# ---------------------------------------------------------------------------


def _confirmed_credit(client, *, total=10000, paid=3000):
    customer = client.post("/api/customers", json={"name": "Kossi M16"})
    assert customer.status_code == 201, customer.text
    sale = client.post(
        "/api/sales",
        json={
            "customer_id": customer.json()["id"],
            "lines": [{"description": "Marchandise", "quantity": 1, "unit_price": total}],
            "amount_paid": paid,
            "payment_method": "cash" if paid else None,
        },
    )
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _legacy_partial_receivable(client, db_session, *, total=10000, paid=3000):
    sale = _confirmed_credit(client, total=total, paid=paid)
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()
    # Ligne legacy : statut « partial » écrit avant la canonisation G1.
    receivable.status = "partial"
    db_session.commit()
    db_session.expire_all()
    return db_session.get(CustomerReceivable, receivable.id)


def test_reg_m16_legacy_partial_payable_via_api_with_idempotency(client, db_session):
    receivable = _legacy_partial_receivable(client, db_session, total=10000, paid=3000)
    assert receivable.status == "partial"
    assert receivable.outstanding_amount == 7000

    first = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 2000, "payment_method": "cash"},
        headers={"Idempotency-Key": "lot4-m16-partial"},
    )
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["receivable"]["outstanding_amount"] == 5000
    # Le statut réécrit est canonique (aucun code ne doit écrire « partial »).
    assert body["receivable"]["status"] == "partially_paid"

    replay = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 2000, "payment_method": "cash"},
        headers={"Idempotency-Key": "lot4-m16-partial"},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["transaction"]["id"] == body["transaction"]["id"]

    db_session.expire_all()
    assert db_session.get(CustomerReceivable, receivable.id).outstanding_amount == 5000
    assert (
        db_session.query(Transaction)
        .filter(Transaction.type == TransactionType.CUSTOMER_REPAYMENT)
        .count()
        == 1
    )


def test_reg_m16_legacy_partial_caps_and_settled_protections_kept(client, db_session):
    receivable = _legacy_partial_receivable(client, db_session, total=5000, paid=0)
    assert receivable.status == "partial"
    assert receivable.outstanding_amount == 5000

    # Sur-paiement toujours refusé sur la ligne legacy.
    too_much = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 5001, "payment_method": "cash"},
        headers={"Idempotency-Key": "lot4-m16-over"},
    )
    assert too_much.status_code == 409, too_much.text

    # Solde complet accepté, puis toute nouvelle tentative refusée (soldée).
    settled = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 5000, "payment_method": "cash"},
        headers={"Idempotency-Key": "lot4-m16-settle"},
    )
    assert settled.status_code == 201, settled.text
    assert settled.json()["receivable"]["status"] == "settled"
    assert settled.json()["receivable"]["outstanding_amount"] == 0

    again = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 100, "payment_method": "cash"},
        headers={"Idempotency-Key": "lot4-m16-after-settle"},
    )
    assert again.status_code == 409, again.text

    db_session.expire_all()
    refreshed = db_session.get(CustomerReceivable, receivable.id)
    assert refreshed.outstanding_amount == 0
    assert refreshed.status == "settled"


# ---------------------------------------------------------------------------
# REG-M17 — is_overdue : règle date canonique (due aujourd'hui ≠ en retard)
# ---------------------------------------------------------------------------


def _receivable(due_date, outstanding=1000):
    return CustomerReceivable(
        business_id="biz-m17",
        customer_id="cust-m17",
        original_amount=outstanding,
        outstanding_amount=outstanding,
        currency="XOF",
        due_date=due_date,
        status="open",
    )


def test_reg_m17_due_today_is_not_overdue_due_yesterday_is():
    # La propriété lit l'horloge réelle : les bornes sont relatives à aujourd'hui.
    today = datetime.now(UTC).date()
    today_start = datetime(today.year, today.month, today.day, tzinfo=UTC)
    cases = [
        # (due_date, attendu) — bornes de la règle date.
        (today_start, False),  # dû aujourd'hui 00:00 : pas en retard
        (today_start + timedelta(hours=23, minutes=59), False),  # dû aujourd'hui
        (today_start - timedelta(minutes=1), True),  # dû hier 23:59 : en retard
        (today_start - timedelta(days=1), True),  # dû hier 00:00
        (today_start + timedelta(days=1), False),  # dû demain
        (None, False),  # sans échéance
    ]
    for due_date, expected in cases:
        row = _receivable(due_date)
        assert row.is_overdue is expected, f"due_date={due_date!r}"
        # Parité exacte avec le helper canonique des compteurs backend.
        assert row.is_overdue == is_overdue_receivable(row, today)


def test_reg_m17_naive_and_timezone_converted_due_dates():
    today = datetime.now(UTC).date()
    today_start = datetime(today.year, today.month, today.day)
    # Naïf : traité comme sa date calendaire (helper receivable_due_date).
    assert _receivable(today_start).is_overdue is False
    assert _receivable(today_start - timedelta(days=1)).is_overdue is True

    # Aware converti en UTC par le helper : 01:00 à UTC+2 aujourd'hui
    # (date locale du fuseau d'origine) = hier 23:00 UTC → en retard en UTC.
    plus_two = timezone(timedelta(hours=2))
    due_local_today = datetime(today.year, today.month, today.day, 1, 0, tzinfo=plus_two)
    row = _receivable(due_local_today)
    assert row.is_overdue == is_overdue_receivable(row, today)
    assert row.is_overdue is True

    # Soldée (reste nul) : jamais en retard, même échue hier.
    settled = _receivable(today_start - timedelta(days=1), outstanding=0)
    assert settled.is_overdue is False


def test_reg_m17_api_reflects_date_rule_for_due_today(client):
    due_today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    customer = client.post("/api/customers", json={"name": "Ama M17"})
    assert customer.status_code == 201, customer.text
    sale = client.post(
        "/api/sales",
        json={
            "customer_id": customer.json()["id"],
            "lines": [{"description": "Marchandise", "quantity": 1, "unit_price": 10000}],
            "amount_paid": 0,
            "payment_method": None,
            "due_date": due_today.isoformat(),
        },
    )
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text

    row = client.get("/api/receivables").json()[0]
    assert row["is_overdue"] is False
