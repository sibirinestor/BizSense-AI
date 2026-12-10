"""Lot F — alignement support, source annonces (étiquetage), exports.

Preuves sur SQLite jetable :
- matrice tickets : SUPER_ADMIN et ADMIN conservent leurs écritures ;
  SUPPORT (admin:support:manage, sans admin:user:write) peut enfin créer,
  commenter et mettre à jour ; marchand/anon refusés partout ;
- annonces : étiquette `source` additive (`sql` vs `legacy_json`), aucune
  bascule ni suppression (décision humaine Lot G), gardes inchangées ;
- exports : les deux routes CSV exigent admin:report:read, contenu sans PII,
  SUPPORT refusé des deux côtés.
"""

from sqlalchemy import select

from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _login(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed_super(db_session, raw_client, email="lotf.super@example.com"):
    admin = bootstrap_super_admin(
        db_session, email=email, display_name="Super Admin Lot F",
        password=PASSWORD, confirmation=PASSWORD,
    )
    return admin, _login(raw_client, admin.email)


def _seed_role_via_api(raw_client, headers, email, role):
    resp = raw_client.post(
        "/api/admin/roles/admins",
        json={"email": email, "display_name": "Lot F", "password": PASSWORD, "role": role},
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return _login(raw_client, email)


def _seed_support(db_session, raw_client, email="lotf.support@example.com"):
    user = User(
        email=email, display_name="Support Lot F",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPPORT, is_active=True, is_verified=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user, _login(raw_client, email)


def _seed_merchant(db_session, raw_client, email="lotf.merchant@example.com"):
    merchant = User(
        email=email, display_name="Commerçant Lot F",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER, is_active=True, is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Commerce Lot F", city="Lomé", currency="XOF")
    db_session.add(business)
    db_session.commit()
    resp = raw_client.post(
        "/api/auth/login", json={"email": email, "password": "MotDePasseCommercant1"}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _ticket_cycle(raw_client, headers, subject):
    created = raw_client.post(
        "/api/admin/support/tickets",
        json={"subject": subject, "body": "Diagnostic interne Lot F.", "priority": "normal"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    ticket_id = created.json()["id"]
    comment = raw_client.post(
        f"/api/admin/support/tickets/{ticket_id}/comments",
        json={"body": "Commentaire interne Lot F."},
        headers=headers,
    )
    assert comment.status_code == 201, comment.text
    updated = raw_client.patch(
        f"/api/admin/support/tickets/{ticket_id}",
        json={"status": "in_progress"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "in_progress"
    listing = raw_client.get("/api/admin/support/tickets", headers=headers)
    assert listing.status_code == 200
    return ticket_id


def test_support_and_admin_can_manage_tickets_merchant_cannot(raw_client, db_session):
    _, super_headers = _seed_super(db_session, raw_client)
    _, support_headers = _seed_support(db_session, raw_client)
    admin_headers = _seed_role_via_api(
        raw_client, super_headers, "lotf.admin@example.com", "admin"
    )
    merchant_headers = _seed_merchant(db_session, raw_client)

    # SUPPORT : lecture + écritures via admin:support:manage (avant Lot F : 403).
    _ticket_cycle(raw_client, support_headers, "Ticket support Lot F")
    # ADMIN : conservation de ses écritures actuelles via admin:user:write.
    _ticket_cycle(raw_client, admin_headers, "Ticket admin Lot F")
    # SUPER_ADMIN : inchangé.
    _ticket_cycle(raw_client, super_headers, "Ticket super Lot F")

    # Marchand : aucune lecture/écriture admin support.
    assert raw_client.get("/api/admin/support/tickets", headers=merchant_headers).status_code in (401, 403)
    assert raw_client.post(
        "/api/admin/support/tickets",
        json={"subject": "Interdit", "body": "Corps interdit Lot F."},
        headers=merchant_headers,
    ).status_code in (401, 403)
    # Anonyme.
    assert raw_client.get("/api/admin/support/tickets").status_code in (401, 403)


def test_announcements_source_labels_and_guards_unchanged(raw_client, db_session):
    _, super_headers = _seed_super(db_session, raw_client)
    _, support_headers = _seed_support(db_session, raw_client)
    merchant_headers = _seed_merchant(db_session, raw_client)

    sql_listing = raw_client.get("/api/admin/superadmin/announcements", headers=super_headers)
    assert sql_listing.status_code == 200, sql_listing.text
    assert sql_listing.json()["source"] == "sql"
    assert "Aucun envoi externe" in sql_listing.json()["note"]

    legacy = raw_client.get("/api/admin/content/announcements", headers=super_headers)
    assert legacy.status_code == 200, legacy.text
    assert legacy.json()["source"] == "legacy_json"
    assert "legacy" in legacy.json()["note"].lower()

    # Gardes inchangées : SUPPORT n'a ni subscription:read ni settings:read ;
    # écriture SQL toujours réservée à admin:content:write (SUPER_ADMIN ici).
    assert raw_client.get("/api/admin/superadmin/announcements", headers=support_headers).status_code == 403
    assert raw_client.get("/api/admin/content/announcements", headers=support_headers).status_code == 403
    assert raw_client.get("/api/admin/superadmin/announcements", headers=merchant_headers).status_code in (401, 403)
    assert raw_client.get("/api/admin/content/announcements", headers=merchant_headers).status_code in (401, 403)


def test_exports_require_report_read_and_carry_no_pii(raw_client, db_session):
    _, super_headers = _seed_super(db_session, raw_client)
    _, support_headers = _seed_support(db_session, raw_client)
    admin_headers = _seed_role_via_api(
        raw_client, super_headers, "lotf.export.admin@example.com", "admin"
    )

    for path in ("/api/admin/superadmin/exports/report.csv", "/api/admin/exports/report.csv"):
        ok = raw_client.get(path, headers=super_headers)
        assert ok.status_code == 200, (path, ok.text)
        assert ok.content.startswith(b"\xef\xbb\xbf")  # BOM UTF-8
        assert "hashed_password" not in ok.text
        assert "@example.com" not in ok.text  # aucun e-mail/PII dans les agrégats
        assert raw_client.get(path, headers=admin_headers).status_code == 200, path
        # SUPPORT : refusé des deux côtés (avant Lot F : 200 via dashboard:read
        # sur la route plateforme).
        assert raw_client.get(path, headers=support_headers).status_code == 403, path
