"""Régression P1-3 : rédaction robuste des identifiants dans les journaux."""

import json

from app.api.routes.admin_audit_logs import _safe_metadata
from app.models.audit import AuditLog
from app.services.audit_service import record_audit
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"
WA_ID = "22890123456"
E164 = "+22890123456"
PHONE_ID = "1448679894996805"


def _headers(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="b3.audit@example.com",
        display_name="Audit B3",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": admin.email, "password": PASSWORD}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_direct_redaction_known_keys():
    redacted = _safe_metadata(
        json.dumps(
            {
                "wa_id": WA_ID,
                "wa_id_e164": E164,
                "phone_number_id": PHONE_ID,
                "reason": "liaison routine",
            }
        )
    )
    assert WA_ID not in json.dumps(redacted)
    assert E164 not in json.dumps(redacted)
    assert PHONE_ID not in json.dumps(redacted)
    assert redacted["reason"] == "liaison routine"
    assert redacted["wa_id"].endswith("3456")
    assert redacted["phone_number_id"].endswith("6805")


def test_direct_redaction_variants_nested_and_lists():
    raw = json.dumps(
        {
            "waId": WA_ID,
            "WA_ID": WA_ID,
            "wa-id": WA_ID,
            "phoneNumberId": PHONE_ID,
            "display_phone_number": E164,
            "context": {"phone_e164": E164, "nested": [{"wa_id": WA_ID}, {"phone": E164}]},
            "items": [{"wa_id_e164": E164}, {"status": "ok"}],
            "reason": "supervision",
        }
    )
    redacted = _safe_metadata(raw)
    encoded = json.dumps(redacted)
    for value in (WA_ID, E164, PHONE_ID):
        assert value not in encoded
    assert redacted["context"]["nested"][1]["phone"].endswith("3456")
    assert redacted["items"][1]["status"] == "ok"
    assert redacted["reason"] == "supervision"


def test_endpoint_never_exposes_identifiers(raw_client, db_session):
    headers = _headers(raw_client, db_session)
    record_audit(
        db_session,
        action="whatsapp.identity.linked",
        resource_type="whatsapp_identity",
        resource_id="identity-b3",
        actor_role="system",
        metadata={
            "wa_id": WA_ID,
            "wa_id_e164": E164,
            "phone_number_id": PHONE_ID,
            "reason": "liaison whatsapp",
        },
    )
    record_audit(
        db_session,
        action="whatsapp.identity.proof_revoked",
        resource_type="user",
        resource_id="user-b3",
        actor_role="system",
        metadata={"phone_e164": E164, "reason": "identity_reassigned"},
    )
    db_session.commit()

    response = raw_client.get(
        "/api/admin/audit-logs?action=whatsapp.identity", headers=headers
    )
    assert response.status_code == 200
    body = json.dumps(response.json())
    for value in (WA_ID, E164, PHONE_ID):
        assert value not in body

    actions = {item["action"] for item in response.json()["items"]}
    assert actions == {"whatsapp.identity.linked", "whatsapp.identity.proof_revoked"}
    linked = next(
        item for item in response.json()["items"] if item["action"] == "whatsapp.identity.linked"
    )
    assert linked["resource_id"] == "identity-b3"
    assert linked["metadata"]["reason"] == "liaison whatsapp"
    assert linked["metadata"]["wa_id"].endswith("3456")
