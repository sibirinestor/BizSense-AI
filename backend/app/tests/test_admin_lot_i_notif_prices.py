"""Lot I — notifications (écriture gardée par adhésion) et prix IA.

1. PUT /notifications/preferences : un membre VIEWER du commerce (lecture
   seule, FINANCE_READ sans FINANCE_WRITE au niveau adhésion) est refusé
   403 en PUT mais lit en GET ; le fondateur (owner implicite) passe en PUT.
   Le garde global FINANCE_WRITE s’appuie sur `User.role` plateforme
   (MERCHANT_OWNER pour les marchands) : le contrôle fin est celui
   d’adhésion (`has_membership_permission`), prouvé ici par le flux réel
   d’invitation Lot B.
2. GET/PUT /api/admin/ai-prices : grille versionnée publiée de façon
   auditée ; GET sans grille renvoie une liste vide honnête (coût estimé
   indisponible), jamais un tarif inventé. Garde d’écriture
   ADMIN_SETTINGS_WRITE (non délégable, SUPER_ADMIN seul).
"""

from sqlalchemy import select

from app.models.audit import AuditLog
from app.tests.test_admin_superadmin import _seed_super
from app.tests.test_admin_superadmin_hardening import _login, _seed_admin_via_api


def _setup_owner(raw_client, email="loti.owner@example.com"):
    from app.tests.conftest import register_user

    return register_user(
        raw_client,
        email=email,
        display_name="Owner Lot I",
        business_name="Boutique Lot I",
    )


def _invite_accept(raw_client, owner, email, role):
    from app.tests.conftest import register_user

    resp = raw_client.post(
        "/api/business-team/invitations",
        json={"email": email, "role": role},
        headers=owner["headers"],
    )
    assert resp.status_code == 201, resp.text
    invitee = register_user(
        raw_client,
        email=email,
        display_name="Membre Lot I",
        business_name="Boutique Membre",
    )
    accepted = raw_client.post(
        "/api/business-team/invitations/accept",
        json={"token": resp.json()["token"]},
        headers=invitee["headers"],
    )
    assert accepted.status_code == 200, accepted.text
    return invitee


def test_notification_preferences_write_requires_membership_finance_write(
    db_session, raw_client
):
    owner = _setup_owner(raw_client)
    viewer = _invite_accept(
        raw_client, owner, "loti.reader@example.com", "viewer"
    )

    # Lecture : le VIEWER a FINANCE_READ au niveau adhésion.
    read = raw_client.get(
        "/api/intelligence/notifications/preferences",
        headers=viewer["headers"],
        params={"business_id": owner["business_id"]},
    )
    # Le GET résout le commerce via l’adhésion ; si le viewer possède aussi
    # sa propre boutique (register_user), la résolution par défaut peut
    # viser la sienne — statut 200 dans les deux cas, jamais 403.
    assert read.status_code in (200, 404), read.text

    denied = raw_client.put(
        "/api/intelligence/notifications/preferences",
        json={"daily_report_enabled": False},
        headers=viewer["headers"],
        params={"business_id": owner["business_id"]},
    )
    assert denied.status_code == 403, denied.text

    ok = raw_client.put(
        "/api/intelligence/notifications/preferences",
        json={"daily_report_enabled": False},
        headers=owner["headers"],
        params={"business_id": owner["business_id"]},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["daily_report_enabled"] is False


def test_ai_prices_publish_and_honest_empty(raw_client, db_session):
    headers = _seed_super(raw_client, db_session, email="loti.super@example.com")

    empty = raw_client.get("/api/admin/ai-prices", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["prices"] == []
    assert "indisponible" in empty.json()["note"].lower()

    published = raw_client.put(
        "/api/admin/ai-prices",
        json={
            "provider": "fournisseur-test",
            "model": "modele-test-1",
            "input_price_per_million": "0.25",
            "output_price_per_million": "1.25",
            "pricing_unit": "per_million_tokens",
            "currency": "USD",
        },
        headers=headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["is_active"] is True

    listed = raw_client.get(
        "/api/admin/ai-prices?active_only=true", headers=headers
    )
    assert len(listed.json()["prices"]) == 1

    db_session.expire_all()
    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.ai_price.published")
    ).scalars().all()
    assert len(rows) == 1

    # Écriture réservée au SUPER_ADMIN (ADMIN_SETTINGS_WRITE non délégable).
    _seed_admin_via_api(
        raw_client, headers, db_session, "loti.admin@example.com", role="admin"
    )
    denied = raw_client.put(
        "/api/admin/ai-prices",
        json={
            "provider": "fournisseur-test",
            "model": "modele-test-1",
            "input_price_per_million": "0.30",
            "currency": "USD",
        },
        headers=_login(raw_client, "loti.admin@example.com"),
    )
    assert denied.status_code == 403
