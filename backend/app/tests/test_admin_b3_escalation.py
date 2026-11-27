"""Régression P1-1 : aucune élévation ADMIN -> SUPER_ADMIN via l’API."""

from sqlalchemy import select

from app.models.admin import RolePermissionOverride
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import User
from scripts.create_super_admin import BootstrapError, bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _super_admin(db_session, email="b3.super@example.com"):
    return bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Super B3",
        password=PASSWORD,
        confirmation=PASSWORD,
    )


def _login(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_admin(raw_client, headers, email, role="admin"):
    return raw_client.post(
        "/api/admin/roles/admins",
        json={"email": email, "display_name": "Admin B3", "password": PASSWORD, "role": role},
        headers=headers,
    )


def test_role_manage_cannot_be_delegated(raw_client, db_session):
    admin = _super_admin(db_session)
    headers = _login(raw_client, admin.email)
    response = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "admin", "permission": "admin:role:manage", "enabled": True},
        headers=headers,
    )
    assert response.status_code == 400
    assert "cannot be delegated" in response.json()["detail"]
    rows = db_session.execute(select(RolePermissionOverride)).scalars().all()
    assert rows == []
    denied = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.role.permission_delegation_denied")
    ).scalars().all()
    assert len(denied) == 1


def test_settings_write_cannot_be_delegated(raw_client, db_session):
    admin = _super_admin(db_session)
    headers = _login(raw_client, admin.email)
    response = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "support", "permission": "admin:settings:write", "enabled": True},
        headers=headers,
    )
    assert response.status_code == 400
    assert db_session.execute(select(RolePermissionOverride)).scalars().all() == []


def test_pii_permission_cannot_be_delegated(raw_client, db_session):
    admin = _super_admin(db_session)
    headers = _login(raw_client, admin.email)
    response = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "admin", "permission": "admin:pii:phone:read", "enabled": True},
        headers=headers,
    )
    assert response.status_code == 400
    assert db_session.execute(select(RolePermissionOverride)).scalars().all() == []


def test_admin_cannot_promote_itself(raw_client, db_session):
    super_admin = _super_admin(db_session)
    super_headers = _login(raw_client, super_admin.email)
    created = _create_admin(raw_client, super_headers, "b3.self@example.com", role="admin")
    assert created.status_code == 201
    admin_id = created.json()["id"]
    admin_headers = _login(raw_client, "b3.self@example.com")

    response = raw_client.patch(
        f"/api/admin/roles/admins/{admin_id}",
        json={"role": "super_admin"},
        headers=admin_headers,
    )
    assert response.status_code == 403  # refusé par le guard de permission
    db_session.expire_all()
    assert db_session.get(User, admin_id).role == UserRole.ADMIN

    # Un SUPER_ADMIN ne peut pas non plus modifier son propre rôle.
    self_change = raw_client.patch(
        f"/api/admin/roles/admins/{super_admin.id}",
        json={"role": "admin"},
        headers=super_headers,
    )
    assert self_change.status_code == 400
    db_session.expire_all()
    assert db_session.get(User, super_admin.id).role == UserRole.SUPER_ADMIN


def test_create_super_admin_via_api_is_always_refused(raw_client, db_session):
    super_admin = _super_admin(db_session)
    headers = _login(raw_client, super_admin.email)

    admin_attempt = _create_admin(raw_client, headers, "b3.created-super@example.com", role="super_admin")
    assert admin_attempt.status_code == 400
    assert db_session.execute(
        select(User).where(User.email == "b3.created-super@example.com")
    ).scalar_one_or_none() is None

    denied = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.role.super_admin_creation_denied")
    ).scalars().all()
    assert len(denied) == 1


def test_admin_cannot_create_super_admin_or_change_settings(raw_client, db_session):
    super_admin = _super_admin(db_session)
    super_headers = _login(raw_client, super_admin.email)
    created = _create_admin(raw_client, super_headers, "b3.limited@example.com", role="admin")
    assert created.status_code == 201
    admin_headers = _login(raw_client, "b3.limited@example.com")

    create = _create_admin(raw_client, admin_headers, "b3.via-admin@example.com", role="super_admin")
    assert create.status_code == 403

    settings = raw_client.patch(
        "/api/admin/settings",
        json={"key": "platform.name", "value": "Escalade"},
        headers=admin_headers,
    )
    assert settings.status_code == 403

    override = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "admin", "permission": "admin:settings:write", "enabled": True},
        headers=admin_headers,
    )
    assert override.status_code == 403


def test_support_cannot_change_own_role(raw_client, db_session):
    super_admin = _super_admin(db_session)
    headers = _login(raw_client, super_admin.email)
    created = _create_admin(raw_client, headers, "b3.support@example.com", role="support")
    assert created.status_code == 201
    support_headers = _login(raw_client, "b3.support@example.com")

    response = raw_client.patch(
        f"/api/admin/roles/admins/{created.json()['id']}",
        json={"role": "admin"},
        headers=support_headers,
    )
    assert response.status_code == 403
    db_session.expire_all()
    assert db_session.get(User, created.json()["id"]).role == UserRole.SUPPORT


def test_unknown_permission_is_refused(raw_client, db_session):
    admin = _super_admin(db_session)
    headers = _login(raw_client, admin.email)
    response = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "admin", "permission": "finance:write", "enabled": True},
        headers=headers,
    )
    assert response.status_code == 400
    assert db_session.execute(select(RolePermissionOverride)).scalars().all() == []


def test_bootstrap_cli_still_enforces_rules(db_session):
    admin = _super_admin(db_session)
    assert admin.role == UserRole.SUPER_ADMIN
    assert admin.is_active is True
    assert admin.is_verified is True
    try:
        bootstrap_super_admin(
            db_session,
            email="b3.second@example.com",
            display_name="Second",
            password=PASSWORD,
            confirmation=PASSWORD,
        )
        assert False, "second bootstrap should be refused"
    except BootstrapError:
        pass
