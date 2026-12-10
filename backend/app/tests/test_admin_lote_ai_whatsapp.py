"""Lot E — coûts/alertes IA réels et monitoring WhatsApp honnête.

Preuves ciblées :
- budgets : une alerte est dérivée du statut réel (warning/critical/exceeded),
  jamais inventée ; aucun budget en alerte => aucune alerte.
- plafond global illimité : alerte visible aussi dans le résumé ai-usage
  (alignement avec /ai-quotas), pas seulement dans la liste des quotas.
- WhatsApp : les erreurs webhook des dernières 24 h sont exposées et
  distinguées du total des messages en échec ; aucun identifiant complet,
  aucun secret, aucun corps de message ne fuite par la route de statut.
- estimé vs réel : sans tarif, estimated reste None ; un coût réel tracé
  reste distinct de l'estimation (comportement hérité, re-prouvé ici).
- un commerçant n'accède ni aux budgets ni au statut WhatsApp admin.
"""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.core.security import hash_password
from app.models.ai_usage import AIQuota, AIUsageRecord, AIBudget
from app.models.conversation import Conversation, Message, WebhookEvent
from app.models.enums import MessageDirection, MessageStatus, MessageType, UserRole
from app.models.merchant import Business, User
from app.services.ai_usage_service import GLOBAL_QUOTA_FEATURE
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _super_headers(raw_client, db_session, email):
    admin = bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Admin Lot E",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_budget(db_session, *, consumed, limit, merchant_id="merchant-lote"):
    budget = AIBudget(
        scope_type="merchant",
        merchant_id=merchant_id,
        feature="",
        period_start=datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0).date(),
        period_end=None,
        limit_amount=Decimal(str(limit)),
        consumed_amount=Decimal(str(consumed)),
        reserved_amount=Decimal("0"),
        currency="USD",
        warning_threshold_percent=70,
        critical_threshold_percent=90,
        block_on_exceed=True,
    )
    db_session.add(budget)
    db_session.flush()
    return budget


def test_ai_budgets_alerts_are_derived_from_real_status(raw_client, db_session):
    headers = _super_headers(raw_client, db_session, "lote.budget@example.com")
    # 95/100 => critical (seuil 90). 10/100 => ok, aucune alerte.
    _seed_budget(db_session, consumed=95, limit=100)
    _seed_budget(db_session, consumed=10, limit=100, merchant_id="merchant-ok")
    db_session.commit()

    body = raw_client.get("/api/admin/ai-budgets", headers=headers).json()
    assert body["alerts"] == [
        {
            "type": "budget_critical",
            "scope_type": "merchant",
            "merchant_id": "merchant-lote",
            "feature": "",
            "status": "critical",
            "limit_amount": 100.0,
            "used_amount": 95.0,
            "currency": "USD",
            "percent": 95.0,
        }
    ]
    assert "sk-secret" not in json.dumps(body)


def test_usage_summary_includes_unlimited_global_alert(raw_client, db_session):
    headers = _super_headers(raw_client, db_session, "lote.global@example.com")
    db_session.add(
        AIQuota(merchant_id="", feature=GLOBAL_QUOTA_FEATURE, limit=None, used=3)
    )
    db_session.commit()

    body = raw_client.get("/api/admin/analytics/ai-usage", headers=headers).json()
    types = [item["type"] for item in body["alerts"]]
    assert types == ["unlimited_global_quota"]
    assert body["alerts"][0]["scope"] == "global"
    assert body["alerts"][0]["limit"] is None


def test_whatsapp_status_exposes_recent_webhook_errors_distinct_from_failed(
    raw_client, db_session
):
    headers = _super_headers(raw_client, db_session, "lote.wa@example.com")
    merchant = User(
        email="lote.wa.merchant@example.com",
        display_name="Commerçant Lot E",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Boutique Lot E", city="Lomé")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id,
        channel="whatsapp",
        channel_user_id="22890000001",
    )
    db_session.add(conversation)
    db_session.flush()
    now = datetime.now(timezone.utc)
    db_session.add(
        Message(
            conversation_id=conversation.id,
            business_id=business.id,
            direction=MessageDirection.INBOUND,
            message_type=MessageType.TEXT,
            status=MessageStatus.FAILED,
            external_message_id="lote-msg-failed",
            body_text="message en échec Lot E",
            created_at=now - timedelta(days=10),
        )
    )
    db_session.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key="lote-wh-1",
            status="failed",
            received_at=now - timedelta(hours=2),
        )
    )
    db_session.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key="lote-wh-2",
            status="error",
            received_at=now - timedelta(hours=3),
        )
    )
    # Erreur ancienne (>24 h) : ne doit pas compter dans recent_errors.
    db_session.add(
        WebhookEvent(
            provider="whatsapp",
            idempotency_key="lote-wh-old",
            status="failed",
            received_at=now - timedelta(days=3),
        )
    )
    db_session.commit()

    body = raw_client.get(
        "/api/admin/whatsapp/status", headers=headers
    ).json()
    assert body["webhook"]["recent_errors"] == 2
    assert body["counts"]["failed_messages"] == 1
    serialized = json.dumps(body)
    assert "message en échec" not in serialized
    assert "22890000001" not in serialized
    # La note backend nomme le mot « secret » ; on vérifie l'absence de valeur.
    assert "ne-pas-exposer" not in serialized
    assert body.get("access_token") is None
    assert body.get("app_secret") is None


def test_estimated_vs_actual_costs_remain_distinct_without_invented_price(
    raw_client, db_session
):
    headers = _super_headers(raw_client, db_session, "lote.cost@example.com")
    now = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.add(
        AIUsageRecord(
            provider="test",
            model="test-model",
            merchant_id="merchant-lote",
            feature="extract_sale",
            call_type="llm",
            input_tokens=10,
            output_tokens=5,
            total_tokens=15,
            latency_ms=100,
            status="success",
            estimated_cost=None,
            currency=None,
            actual_cost=Decimal("0.25"),
            actual_currency="USD",
            cost_kind="actual",
            token_measurement="reported",
            created_at=now,
        )
    )
    db_session.commit()

    body = raw_client.get("/api/admin/analytics/ai-usage", headers=headers).json()
    # Aucun tarif publié => estimated reste indisponible, jamais inventé.
    assert body["cost"]["estimated"] is None
    assert body["cost"]["actual"] == 0.25
    assert body["cost"]["actual_by_currency"] == {"USD": 0.25}
    assert body["measurements"]["cost"]["actual"] == 1
    assert body["measurements"]["cost"]["unavailable"] == 0


def test_merchant_has_no_access_to_lote_admin_endpoints(client):
    assert client.get("/api/admin/ai-budgets").status_code in (401, 403)
    assert client.get("/api/admin/whatsapp/status").status_code in (401, 403)
    assert client.get("/api/admin/analytics/ai-usage").status_code in (401, 403)
