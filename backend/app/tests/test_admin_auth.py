import pytest

from app.api.routes.admin_auth import admin_login_limiter
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.merchant import User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _make_admin(db_session, email="admin@example.com", role=UserRole.SUPER_ADMIN):
    if role == UserRole.SUPER_ADMIN:
        return bootstrap_super_admin(
            db_session,
            email=email,
            display_name="Admin",
            password=PASSWORD,
            confirmation=PASSWORD,
        )
    user = User(
        email=email,
        display_name="Admin",
        hashed_password=hash_password(PASSWORD),
        role=role,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    db_session.add(user)
    db_session.flush()
    db_session.commit()
    return user


def _login(raw_client, email="admin@example.com", password=PASSWORD):
    return raw_client.post(
        "/api/admin/auth/login",
        json={"email": email, "password": password},
    )


def test_admin_login_returns_admin_access_token(raw_client, db_session):
    _make_admin(db_session)
    response = _login(raw_client)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "admin_access"
    assert body["role"] == UserRole.SUPER_ADMIN.value
    assert body["access_token"]

    me = raw_client.get(
        "/api/admin/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["role"] == UserRole.SUPER_ADMIN.value
    assert "admin:role:manage" in me.json()["permissions"]


def test_merchant_token_is_rejected_on_admin_route(client, auth_headers):
    response = client.get("/api/admin/auth/me", headers=auth_headers)
    assert response.status_code in (401, 403)


def test_admin_token_is_rejected_on_merchant_route(raw_client, db_session):
    _make_admin(db_session)
    token = _login(raw_client).json()["access_token"]
    response = raw_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code in (401, 403)


def test_merchant_account_cannot_login_to_admin(raw_client, db_session):
    merchant = User(
        email="merchant-on-admin@example.com",
        display_name="Commerçant",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    db_session.commit()
    response = _login(raw_client, email=merchant.email)
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"
    body = response.text.lower()
    assert "merchant" not in body
    assert "inactive" not in body
    assert "role" not in body


def test_logout_revokes_admin_session(raw_client, db_session):
    _make_admin(db_session)
    token = _login(raw_client).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert raw_client.get("/api/admin/auth/me", headers=headers).status_code == 200
    assert raw_client.post("/api/admin/auth/logout", headers=headers).status_code == 200

    revoked = raw_client.get("/api/admin/auth/me", headers=headers)
    assert revoked.status_code == 401
    assert "revoked" in revoked.json()["detail"].lower()


def test_admin_login_rate_limit(raw_client, db_session):
    admin_login_limiter.clear()
    _make_admin(db_session)
    key_email = "rate-limit-admin@example.com"
    for _ in range(30):
        assert _login(raw_client, email=key_email, password="wrong-password").status_code == 401
    response = _login(raw_client, email=key_email, password="wrong-password")
    assert response.status_code == 429
    admin_login_limiter.clear()
