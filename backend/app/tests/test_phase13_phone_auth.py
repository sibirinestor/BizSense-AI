"""Inscription et connexion téléphone-first (MVP).

Ces tests vérifient les parcours demandés pour un commerçant qui n'utilise que
WhatsApp : aucun e-mail obligatoire, aucun mot de passe obligatoire, preuve de
possession du numéro par code à usage unique.
"""

from __future__ import annotations

from app.api import deps
from app.main import app
from app.messaging.simulated import SimulatedWhatsAppProvider

PHONE = "+22890123456"
NEW_PHONE = "+22890765432"


def _register_phone_only(raw_client, phone: str = PHONE, **overrides):
    payload = {
        "phone_number": phone,
        "display_name": "Ama",
        "business_name": "Boutique Ama",
        "business_sector": "commerce",
        "city": "Lomé",
        "accept_terms": True,
    }
    payload.update(overrides)
    return raw_client.post("/api/auth/register", json=payload)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_phone_only_creates_account_and_business(raw_client, db_session):
    from app.models.merchant import Business, User

    resp = _register_phone_only(raw_client)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["user"]["email"] is None
    assert data["user"]["phone_number"] == PHONE
    assert data["user"]["is_verified"] is False
    assert data["phone_verification_required"] is True

    db_session.expire_all()
    user = db_session.get(User, data["user"]["id"])
    assert user is not None
    assert user.hashed_password is None
    assert user.consent_accepted_at is not None
    assert user.consent_version

    business = db_session.get(Business, data["business_id"])
    assert business is not None
    assert business.name == "Boutique Ama"
    assert business.city == "Lomé"
    assert business.sector == "commerce"


def test_register_requires_terms_acceptance(raw_client):
    resp = _register_phone_only(raw_client, accept_terms=False)
    assert resp.status_code == 400
    assert "conditions" in resp.json()["detail"].lower()


def test_register_requires_email_or_phone(raw_client):
    resp = raw_client.post(
        "/api/auth/register",
        json={"display_name": "Sans identité", "accept_terms": True},
    )
    assert resp.status_code == 422


def test_register_duplicate_phone_is_generic(raw_client):
    first = _register_phone_only(raw_client)
    assert first.status_code == 200
    second = _register_phone_only(raw_client, display_name="Autre")
    assert second.status_code == 200
    # Le message ne doit pas révéler quel identifiant existe déjà.
    body = second.json()
    detail = body.get("detail") or body.get("message") or ""
    assert "téléphone" not in detail.lower()
    assert "email" not in detail.lower()
    assert "existe déjà" not in detail.lower()


def test_declared_phone_does_not_unlock_business_endpoints(raw_client):
    reg = _register_phone_only(raw_client).json()
    resp = raw_client.get("/api/transactions", headers=_auth(reg["access_token"]))
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Account verification required"


def test_phone_otp_proves_number_and_unlocks_app(raw_client):
    reg = _register_phone_only(raw_client).json()
    headers = _auth(reg["access_token"])

    requested = raw_client.post("/api/auth/phone/verification/request", headers=headers)
    assert requested.status_code == 200, requested.text
    code = requested.json().get("code")
    assert code, "le code doit être exposé en développement"

    confirmed = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=headers
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["phone_verified"] is True

    me = raw_client.get("/api/auth/me", headers=headers).json()
    assert me["user"]["phone_verified"] is True

    assert raw_client.get("/api/transactions", headers=headers).status_code == 200


def test_login_with_phone_otp(raw_client):
    reg = _register_phone_only(raw_client).json()
    headers = _auth(reg["access_token"])
    code = raw_client.post(
        "/api/auth/phone/verification/request", headers=headers
    ).json()["code"]
    raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=headers
    )

    # Nouvelle session : ni e-mail ni mot de passe.
    requested = raw_client.post("/api/auth/otp/request", json={"phone_number": PHONE})
    assert requested.status_code == 200
    login_code = requested.json().get("code")
    assert login_code

    verified = raw_client.post(
        "/api/auth/otp/verify", json={"phone_number": PHONE, "code": login_code}
    )
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["access_token"]
    assert body["user"]["id"] == reg["user"]["id"]
    assert body["business_ids"] == [reg["business_id"]]

    assert raw_client.get("/api/transactions", headers=_auth(body["access_token"])).status_code == 200


def test_login_otp_is_single_use(raw_client):
    reg = _register_phone_only(raw_client).json()
    headers = _auth(reg["access_token"])
    code = raw_client.post(
        "/api/auth/phone/verification/request", headers=headers
    ).json()["code"]
    raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=headers
    )

    login_code = raw_client.post(
        "/api/auth/otp/request", json={"phone_number": PHONE}
    ).json()["code"]
    first = raw_client.post(
        "/api/auth/otp/verify", json={"phone_number": PHONE, "code": login_code}
    )
    assert first.status_code == 200
    replay = raw_client.post(
        "/api/auth/otp/verify", json={"phone_number": PHONE, "code": login_code}
    )
    assert replay.status_code == 400


def test_login_otp_request_never_reveals_account_existence(raw_client):
    resp = raw_client.post("/api/auth/otp/request", json={"phone_number": "+22890000000"})
    assert resp.status_code == 200
    body = resp.json()
    assert "code" not in body
    assert body["message"].startswith("Si ce numéro correspond")


def test_phone_change_requires_proof_of_new_number(raw_client):
    reg = _register_phone_only(raw_client).json()
    headers = _auth(reg["access_token"])
    code = raw_client.post(
        "/api/auth/phone/verification/request", headers=headers
    ).json()["code"]
    raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=headers
    )

    requested = raw_client.post(
        "/api/auth/phone/change/request", json={"phone_number": NEW_PHONE}, headers=headers
    )
    assert requested.status_code == 200, requested.text
    change_code = requested.json()["code"]

    # Un code faux ne change rien.
    wrong = raw_client.post(
        "/api/auth/phone/change/confirm",
        json={"phone_number": NEW_PHONE, "code": "000000"},
        headers=headers,
    )
    assert wrong.status_code == 400
    assert raw_client.get("/api/auth/me", headers=headers).json()["user"]["phone_number"] == PHONE

    confirmed = raw_client.post(
        "/api/auth/phone/change/confirm",
        json={"phone_number": NEW_PHONE, "code": change_code},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    me = raw_client.get("/api/auth/me", headers=headers).json()
    assert me["user"]["phone_number"] == NEW_PHONE
    assert me["user"]["phone_verified"] is True


def test_email_change_requires_password_when_account_has_one(raw_client):
    raw_client.post(
        "/api/auth/register",
        json={
            "email": "change-me@example.com",
            "password": "Password123!",
            "accept_terms": True,
        },
    )
    login = raw_client.post(
        "/api/auth/login",
        json={"email": "change-me@example.com", "password": "Password123!"},
    )
    headers = _auth(login.json()["access_token"])

    wrong = raw_client.post(
        "/api/auth/email/change",
        json={"email": "new-address@example.com", "password": "wrong-password"},
        headers=headers,
    )
    assert wrong.status_code == 401

    ok = raw_client.post(
        "/api/auth/email/change",
        json={"email": "new-address@example.com", "password": "Password123!"},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    # Deux phases : l'ancienne adresse reste active tant que la nouvelle n'est
    # pas prouvée par le code reçu.
    assert "email" not in ok.json()
    before = raw_client.get("/api/auth/me", headers=headers).json()["user"]
    assert before["email"] == "change-me@example.com"

    code = ok.json()["code"]  # exposition locale explicite uniquement
    confirmed = raw_client.post(
        "/api/auth/email/change/confirm",
        json={"email": "new-address@example.com", "code": code},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["email"] == "new-address@example.com"
    assert confirmed.json()["is_verified"] is True


def test_sale_creation_is_idempotent(client):
    payload = {
        "lines": [{"description": "Riz 5kg", "quantity": 1, "unit_price": 5000}],
        "amount_paid": 5000,
        "payment_method": "cash",
    }
    headers = {"Idempotency-Key": "sale-demo-key-0001"}

    first = client.post("/api/sales", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    second = client.post("/api/sales", json=payload, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]

    other = client.post("/api/sales", json=payload, headers={"Idempotency-Key": "sale-demo-key-0002"})
    assert other.status_code == 201
    assert other.json()["id"] != first.json()["id"]


def test_simulator_is_disabled_when_cloud_provider_is_configured(client, monkeypatch):
    from types import SimpleNamespace

    from app.api.routes import simulate as simulate_routes

    monkeypatch.setattr(
        simulate_routes, "get_settings", lambda: SimpleNamespace(whatsapp_provider="cloud")
    )
    resp = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": PHONE, "text": "vente 5000"},
    )
    assert resp.status_code == 404


def test_simulator_still_works_with_simulated_provider(client):
    provider = SimulatedWhatsAppProvider()
    app.dependency_overrides[deps.get_messaging_provider] = lambda: provider
    try:
        resp = client.post(
            "/api/simulate/whatsapp",
            json={"from_number": PHONE, "text": "bonjour"},
        )
        assert resp.status_code == 200, resp.text
    finally:
        app.dependency_overrides.pop(deps.get_messaging_provider, None)
