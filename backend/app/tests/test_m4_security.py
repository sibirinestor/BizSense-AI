"""Non-régressions M4 : cookies, CSRF, proxy de confiance et surface API."""

from __future__ import annotations

from app.core.config import Settings
from app.tests.conftest import register_user
from scripts.create_super_admin import bootstrap_super_admin

COOKIE_MODE = {"X-BizSense-Session-Mode": "cookie"}
ADMIN_PASSWORD = "MotDePasseAdmin123"


def _set_cookie_headers(response) -> list[str]:
    return response.headers.get_list("set-cookie")


def test_merchant_cookie_session_is_httponly_and_csrf_protected(raw_client):
    account = register_user(raw_client, email="cookie.merchant@example.com")
    assert account["user"]["is_verified"] is True
    raw_client.cookies.clear()

    login = raw_client.post(
        "/api/auth/login",
        json={"email": "cookie.merchant@example.com", "password": "Password123!"},
        headers=COOKIE_MODE,
    )
    assert login.status_code == 200, login.text
    assert login.json()["access_token"] is None
    cookies = _set_cookie_headers(login)
    session_cookie = next(item for item in cookies if item.startswith("bizsense_session="))
    assert "HttpOnly" in session_cookie
    assert "SameSite=lax" in session_cookie
    assert "bizsense_session_present=" in "\n".join(cookies)

    assert raw_client.get("/api/auth/me").status_code == 200

    without_csrf = raw_client.post("/api/auth/logout", headers=COOKIE_MODE)
    assert without_csrf.status_code == 403

    csrf = raw_client.cookies.get("bizsense_csrf")
    assert csrf
    logout = raw_client.post(
        "/api/auth/logout",
        headers={**COOKIE_MODE, "X-CSRF-Token": csrf},
    )
    assert logout.status_code == 200, logout.text


def test_bearer_clients_do_not_need_csrf(raw_client):
    account = register_user(raw_client, email="bearer.merchant@example.com")
    assert raw_client.get("/api/auth/me", headers=account["headers"]).status_code == 200
    # Une requête mutante authentifiée par Bearer reste acceptée sans CSRF.
    assert raw_client.post("/api/auth/logout", headers=account["headers"]).status_code == 200


def test_admin_cookie_session_and_csrf(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="cookie.admin@example.com",
        display_name="Admin Cookie",
        password=ADMIN_PASSWORD,
        confirmation=ADMIN_PASSWORD,
    )
    raw_client.cookies.clear()
    login = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": ADMIN_PASSWORD},
        headers=COOKIE_MODE,
    )
    assert login.status_code == 200, login.text
    assert login.json()["access_token"] is None
    assert any("bizsense_admin_session=" in item and "HttpOnly" in item for item in _set_cookie_headers(login))
    assert raw_client.get("/api/admin/auth/me").status_code == 200

    assert raw_client.post("/api/admin/auth/logout", headers=COOKIE_MODE).status_code == 403
    csrf = raw_client.cookies.get("bizsense_admin_csrf")
    assert csrf
    assert (
        raw_client.post(
            "/api/admin/auth/logout",
            headers={**COOKIE_MODE, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

    # Un cookie marchand ne doit jamais ouvrir une route admin.
    assert raw_client.get("/api/admin/auth/me").status_code == 401


def test_production_rejects_an_existing_admin_session_without_mfa(
    raw_client, db_session, monkeypatch
):
    admin = bootstrap_super_admin(
        db_session,
        email="legacy.admin@example.com",
        display_name="Legacy Admin",
        password=ADMIN_PASSWORD,
        confirmation=ADMIN_PASSWORD,
    )
    login = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": ADMIN_PASSWORD},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    prod = Settings(
        _env_file=None,
        app_env="production",
        proxy_shared_secret="proxy-shared-secret-production-123456",
        admin_mfa_required_in_production=True,
    )
    monkeypatch.setattr("app.api.deps.get_settings", lambda: prod)
    response = raw_client.get("/api/admin/auth/me", headers=headers)
    assert response.status_code == 403
    assert "MFA" in response.json()["detail"]


def test_production_proxy_secret_blocks_direct_backend_calls(raw_client, monkeypatch):
    prod = Settings(
        _env_file=None,
        app_env="production",
        proxy_shared_secret="proxy-shared-secret-production-123456",
    )
    monkeypatch.setattr("app.main.get_settings", lambda: prod)

    denied = raw_client.get("/api/auth/me")
    assert denied.status_code == 403
    assert denied.json() == {"detail": "Forbidden"}

    allowed = raw_client.get(
        "/api/auth/me",
        headers={"X-BizSense-Proxy-Secret": prod.proxy_shared_secret},
    )
    assert allowed.status_code == 401

    # Healthchecks Render et webhook Meta restent joignables directement.
    assert raw_client.get("/health").status_code == 200
    for path in ("/webhooks/whatsapp", "/api/webhooks/whatsapp"):
        webhook = raw_client.get(path)
        assert webhook.status_code != 403, path
    # L'ancien alias n'est pas exposé : il ne doit pas être exempté du proxy.
    stale = raw_client.get("/api/whatsapp/webhook")
    assert stale.status_code == 403


def test_production_hides_api_docs(raw_client, monkeypatch):
    prod = Settings(
        _env_file=None,
        app_env="production",
        proxy_shared_secret="proxy-shared-secret-production-123456",
    )
    monkeypatch.setattr("app.main.get_settings", lambda: prod)
    headers = {"X-BizSense-Proxy-Secret": prod.proxy_shared_secret}
    for path in ("/docs", "/redoc", "/openapi.json"):
        response = raw_client.get(path, headers=headers)
        assert response.status_code == 404, path
