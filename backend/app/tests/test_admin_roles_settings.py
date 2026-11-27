import pytest

from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _super_headers(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="roles.admin@example.com",
        display_name="Super Admin",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    response = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    )
    return admin, {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_admin(raw_client, headers, email, role="admin"):
    return raw_client.post(
        "/api/admin/roles/admins",
        json={
            "email": email,
            "display_name": email.split("@")[0],
            "password": PASSWORD,
            "role": role,
        },
        headers=headers,
    )


def _headers_for(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_roles_list_permissions(raw_client, db_session):
    _, headers = _super_headers(raw_client, db_session)
    response = raw_client.get("/api/admin/roles", headers=headers)
    assert response.status_code == 200
    roles = {item["role"]: set(item["permissions"]) for item in response.json()["roles"]}
    assert roles.keys() == {"super_admin", "admin", "support"}
    assert "admin:role:manage" in roles["super_admin"]
    assert "admin:role:manage" not in roles["admin"]
    assert "admin:conversation:read" not in roles["support"]


def test_admin_cannot_manage_roles(raw_client, db_session):
    _, headers = _super_headers(raw_client, db_session)
    created = _create_admin(raw_client, headers, "roles.simple@example.com", role="admin")
    assert created.status_code == 201
    response = raw_client.get("/api/admin/roles", headers=_headers_for(raw_client, "roles.simple@example.com"))
    assert response.status_code == 403


def test_create_admin_and_role_change_revokes_token(raw_client, db_session):
    _, headers = _super_headers(raw_client, db_session)
    created = _create_admin(raw_client, headers, "roles.change@example.com", role="support")
    assert created.status_code == 201
    user_id = created.json()["id"]
    support_headers = _headers_for(raw_client, "roles.change@example.com")

    updated = raw_client.patch(
        f"/api/admin/roles/admins/{user_id}",
        json={"role": "admin"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "admin"
    assert updated.json()["admin_token_version"] == 1

    denied = raw_client.get("/api/admin/auth/me", headers=support_headers)
    assert denied.status_code == 401


def test_last_super_admin_cannot_be_disabled(raw_client, db_session):
    admin, headers = _super_headers(raw_client, db_session)
    response = raw_client.patch(
        f"/api/admin/roles/admins/{admin.id}",
        json={"is_active": False},
        headers=headers,
    )
    assert response.status_code == 409

    revoked = raw_client.post(
        f"/api/admin/roles/admins/{admin.id}/revoke-sessions",
        headers=headers,
    )
    assert revoked.status_code == 200
    assert revoked.json()["admin_token_version"] == 1


def test_permission_override_whitelist(raw_client, db_session):
    _, headers = _super_headers(raw_client, db_session)
    # B5 : la lecture du contenu des conversations n'est plus délégable.
    blocked_conversation = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "admin", "permission": "admin:conversation:read", "enabled": True},
        headers=headers,
    )
    assert blocked_conversation.status_code == 400

    roles = raw_client.get("/api/admin/roles", headers=headers).json()
    admin_permissions = next(item for item in roles["roles"] if item["role"] == "admin")
    assert "admin:conversation:read" not in admin_permissions["permissions"]

    blocked = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "admin", "permission": "finance:read", "enabled": True},
        headers=headers,
    )
    assert blocked.status_code == 400

    super_blocked = raw_client.put(
        "/api/admin/roles/permissions",
        json={"role": "super_admin", "permission": "admin:audit:read", "enabled": False},
        headers=headers,
    )
    assert super_blocked.status_code == 400


def test_platform_settings_whitelist_and_types(raw_client, db_session):
    _, headers = _super_headers(raw_client, db_session)
    initial = raw_client.get("/api/admin/settings", headers=headers)
    assert initial.status_code == 200
    assert "platform.name" in initial.json()["settings"]

    updated = raw_client.patch(
        "/api/admin/settings",
        json={"key": "platform.name", "value": "BizSense AI Pro"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert raw_client.get("/api/admin/settings", headers=headers).json()["settings"]["platform.name"] == "BizSense AI Pro"

    secret = raw_client.patch(
        "/api/admin/settings",
        json={"key": "AUTH_SECRET_KEY", "value": "secret"},
        headers=headers,
    )
    assert secret.status_code == 400

    wrong_type = raw_client.patch(
        "/api/admin/settings",
        json={"key": "maintenance.enabled", "value": "yes"},
        headers=headers,
    )
    assert wrong_type.status_code == 422
