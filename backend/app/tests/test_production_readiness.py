"""Garanties de mise en production : reprise après redémarrage et diagnostic."""

from __future__ import annotations

import asyncio
import json

from app.api.routes.whatsapp_webhook import recover_pending_events
from app.models.conversation import WebhookEvent
from app.tests.test_phase6_whatsapp_webhook import cloud  # noqa: F401


def test_readiness_never_exposes_secrets(raw_client):
    response = raw_client.get("/health/ready")
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["status"] == "ready"
    assert body["service"] == "bizsense-ai-backend"
    assert set(body["checks"]) == {
        "database",
        "schema",
        "auth_secret",
        "whatsapp_cloud",
        "whatsapp_send",
        "whatsapp_webhook",
        "rodium",
        "transcription",
        "transcription_fallback",
        "email",
        "frontend_url",
        "privacy_contact",
    }
    serialized = json.dumps(body).lower()
    for forbidden in ("access_token", "app_secret", "verify_token", "api_key"):
        assert forbidden not in serialized
    assert "missing" in body
    assert isinstance(body["email_missing"], list)


def test_cors_allows_only_the_configured_origins(raw_client):
    allowed_origin = "http://localhost:5173"
    response = raw_client.options(
        "/auth/register",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("access-control-allow-origin") == allowed_origin

    rejected = raw_client.options(
        "/auth/register",
        headers={
            "Origin": "https://bizsense-web.onrender.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert rejected.headers.get("access-control-allow-origin") is None


def test_pending_whatsapp_event_is_replayed_after_restart(client, cloud, db_session):  # noqa: F811
    settings, provider, _ = cloud
    message = {
        "id": "wamid.recovered.1",
        "from": "22890007777",
        "timestamp": "1700000100",
        "type": "text",
        "text": {"body": "Bonjour"},
    }
    job = {
        "message": message,
        "sender_name": "Awa",
        "phone_number_id": settings.whatsapp_phone_number_id,
    }
    db_session.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key=message["id"],
            event_type="text",
            payload=json.dumps(job),
            status="received",
        )
    )
    db_session.commit()

    recovered = asyncio.run(recover_pending_events())

    assert recovered == 1
    assert provider.sent, "le message repris doit recevoir une réponse"
    event = db_session.query(WebhookEvent).filter_by(idempotency_key=message["id"]).one()
    db_session.refresh(event)
    assert event.status == "processed"
    assert event.payload is None
    assert event.processed_at is not None


def test_recovery_ignores_events_older_than_the_window(client, cloud, db_session):  # noqa: F811
    from datetime import datetime, timedelta, timezone

    settings, _, _ = cloud
    db_session.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key="wamid.old",
            event_type="text",
            payload=json.dumps(
                {
                    "message": {
                        "id": "wamid.old",
                        "from": "22890008888",
                        "type": "text",
                        "text": {"body": "Bonjour"},
                    },
                    "sender_name": None,
                    "phone_number_id": settings.whatsapp_phone_number_id,
                }
            ),
            status="received",
            received_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
    )
    db_session.commit()

    assert asyncio.run(recover_pending_events()) == 0
    event = db_session.query(WebhookEvent).filter_by(idempotency_key="wamid.old").one()
    db_session.refresh(event)
    assert event.status == "expired"
    assert event.payload is None
