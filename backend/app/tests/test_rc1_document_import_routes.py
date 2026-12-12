"""Phase 3 §10 — routes humaines preview / import-products.

- ``POST /api/documents/preview`` : aperçu diagnostique du service pur,
  zéro écriture (aucun produit créé), document inconnu en ``200``.
- ``POST /api/documents/import-products`` : revalidation serveur ligne
  par ligne (prix négatif rejeté sans faire échouer le lot), doublon
  exact sauté, doublon probable signalé sans création, catégorie
  résolue par nom exact seulement (jamais créée), quantité ignorée
  (aucun mouvement de stock), audit ``document.import_products``.
- Autorisation : permission globale ``FINANCE_WRITE`` + adhésion
  ``FINANCE_WRITE`` du commerce résolu — viewer membre ``403``,
  tiers sans adhésion ``404`` (patron ``_invite_member`` repris de
  ``test_rc1_membership_write_gaps.py``).
"""

from __future__ import annotations

import json
from decimal import Decimal

from app.models.audit import AuditLog
from app.models.catalog import Category, Product
from app.models.stock import StockMovement
from app.tests.conftest import register_user

CSV_CONTENT = (
    "Produit;Quantité;Prix unitaire;Prix de vente;Catégorie\n"
    "Riz;2;1000;1500;Épicerie\n"
    "Huile;1;2000;2600;Épicerie\n"
).encode("utf-8")


def _invite_member(raw_client, owner, *, email, role):
    invitee = register_user(raw_client, email=email)
    inv = raw_client.post(
        "/api/business-team/invitations",
        json={"email": email, "role": role},
        headers=owner["headers"],
    )
    assert inv.status_code == 201, inv.text
    accepted = raw_client.post(
        "/api/business-team/invitations/accept",
        json={"token": inv.json()["token"]},
        headers=invitee["headers"],
    )
    assert accepted.status_code == 200, accepted.text
    return invitee


def _preview(raw_client, user, *, business_id):
    return raw_client.post(
        "/api/documents/preview",
        params={"business_id": business_id},
        files={"file": ("stock.csv", CSV_CONTENT, "text/csv")},
        headers=user["headers"],
    )


def _product_via_api(raw_client, owner, **payload):
    resp = raw_client.post(
        "/api/products",
        params={"business_id": owner["business_id"]},
        json=payload,
        headers=owner["headers"],
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- Preview : diagnostique, zéro écriture -------------------------------


def test_preview_csv_returns_summary_and_writes_nothing(raw_client, db_session):
    owner = register_user(
        raw_client,
        email="rc1doc.owner@example.com",
        display_name="Owner",
        business_name="Boutique Doc",
    )

    resp = _preview(raw_client, owner, business_id=owner["business_id"])

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["detected_kind"] == "csv"
    assert body["summary"]["detected_kind"] == "csv"
    assert body["summary"]["rows_accepted"] == 2
    assert body["summary"]["rows_rejected"] == 0
    assert body["mapped_columns"]["product_name"] == "Produit"
    assert [row["product_name"] for row in body["rows"]] == ["Riz", "Huile"]
    assert body["rows"][0]["quantity"] == "2"
    assert body["rows"][0]["sale_price"] == "1500"

    db_session.expire_all()
    assert db_session.query(Product).count() == 0
    assert db_session.query(StockMovement).count() == 0


def test_preview_unknown_format_is_200_unknown_without_writes(raw_client, db_session):
    owner = register_user(
        raw_client,
        email="rc1doc.pdf@example.com",
        display_name="Owner",
        business_name="Boutique PDF",
    )

    resp = raw_client.post(
        "/api/documents/preview",
        params={"business_id": owner["business_id"]},
        files={"file": ("facture.pdf", b"%PDF-1.4 fake", "application/pdf")},
        headers=owner["headers"],
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["detected_kind"] == "unknown"
    assert body["errors"]
    assert body["rows"] == []

    db_session.expire_all()
    assert db_session.query(Product).count() == 0


# --- Preview + import : viewer membre 403, tiers 404 ----------------------


def test_viewer_member_gets_403_on_preview_and_import(raw_client, db_session):
    owner = register_user(
        raw_client,
        email="rc1doc.viewer-owner@example.com",
        display_name="Owner",
        business_name="Boutique Doc Viewer",
    )
    viewer = _invite_member(
        raw_client, owner, email="rc1doc.viewer@example.com", role="viewer"
    )

    preview = _preview(raw_client, viewer, business_id=owner["business_id"])
    assert preview.status_code == 403, preview.text

    imported = raw_client.post(
        "/api/documents/import-products",
        json={
            "business_id": owner["business_id"],
            "filename": "stock.csv",
            "rows": [{"name": "Produit viewer"}],
        },
        headers=viewer["headers"],
    )
    assert imported.status_code == 403, imported.text

    db_session.expire_all()
    assert db_session.query(Product).count() == 0


def test_outsider_without_membership_gets_404(raw_client, db_session):
    owner = register_user(
        raw_client,
        email="rc1doc.out-owner@example.com",
        display_name="Owner",
        business_name="Boutique Doc Outsider",
    )
    outsider = register_user(raw_client, email="rc1doc.outsider@example.com")

    preview = _preview(raw_client, outsider, business_id=owner["business_id"])
    assert preview.status_code == 404, preview.text

    imported = raw_client.post(
        "/api/documents/import-products",
        json={
            "business_id": owner["business_id"],
            "filename": "stock.csv",
            "rows": [{"name": "Produit tiers"}],
        },
        headers=outsider["headers"],
    )
    assert imported.status_code == 404, imported.text

    db_session.expire_all()
    assert db_session.query(Product).count() == 0


# --- Import confirmé : créations, sauts, rejets, audit --------------------


def test_import_creates_skips_exact_and_rejects_per_row(raw_client, db_session):
    owner = register_user(
        raw_client,
        email="rc1doc.import@example.com",
        display_name="Owner",
        business_name="Boutique Doc Import",
    )
    category_resp = raw_client.post(
        "/api/categories",
        params={"business_id": owner["business_id"]},
        json={"name": "Épicerie"},
        headers=owner["headers"],
    )
    assert category_resp.status_code == 201, category_resp.text
    category_id = category_resp.json()["id"]

    existing = _product_via_api(
        raw_client, owner, name="Sucre en poudre", sale_price=1000
    )

    resp = raw_client.post(
        "/api/documents/import-products",
        json={
            "business_id": owner["business_id"],
            "filename": "stock.csv",
            "rows": [
                {
                    "name": "Riz parfumé",
                    "quantity": 5,  # ignorée : aucun stock ne naît de l'import
                    "unit": "kg",
                    "purchase_price": 1000,
                    "sale_price": 1800,
                    "category": "Épicerie",
                },
                {
                    "product_name": "Huile de tournesol",
                    "purchase_price": 2000,
                    "sale_price": 2600,
                    "category": "Catégorie inconnue",
                },
                {"name": "Sucre en poudre", "sale_price": 1100},
                {"name": "Prix invalide", "sale_price": -10},
            ],
        },
        headers=owner["headers"],
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["business_id"] == owner["business_id"]
    assert body["filename"] == "stock.csv"
    assert body["summary"] == {
        "total": 4,
        "created": 2,
        "skipped_exact_duplicate": 1,
        "probable_duplicate": 0,
        "rejected": 1,
    }

    results = body["results"]
    assert [r["row"] for r in results] == [1, 2, 3, 4]
    assert [r["status"] for r in results] == [
        "created",
        "created",
        "skipped_exact_duplicate",
        "rejected",
    ]
    assert results[0]["product_id"]
    assert results[0]["category_id"] == category_id
    assert results[0]["category_unresolved"] is False
    # Catégorie inconnue : produit créé sans catégorie, jamais auto-créée.
    assert results[1]["product_id"]
    assert results[1]["category_id"] is None
    assert results[1]["category_requested"] == "Catégorie inconnue"
    assert results[1]["category_unresolved"] is True
    # Doublon exact : sauté, jamais fusionné ni mis à jour.
    assert results[2]["product_id"] is None
    assert results[2]["existing_product_id"] == existing["id"]
    # Prix négatif : ligne rejetée, le lot continue.
    assert results[3]["product_id"] is None
    assert "sale_price" in results[3]["reason"]

    db_session.expire_all()
    products = (
        db_session.query(Product).order_by(Product.created_at.asc()).all()
    )
    assert len(products) == 3  # préexistant + 2 créés
    by_name = {p.name: p for p in products}
    riz = by_name["Riz parfumé"]
    assert riz.category_id == category_id
    assert riz.unit == "kg"
    assert riz.purchase_price == 1000
    assert riz.sale_price == 1800
    assert riz.track_stock is False
    assert riz.quantity == Decimal("0")  # quantité de la ligne ignorée
    assert by_name["Huile de tournesol"].category_id is None
    assert by_name["Sucre en poudre"].sale_price == 1000  # inchangé
    assert db_session.query(Category).count() == 1  # rien d'auto-créé
    assert db_session.query(StockMovement).count() == 0

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "document.import_products")
        .one()
    )
    assert audit.business_id == owner["business_id"]
    assert audit.actor_user_id == owner["user"]["id"]
    metadata = json.loads(audit.metadata_json)
    assert metadata["created"] == 2
    assert metadata["skipped_exact_duplicate"] == 1
    assert metadata["probable_duplicate"] == 0
    assert metadata["rejected"] == 1
    assert metadata["total_rows"] == 4


def test_import_probable_duplicates_are_flagged_not_created(raw_client, db_session):
    owner = register_user(
        raw_client,
        email="rc1doc.probable@example.com",
        display_name="Owner",
        business_name="Boutique Doc Probable",
    )
    _product_via_api(raw_client, owner, name="Riz parfumé", sale_price=1500)
    _product_via_api(raw_client, owner, name="Huile de tournesol", sale_price=2600)

    resp = raw_client.post(
        "/api/documents/import-products",
        json={
            "business_id": owner["business_id"],
            "filename": "stock.csv",
            "rows": [
                {"name": "Riz parfume"},  # même clé après pliage accents
                {"name": "Huile"},  # sous-chaîne d'un nom existant
            ],
        },
        headers=owner["headers"],
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["summary"]["created"] == 0
    assert body["summary"]["probable_duplicate"] == 2
    assert [r["status"] for r in body["results"]] == [
        "probable_duplicate",
        "probable_duplicate",
    ]
    assert all(r["product_id"] is None for r in body["results"])
    assert all(r["existing_product_id"] for r in body["results"])

    db_session.expire_all()
    assert db_session.query(Product).count() == 2
