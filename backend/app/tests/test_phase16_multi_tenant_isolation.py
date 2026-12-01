"""Isolation multi-tenant des collections et des accès directs.

Ces tests complètent les tests historiques par un contrôle transversal :
les routes qui agrègent plusieurs commerces possédés ne doivent jamais
retourner une ligne d'un autre propriétaire, y compris avec des filtres ou des
identifiants forgés. Ils vérifient aussi l'ordre déterministe du commerce par
défaut.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import Business, User
from app.services.authorization_service import (
    get_user_business_ids,
    resolve_business_id,
    scope_to_authorized_businesses,
)
from app.tests.conftest import register_user


def _pair(raw_client):
    a = register_user(
        raw_client, email="iso-a@example.com", business_name="Commerce A"
    )
    b = register_user(
        raw_client, email="iso-b@example.com", business_name="Commerce B"
    )
    return a, b


def _transaction(client, ctx, *, key: str, amount: int = 1000):
    response = client.post(
        "/api/transactions",
        params={"business_id": ctx["business_id"]},
        json={
            "transaction_type": "cash_sale",
            "amount": amount,
            "payment_method": "cash",
        },
        headers={**ctx["headers"], "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _sale(client, ctx, *, amount: int = 1000):
    response = client.post(
        "/api/sales",
        params={"business_id": ctx["business_id"]},
        json={
            "lines": [
                {"description": "Article", "quantity": 1, "unit_price": amount}
            ],
            "amount_paid": amount,
            "payment_method": "cash",
        },
        headers=ctx["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def _category(client, ctx, name: str):
    response = client.post(
        "/api/categories",
        params={"business_id": ctx["business_id"]},
        json={"name": name},
        headers=ctx["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def _product(client, ctx, name: str, category_id: str | None = None):
    response = client.post(
        "/api/products",
        params={"business_id": ctx["business_id"]},
        json={"name": name, "sale_price": 1000, "category_id": category_id},
        headers=ctx["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def _conversation(client, ctx, number: str):
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Bonjour"},
        headers=ctx["headers"],
    )
    assert response.status_code == 200, response.text
    return response.json()["conversation"]


def _account(client, ctx):
    response = client.get("/api/financial-accounts", headers=ctx["headers"])
    assert response.status_code == 200, response.text
    accounts = response.json()
    if not accounts:
        created = client.post(
            "/api/financial-accounts",
            params={"business_id": ctx["business_id"]},
            json={"account_type": "cash", "opening_balance": 0},
            headers=ctx["headers"],
        )
        assert created.status_code == 201, created.text
        return created.json()
    return accounts[0]


def _close(client, ctx, account_id: str, key: str):
    response = client.post(
        "/api/reconciliations",
        json={
            "account_id": account_id,
            "close_date": date.today().isoformat(),
            "declared_balance": 0,
        },
        headers={**ctx["headers"], "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _receivable(db_session, business_id: str):
    customer = Customer(
        business_id=business_id,
        name="Client B",
        normalized_name="client b",
    )
    db_session.add(customer)
    db_session.flush()
    receivable = CustomerReceivable(
        business_id=business_id,
        customer_id=customer.id,
        original_amount=1000,
        outstanding_amount=1000,
    )
    db_session.add(receivable)
    db_session.commit()
    return receivable


def test_collection_routes_only_return_the_authenticated_business(raw_client):
    a, b = _pair(raw_client)
    tx_a = _transaction(raw_client, a, key="iso-tx-a")
    tx_b = _transaction(raw_client, b, key="iso-tx-b")
    sale_a = _sale(raw_client, a)
    sale_b = _sale(raw_client, b)
    cat_a = _category(raw_client, a, "Catégorie A")
    cat_b = _category(raw_client, b, "Catégorie B")
    product_a = _product(raw_client, a, "Produit A", cat_a["id"])
    product_b = _product(raw_client, b, "Produit B", cat_b["id"])
    conv_a = _conversation(raw_client, a, "+22898110001")
    conv_b = _conversation(raw_client, b, "+22898110002")

    cases = [
        ("/api/transactions", {tx_a["id"]}, {tx_b["id"]}),
        ("/api/sales", {sale_a["id"]}, {sale_b["id"]}),
        ("/api/categories", {cat_a["id"]}, {cat_b["id"]}),
        ("/api/products", {product_a["id"]}, {product_b["id"]}),
        ("/api/conversations", {conv_a["id"]}, {conv_b["id"]}),
    ]

    for path, expected_ids, forbidden_ids in cases:
        response = raw_client.get(path, headers=a["headers"])
        assert response.status_code == 200, (path, response.text)
        rows = response.json()
        returned_ids = {row["id"] for row in rows}
        assert expected_ids <= returned_ids, (path, returned_ids)
        assert returned_ids.isdisjoint(forbidden_ids), (path, returned_ids)
        assert all(row["business_id"] == a["business_id"] for row in rows), path

    # Un filtre fourni par le client ne doit pas élargir le périmètre.
    filtered = raw_client.get(
        "/api/products",
        params={"category_id": cat_b["id"]},
        headers=a["headers"],
    )
    assert filtered.status_code == 200
    assert filtered.json() == []


def test_explicit_foreign_business_filter_is_indistinguishable_from_missing(raw_client):
    a, b = _pair(raw_client)

    protected = [
        "/api/transactions",
        "/api/sales",
        "/api/categories",
        "/api/products",
        "/api/conversations",
        "/api/pending-confirmations",
        "/api/audit",
        "/api/reconciliations",
        "/api/reconciliations/report",
        "/api/reports/weekly-summary",
        "/api/financial-accounts",
        "/api/receivables",
        "/api/customers",
        "/api/ai/analyses",
    ]
    for path in protected:
        foreign = raw_client.get(
            path, params={"business_id": b["business_id"]}, headers=a["headers"]
        )
        missing = raw_client.get(
            path, params={"business_id": "does-not-exist"}, headers=a["headers"]
        )
        assert foreign.status_code == 404, (path, foreign.text)
        assert missing.status_code == 404, (path, missing.text)
        assert foreign.json() == missing.json(), path


def test_direct_identifiers_from_another_business_are_blocked(raw_client, db_session):
    a, b = _pair(raw_client)
    tx_b = _transaction(raw_client, b, key="iso-direct-tx-b")
    sale_b = _sale(raw_client, b)
    receivable_b = _receivable(db_session, b["business_id"])
    conv_b = _conversation(raw_client, b, "+22898110003")
    account_b = _account(raw_client, b)
    close_b = _close(raw_client, b, account_b["id"], "iso-direct-close-b")

    direct = [
        f"/api/transactions/{tx_b['id']}",
        f"/api/sales/{sale_b['id']}",
        f"/api/receivables/{receivable_b.id}",
        f"/api/conversations/{conv_b['id']}",
        f"/api/financial-accounts/{account_b['id']}",
        f"/api/reconciliations/{close_b['id']}",
    ]
    for path in direct:
        response = raw_client.get(path, headers=a["headers"])
        assert response.status_code == 404, (path, response.text)


def test_creation_and_mutation_cannot_target_another_business(raw_client, db_session):
    a, b = _pair(raw_client)
    tx_b = _transaction(raw_client, b, key="iso-mutate-tx-b")
    before = db_session.query(Transaction).count()

    create_foreign = raw_client.post(
        "/api/transactions",
        params={"business_id": b["business_id"]},
        json={
            "transaction_type": "cash_sale",
            "amount": 2000,
            "payment_method": "cash",
        },
        headers={**a["headers"], "Idempotency-Key": "iso-mutate-foreign"},
    )
    assert create_foreign.status_code == 404
    assert db_session.query(Transaction).count() == before

    category_foreign = raw_client.post(
        "/api/categories",
        params={"business_id": b["business_id"]},
        json={"name": "Interdit"},
        headers=a["headers"],
    )
    assert category_foreign.status_code == 404

    sale_foreign = raw_client.post(
        "/api/sales",
        params={"business_id": b["business_id"]},
        json={
            "lines": [{"description": "Interdit", "quantity": 1, "unit_price": 1000}],
            "amount_paid": 0,
        },
        headers=a["headers"],
    )
    assert sale_foreign.status_code == 404

    correction = raw_client.post(
        f"/api/transactions/{tx_b['id']}/correct",
        json={"amount": 1500, "reason": "tentative inter-commerce"},
        headers=a["headers"],
    )
    assert correction.status_code == 404

    cancellation = raw_client.post(
        f"/api/transactions/{tx_b['id']}/cancel",
        json={"reason": "tentative inter-commerce"},
        headers=a["headers"],
    )
    assert cancellation.status_code == 404


def test_indirect_relations_cannot_cross_business_boundaries(raw_client, db_session):
    a, b = _pair(raw_client)
    cat_b = _category(raw_client, b, "Catégorie B")
    account_b = _account(raw_client, b)
    receivable_b = _receivable(db_session, b["business_id"])

    # Un produit du commerce A ne peut pas référencer une catégorie de B.
    foreign_product = raw_client.post(
        "/api/products",
        params={"business_id": a["business_id"]},
        json={"name": "Produit lié", "sale_price": 1000, "category_id": cat_b["id"]},
        headers=a["headers"],
    )
    assert foreign_product.status_code == 404, foreign_product.text

    # Un client du commerce A ne peut pas créer une créance sur B ni sur un
    # client de B.
    foreign_customer = raw_client.post(
        "/api/customers",
        params={"business_id": b["business_id"]},
        json={"name": "Client interdit"},
        headers=a["headers"],
    )
    assert foreign_customer.status_code == 404

    foreign_repayment = raw_client.post(
        f"/api/receivables/{receivable_b.id}/repayments",
        json={"amount": 100, "payment_method": "cash"},
        headers={**a["headers"], "Idempotency-Key": "iso-foreign-repayment"},
    )
    assert foreign_repayment.status_code == 404

    foreign_close = raw_client.post(
        "/api/reconciliations",
        json={
            "account_id": account_b["id"],
            "close_date": date.today().isoformat(),
            "declared_balance": 0,
        },
        headers={**a["headers"], "Idempotency-Key": "iso-foreign-close"},
    )
    assert foreign_close.status_code == 404


def test_merchant_token_never_opens_admin_routes(raw_client):
    a = register_user(raw_client, email="iso-admin-boundary@example.com")
    for path in ("/api/admin/dashboard", "/api/admin/merchants", "/api/admin/audit-logs"):
        response = raw_client.get(path, headers=a["headers"])
        assert response.status_code in {401, 403}, (path, response.text)


def test_default_business_is_the_oldest_and_selection_is_stable(raw_client, db_session):
    a = register_user(raw_client, email="iso-default@example.com", business_name="Premier")
    user = db_session.get(User, a["user"]["id"])
    assert user is not None

    second = Business(
        owner_user_id=user.id,
        name="Deuxième",
        created_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    db_session.add(second)
    db_session.commit()

    first_ids = get_user_business_ids(db_session, user)
    assert first_ids[0] == a["business_id"]
    assert first_ids[1] == second.id
    assert resolve_business_id(db_session, user, None) == a["business_id"]
    assert get_user_business_ids(db_session, user) == first_ids


def test_default_business_ties_use_stable_identifier_order(raw_client, db_session):
    a = register_user(raw_client, email="iso-tie@example.com", business_name="Ancien")
    user = db_session.get(User, a["user"]["id"])
    assert user is not None
    first = db_session.get(Business, a["business_id"])
    assert first is not None

    # Même date de création : seul l'identifiant départage, jamais l'ordre
    # d'insertion ou le plan d'exécution de la base.
    second = Business(
        owner_user_id=user.id,
        name="Même date",
        created_at=first.created_at,
    )
    db_session.add(second)
    db_session.commit()

    expected = sorted([first.id, second.id])
    assert get_user_business_ids(db_session, user) == expected
    assert resolve_business_id(db_session, user, None) == expected[0]


def test_scope_helper_refuses_an_unscoped_query_without_business(db_session):
    user = User(display_name="Sans commerce", is_verified=True)
    db_session.add(user)
    db_session.commit()

    scoped = scope_to_authorized_businesses(
        select(Transaction),
        model=Transaction,
        db=db_session,
        user=user,
        business_id=None,
    )
    assert scoped is None
