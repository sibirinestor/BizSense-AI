"""Tests de non-régression sécurité avec comptes fictifs et base isolée.

Aucun secret réel, aucune donnée client, aucun appel réseau externe, aucune
base distante ni migration.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

import pytest

from app.api.routes.auth import login_rate_limiter
from app.models.catalog import Product
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType, UserRole
from app.models.finance import Transaction
from app.models.merchant import User
from app.services.otp_service import (
    CHANNEL_WHATSAPP,
    PURPOSE_LOGIN,
    OtpError,
    confirm_otp,
    request_otp,
)
from app.tests.conftest import register_user

UTC = timezone.utc
PASSWORD = "Fictitious-Password-123!"


def _register(raw_client, email: str, business_name: str = "Commerce fictif", *, verify: bool = True) -> dict:
    return register_user(
        raw_client,
        email=email,
        password=PASSWORD,
        display_name="Utilisateur fictif",
        business_name=business_name,
        verify=verify,
    )


def _confirmed_transaction(db_session, business_id: str, *, description="Opération fictive") -> Transaction:
    tx = Transaction(
        business_id=business_id,
        account_id=None,
        type=TransactionType.CASH_SALE,
        status=TransactionStatus.CONFIRMED,
        amount=1234,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="test",
        description=description,
        occurred_at=datetime.now(UTC),
    )
    db_session.add(tx)
    db_session.flush()
    return tx


def _product(db_session, business_id: str, name="Produit fictif") -> Product:
    product = Product(
        business_id=business_id,
        name=name,
        normalized_name=name.lower(),
        unit="pièce",
        purchase_price=10,
        sale_price=20,
        is_active=True,
    )
    db_session.add(product)
    db_session.flush()
    return product


def test_unauthenticated_cannot_access_protected_merchant_or_admin_api(raw_client):
    assert raw_client.get("/api/transactions").status_code == 401
    assert raw_client.get("/api/financial-accounts").status_code == 401
    assert raw_client.get("/api/reports/weekly-summary").status_code == 401
    assert raw_client.get("/api/customers").status_code == 401
    assert raw_client.get("/api/admin/dashboard").status_code == 401
    assert raw_client.get("/api/admin/roles").status_code == 401
    assert raw_client.get("/api/admin/merchants").status_code == 401


def test_merchant_cannot_read_or_modify_other_tenant_resource(raw_client, db_session):
    alice = _register(raw_client, "alice@example.test", "Commerce A")
    bob = _register(raw_client, "bob@example.test", "Commerce B")
    tx = _confirmed_transaction(db_session, alice["business_id"], description="Donnée A confidentielle")
    db_session.commit()

    # Identifiant de ressource modifié + business_id d'un autre tenant forgé.
    read = raw_client.get(f"/api/transactions/{tx.id}", headers=bob["headers"])
    assert read.status_code == 404
    assert read.text.find("Donnée A confidentielle") == -1
    scoped = raw_client.get(
        f"/api/transactions?business_id={alice['business_id']}", headers=bob["headers"]
    )
    assert scoped.status_code == 404

    correct = raw_client.post(
        f"/api/transactions/{tx.id}/correct",
        headers=bob["headers"],
        json={"amount": 9999, "reason": "Tentative cross-tenant", "business_id": alice["business_id"]},
    )
    assert correct.status_code in {404, 422}
    cancel = raw_client.post(
        f"/api/transactions/{tx.id}/cancel",
        headers=bob["headers"],
        json={"reason": "Tentative cross-tenant"},
    )
    assert cancel.status_code == 404

    db_session.expire_all()
    stored = db_session.get(Transaction, tx.id)
    assert stored is not None
    assert stored.amount == 1234
    assert stored.status == TransactionStatus.CONFIRMED
    assert stored.business_id == alice["business_id"]

    # Lecture restreinte au propre tenant de Bob.
    own = raw_client.get("/api/transactions", headers=bob["headers"])
    assert own.status_code == 200
    assert own.json() == []


def test_merchant_cannot_modify_or_delete_other_tenant_product(raw_client, db_session):
    alice = _register(raw_client, "alice-product@example.test", "Commerce A")
    bob = _register(raw_client, "bob-product@example.test", "Commerce B")
    product = _product(db_session, alice["business_id"], name="Secret A")
    db_session.commit()

    patch = raw_client.patch(
        f"/api/products/{product.id}",
        headers=bob["headers"],
        json={"name": "Détourné", "business_id": alice["business_id"], "role": "admin"},
    )
    assert patch.status_code == 404
    delete = raw_client.delete(f"/api/products/{product.id}", headers=bob["headers"])
    assert delete.status_code == 404

    db_session.expire_all()
    stored = db_session.get(Product, product.id)
    assert stored.name == "Secret A"
    assert stored.is_active is True
    assert stored.business_id == alice["business_id"]


def test_modified_request_cannot_override_merchant_or_tenant(raw_client, db_session):
    alice = _register(raw_client, "alice-mass@example.test", "Commerce A")
    bob = _register(raw_client, "bob-mass@example.test", "Commerce B")

    payload = {
        "transaction_type": "cash_sale",
        "amount": 100,
        "payment_method": "cash",
        "category": "test",
        "occurred_at": datetime.now(UTC).isoformat(),
        # Champs interdits ajoutés depuis une requête modifiée.
        "merchant_id": bob["business_id"],
        "business_id": bob["business_id"],
        "tenant_id": bob["business_id"],
        "user_id": bob["user"]["id"],
        "role": "admin",
    }
    response = raw_client.post(
        "/api/transactions",
        headers={**alice["headers"], "Idempotency-Key": "security-mass-assignment-001"},
        json=payload,
    )
    assert response.status_code == 422
    assert db_session.query(Transaction).count() == 0

    # Un body ne peut pas attribuer une ressource à un autre tenant.
    body = {
        "transaction_type": "cash_sale",
        "amount": 100,
        "payment_method": "cash",
        "occurred_at": datetime.now(UTC).isoformat(),
    }
    forged_query = raw_client.post(
        f"/api/transactions?business_id={bob['business_id']}",
        headers={**alice["headers"], "Idempotency-Key": "security-cross-tenant-002"},
        json=body,
    )
    assert forged_query.status_code == 404
    assert db_session.query(Transaction).count() == 0


def test_standard_merchant_cannot_call_admin_api(raw_client):
    alice = _register(raw_client, "not-admin@example.test")
    headers = {
        **alice["headers"],
        "X-Role": "admin",
        "X-User-Id": "admin",
        "X-Business-Id": "other",
    }
    assert raw_client.get("/api/admin/dashboard", headers=headers).status_code == 401
    assert raw_client.get("/api/admin/merchants", headers=headers).status_code == 401
    assert raw_client.get("/api/admin/roles", headers=headers).status_code == 401
    assert raw_client.patch("/api/admin/merchants/admin", headers=headers, json={"is_active": False}).status_code == 401
    put = raw_client.put(
        "/api/admin/roles/permissions",
        headers=headers,
        json={"role": "admin", "permission": "admin:role:manage", "enabled": True},
    )
    assert put.status_code == 401

    # Un utilisateur non admin ne peut pas s'auto-promouvoir à l'inscription.
    created = raw_client.post(
        "/api/auth/register",
        json={
            "email": "role-escalation@example.test",
            "password": PASSWORD,
            "accept_terms": True,
            "role": "super_admin",
        },
    )
    assert created.status_code == 422


def test_expired_and_already_consumed_otp_are_rejected(raw_client, db_session):
    alice = _register(raw_client, "otp-user@example.test", verify=False)
    email = "otp-user@example.test"
    user = db_session.query(User).filter(User.email == email).one()
    user.role = UserRole.MERCHANT_OWNER
    user.phone_number = "+22890000000"
    user.phone_e164 = "+22890000000"
    db_session.commit()

    now = datetime(2026, 1, 1, tzinfo=UTC)
    issued = request_otp(
        db_session,
        user=user,
        channel=CHANNEL_WHATSAPP,
        purpose=PURPOSE_LOGIN,
        now=now,
    )
    db_session.commit()

    with pytest.raises(OtpError):
        confirm_otp(
            db_session,
            user=user,
            channel=CHANNEL_WHATSAPP,
            code=issued.code,
            purpose=PURPOSE_LOGIN,
            now=now + timedelta(seconds=301),
        )
    db_session.commit()

    later = now + timedelta(minutes=20)
    issued = request_otp(
        db_session,
        user=user,
        channel=CHANNEL_WHATSAPP,
        purpose=PURPOSE_LOGIN,
        now=later,
    )
    db_session.commit()
    confirm_otp(
        db_session,
        user=user,
        channel=CHANNEL_WHATSAPP,
        code=issued.code,
        purpose=PURPOSE_LOGIN,
        now=later,
    )
    db_session.commit()

    with pytest.raises(OtpError):
        confirm_otp(
            db_session,
            user=user,
            channel=CHANNEL_WHATSAPP,
            code=issued.code,
            purpose=PURPOSE_LOGIN,
            now=later + timedelta(seconds=1),
        )


def test_login_rate_limit_is_enforced(raw_client):
    alice = _register(raw_client, "rate-limit@example.test")
    login_rate_limiter.clear()
    old_max = login_rate_limiter.max_attempts
    try:
        login_rate_limiter.max_attempts = 2
        payload = {"email": "rate-limit@example.test", "password": "wrong-password"}
        assert raw_client.post("/api/auth/login", json=payload).status_code == 401
        assert raw_client.post("/api/auth/login", json=payload).status_code == 401
        blocked = raw_client.post("/api/auth/login", json=payload)
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After") is not None
        # Payload JSON ne modifie pas la clé ni le compteur.
        assert raw_client.post("/api/auth/login", json=payload).status_code == 429
    finally:
        login_rate_limiter.max_attempts = old_max
        login_rate_limiter.clear()


def test_malicious_html_javascript_is_not_returned_as_raw_html(raw_client, db_session):
    alice = _register(raw_client, "xss-user@example.test")
    payload = '<img src=x onerror="alert(1)"><script>alert(1)</script><svg onload=alert(1)>'
    customer = raw_client.post(
        "/api/customers",
        headers=alice["headers"],
        json={"name": payload, "phone_number": None},
    )
    assert customer.status_code == 201, customer.text
    assert customer.json()["name"] == " ".join(payload.split())
    assert customer.headers["content-type"].startswith("application/json")

    listed = raw_client.get("/api/customers", headers=alice["headers"])
    assert listed.status_code == 200
    assert listed.json()[0]["name"] == customer.json()["name"]
    assert listed.headers["content-type"].startswith("application/json")

    tx = raw_client.post(
        "/api/transactions",
        headers={**alice["headers"], "Idempotency-Key": "security-xss-transaction-001"},
        json={
            "transaction_type": "expense",
            "amount": 1,
            "payment_method": "cash",
            "category": payload,
            "description": payload,
            "occurred_at": datetime.now(UTC).isoformat(),
        },
    )
    assert tx.status_code == 201, tx.text
    assert tx.json()["description"] == payload
    assert tx.json()["category"] == payload
    assert tx.headers["content-type"].startswith("application/json")


def test_inaccessible_or_deleted_resource_returns_404_without_leak(raw_client):
    alice = _register(raw_client, "missing-user@example.test")
    h = alice["headers"]
    assert raw_client.get("/api/transactions/does-not-exist", headers=h).status_code == 404
    assert raw_client.get("/api/sales/does-not-exist", headers=h).status_code == 404
    assert raw_client.get("/api/products/does-not-exist", headers=h).status_code == 404
    assert raw_client.get("/api/financial-accounts/does-not-exist", headers=h).status_code == 404
    assert raw_client.get("/api/reconciliations/does-not-exist", headers=h).status_code == 404
    assert raw_client.patch("/api/products/does-not-exist", headers=h, json={"name": "x"}).status_code == 404
    assert raw_client.delete("/api/products/does-not-exist", headers=h).status_code == 404
    cancel = raw_client.post(
        "/api/transactions/does-not-exist/cancel", headers=h, json={"reason": "inexistant"}
    )
    assert cancel.status_code == 404
    correct = raw_client.post(
        "/api/transactions/does-not-exist/correct",
        headers=h,
        json={"amount": 1, "reason": "inexistant"},
    )
    assert correct.status_code == 404


def test_api_responses_do_not_expose_secrets_or_other_tenant_data(raw_client, db_session):
    alice = _register(raw_client, "secret-a@example.test", "Tenant A unique")
    bob = _register(raw_client, "secret-b@example.test", "Tenant B unique")
    tx = _confirmed_transaction(db_session, alice["business_id"], description="A only secret marker")
    _product(db_session, alice["business_id"], name="Product A only")
    db_session.commit()

    responses = [
        raw_client.get("/api/auth/me", headers=bob["headers"]),
        raw_client.get("/api/transactions", headers=bob["headers"]),
        raw_client.get("/api/products", headers=bob["headers"]),
        raw_client.get("/api/customers", headers=bob["headers"]),
        raw_client.get(f"/api/transactions/{tx.id}", headers=bob["headers"]),
    ]
    forbidden = {
        "hashed_password",
        "password",
        "auth_secret_key",
        "access_token",
        "whatsapp_access_token",
        "whatsapp_app_secret",
        "whatsapp_verify_token",
        "rodium_api_key",
        "smtp_password",
        "database_url",
        "a only secret marker",
        "tenant a unique",
        "product a only",
    }
    for response in responses:
        assert response.status_code in {200, 404}
        serialized = json.dumps(response.json()).lower()
        for marker in forbidden:
            assert marker not in serialized
        assert alice["business_id"] not in serialized
        assert "secret-a@example.test" not in serialized
