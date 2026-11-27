from sqlalchemy import select

from app.models.accounting import AccountBalanceDeclaration
from app.models.audit import AuditLog
from app.tests.conftest import register_user


def _account(client, *, account_type="cash", opening_balance=0, headers=None, business_id=None):
    suffix = f"?business_id={business_id}" if business_id else ""
    return client.post(
        f"/api/financial-accounts{suffix}",
        json={"account_type": account_type, "opening_balance": opening_balance},
        headers=headers,
    )


def test_account_creation_uses_opening_balance_and_is_audited(client, db_session):
    response = _account(client, opening_balance=15000)
    assert response.status_code == 201, response.text
    account = response.json()
    assert account["current_balance"] == 15000
    assert account["theoretical_balance"] == 15000
    assert account["difference"] == 0
    assert account["account_type"] == "cash"

    logs = db_session.execute(
        select(AuditLog).where(AuditLog.action == "financial_account.create")
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].business_id == account["business_id"]


def test_only_one_account_per_type_in_p0(client):
    assert _account(client, account_type="cash").status_code == 201
    duplicate = _account(client, account_type="cash")
    assert duplicate.status_code == 409
    assert "existe déjà" in duplicate.json()["detail"]


def test_listed_accounts_reconcile_opening_balance_and_confirmed_sale(client):
    account = _account(client, opening_balance=5000).json()

    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"description": "Sac", "quantity": 1, "unit_price": 2000}],
            "amount_paid": 2000,
            "payment_method": "cash",
        },
    )
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text

    listed = client.get("/api/financial-accounts")
    assert listed.status_code == 200
    row = next(item for item in listed.json() if item["id"] == account["id"])
    assert row["current_balance"] == 7000
    assert row["theoretical_balance"] == 7000
    assert row["difference"] == 0


def test_balance_declaration_is_idempotent_and_never_mutates_account(client, db_session):
    account = _account(client).json()

    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"description": "Article", "quantity": 1, "unit_price": 1000}],
            "amount_paid": 1000,
            "payment_method": "cash",
        },
    )
    client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})

    first = client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 900, "note": "Comptage du soir"},
        headers={"Idempotency-Key": "declaration-0001"},
    )
    assert first.status_code == 201, first.text
    assert first.json()["theoretical_balance"] == 1000
    assert first.json()["difference"] == -100

    replay = client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 900, "note": "Comptage du soir"},
        headers={"Idempotency-Key": "declaration-0001"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    assert db_session.query(AccountBalanceDeclaration).count() == 1

    refreshed = client.get(f"/api/financial-accounts/{account['id']}")
    assert refreshed.json()["current_balance"] == 1000
    assert refreshed.json()["theoretical_balance"] == 1000


def test_balance_declaration_idempotency_conflict_is_rejected(client, db_session):
    account = _account(client).json()
    first = client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 500},
        headers={"Idempotency-Key": "declaration-conflict"},
    )
    assert first.status_code == 201

    conflict = client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 600},
        headers={"Idempotency-Key": "declaration-conflict"},
    )
    assert conflict.status_code == 409
    assert db_session.query(AccountBalanceDeclaration).count() == 1


def test_balance_declaration_requires_idempotency_key(client):
    account = _account(client).json()
    response = client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 500},
    )
    assert response.status_code == 422


def test_financial_accounts_are_isolated_between_businesses(raw_client):
    a = register_user(raw_client, email="accounts-a@example.com")
    b = register_user(raw_client, email="accounts-b@example.com")

    created = _account(raw_client, headers=a["headers"], opening_balance=1000)
    assert created.status_code == 201
    account_id = created.json()["id"]

    cross = raw_client.get(f"/api/financial-accounts/{account_id}", headers=b["headers"])
    assert cross.status_code == 404
    cross_filter = raw_client.get(
        f"/api/financial-accounts?business_id={a['business_id']}", headers=b["headers"]
    )
    assert cross_filter.status_code == 404
    list_b = raw_client.get("/api/financial-accounts", headers=b["headers"])
    assert list_b.status_code == 200
    assert list_b.json() == []

    declaration = raw_client.post(
        f"/api/financial-accounts/{account_id}/declarations",
        json={"declared_balance": 1000},
        headers={**b["headers"], "Idempotency-Key": "cross-business-declaration"},
    )
    assert declaration.status_code == 404
