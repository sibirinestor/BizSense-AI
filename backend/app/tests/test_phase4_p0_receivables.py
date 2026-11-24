from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.enums import TransactionType
from app.services.financial_integrity import audit_business_balances
from app.tests.conftest import register_user


def _customer(client, name="Kossi", headers=None, business_id=None):
    suffix = f"?business_id={business_id}" if business_id else ""
    return client.post(f"/api/customers{suffix}", json={"name": name}, headers=headers)


def _credit_sale(client, *, customer_id, total=10000, paid=3000, due_date=None, headers=None):
    return client.post(
        "/api/sales",
        headers=headers,
        json={
            "customer_id": customer_id,
            "lines": [{"description": "Marchandise", "quantity": 1, "unit_price": total}],
            "amount_paid": paid,
            "payment_method": "cash" if paid else None,
            "due_date": due_date,
        },
    )


def _confirmed_credit(client, **kwargs):
    customer = _customer(client)
    assert customer.status_code == 201, customer.text
    sale = _credit_sale(client, customer_id=customer.json()["id"], **kwargs)
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    return customer.json(), confirmed.json()


def test_partial_credit_sale_links_receivable_to_sale_and_paid_inflow(client, db_session):
    due = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    _, sale = _confirmed_credit(client, total=10000, paid=3000, due_date=due)

    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()
    assert receivable.original_amount == 7000
    assert receivable.outstanding_amount == 7000
    assert receivable.status == "open"
    assert receivable.due_date is not None

    txs = db_session.execute(
        select(Transaction).where(Transaction.sale_id == sale["id"]).order_by(Transaction.amount.asc())
    ).scalars().all()
    assert {tx.type for tx in txs} == {TransactionType.CASH_SALE, TransactionType.CREDIT_SALE}
    assert all(tx.related_receivable_id == receivable.id for tx in txs if tx.type == TransactionType.CREDIT_SALE)

    response = client.get("/api/receivables")
    assert response.status_code == 200
    row = response.json()[0]
    assert row["sale_id"] == sale["id"]
    assert row["customer_name"] == "Kossi"
    assert row["outstanding_amount"] == 7000


def test_repayment_is_atomic_idempotent_and_linked_to_sale(client, db_session):
    _, sale = _confirmed_credit(client, total=10000, paid=3000)
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()
    payload = {"amount": 2000, "payment_method": "mobile_money", "note": "Acompte"}

    first = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json=payload,
        headers={"Idempotency-Key": "repayment-0001"},
    )
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["receivable"]["outstanding_amount"] == 5000
    assert body["transaction"]["type"] == "customer_repayment"
    assert body["transaction"]["sale_id"] == sale["id"]
    assert body["transaction"]["related_receivable_id"] == receivable.id

    replay = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json=payload,
        headers={"Idempotency-Key": "repayment-0001"},
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["transaction"]["id"] == body["transaction"]["id"]
    assert db_session.query(Transaction).filter_by(type=TransactionType.CUSTOMER_REPAYMENT).count() == 1

    accounts = client.get("/api/financial-accounts").json()
    mobile = next(a for a in accounts if a["account_type"] == "mobile_money")
    assert mobile["current_balance"] == 2000
    assert mobile["theoretical_balance"] == 2000
    assert mobile["difference"] == 0

    audit = db_session.execute(select(AuditLog).where(AuditLog.action == "receivable.repayment")).scalar_one()
    assert audit.business_id == sale["business_id"]


def test_repayment_idempotency_conflict_does_not_move_money(client, db_session):
    _, sale = _confirmed_credit(client)
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()

    first = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 1000, "payment_method": "cash"},
        headers={"Idempotency-Key": "repayment-conflict"},
    )
    assert first.status_code == 201
    conflict = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 2000, "payment_method": "cash"},
        headers={"Idempotency-Key": "repayment-conflict"},
    )
    assert conflict.status_code == 409

    db_session.expire_all()
    refreshed = db_session.get(CustomerReceivable, receivable.id)
    assert refreshed.outstanding_amount == 6000
    assert db_session.query(Transaction).filter_by(type=TransactionType.CUSTOMER_REPAYMENT).count() == 1


def test_overpayment_and_settled_receivable_are_rejected(client, db_session):
    _, sale = _confirmed_credit(client, total=5000, paid=0)
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()

    too_much = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 5001, "payment_method": "cash"},
        headers={"Idempotency-Key": "repayment-over"},
    )
    assert too_much.status_code == 409

    settled = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 5000, "payment_method": "cash"},
        headers={"Idempotency-Key": "repayment-settle"},
    )
    assert settled.status_code == 201
    assert settled.json()["receivable"]["status"] == "settled"
    assert settled.json()["receivable"]["outstanding_amount"] == 0

    again = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 100, "payment_method": "cash"},
        headers={"Idempotency-Key": "repayment-after-settle"},
    )
    assert again.status_code == 409


def test_repayment_requires_idempotency_key(client, db_session):
    _, sale = _confirmed_credit(client)
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()
    response = client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 1000, "payment_method": "cash"},
    )
    assert response.status_code == 422


def test_receivables_and_repayments_are_isolated(raw_client, db_session):
    a = register_user(raw_client, email="receivables-a@example.com")
    b = register_user(raw_client, email="receivables-b@example.com")

    customer = _customer(raw_client, headers=a["headers"])
    sale = _credit_sale(raw_client, customer_id=customer.json()["id"], headers=a["headers"])
    assert sale.status_code == 201, sale.text
    raw_client.post(
        f"/api/sales/{sale.json()['id']}/confirm", json={}, headers=a["headers"]
    )
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.business_id == a["business_id"])
    ).scalar_one()

    assert raw_client.get("/api/receivables", headers=b["headers"]).json() == []
    filtered = raw_client.get(
        f"/api/receivables?business_id={a['business_id']}", headers=b["headers"]
    )
    assert filtered.status_code == 404
    cross = raw_client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 100, "payment_method": "cash"},
        headers={**b["headers"], "Idempotency-Key": "cross-repayment"},
    )
    assert cross.status_code == 404
    assert db_session.query(Transaction).filter_by(type=TransactionType.CUSTOMER_REPAYMENT).count() == 0


def test_due_date_marks_receivable_overdue(client):
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    _confirmed_credit(client, due_date=past)
    row = client.get("/api/receivables").json()[0]
    assert row["is_overdue"] is True


def test_customer_names_are_unique_per_business(client):
    assert _customer(client, name="Ama").status_code == 201
    assert _customer(client, name="  ama ").status_code == 409


def test_balances_stay_consistent_after_partial_credit_and_repayment(client, db_session, auth_context):
    _, sale = _confirmed_credit(client, total=10000, paid=4000)
    receivable = db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale["id"])
    ).scalar_one()
    client.post(
        f"/api/receivables/{receivable.id}/repayments",
        json={"amount": 3000, "payment_method": "cash"},
        headers={"Idempotency-Key": "consistency-repayment"},
    )
    audit = audit_business_balances(db_session, auth_context["business_id"])
    assert audit.consistent is True
    assert audit.recorded == audit.theoretical == {"cash": 7000}
