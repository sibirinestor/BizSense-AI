"""Lot C — Super Admin utilisateurs/organisations.

Couvre, sur base SQLite jetable et via les gardes existantes :
- recherche commerçants (filtrée, sans champs secrets) ;
- suspension/réactivation marchand avec motif obligatoire et audit ;
- révocation des sessions marchandes (motif, audit, jeton marchand invalidé) ;
- détail commerce Super Admin en lecture seule (aucune écriture financière) ;
- refus d’un marchand sur les endpoints admin et d’un admin sans
  `admin:user:write` sur les écritures Lot C.
"""

from sqlalchemy import select

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.tests.conftest import register_user
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _login(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed_super(db_session, email="lotc.super@example.com"):
    admin = bootstrap_super_admin(
        db_session, email=email, display_name="Super Admin Lot C",
        password=PASSWORD, confirmation=PASSWORD,
    )
    return admin


def _seed_merchant(db_session, email, name, display_name):
    merchant = User(
        email=email, display_name=display_name,
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER, is_active=True, is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name=name, city="Lomé", currency="XOF")
    db_session.add(business)
    db_session.commit()
    db_session.refresh(merchant)
    db_session.refresh(business)
    return merchant, business


def test_merchant_search_filters_and_no_secret_fields(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotc.super@example.com")
    _seed_merchant(db_session, "lotc.alpha@example.com", "Boutique Alpha", "Alpha Marchand")
    _seed_merchant(db_session, "lotc.beta@example.com", "Boutique Beta", "Beta Marchand")

    found = raw_client.get("/api/admin/merchants?search=Alpha", headers=headers)
    assert found.status_code == 200, found.text
    assert found.json()["pagination"]["total"] == 1
    item = found.json()["items"][0]
    assert item["email"] == "lotc.alpha@example.com"
    for forbidden in ("hashed_password", "mfa_secret", "mfa_pending_secret"):
        assert forbidden not in item
    assert "hashed_password" not in found.text

    none = raw_client.get("/api/admin/merchants?search=Zzzsansresultat", headers=headers)
    assert none.status_code == 200
    assert none.json()["pagination"]["total"] == 0


def test_suspend_requires_reason_and_is_audited(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotc.super@example.com")
    merchant, _business = _seed_merchant(
        db_session, "lotc.susp@example.com", "Boutique Susp", "Marchand Susp"
    )

    short = raw_client.patch(
        f"/api/admin/merchants/{merchant.id}/status",
        json={"status": "suspended", "reason": "ab"},
        headers=headers,
    )
    assert short.status_code == 422

    ok = raw_client.patch(
        f"/api/admin/merchants/{merchant.id}/status",
        json={"status": "suspended", "reason": "Suspension de sécurité Lot C"},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["is_active"] is False

    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.merchant.status_changed")
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].metadata_json and "Suspension de sécurité Lot C" in rows[0].metadata_json


def test_revoke_sessions_requires_reason_audited_and_invalidates_merchant_token(
    raw_client, db_session
):
    _seed_super(db_session)
    headers = _login(raw_client, "lotc.super@example.com")

    # Jeton marchand réel (register_user crée aussi son propre commerce).
    session = register_user(
        raw_client,
        email="lotc.session@example.com",
        display_name="Session Marchand",
        business_name="Boutique Session",
    )
    merchant_id = session["user"]["id"]

    before = raw_client.get("/api/business-team/members", headers=session["headers"])
    assert before.status_code == 200, before.text

    no_reason = raw_client.post(
        f"/api/admin/superadmin/merchants/{merchant_id}/revoke-sessions",
        json={"reason": "x"},
        headers=headers,
    )
    assert no_reason.status_code == 400

    ok = raw_client.post(
        f"/api/admin/superadmin/merchants/{merchant_id}/revoke-sessions",
        json={"reason": "Incident de sécurité avéré Lot C"},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["revoked"] is True

    # Le jeton marchand émis avant la révocation est désormais invalide.
    after = raw_client.get("/api/business-team/members", headers=session["headers"])
    assert after.status_code == 401

    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.merchant.sessions_revoked")
    ).scalars().all()
    assert len(rows) == 1

    # Le marchand ne peut pas utiliser l’endpoint d’administration lui-même.
    denied = raw_client.post(
        f"/api/admin/superadmin/merchants/{merchant_id}/revoke-sessions",
        json={"reason": "Incident de sécurité avéré Lot C"},
        headers=session["headers"],
    )
    assert denied.status_code in (401, 403)


def test_admin_without_user_write_cannot_mutate(raw_client, db_session):
    _seed_super(db_session)
    super_headers = _login(raw_client, "lotc.super@example.com")
    created = raw_client.post(
        "/api/admin/roles/admins",
        json={
            "email": "lotc.support@example.com",
            "display_name": "Support Lot C",
            "password": PASSWORD,
            "role": "support",
        },
        headers=super_headers,
    )
    assert created.status_code in (200, 201), created.text
    support_headers = _login(raw_client, "lotc.support@example.com")

    merchant, business = _seed_merchant(
        db_session, "lotc.target@example.com", "Boutique Cible", "Marchand Cible"
    )

    # Lecture commerce autorisée pour le support (admin:business:read).
    read = raw_client.get(f"/api/admin/businesses/{business.id}", headers=support_headers)
    assert read.status_code == 200, read.text

    # Écritures Lot C refusées sans admin:user:write.
    suspend = raw_client.patch(
        f"/api/admin/merchants/{merchant.id}/status",
        json={"status": "suspended", "reason": "Suspension de sécurité Lot C"},
        headers=support_headers,
    )
    assert suspend.status_code == 403

    revoke = raw_client.post(
        f"/api/admin/superadmin/merchants/{merchant.id}/revoke-sessions",
        json={"reason": "Incident de sécurité avéré Lot C"},
        headers=support_headers,
    )
    assert revoke.status_code == 403


def test_business_detail_read_only_and_masked(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotc.super@example.com")
    merchant, business = _seed_merchant(
        db_session, "lotc.detail@example.com", "Boutique Détail", "Marchand Détail"
    )

    detail = raw_client.get(
        f"/api/admin/superadmin/businesses/{business.id}", headers=headers
    )
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["general"]["id"] == business.id
    assert body["general"]["status"] == "active"
    assert body["users"][0]["id"] == merchant.id
    # Numéro absent en base de test : l’API renvoie `phone_masked=None`
    # (jamais un numéro en clair) ; le masquage lui-même est couvert par
    # test_admin_b3_pii.
    assert body["users"][0]["phone_masked"] is None
    assert "transactions" not in body  # aucune liste financière mutable exposée
    assert body["note"] and "ne peut être modifiée" in body["note"]

    missing = raw_client.get(
        "/api/admin/superadmin/businesses/commerce-introuvable-123", headers=headers
    )
    assert missing.status_code == 404
