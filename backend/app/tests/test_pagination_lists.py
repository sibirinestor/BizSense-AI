"""Lot G — pagination bornée des listes marchandes.

Vérifie les valeurs par défaut, les offsets, le plafond de 500 et l'isolation
multi-tenant. Les réponses restent des listes JSON : ces tests protègent la
compatibilité des clients existants en plus des nouvelles bornes.
"""

from __future__ import annotations

from app.tests.conftest import register_user


def _expense(client, key: str, amount: int) -> dict:
    response = client.post(
        "/api/transactions",
        json={"transaction_type": "expense", "amount": amount, "payment_method": "cash"},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def _customer(client, name: str) -> dict:
    response = client.post("/api/customers", json={"name": name})
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_transactions_limit_offset_and_bounds(client):
    created = [_expense(client, f"page-{i:04d}", 100 * (i + 1)) for i in range(3)]
    expected_ids = {tx["id"] for tx in created}

    page = client.get("/api/transactions", params={"limit": 2})
    assert page.status_code == 200, page.text
    assert len(page.json()) == 2

    rest = client.get("/api/transactions", params={"limit": 2, "offset": 2})
    assert rest.status_code == 200, rest.text
    assert len(rest.json()) == 1

    assert {tx["id"] for tx in page.json()} | {tx["id"] for tx in rest.json()} == expected_ids
    assert not ({tx["id"] for tx in page.json()} & {tx["id"] for tx in rest.json()})

    assert client.get("/api/transactions", params={"limit": 0}).status_code == 422
    assert client.get("/api/transactions", params={"limit": 501}).status_code == 422
    assert client.get("/api/transactions", params={"offset": -1}).status_code == 422
    assert client.get("/api/transactions", params={"limit": 500}).status_code == 200


def test_customers_pagination_keeps_default_limit(client):
    for name in ("Awa", "Benoît", "Chantal"):
        _customer(client, name)

    all_customers = client.get("/api/customers")
    assert all_customers.status_code == 200, all_customers.text
    assert len(all_customers.json()) == 3

    first = client.get("/api/customers", params={"limit": 1})
    second = client.get("/api/customers", params={"limit": 1, "offset": 1})
    assert len(first.json()) == 1
    assert len(second.json()) == 1
    assert first.json()[0]["id"] != second.json()[0]["id"]


def test_customers_search_finds_beyond_the_first_page(client):
    """Une recherche par nom ne doit pas dépendre de la page affichée."""
    for name in ("Awa", "Benoît", "Chantal"):
        _customer(client, name)

    found = client.get("/api/customers", params={"search": "chant", "limit": 20})
    assert found.status_code == 200, found.text
    assert [c["name"] for c in found.json()] == ["Chantal"]

    upper = client.get("/api/customers", params={"search": "BENOÎT"})
    assert [c["name"] for c in upper.json()] == ["Benoît"]

    none = client.get("/api/customers", params={"search": "inconnu"})
    assert none.json() == []



def test_pagination_does_not_cross_tenants(client, raw_client, auth_context):
    _expense(client, "tenant-a-0001", 500)

    other = register_user(
        raw_client,
        email="other@example.com",
        display_name="Autre",
        business_name="Autre Boutique",
    )
    other_expense = raw_client.post(
        "/api/transactions",
        json={"transaction_type": "expense", "amount": 900, "payment_method": "cash"},
        headers={**other["headers"], "Idempotency-Key": "tenant-b-0001"},
    )
    assert other_expense.status_code in (200, 201), other_expense.text

    visible = client.get("/api/transactions", params={"limit": 500})
    assert visible.status_code == 200, visible.text
    ids = {tx["id"] for tx in visible.json()}
    assert other_expense.json()["id"] not in ids

    cross = client.get(
        "/api/transactions",
        params={"business_id": other["business_id"], "limit": 500},
    )
    assert cross.status_code in (403, 404), cross.text
