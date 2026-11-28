"""Régressions B5 : failles reproduites dans l’audit indépendant B4."""

import json

from sqlalchemy import select

from app.api.routes.admin_audit_logs import _safe_metadata
from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.conversation import Conversation, Message
from app.models.enums import (
    MessageDirection,
    MessageStatus,
    MessageType,
    TransactionStatus,
    TransactionType,
    UserRole,
)
from app.models.finance import Transaction
from app.models.merchant import Business, User, WhatsAppIdentity
from app.services.audit_service import record_audit
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"
PHONE = "+228 90 12 34 56"
WA = "22890123456"
PHONE_ID = "1448679894996805"


def _seed(db_session):
    super_admin = bootstrap_super_admin(
        db_session,
        email="b5.super@example.com",
        display_name="Super B5",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    admin = User(
        email="b5.admin@example.com",
        display_name="Admin B5",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    support = User(
        email="b5.support@example.com",
        display_name="Support B5",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPPORT,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    merchant = User(
        email="b5.merchant@example.com",
        display_name="Commerçant B5",
        hashed_password=hash_password("MotDePasseMarchand1"),
        phone_number=PHONE,
        phone_e164=WA,
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([admin, support, merchant])
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Boutique B5", city="Lome")
    db_session.add(business)
    db_session.flush()
    db_session.add(
        WhatsAppIdentity(
            user_id=merchant.id,
            business_id=business.id,
            wa_id=WA,
            wa_id_e164=WA,
            phone_number_id=PHONE_ID,
            display_phone_number=PHONE,
        )
    )
    db_session.add(
        Transaction(
            business_id=business.id,
            type=TransactionType.CASH_SALE,
            status=TransactionStatus.CONFIRMED,
            amount=12500,
            currency="XOF",
            description=f"Appelez {WA} pour livraison",
            idempotency_key=WA,
        )
    )
    db_session.flush()
    conversation = Conversation(business_id=business.id, channel="whatsapp", channel_user_id=WA)
    db_session.add(conversation)
    db_session.flush()
    db_session.add(
        Message(
            conversation_id=conversation.id,
            business_id=business.id,
            direction=MessageDirection.INBOUND,
            message_type=MessageType.TEXT,
            status=MessageStatus.RECEIVED,
            external_message_id="b5-message",
            body_text="Vente 12 500 FCFA. Mon numero est +22890123456, code OTP 482913.",
        )
    )
    db_session.commit()
    return super_admin, admin, support, merchant, business, conversation


def _admin_headers(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_phone_search_oracle_removed(raw_client, db_session):
    _, _, support, _, _, _ = _seed(db_session)
    headers = _admin_headers(raw_client, support.email)
    for value in ("228", "228 90 12", "3456", WA, PHONE):
        response = raw_client.get(
            "/api/admin/merchants", params={"search": value}, headers=headers
        )
        assert response.status_code == 200
        assert response.json()["pagination"]["total"] == 0
        assert PHONE not in response.text
    response = raw_client.get(
        "/api/admin/merchants", params={"search": "Boutique B5"}, headers=headers
    )
    assert response.json()["pagination"]["total"] == 1


def test_reason_validation_rejects_spaces_and_placeholders(raw_client, db_session):
    super_admin, _, _, merchant, business, conversation = _seed(db_session)
    headers = _admin_headers(raw_client, super_admin.email)
    bad_reasons = ["          ", "aaaaaaaaaaaa", "123456", "test", "raison", "ok", "n/a"]
    for reason in bad_reasons:
        response = raw_client.get(
            f"/api/admin/merchants/{merchant.id}/phone",
            params={"reason": reason},
            headers=headers,
        )
        assert response.status_code == 422, reason
        response = raw_client.get(
            f"/api/admin/businesses/{business.id}/phone",
            params={"reason": reason},
            headers=headers,
        )
        assert response.status_code == 422, reason
        response = raw_client.get(
            f"/api/admin/whatsapp/conversations/{conversation.id}",
            params={"reason": reason},
            headers=headers,
        )
        assert response.status_code == 422, reason

    for path in (
        f"/api/admin/merchants/{merchant.id}/phone",
        f"/api/admin/businesses/{business.id}/phone",
        f"/api/admin/whatsapp/conversations/{conversation.id}",
    ):
        response = raw_client.get(
            path,
            params={"reason": "  Controle qualite journalise B5  "},
            headers=headers,
        )
        assert response.status_code == 200, path


def test_conversation_access_is_non_delegable_and_redacted(raw_client, db_session):
    super_admin, admin, support, _, _, conversation = _seed(db_session)
    super_headers = _admin_headers(raw_client, super_admin.email)

    delegated = raw_client.put(
        "/api/admin/roles/permissions",
        json={
            "role": "support",
            "permission": "admin:conversation:read",
            "enabled": True,
        },
        headers=super_headers,
    )
    assert delegated.status_code == 400

    for email in (support.email, admin.email):
        response = raw_client.get(
            f"/api/admin/whatsapp/conversations/{conversation.id}",
            params={"reason": "Controle qualite journalise B5"},
            headers=_admin_headers(raw_client, email),
        )
        assert response.status_code == 403

    response = raw_client.get(
        f"/api/admin/whatsapp/conversations/{conversation.id}",
        params={"reason": "Controle qualite journalise B5"},
        headers=super_headers,
    )
    assert response.status_code == 200
    body = response.json()["messages"][0]["body_text"]
    assert "12500" in body.replace(" ", "") or "12 500" in body
    assert WA not in body
    assert "+22890123456" not in body
    assert "482913" not in body

    logs = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.conversation.read")
    ).scalars().all()
    assert len(logs) == 1
    assert WA not in logs[0].metadata_json


def test_audit_redaction_is_centralized(raw_client, db_session):
    super_admin, _, _, merchant, business, _ = _seed(db_session)
    record_audit(
        db_session,
        action="whatsapp.identity.linked",
        resource_type="whatsapp_identity",
        resource_id="identity-b5",
        business_id=business.id,
        actor_role="system",
        metadata={
            "wa_id": WA,
            "wa_id_e164": WA,
            "phone_number_id": PHONE_ID,
            "note": f"Appelez {WA}",
            "items": [{"sender": WA}, {"amount": 12500}],
            "context": {"nested": [{"phone_e164": WA}]},
            WA: "client",
            "reason": "liaison routine",
        },
    )
    db_session.commit()

    admin_response = raw_client.get(
        "/api/admin/audit-logs?action=whatsapp.identity.linked",
        headers=_admin_headers(raw_client, super_admin.email),
    )
    assert admin_response.status_code == 200
    admin_body = json.dumps(admin_response.json())
    assert WA not in admin_body
    assert PHONE_ID not in admin_body
    assert "liaison routine" in admin_body

    merchant_token = raw_client.post(
        "/api/auth/login",
        json={"email": merchant.email, "password": "MotDePasseMarchand1"},
    ).json()["access_token"]
    merchant_response = raw_client.get(
        f"/api/audit?business_id={business.id}",
        headers={"Authorization": f"Bearer {merchant_token}"},
    )
    assert merchant_response.status_code == 200
    merchant_body = json.dumps(merchant_response.json())
    assert WA not in merchant_body
    assert PHONE_ID not in merchant_body

    direct = _safe_metadata(
        json.dumps({"displayPhoneNumber": PHONE, "waId": WA, "country_code": "228"})
    )
    assert PHONE not in json.dumps(direct)
    assert WA not in json.dumps(direct)


def test_transaction_free_text_is_redacted(raw_client, db_session):
    super_admin, _, _, _, _, _ = _seed(db_session)
    response = raw_client.get(
        "/api/admin/transactions",
        headers=_admin_headers(raw_client, super_admin.email),
    )
    assert response.status_code == 200
    body = json.dumps(response.json())
    assert WA not in body
    assert "12500" in body or "12 500" in body
    assert response.json()["items"][0]["currency"] == "XOF"


def test_platform_accounts_cannot_use_merchant_login(raw_client, db_session):
    super_admin, admin, support, merchant, _, _ = _seed(db_session)
    for account in (super_admin, admin, support):
        response = raw_client.post(
            "/api/auth/login",
            json={"email": account.email, "password": PASSWORD},
        )
        assert response.status_code == 403
        assert "access_token" not in response.json()

    response = raw_client.post(
        "/api/auth/login",
        json={"email": merchant.email, "password": "MotDePasseMarchand1"},
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"

    admin_token = _admin_headers(raw_client, super_admin.email)["Authorization"].split(" ", 1)[1]
    merchant_route = raw_client.get(
        "/api/whatsapp/status", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert merchant_route.status_code in (401, 403)
