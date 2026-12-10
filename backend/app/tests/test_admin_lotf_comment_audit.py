"""Lot F (delta repris) — audit de création de commentaire support.

Preuve SQLite jetable : un commentaire de ticket créé par SUPPORT et par
ADMIN produit un AuditLog `admin.support.comment_added` sans le corps du
commentaire dans les métadonnées ; un marchand ne peut pas commenter.
"""

import json

from sqlalchemy import select

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"
COMMENT_BODY = "Corps secret de commentaire Lot F à ne pas journaliser."


def _login(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed_support(db_session, raw_client, email="lotfca.support@example.com"):
    user = User(
        email=email, display_name="Support Lot F audit",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPPORT, is_active=True, is_verified=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user, _login(raw_client, email)


def _seed_role_via_api(raw_client, headers, email, role):
    resp = raw_client.post(
        "/api/admin/roles/admins",
        json={"email": email, "display_name": "Lot F audit", "password": PASSWORD, "role": role},
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return _login(raw_client, email)


def _seed_merchant(db_session, raw_client, email="lotfca.merchant@example.com"):
    merchant = User(
        email=email, display_name="Commerçant Lot F audit",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER, is_active=True, is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Commerce Lot F audit", city="Lomé", currency="XOF")
    db_session.add(business)
    db_session.commit()
    resp = raw_client.post(
        "/api/auth/login", json={"email": email, "password": "MotDePasseCommercant1"}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_ticket(raw_client, headers):
    created = raw_client.post(
        "/api/admin/support/tickets",
        json={"subject": "Ticket audit Lot F", "body": "Diagnostic interne Lot F.", "priority": "normal"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _comment_audits(db_session, ticket_id):
    return db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.support.comment_added",
            AuditLog.resource_type == "support_ticket",
            AuditLog.resource_id == ticket_id,
        )
    ).scalars().all()


def test_support_comment_is_audited_without_body(raw_client, db_session):
    _, support_headers = _seed_support(db_session, raw_client)
    ticket_id = _create_ticket(raw_client, support_headers)

    response = raw_client.post(
        f"/api/admin/support/tickets/{ticket_id}/comments",
        json={"body": COMMENT_BODY},
        headers=support_headers,
    )
    assert response.status_code == 201, response.text

    db_session.expire_all()
    audits = _comment_audits(db_session, ticket_id)
    assert len(audits) == 1
    assert audits[0].status == "success"
    metadata = json.loads(audits[0].metadata_json)
    assert metadata == {"ticket_id": ticket_id}
    assert COMMENT_BODY not in audits[0].metadata_json


def test_admin_comment_is_audited_and_merchant_cannot_comment(raw_client, db_session):
    super_admin = bootstrap_super_admin(
        db_session, email="lotfca.super@example.com", display_name="Super Admin Lot F audit",
        password=PASSWORD, confirmation=PASSWORD,
    )
    super_headers = _login(raw_client, super_admin.email)
    admin_headers = _seed_role_via_api(
        raw_client, super_headers, "lotfca.admin@example.com", "admin"
    )
    merchant_headers = _seed_merchant(db_session, raw_client)

    ticket_id = _create_ticket(raw_client, admin_headers)
    before = len(_comment_audits(db_session, ticket_id))

    denied = raw_client.post(
        f"/api/admin/support/tickets/{ticket_id}/comments",
        json={"body": "Tentative marchand Lot F."},
        headers=merchant_headers,
    )
    assert denied.status_code in (401, 403)

    response = raw_client.post(
        f"/api/admin/support/tickets/{ticket_id}/comments",
        json={"body": COMMENT_BODY},
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text

    db_session.expire_all()
    audits = _comment_audits(db_session, ticket_id)
    assert len(audits) == before + 1
    assert COMMENT_BODY not in audits[-1].metadata_json
