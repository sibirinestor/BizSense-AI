"""Endpoints de synthèse IA admin : quotas, mesures, coûts et absence de secret."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.rbac import Permission
from app.models.admin import RolePermissionOverride
from app.models.audit import AuditLog
from app.models.ai_usage import AIQuota, AIUsageRecord
from app.models.enums import UserRole
from app.models.merchant import User
from app.core.security import hash_password
from app.services.ai_usage_service import GLOBAL_QUOTA_FEATURE, quota_period
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _admin_headers(raw_client, db_session, email="aicost.admin@example.com"):
    admin = bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Admin IA coûts",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _plain_admin_headers(raw_client, db_session, email="aicost.limited@example.com", role=UserRole.ADMIN):
    user = User(
        email=email,
        display_name="Admin limité",
        hashed_password=hash_password(PASSWORD),
        role=role,
        is_active=True,
        is_verified=True,
        admin_token_version=0,
    )
    db_session.add(user)
    db_session.flush()
    db_session.commit()
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user


def _usage(
    db_session,
    *,
    merchant_id="merchant-1",
    feature="extract_sale",
    provider="openai",
    model="gpt-test",
    status="success",
    input_tokens=100,
    output_tokens=40,
    latency_ms=250,
    estimated_cost=None,
    currency=None,
    actual_cost=None,
    cost_kind="unavailable",
    token_measurement="unavailable",
    days_ago=1,
    created_at=None,
):
    record = AIUsageRecord(
        provider=provider,
        model=model,
        merchant_id=merchant_id,
        feature=feature,
        call_type="llm",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=(input_tokens or 0) + (output_tokens or 0),
        latency_ms=latency_ms,
        status=status,
        estimated_cost=estimated_cost,
        currency=currency,
        actual_cost=actual_cost,
        cost_kind=cost_kind,
        token_measurement=token_measurement,
        # Jamais de prompt ni de secret : seul un identifiant technique opaque.
        provider_request_id="sk-secret-never-exposed",
        created_at=created_at
        if created_at is not None
        else datetime.now(timezone.utc) - timedelta(days=days_ago),
    )
    db_session.add(record)
    db_session.flush()
    return record


def test_ai_usage_summary_aggregates_real_records(raw_client, db_session, monkeypatch):
    # Date de référence contrôlée : les deux enregistrements restent dans le
    # même mois, indépendamment de la date réelle d'exécution.
    from datetime import date as _date

    monkeypatch.setattr(
        "app.services.admin_ai_usage_service._period_start",
        lambda days: _date(2026, 6, 9),
    )
    fixed_now = datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc)
    headers = _admin_headers(raw_client, db_session)
    _usage(db_session, merchant_id="merchant-1", created_at=fixed_now)
    _usage(
        db_session,
        merchant_id="merchant-2",
        feature="transcribe_audio",
        provider="openai",
        model="whisper-test",
        status="failed",
        input_tokens=None,
        output_tokens=None,
        latency_ms=500,
        created_at=fixed_now - timedelta(days=1),
    )
    db_session.commit()

    response = raw_client.get("/api/admin/analytics/ai-usage?days=7", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period_days"] == 7
    assert body["counts"] == {"total": 2, "success": 1, "failed": 1, "uncertain": 0}
    assert body["tokens"] == {"input": 100, "output": 40, "total": 140, "cached": 0}
    assert body["latency_ms"]["samples"] == 2
    assert body["latency_ms"]["average"] == 375
    assert len(body["daily"]) == 2
    assert body["monthly"][0]["calls"] == 2
    assert {item["merchant_id"] for item in body["by_merchant"]} == {"merchant-1", "merchant-2"}
    assert {item["feature"] for item in body["by_feature"]} == {"extract_sale", "transcribe_audio"}
    assert {item["model"] for item in body["by_provider_model"]} == {"gpt-test", "whisper-test"}


def test_ai_usage_cost_is_none_without_price(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-noprice@example.com")
    _usage(db_session, merchant_id="merchant-1")
    db_session.commit()

    response = raw_client.get("/api/admin/analytics/ai-usage", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["cost"]["estimated"] is None
    assert body["cost"]["actual"] is None
    assert body["cost"]["currency"] is None
    assert body["cost"]["by_currency"] == {}
    assert body["cost"]["priced_calls"] == 0
    assert body["cost"]["unpriced_calls"] == 1
    assert body["measurements"]["cost"]["unavailable"] == 1
    assert body["by_feature"][0]["cost"]["estimated"] is None


def test_ai_usage_cost_only_from_recorded_price(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-price@example.com")
    _usage(
        db_session,
        estimated_cost=Decimal("0.000240"),
        currency="USD",
        cost_kind="estimated",
    )
    _usage(db_session, merchant_id="merchant-2", days_ago=2)
    db_session.commit()

    body = raw_client.get("/api/admin/analytics/ai-usage", headers=headers).json()
    assert body["cost"]["estimated"] == 0.00024
    assert body["cost"]["actual"] is None
    assert body["cost"]["currency"] == "USD"
    assert body["cost"]["by_currency"]["USD"] == 0.00024
    assert body["cost"]["priced_calls"] == 1
    assert body["cost"]["unpriced_calls"] == 1
    assert body["measurements"]["cost"]["estimated"] == 1


def test_ai_usage_actual_cost_is_distinct_from_estimate(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-actual@example.com")
    _usage(
        db_session,
        estimated_cost=Decimal("0.000240"),
        currency="USD",
        cost_kind="estimated",
        token_measurement="reported",
    )
    _usage(
        db_session,
        merchant_id="merchant-2",
        feature="understand_message",
        actual_cost=Decimal("0.50000000"),
        currency="EUR",
        cost_kind="actual",
        token_measurement="estimated",
        days_ago=2,
    )
    db_session.commit()

    body = raw_client.get("/api/admin/analytics/ai-usage", headers=headers).json()
    assert body["cost"]["estimated"] == 0.00024
    assert body["cost"]["actual"] == 0.5
    assert body["cost"]["estimated"] != body["cost"]["actual"]
    assert body["cost"]["by_currency"] == {"USD": 0.00024}
    assert body["cost"]["actual_by_currency"] == {"EUR": 0.5}
    assert body["measurements"]["cost"] == {"estimated": 1, "actual": 1, "unavailable": 0}
    assert body["measurements"]["tokens"] == {"reported": 1, "estimated": 1, "unavailable": 0}


def test_ai_usage_uncertain_calls_are_counted_separately(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-uncertain@example.com")
    _usage(db_session, status="success", token_measurement="reported")
    _usage(
        db_session,
        merchant_id="merchant-2",
        status="unknown_after_call",
        feature="understand_message",
        days_ago=2,
    )
    db_session.commit()

    body = raw_client.get("/api/admin/analytics/ai-usage", headers=headers).json()
    assert body["counts"]["total"] == 2
    assert body["counts"]["failed"] == 1
    assert body["counts"]["uncertain"] == 1
    assert body["by_status"]["success"] == 1
    assert body["by_status"]["unknown_after_call"] == 1
    assert body["measurements"]["tokens"]["reported"] == 1


def test_ai_usage_summary_never_exposes_secrets(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-secret@example.com")
    _usage(db_session)
    db_session.commit()

    response = raw_client.get("/api/admin/analytics/ai-usage", headers=headers)
    assert response.status_code == 200
    assert "sk-secret-never-exposed" not in response.text
    assert "authorization" not in response.text.lower()
    assert "prompt" not in response.text.lower()


def test_ai_quotas_endpoint_reports_real_limits_and_alerts(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-quota@example.com")
    db_session.add(
        AIQuota(merchant_id="merchant-1", feature="extract_sale", limit=10, used=10)
    )
    db_session.add(
        AIQuota(merchant_id="merchant-2", feature="understand_message", limit=100, used=3)
    )
    db_session.add(AIQuota(merchant_id="", feature="transcribe_audio", limit=None, used=7))
    db_session.commit()

    response = raw_client.get("/api/admin/ai-quotas?days=30", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period_days"] == 30
    assert len(body["quotas"]) == 3
    by_feature = {item["feature"]: item for item in body["quotas"]}
    assert by_feature["extract_sale"]["status"] == "exceeded"
    assert by_feature["extract_sale"]["remaining"] == 0
    assert by_feature["understand_message"]["status"] == "ok"
    assert by_feature["understand_message"]["remaining"] == 97
    assert by_feature["transcribe_audio"]["status"] == "unlimited"
    assert by_feature["transcribe_audio"]["limit"] is None
    current_start, current_end, timezone_name = quota_period()
    for quota in body["quotas"]:
        assert quota["period_start"] == current_start.isoformat()
        assert quota["period_end"] == current_end.isoformat()
        assert quota["period_timezone"] == timezone_name
        assert "secret" not in json.dumps(quota).lower()
    assert body["alerts"] == [
        {
            "type": "quota_exceeded",
            "scope": "merchant",
            "merchant_id": "merchant-1",
            "feature": "extract_sale",
            "used": 10,
            "limit": 10,
            "period_start": current_start.isoformat(),
            "period_end": current_end.isoformat(),
            "period_timezone": timezone_name,
        }
    ]


def test_ai_quotas_expose_real_timeouts_without_inactive_settings(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-timeouts@example.com")
    body = raw_client.get("/api/admin/ai-quotas", headers=headers).json()
    timeouts = body["timeouts"]
    assert set(timeouts) == {
        "analyze_financial_snapshot",
        "understand_message",
        "extract_sale",
        "transcribe_audio",
    }
    assert all(isinstance(value, (int, float)) and value >= 1 for value in timeouts.values())
    assert "ai_gateway_monthly_call_limit" not in json.dumps(body)


def test_patch_quota_requires_non_delegable_settings_write(raw_client, db_session, client):
    super_headers = _admin_headers(raw_client, db_session, "aicost.admin-write@example.com")
    limited_headers, limited_user = _plain_admin_headers(
        raw_client, db_session, "aicost.admin-limited@example.com"
    )
    payload = {"merchant_id": "merchant-1", "feature": "extract_sale", "limit": 12}

    # Un ADMIN lit les quotas mais n'a pas la permission d'écriture.
    assert raw_client.get("/api/admin/ai-quotas", headers=limited_headers).status_code == 200
    denied = raw_client.patch("/api/admin/ai-quotas", headers=limited_headers, json=payload)
    assert denied.status_code == 403, denied.text

    # Même une dérogation insérée en base ne peut pas déléguer ADMIN_SETTINGS_WRITE.
    db_session.add(
        RolePermissionOverride(
            role=UserRole.ADMIN.value,
            permission=Permission.ADMIN_SETTINGS_WRITE.value,
            enabled=True,
            updated_by_user_id=limited_user.id,
        )
    )
    db_session.commit()
    denied_again = raw_client.patch("/api/admin/ai-quotas", headers=limited_headers, json=payload)
    assert denied_again.status_code == 403, denied_again.text

    # Un commerçant n'a aucun accès au pilotage IA.
    assert client.patch("/api/admin/ai-quotas", json=payload).status_code in (401, 403)

    allowed = raw_client.patch("/api/admin/ai-quotas", headers=super_headers, json=payload)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["limit"] == 12


def test_patch_quota_validates_payload(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-validation@example.com")
    assert raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": None, "feature": "   ", "limit": 5},
    ).status_code == 400
    assert raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": None, "feature": GLOBAL_QUOTA_FEATURE, "limit": -1},
    ).status_code == 400
    # Aucun paramètre de passerelle ni secret n'est accepté dans le corps.
    assert raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"feature": "extract_sale", "limit": 5, "api_key": "sk-secret-never-exposed"},
    ).status_code == 422


def test_patch_quota_is_audited_without_secrets(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-audit@example.com")
    payload = {
        "merchant_id": None,
        "feature": GLOBAL_QUOTA_FEATURE,
        "limit": 250,
    }
    response = raw_client.patch("/api/admin/ai-quotas", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    assert "sk-secret-never-exposed" not in response.text

    logs = list(
        db_session.execute(
            select(AuditLog).where(AuditLog.action == "admin.ai_quota.updated")
        ).scalars()
    )
    assert len(logs) == 1
    metadata = json.loads(logs[0].metadata_json)
    assert set(metadata) == {"merchant_id", "feature", "limit", "period_start"}
    assert metadata["merchant_id"] is None
    assert metadata["feature"] == GLOBAL_QUOTA_FEATURE
    assert metadata["limit"] == 250
    assert metadata["period_start"] == quota_period()[0].isoformat()
    serialized = json.dumps(metadata)
    assert "sk-secret-never-exposed" not in serialized
    assert "authorization" not in serialized.lower()


def test_global_feature_limit_is_reported_as_global_scope(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-global@example.com")
    response = raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": None, "feature": GLOBAL_QUOTA_FEATURE, "limit": 100},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scope"] == "global"
    assert body["merchant_id"] is None
    assert body["limit"] == 100
    quotas = raw_client.get("/api/admin/ai-quotas", headers=headers).json()["quotas"]
    global_quotas = [item for item in quotas if item["feature"] == GLOBAL_QUOTA_FEATURE]
    assert len(global_quotas) == 1
    assert global_quotas[0]["scope"] == "global"
    assert global_quotas[0]["remaining"] == 100


def test_quota_period_change_creates_fresh_counter_without_deleting_history(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-period@example.com")
    old_start, old_end, old_tz = quota_period(
        now=datetime(2020, 1, 15, tzinfo=timezone.utc)
    )
    previous = AIQuota(
        merchant_id="merchant-old",
        feature="extract_sale",
        limit=5,
        used=50,
        period_start=old_start,
        period_end=old_end,
        period_timezone=old_tz,
    )
    db_session.add(previous)
    db_session.commit()

    response = raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": "merchant-old", "feature": "extract_sale", "limit": 3},
    )
    assert response.status_code == 200, response.text
    assert response.json()["used"] == 0
    assert response.json()["remaining"] == 3

    quotas = raw_client.get("/api/admin/ai-quotas", headers=headers).json()["quotas"]
    assert len(quotas) == 1
    current = quotas[0]
    assert current["used"] == 0
    assert current["period_start"] == quota_period()[0].isoformat()
    # L'ancien compteur reste intact dans la base, mais n'est plus un réglage actif.
    db_session.refresh(previous)
    assert previous.used == 50


def test_all_exceeded_scopes_are_visible_to_admin(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-alerts@example.com")
    db_session.add(
        AIQuota(
            merchant_id="",
            feature=GLOBAL_QUOTA_FEATURE,
            limit=10,
            used=10,
        )
    )
    db_session.add(
        AIQuota(
            merchant_id="merchant-1",
            feature=GLOBAL_QUOTA_FEATURE,
            limit=5,
            used=5,
        )
    )
    db_session.add(
        AIQuota(merchant_id="merchant-2", feature="extract_sale", limit=2, used=3)
    )
    db_session.commit()

    body = raw_client.get("/api/admin/ai-quotas", headers=headers).json()
    alerts = {
        (item["merchant_id"], item["feature"]): item for item in body["alerts"]
    }
    assert set(alerts) == {
        (None, GLOBAL_QUOTA_FEATURE),
        ("merchant-1", GLOBAL_QUOTA_FEATURE),
        ("merchant-2", "extract_sale"),
    }
    assert all(item["type"] == "quota_exceeded" for item in alerts.values())
    assert alerts[(None, GLOBAL_QUOTA_FEATURE)]["used"] == 10
    assert alerts[("merchant-1", GLOBAL_QUOTA_FEATURE)]["used"] == 5
    assert alerts[("merchant-2", "extract_sale")]["used"] == 3

    usage_alerts = raw_client.get(
        "/api/admin/analytics/ai-usage", headers=headers
    ).json()["alerts"]
    assert len(usage_alerts) == 3


def test_multi_tenant_quota_updates_are_isolated(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-isolation@example.com")
    first = raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": "merchant-a", "feature": "extract_sale", "limit": 4},
    )
    second = raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": "merchant-b", "feature": "extract_sale", "limit": 9},
    )
    assert first.status_code == 200 and second.status_code == 200
    again = raw_client.patch(
        "/api/admin/ai-quotas",
        headers=headers,
        json={"merchant_id": "merchant-a", "feature": "extract_sale", "limit": 7},
    )
    assert again.status_code == 200, again.text

    quotas = raw_client.get("/api/admin/ai-quotas", headers=headers).json()["quotas"]
    limits = {(item["merchant_id"], item["feature"]): item["limit"] for item in quotas}
    assert limits[("merchant-a", "extract_sale")] == 7
    assert limits[("merchant-b", "extract_sale")] == 9
    global_quotas = [item for item in quotas if item["merchant_id"] is None]
    assert global_quotas == []


def test_admin_ai_usage_endpoints_require_admin_permission(client):
    # `client` est authentifié comme commerçant : aucun accès au pilotage IA.
    usage = client.get("/api/admin/analytics/ai-usage")
    quotas = client.get("/api/admin/ai-quotas")
    assert usage.status_code in (401, 403)
    assert quotas.status_code in (401, 403)


def test_admin_ai_usage_endpoints_validate_days(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.admin-days@example.com")
    for path in ("/api/admin/analytics/ai-usage", "/api/admin/ai-quotas"):
        assert raw_client.get(f"{path}?days=0", headers=headers).status_code == 422
        assert raw_client.get(f"{path}?days=366", headers=headers).status_code == 422


def test_admin_ai_budgets_require_admin_permission(client):
    usage = client.get("/api/admin/ai-budgets")
    assert usage.status_code in (401, 403)


def test_admin_ai_budgets_endpoints_work_for_super_admin(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session, "aicost.budget-admin@example.com")
    put = raw_client.put(
        "/api/admin/ai-budgets",
        headers=headers,
        json={
            "scope_type": "global",
            "limit_amount": 10,
            "currency": "USD",
            "warning_threshold_percent": 70,
            "critical_threshold_percent": 90,
            "block_on_exceed": True,
        },
    )
    assert put.status_code == 200, put.text
    assert put.json()["limit_amount"] == 10
    get = raw_client.get("/api/admin/ai-budgets", headers=headers)
    assert get.status_code == 200, get.text
    assert len(get.json()["budgets"]) >= 1


def test_admin_ai_budgets_write_requires_settings_write(raw_client, db_session):
    headers, _ = _plain_admin_headers(raw_client, db_session, "aicost.budget-limited@example.com")
    resp = raw_client.put(
        "/api/admin/ai-budgets",
        headers=headers,
        json={"scope_type": "global", "limit_amount": 1, "currency": "USD"},
    )
    assert resp.status_code in (401, 403)
