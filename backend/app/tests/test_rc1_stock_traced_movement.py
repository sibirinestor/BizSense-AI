"""RC1 Phase 1 (§6) — endpoint de mouvement de stock tracé.

``POST /api/products/{product_id}/stock-movements`` : delta explicite
(``in``/``out``, convention existante, quantité toujours > 0) ou comptage
(``set_quantity_to`` converti en delta tracé sous verrou produit).

Preuve de schéma (models/stock.py) : ``reason``, ``reference_type``,
``reference_id`` et ``occurred_at`` existent sur ``StockMovement`` ; il n'y a
pas de colonne ``actor`` — l'acteur est tracé par la ligne ``AuditLog``
(constatée ici), comme dans ``stock_service.create_movement``.
"""

from __future__ import annotations

import uuid

from app.models.audit import AuditLog
from app.models.catalog import Product
from app.models.stock import StockMovement
from app.tests.conftest import register_user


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


def _setup(raw_client):
    owner = register_user(
        raw_client,
        email="rc1stock.owner@example.com",
        display_name="Owner",
        business_name="Boutique Stock RC1",
    )
    viewer = _invite_member(
        raw_client, owner, email="rc1stock.viewer@example.com", role="viewer"
    )
    outsider = register_user(
        raw_client,
        email="rc1stock.outsider@example.com",
        display_name="Outsider",
        business_name="Autre boutique",
    )
    return owner, viewer, outsider


def _tracked_product(raw_client, owner, *, initial_quantity=10):
    resp = raw_client.post(
        "/api/products",
        json={
            "name": "Riz ajustement RC1",
            "unit": "sac",
            "track_stock": True,
            "initial_quantity": initial_quantity,
        },
        headers=owner["headers"],
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert float(body["quantity"]) == initial_quantity
    return body


def _post_movement(raw_client, product_id, headers, payload):
    return raw_client.post(
        f"/api/products/{product_id}/stock-movements",
        json=payload,
        headers=headers,
    )


def _product_quantity(raw_client, owner, product_id):
    resp = raw_client.get(f"/api/products/{product_id}", headers=owner["headers"])
    assert resp.status_code == 200, resp.text
    return float(resp.json()["quantity"])


def _movements(db_session, product_id):
    db_session.expire_all()
    return (
        db_session.query(StockMovement)
        .filter(StockMovement.product_id == product_id)
        .order_by(StockMovement.created_at.asc())
        .all()
    )


def test_delta_out_loss_is_traced_with_reference_reason_actor_and_time(
    raw_client, db_session
):
    owner, _, _ = _setup(raw_client)
    product = _tracked_product(raw_client, owner, initial_quantity=10)

    resp = _post_movement(
        raw_client,
        product["id"],
        owner["headers"],
        {
            "movement_type": "out",
            "quantity": 3,
            "reason": "Casse - sachets percés",
            "reference_id": "comptage-2026-12-12",
            "occurred_at": "2026-12-12T08:30:00Z",
        },
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["movement_type"] == "out"
    assert float(body["quantity"]) == 3
    assert float(body["quantity_after"]) == 7
    assert body["reason"] == "Casse - sachets percés"
    assert body["reference_id"] == "comptage-2026-12-12"
    assert body["reference_type"] == "stock_adjustment"
    assert body["product_id"] == product["id"]
    assert body["business_id"] == owner["business_id"]
    assert body["actor_user_id"] == owner["user"]["id"]
    assert body["occurred_at"].startswith("2026-12-12T08:30:00")

    assert _product_quantity(raw_client, owner, product["id"]) == 7

    movements = _movements(db_session, product["id"])
    assert len(movements) == 2  # stock initial + cet ajustement
    traced = movements[-1]
    assert traced.id == body["id"]
    assert traced.movement_type == "out"
    assert float(traced.quantity) == 3
    assert traced.reason == "Casse - sachets percés"
    assert traced.reference_id == "comptage-2026-12-12"
    assert traced.reference_type == "stock_adjustment"
    db_session.refresh(traced)
    assert float(db_session.get(Product, product["id"]).quantity) == 7

    # Pas de colonne actor sur StockMovement : trace via AuditLog.
    audits = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.action == "stock.movement",
            AuditLog.resource_id == product["id"],
        )
        .all()
    )
    assert len(audits) == 1
    assert audits[0].actor_user_id == owner["user"]["id"]


def test_set_quantity_to_creates_signed_delta_movements(raw_client, db_session):
    owner, _, _ = _setup(raw_client)
    product = _tracked_product(raw_client, owner, initial_quantity=10)

    # Comptage à 4 : delta -6 -> mouvement "out" de 6.
    down = _post_movement(
        raw_client,
        product["id"],
        owner["headers"],
        {"set_quantity_to": 4, "reason": "Ajustement inventaire - comptage"},
    )
    assert down.status_code == 201, down.text
    body = down.json()
    assert body["movement_type"] == "out"
    assert float(body["quantity"]) == 6
    assert float(body["quantity_after"]) == 4
    # Référence non fournie : générée (uuid 36 caractères).
    assert body["reference_id"]
    assert len(body["reference_id"]) == 36
    uuid.UUID(body["reference_id"])

    # Comptage à 15 : delta +11 -> mouvement "in" de 11.
    up = _post_movement(
        raw_client,
        product["id"],
        owner["headers"],
        {
            "set_quantity_to": 15,
            "reason": "Réception fournisseur",
            "reference_id": "reception-2026-12-12",
        },
    )
    assert up.status_code == 201, up.text
    assert up.json()["movement_type"] == "in"
    assert float(up.json()["quantity"]) == 11
    assert float(up.json()["quantity_after"]) == 15
    assert up.json()["reference_id"] == "reception-2026-12-12"

    assert _product_quantity(raw_client, owner, product["id"]) == 15
    movements = _movements(db_session, product["id"])
    assert [m.movement_type for m in movements] == ["in", "out", "in"]
    assert [float(m.quantity) for m in movements] == [10, 6, 11]


def test_viewer_member_gets_403_and_nothing_is_written(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    product = _tracked_product(raw_client, owner, initial_quantity=10)

    resp = _post_movement(
        raw_client,
        product["id"],
        viewer["headers"],
        {"movement_type": "out", "quantity": 1, "reason": "Perte"},
    )

    assert resp.status_code == 403, resp.text
    assert _product_quantity(raw_client, owner, product["id"]) == 10
    assert len(_movements(db_session, product["id"])) == 1  # stock initial seul


def test_outsider_gets_404_and_nothing_is_written(raw_client, db_session):
    owner, _, outsider = _setup(raw_client)
    product = _tracked_product(raw_client, owner, initial_quantity=10)

    resp = _post_movement(
        raw_client,
        product["id"],
        outsider["headers"],
        {"movement_type": "out", "quantity": 1, "reason": "Perte"},
    )

    assert resp.status_code == 404, resp.text
    assert _product_quantity(raw_client, owner, product["id"]) == 10
    assert len(_movements(db_session, product["id"])) == 1


def test_unknown_product_is_404_not_500(raw_client, db_session):
    owner, _, _ = _setup(raw_client)

    resp = _post_movement(
        raw_client,
        "produit-inexistant",
        owner["headers"],
        {"movement_type": "in", "quantity": 1, "reason": "Réception"},
    )

    assert resp.status_code == 404, resp.text


def test_untracked_and_inactive_products_are_rejected_4xx(raw_client, db_session):
    owner, _, _ = _setup(raw_client)

    untracked = raw_client.post(
        "/api/products",
        json={"name": "Service sans stock", "unit": "pièce", "track_stock": False},
        headers=owner["headers"],
    )
    assert untracked.status_code == 201, untracked.text
    resp = _post_movement(
        raw_client,
        untracked.json()["id"],
        owner["headers"],
        {"movement_type": "in", "quantity": 1, "reason": "Réception"},
    )
    assert resp.status_code == 409, resp.text
    assert len(_movements(db_session, untracked.json()["id"])) == 0

    product = _tracked_product(raw_client, owner, initial_quantity=5)
    deactivated = raw_client.delete(
        f"/api/products/{product['id']}", headers=owner["headers"]
    )
    assert deactivated.status_code == 200, deactivated.text

    resp_inactive = _post_movement(
        raw_client,
        product["id"],
        owner["headers"],
        {"movement_type": "out", "quantity": 1, "reason": "Casse"},
    )
    assert resp_inactive.status_code == 409, resp_inactive.text
    assert len(_movements(db_session, product["id"])) == 1  # stock initial seul
    db_session.expire_all()
    assert float(db_session.get(Product, product["id"]).quantity) == 5


def test_invalid_payloads_are_422_and_write_nothing(raw_client, db_session):
    owner, _, _ = _setup(raw_client)
    product = _tracked_product(raw_client, owner, initial_quantity=10)

    bad_payloads = [
        {"movement_type": "out", "quantity": 0, "reason": "Perte"},  # zéro
        {"movement_type": "out", "quantity": -1, "reason": "Perte"},
        {"set_quantity_to": -1, "reason": "Comptage"},
        {"set_quantity_to": 10, "reason": "Comptage inchangé"},  # delta nul
        {"movement_type": "out", "quantity": 999, "reason": "Perte"},  # insuffisant
        {"movement_type": "out", "quantity": 1},  # motif manquant
        {"movement_type": "out", "quantity": 1, "reason": "   "},
        {  # les deux modes à la fois
            "movement_type": "in",
            "quantity": 1,
            "set_quantity_to": 12,
            "reason": "Ambigu",
        },
        {"reason": "Aucun mode"},  # ni delta ni cible
        {"movement_type": "in", "quantity": 1, "reason": "X", "inconnu": 1},
    ]
    for payload in bad_payloads:
        resp = _post_movement(raw_client, product["id"], owner["headers"], payload)
        assert resp.status_code == 422, (payload, resp.text)

    assert _product_quantity(raw_client, owner, product["id"]) == 10
    assert len(_movements(db_session, product["id"])) == 1


def test_bare_quantity_patch_still_refused_422(raw_client, db_session):
    """Non-régression : aucun chemin PATCH nu de quantité n'est ajouté."""
    owner, _, _ = _setup(raw_client)
    product = _tracked_product(raw_client, owner, initial_quantity=10)

    resp = raw_client.patch(
        f"/api/products/{product['id']}",
        json={"quantity": 3},
        headers=owner["headers"],
    )

    assert resp.status_code == 422, resp.text
    assert "mouvement tracé" in resp.text
    assert _product_quantity(raw_client, owner, product["id"]) == 10
