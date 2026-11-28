"""Régression P1-2 : numéros complets protégés par défaut."""

import json

from sqlalchemy import select

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import Business, User, WhatsAppIdentity
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"
MERCHANT_PHONE = "+228 90 12 34 56"
WA_ID = "22890123456"


def _seed(db_session):
    super_admin = bootstrap_super_admin(
        db_session,
        email="b3.pii.super@example.com",
        display_name="Super PII",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    admin = User(
        email="b3.pii.admin@example.com",
        display_name="Admin PII",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    support = User(
        email="b3.pii.support@example.com",
        display_name="Support PII",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.SUPPORT,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    merchant = User(
        email="b3.pii.merchant@example.com",
        display_name="Commerçant PII",
        phone_number=MERCHANT_PHONE,
        phone_e164=WA_ID,
        phone_verified_at=None,
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([admin, support, merchant])
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Boutique PII", city="Lomé")
    db_session.add(business)
    db_session.flush()
    identity = WhatsAppIdentity(
        user_id=merchant.id,
        business_id=business.id,
        wa_id=WA_ID,
        wa_id_e164=WA_ID,
        phone_number_id="1448679894996805",
        display_phone_number=MERCHANT_PHONE,
    )
    db_session.add(identity)
    db_session.commit()
    return super_admin, admin, support, merchant, business, identity


def _headers(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_support_and_admin_only_get_masked_numbers(raw_client, db_session):
    _, admin, support, merchant, business, _ = _seed(db_session)
    for email in (support.email, admin.email):
        headers = _headers(raw_client, email)
        merchants = raw_client.get("/api/admin/merchants", headers=headers)
        assert merchants.status_code == 200
        body = json.dumps(merchants.json())
        assert MERCHANT_PHONE not in body
        assert WA_ID not in body
        assert merchants.json()["items"][0]["phone_number"].endswith("3456")

        detail = raw_client.get(f"/api/admin/merchants/{merchant.id}", headers=headers)
        assert detail.status_code == 200
        assert MERCHANT_PHONE not in json.dumps(detail.json())
        assert WA_ID not in json.dumps(detail.json())

        businesses = raw_client.get("/api/admin/businesses", headers=headers)
        assert businesses.status_code == 200
        assert MERCHANT_PHONE not in json.dumps(businesses.json())
        assert WA_ID not in json.dumps(businesses.json())

        business_detail = raw_client.get(f"/api/admin/businesses/{business.id}", headers=headers)
        assert business_detail.status_code == 200
        assert MERCHANT_PHONE not in json.dumps(business_detail.json())
        assert WA_ID not in json.dumps(business_detail.json())


def test_search_by_phone_does_not_create_oracle(raw_client, db_session):
    """B5 : la recherche téléphonique est retirée pour éviter l'oracle."""
    _, _, support, _, _, _ = _seed(db_session)
    for query in ("228", "228 90 12", "3456", "+22890123456"):
        response = raw_client.get(
            f"/api/admin/merchants?search={query.replace(' ', '%20').replace('+', '%2B')}",
            headers=_headers(raw_client, support.email),
        )
        assert response.status_code == 200
        assert response.json()["pagination"]["total"] == 0
        assert MERCHANT_PHONE not in response.text


def test_unauthorized_cannot_bypass_with_direct_id(raw_client, db_session):
    _, _, support, merchant, business, _ = _seed(db_session)
    headers = _headers(raw_client, support.email)
    denied_merchant = raw_client.get(
        f"/api/admin/merchants/{merchant.id}/phone?reason=Motif%20de%20controle%20journalise",
        headers=headers,
    )
    assert denied_merchant.status_code == 403
    denied_business = raw_client.get(
        f"/api/admin/businesses/{business.id}/phone?reason=Motif%20de%20controle%20journalise",
        headers=headers,
    )
    assert denied_business.status_code == 403

    logs = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.pii.phone.read", AuditLog.status == "denied"
        )
    ).scalars().all()
    assert len(logs) == 2


def test_full_phone_access_requires_valid_reason_and_is_audited(raw_client, db_session):
    super_admin, _, _, merchant, business, _ = _seed(db_session)
    headers = _headers(raw_client, super_admin.email)

    missing = raw_client.get(f"/api/admin/merchants/{merchant.id}/phone", headers=headers)
    assert missing.status_code == 422

    response = raw_client.get(
        f"/api/admin/merchants/{merchant.id}/phone?reason=Controle%20qualite%20journalise",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["phone_number"] == MERCHANT_PHONE
    assert response.json()["whatsapp_identities"][0]["wa_id_e164"] == WA_ID

    logs = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.pii.phone.read", AuditLog.status == "success"
        )
    ).scalars().all()
    assert len(logs) == 1
    metadata = json.loads(logs[0].metadata_json)
    assert metadata["reason"].startswith("Controle")
    assert MERCHANT_PHONE not in json.dumps(metadata)
    assert WA_ID not in json.dumps(metadata)

    business_response = raw_client.get(
        f"/api/admin/businesses/{business.id}/phone?reason=Controle%20business%20journalise",
        headers=headers,
    )
    assert business_response.status_code == 200
    assert business_response.json()["phone_e164"] == WA_ID


def test_business_data_unchanged(raw_client, db_session):
    _, _, _, merchant, business, identity = _seed(db_session)
    db_session.expire_all()
    assert db_session.get(User, merchant.id).phone_number == MERCHANT_PHONE
    assert db_session.get(Business, business.id).name == "Boutique PII"
    assert db_session.get(WhatsAppIdentity, identity.id).wa_id_e164 == WA_ID
