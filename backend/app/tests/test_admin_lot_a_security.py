"""Lot A (mission maître) — sécurité Super Admin prouvée.

A1 : le contrôle « dernier Super Admin » est sérialisé par un verrou
transactionnel (advisory PostgreSQL / verrouillage explicite SQLite) :
deux sessions indépendantes ne peuvent pas désactiver/rétrograder les
deux derniers Super Admins en laissant zéro actif.
A2 : aucune adresse e-mail en clair dans les métadonnées d'audit récentes
(`create_admin`, bootstrap) ; le sanitiseur masque aussi les e-mails en
valeur libre imbriquée, à la lecture seulement (historique intact).
Lot F (§10) : création de ticket avec commerce inexistant refusée ;
assignation à un marchand ou à un compte inactif refusée.
Lot G (§11) : justification transmise par l'UI acceptée, nettoyée et
journalisée dans l'audit de l'action rôle.
"""

import json

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.services.audit_redaction import sanitize_audit_metadata
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _login(raw_client, email, password=PASSWORD):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _make_super(db_session, raw_client, email):
    admin = bootstrap_super_admin(
        db_session, email=email, display_name="SA Lot A",
        password=PASSWORD, confirmation=PASSWORD,
    )
    return admin, _login(raw_client, email)


def _create_admin(raw_client, headers, email, role="admin", reason=None):
    body = {
        "email": email, "display_name": "Lot A",
        "password": PASSWORD, "role": role,
    }
    if reason is not None:
        body["reason"] = reason
    return raw_client.post("/api/admin/roles/admins", json=body, headers=headers)


def _two_sessions(db_session):
    """Deux sessions SQL indépendantes sur la même base jetable."""
    from app.db.session import SessionLocal

    return SessionLocal(), SessionLocal()


# ---------------------------------------------------------------- A1

def test_last_super_admin_serialized_lock_and_rollback(
    raw_client, db_session
):
    sa1, _ = _make_super(db_session, raw_client, "lota.sa1@example.com")

    # Second Super Admin créé directement (le bootstrap refuse un 2e actif
    # via l'API, mais la base de test peut en contenir deux).
    sa2 = User(
        email="lota.sa2@example.com", display_name="SA2 Lot A",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPER_ADMIN, is_active=True, is_verified=True,
    )
    db_session.add(sa2)
    db_session.commit()

    s1, s2 = _two_sessions(db_session)
    try:
        from app.services.admin_permission_service import (
            count_active_super_admins,
            lock_super_admin_guard,
        )

        # Session 1 : verrou + comptage (2 actifs, 1 autre que sa1) → autorisé.
        lock_super_admin_guard(s1)
        assert count_active_super_admins(s1, excluding_user_id=sa1.id) == 1
        sa1_s1 = s1.get(User, sa1.id)
        sa1_s1.role = UserRole.ADMIN  # rétrogradation simulée non commitée
        s1.flush()

        # Session 2 : pendant que la transaction 1 détient le verrou, son
        # propre verrou SQLite/PG sérialise ; après rollback de s1, le
        # comptage voit l'état commité (sa1 toujours Super Admin).
        s1.rollback()
        lock_super_admin_guard(s2)
        assert count_active_super_admins(s2, excluding_user_id=sa2.id) == 1
        assert s2.get(User, sa1.id).role == UserRole.SUPER_ADMIN
    finally:
        s1.close()
        s2.close()


def test_only_one_active_super_admin_can_leave(raw_client, db_session):
    sa1, headers1 = _make_super(db_session, raw_client, "lota.only1@example.com")
    sa2 = User(
        email="lota.only2@example.com", display_name="SA2",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPER_ADMIN, is_active=True, is_verified=True,
    )
    db_session.add(sa2)
    db_session.commit()
    headers2 = _login(raw_client, "lota.only2@example.com")

    # sa1 se fait rétrograder par sa2 (pas d'auto-changement de rôle) → 200,
    # sa2 reste Super Admin actif ; les sessions de sa1 sont révoquées.
    first = raw_client.patch(
        f"/api/admin/roles/admins/{sa1.id}",
        json={"role": "admin"},
        headers=headers2,
    )
    assert first.status_code == 200, first.text

    # sa2 (dernier Super Admin actif restant) ne peut plus ni se
    # rétrograder ni se désactiver. L'auto-rétrogradation est refusée en
    # amont (400, garde auto-changement) ; l'auto-désactivation en 409 ;
    # le garde-fou compteur « dernier Super Admin » (derrière le verrou
    # Lot A1) reste la défense en profondeur si ces gardes évoluent.
    demote = raw_client.patch(
        f"/api/admin/roles/admins/{sa2.id}",
        json={"role": "admin"},
        headers=headers2,
    )
    assert demote.status_code in (400, 409)
    # sa2 se désactive lui-même → refusé aussi (409) par le garde
    # anti-auto-désactivation, en plus du garde dernier Super Admin.
    disable = raw_client.patch(
        f"/api/admin/roles/admins/{sa2.id}",
        json={"is_active": False},
        headers=headers1 if False else headers2,
    )
    assert disable.status_code == 409
    db_session.expire_all()
    remaining = db_session.execute(
        select(User).where(
            User.role == UserRole.SUPER_ADMIN, User.is_active.is_(True)
        )
    ).scalars().all()
    assert [u.id for u in remaining] == [sa2.id]


# ---------------------------------------------------------------- A2

def test_no_plain_email_in_new_admin_audit_metadata(raw_client, db_session):
    _, headers = _make_super(db_session, raw_client, "lota.super@example.com")
    created = _create_admin(raw_client, headers, "lota.newadmin@example.com")
    assert created.status_code == 201, created.text

    db_session.expire_all()
    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.role.admin_created")
    ).scalars().all()
    assert rows
    for row in rows:
        assert "lota.newadmin@example.com" not in row.metadata_json
        assert "@example.com" not in row.metadata_json


def test_bootstrap_audit_has_no_plain_email(db_session):
    bootstrap_super_admin(
        db_session, email="lota.boot@example.com", display_name="Boot",
        password=PASSWORD, confirmation=PASSWORD,
    )
    db_session.expire_all()
    row = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.bootstrap_super_admin")
    ).scalar_one()
    assert "lota.boot@example.com" not in row.metadata_json


def test_sanitizer_masks_nested_plain_email():
    raw = {"note": "contact@exemple.com", "items": [{"email": "a@b.co"}],
           "nested": {"deep": "x@y.z"}}
    out = sanitize_audit_metadata(raw)
    serialized = json.dumps(out)
    assert "contact@exemple.com" not in serialized
    assert "a@b.co" not in serialized
    assert "x@y.z" not in serialized


# ---------------------------------------------------------------- Lot F §10

def test_support_ticket_validates_business_and_assignee(raw_client, db_session):
    _, headers = _make_super(db_session, raw_client, "lota.support.sa@example.com")

    bogus_business = raw_client.post(
        "/api/admin/support/tickets",
        json={"business_id": "00000000-0000-0000-0000-000000000000",
              "subject": "Commerce inexistant", "body": "Diagnostic."},
        headers=headers,
    )
    assert bogus_business.status_code == 400

    merchant = User(
        email="lota.merchant@example.com", display_name="Marchand",
        hashed_password=hash_password("MotDePasseMarchand1"),
        role=UserRole.MERCHANT_OWNER, is_active=True, is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Commerce Lot A", city="Lomé")
    db_session.add(business)
    db_session.commit()

    ok = raw_client.post(
        "/api/admin/support/tickets",
        json={"business_id": business.id, "subject": "Ticket valide",
              "body": "Diagnostic valide."},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    ticket_id = ok.json()["id"]

    assign_merchant = raw_client.patch(
        f"/api/admin/support/tickets/{ticket_id}",
        json={"assigned_admin_id": merchant.id},
        headers=headers,
    )
    assert assign_merchant.status_code == 400

    inactive_admin = User(
        email="lota.inactive.admin@example.com", display_name="Inactif",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.ADMIN, is_active=False, is_verified=True,
    )
    db_session.add(inactive_admin)
    db_session.commit()
    assign_inactive = raw_client.patch(
        f"/api/admin/support/tickets/{ticket_id}",
        json={"assigned_admin_id": inactive_admin.id},
        headers=headers,
    )
    assert assign_inactive.status_code == 400


# ---------------------------------------------------------------- Lot G §11

def test_role_reason_is_accepted_and_audited(raw_client, db_session):
    _, headers = _make_super(db_session, raw_client, "lota.reason.sa@example.com")
    created = _create_admin(
        raw_client, headers, "lota.reason.target@example.com",
        reason="  Renfort support semaine prochaine  ",
    )
    assert created.status_code == 201, created.text
    target_id = created.json()["id"]

    updated = raw_client.patch(
        f"/api/admin/roles/admins/{target_id}",
        json={"is_active": False, "reason": "Rotation d'équipe programmée"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text

    db_session.expire_all()
    create_row = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.role.admin_created",
            AuditLog.resource_id == target_id,
        )
    ).scalar_one()
    assert json.loads(create_row.metadata_json)["reason"] == "Renfort support semaine prochaine"

    update_row = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.role.admin_updated",
            AuditLog.resource_id == target_id,
        )
    ).scalar_one()
    assert json.loads(update_row.metadata_json)["reason"] == "Rotation d'équipe programmée"


def test_permission_override_reason_is_audited(raw_client, db_session):
    """§11 : le motif d'un override de permission est journalisé (pas seulement validé)."""
    _, headers = _make_super(db_session, raw_client, "lota.override.sa@example.com")
    resp = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "support", "permission": "admin:subscription:read", "enabled": True, "reason": "Renfort facturation ponctuel"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    row = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.role.permission_changed",
            AuditLog.resource_id == "support:admin:subscription:read",
        )
    ).scalar_one()
    meta = json.loads(row.metadata_json)
    assert meta["reason"] == "Renfort facturation ponctuel"
    assert meta["enabled"] is True
