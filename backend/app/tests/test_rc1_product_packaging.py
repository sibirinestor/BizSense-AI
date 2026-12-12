"""Conditionnements explicites (mission maître §5 + extension).

Fondation stockage uniquement : achat en « carton » de 12 « bouteilles ».
Aucune conversion n'est appliquée automatiquement tant qu'elle n'est pas
définie par le commerçant — le trio est validé tout-ou-rien.
"""

from app.tests.conftest import register_user


def _create(raw_client, owner, **extra):
    payload = {
        "name": "Boissons",
        "unit": "bouteille",
        "sale_price": 700,
        **extra,
    }
    return raw_client.post(
        "/api/products",
        params={"business_id": owner["business_id"]},
        json=payload,
        headers=owner["headers"],
    )


def test_packaging_trio_roundtrip(raw_client):
    owner = register_user(raw_client, email="pack.owner@example.com")
    created = _create(
        raw_client,
        owner,
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package="12",
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["purchase_unit"] == "carton"
    assert body["sale_unit"] == "bouteille"
    assert body["units_per_package"] == "12.000"


def test_packaging_defaults_null(raw_client):
    owner = register_user(raw_client, email="pack.default@example.com")
    created = _create(raw_client, owner)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["purchase_unit"] is None
    assert body["sale_unit"] is None
    assert body["units_per_package"] is None


def test_package_size_without_both_units_rejected(raw_client):
    owner = register_user(raw_client, email="pack.invalid@example.com")
    assert _create(raw_client, owner, units_per_package="12").status_code == 422
    assert _create(
        raw_client, owner, units_per_package="12", purchase_unit="carton"
    ).status_code == 422
    assert _create(
        raw_client,
        owner,
        units_per_package="0",
        purchase_unit="carton",
        sale_unit="bouteille",
    ).status_code == 422


def test_packaging_update_and_clear(raw_client):
    owner = register_user(raw_client, email="pack.update@example.com")
    created = _create(raw_client, owner)
    product_id = created.json()["id"]

    updated = raw_client.patch(
        f"/api/products/{product_id}",
        json={
            "purchase_unit": "sac",
            "sale_unit": "mesure",
            "units_per_package": "5",
        },
        headers=owner["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["purchase_unit"] == "sac"
    assert updated.json()["units_per_package"] == "5.000"

    # Retirer le facteur sans retirer les unités laisserait un état invalide.
    invalid = raw_client.patch(
        f"/api/products/{product_id}",
        json={"purchase_unit": None},
        headers=owner["headers"],
    )
    assert invalid.status_code == 422, invalid.text

    cleared = raw_client.patch(
        f"/api/products/{product_id}",
        json={"purchase_unit": None, "sale_unit": None, "units_per_package": None},
        headers=owner["headers"],
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["units_per_package"] is None
