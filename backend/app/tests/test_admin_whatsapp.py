import json

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.conversation import Conversation, Message
from app.models.enums import MessageDirection, MessageStatus, MessageType, UserRole
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _seed(db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="wa.admin@example.com",
        display_name="Admin WhatsApp",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    support = User(
        email="wa.support@example.com",
        display_name="Support",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPPORT,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    merchant = User(
        email="wa.merchant@example.com",
        display_name="Commerçant",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([support, merchant])
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Boutique WhatsApp", city="Lomé")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id,
        channel="whatsapp",
        channel_user_id="22890123456",
    )
    db_session.add(conversation)
    db_session.flush()
    db_session.add(
        Message(
            conversation_id=conversation.id,
            business_id=business.id,
            direction=MessageDirection.INBOUND,
            message_type=MessageType.TEXT,
            status=MessageStatus.RECEIVED,
            external_message_id="wa-message-1",
            body_text="J'ai vendu 5 000 FCFA en espèces",
            raw_payload=json.dumps({"secret_token": "ne-pas-exposer"}),
        )
    )
    db_session.commit()
    return admin, support, conversation


def _headers(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_whatsapp_status_masks_identifier(raw_client, db_session):
    _seed(db_session)
    settings = get_settings()
    response = raw_client.get(
        "/api/admin/whatsapp/status",
        headers=_headers(raw_client, "wa.admin@example.com"),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["phone_number_id_masked"] != settings.whatsapp_phone_number_id
    assert body["phone_number_id_masked"].endswith(settings.whatsapp_phone_number_id[-4:])
    assert "access_token" not in json.dumps(body)
    assert "ne-pas-exposer" not in json.dumps(body)


def test_conversation_metadata_has_no_content(raw_client, db_session):
    _seed(db_session)
    response = raw_client.get(
        "/api/admin/whatsapp/conversations",
        headers=_headers(raw_client, "wa.support@example.com"),
    )
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert "body_text" not in item
    assert "22890123456" not in json.dumps(item)
    assert item["participant"].endswith("3456")


def test_support_cannot_read_conversation_body(raw_client, db_session):
    _, _, conversation = _seed(db_session)
    response = raw_client.get(
        f"/api/admin/whatsapp/conversations/{conversation.id}?reason=Verification%20support",
        headers=_headers(raw_client, "wa.support@example.com"),
    )
    assert response.status_code == 403


def test_conversation_read_requires_reason_and_is_audited(raw_client, db_session):
    _, _, conversation = _seed(db_session)
    headers = _headers(raw_client, "wa.admin@example.com")

    missing = raw_client.get(
        f"/api/admin/whatsapp/conversations/{conversation.id}",
        headers=headers,
    )
    assert missing.status_code == 422

    response = raw_client.get(
        f"/api/admin/whatsapp/conversations/{conversation.id}?reason=Controle%20qualite%20journalise",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["messages"][0]["body_text"]
    assert "raw_payload" not in json.dumps(response.json())

    logs = raw_client.get(
        "/api/admin/audit-logs?action=admin.conversation.read",
        headers=headers,
    )
    assert logs.status_code == 200
    assert logs.json()["pagination"]["total"] == 1
    assert logs.json()["items"][0]["metadata"]["reason"].startswith("Controle")


def test_integrations_expose_no_secrets(raw_client, db_session):
    _seed(db_session)
    response = raw_client.get(
        "/api/admin/integrations",
        headers=_headers(raw_client, "wa.admin@example.com"),
    )
    assert response.status_code == 200
    body = response.json()
    assert "access_token" not in json.dumps(body)
    assert "app_secret" not in json.dumps(body)
    statuses = {item["service"]: item["status"] for item in body["services"]}
    assert statuses["database"] == "available"
    assert statuses["whatsapp_cloud"] in {"configured_unverified", "not_configured"}
