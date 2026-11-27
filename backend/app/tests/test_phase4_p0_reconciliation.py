from datetime import date, timedelta

from sqlalchemy import select

from app.models.accounting import AccountBalanceDeclaration, DailyAccountClose
from app.models.audit import AuditLog
from app.tests.conftest import register_user


def _account(client, *, account_type="cash", opening_balance=0):
    response = client.post(
        "/api/financial-accounts",
        json={"account_type": account_type, "opening_balance": opening_balance},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _cash_sale(client, amount):
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"description": "Article", "quantity": 1, "unit_price": amount}],
            "amount_paid": amount,
            "payment_method": "cash",
        },
    )
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _close(client, account_id, declared, **kwargs):
    headers = kwargs.pop("headers", {"Idempotency-Key": "close-0001"})
    payload = {
        "account_id": account_id,
        "close_date": kwargs.pop("close_date", date.today()).isoformat(),
        "declared_balance": declared,
        "note": kwargs.pop("note", "Clôture du soir"),
    }
    return client.post("/api/reconciliations", json=payload, headers=headers, **kwargs)


def test_preview_and_daily_close_compute_backend_balances(client, db_session):
    account = _account(client, opening_balance=5000)
    _cash_sale(client, 2000)

    preview = client.get(
        "/api/reconciliations/preview",
        params={"account_id": account["id"], "close_date": date.today().isoformat()},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["theoretical_balance"] == 7000
    assert preview.json()["existing_close_id"] is None

    closed = _close(client, account["id"], declared=6900)
    assert closed.status_code == 201, closed.text
    body = closed.json()
    assert body["theoretical_balance"] == 7000
    assert body["declared_balance"] == 6900
    assert body["difference"] == -100
    assert body["status"] == "closed"
    assert body["account_name"] == "Caisse cash"

    close = db_session.get(DailyAccountClose, body["id"])
    assert close is not None
    assert close.declaration_id is not None
    declaration = db_session.get(AccountBalanceDeclaration, close.declaration_id)
    assert declaration.theoretical_balance == 7000
    assert declaration.declared_balance == 6900

    audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "reconciliation.close")
    ).scalar_one()
    assert audit.business_id == body["business_id"]


def test_close_is_idempotent_and_same_day_replay_is_rejected_with_another_key(client, db_session):
    account = _account(client, opening_balance=1000)

    first = _close(client, account["id"], declared=1000)
    assert first.status_code == 201
    replay = _close(client, account["id"], declared=1000)
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    assert db_session.query(DailyAccountClose).count() == 1

    conflict = _close(
        client,
        account["id"],
        declared=900,
        headers={"Idempotency-Key": "close-conflict"},
    )
    assert conflict.status_code == 409
    assert "ne peut pas être modifiée" in conflict.json()["detail"]
    assert db_session.query(DailyAccountClose).count() == 1
    assert db_session.query(AccountBalanceDeclaration).count() == 1


def test_idempotency_key_conflict_on_close_is_rejected(client, db_session):
    account = _account(client, opening_balance=1000)
    assert _close(client, account["id"], declared=1000).status_code == 201
    conflict = _close(
        client,
        account["id"],
        declared=900,
        close_date=date.today() - timedelta(days=1),
    )
    assert conflict.status_code == 409
    assert db_session.query(DailyAccountClose).count() == 1


def test_closed_snapshot_is_never_changed_by_later_transactions(client):
    account = _account(client, opening_balance=5000)
    _cash_sale(client, 2000)
    closed = _close(client, account["id"], declared=7000)
    assert closed.status_code == 201

    _cash_sale(client, 1000)
    fetched = client.get(f"/api/reconciliations/{closed.json()['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["theoretical_balance"] == 7000
    assert fetched.json()["declared_balance"] == 7000
    assert fetched.json()["difference"] == 0

    history = client.get("/api/reconciliations").json()
    assert len(history) == 1


def test_close_as_of_past_date_excludes_later_movements(client):
    account = _account(client, opening_balance=5000)
    _cash_sale(client, 2000)
    yesterday = date.today() - timedelta(days=1)
    closed = _close(
        client,
        account["id"],
        declared=5000,
        close_date=yesterday,
        headers={"Idempotency-Key": "close-yesterday"},
    )
    assert closed.status_code == 201, closed.text
    assert closed.json()["theoretical_balance"] == 5000
    assert closed.json()["difference"] == 0


def test_each_account_can_close_the_same_day(client, db_session):
    cash = _account(client, account_type="cash", opening_balance=1000)
    mobile = _account(client, account_type="mobile_money", opening_balance=2000)

    assert _close(client, cash["id"], declared=1000).status_code == 201
    second = _close(
        client,
        mobile["id"],
        declared=2000,
        headers={"Idempotency-Key": "close-mobile"},
    )
    assert second.status_code == 201, second.text
    assert db_session.query(DailyAccountClose).count() == 2


def test_future_close_negative_balance_and_missing_key_are_rejected(client):
    account = _account(client)
    future = _close(
        client,
        account["id"],
        declared=0,
        close_date=date.today() + timedelta(days=1),
        headers={"Idempotency-Key": "close-future"},
    )
    assert future.status_code == 400

    negative = _close(client, account["id"], declared=-1)
    assert negative.status_code == 422

    missing = client.post(
        "/api/reconciliations",
        json={
            "account_id": account["id"],
            "close_date": date.today().isoformat(),
            "declared_balance": 0,
        },
    )
    assert missing.status_code == 422


def test_close_history_has_no_update_or_delete_route(client):
    account = _account(client)
    closed = _close(client, account["id"], declared=0)
    close_id = closed.json()["id"]
    assert client.patch(f"/api/reconciliations/{close_id}", json={}).status_code == 405
    assert client.delete(f"/api/reconciliations/{close_id}").status_code == 405


def test_reconciliation_is_isolated_between_businesses(raw_client, db_session):
    a = register_user(raw_client, email="reconcile-a@example.com")
    b = register_user(raw_client, email="reconcile-b@example.com")

    account = raw_client.post(
        "/api/financial-accounts",
        json={"account_type": "cash", "opening_balance": 1000},
        headers=a["headers"],
    ).json()
    closed = raw_client.post(
        "/api/reconciliations",
        json={
            "account_id": account["id"],
            "close_date": date.today().isoformat(),
            "declared_balance": 1000,
        },
        headers={**a["headers"], "Idempotency-Key": "close-isolation-a"},
    )
    assert closed.status_code == 201
    close_id = closed.json()["id"]

    assert raw_client.get("/api/reconciliations", headers=b["headers"]).json() == []
    assert raw_client.get(f"/api/reconciliations/{close_id}", headers=b["headers"]).status_code == 404
    assert (
        raw_client.get(
            f"/api/reconciliations?business_id={a['business_id']}", headers=b["headers"]
        ).status_code
        == 404
    )
    cross = raw_client.post(
        "/api/reconciliations",
        json={
            "account_id": account["id"],
            "close_date": date.today().isoformat(),
            "declared_balance": 1000,
        },
        headers={**b["headers"], "Idempotency-Key": "close-isolation-b"},
    )
    assert cross.status_code == 404
    assert db_session.query(DailyAccountClose).count() == 1
