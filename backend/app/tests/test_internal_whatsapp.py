import json

from app.models.merchant import Business, User


def _configure_gateway(monkeypatch, *, enabled=True, token="test-internal-token-long-enough-32"):
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "baileys_internal_enabled", enabled, raising=False)
    monkeypatch.setattr(settings, "baileys_internal_token", token, raising=False)
    return settings


def test_internal_whatsapp_rejects_missing_or_invalid_token(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    payload = {
        "from_number": "22890000001",
        "external_message_id": "BAE5-message-0001",
        "text": "Bonjour BizSense",
    }

    assert raw_client.post("/api/internal/whatsapp/turn", json=payload).status_code == 401
    assert raw_client.post(
        "/api/internal/whatsapp/turn",
        json=payload,
        headers={"X-BizSense-Internal-Token": "incorrect"},
    ).status_code == 401


def test_internal_whatsapp_rejects_token_reused_from_proxy(raw_client, monkeypatch):
    settings = _configure_gateway(monkeypatch)
    monkeypatch.setattr(settings, "proxy_shared_secret", "test-internal-token-long-enough-32")
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-token-reuse-001",
            "text": "Bonjour BizSense",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 503
    assert "token" not in response.text.lower()


def test_internal_whatsapp_is_closed_without_kill_switch(raw_client, monkeypatch):
    _configure_gateway(monkeypatch, enabled=False)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-message-0001",
            "text": "Bonjour BizSense",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 404


def test_internal_whatsapp_maps_sender_on_server_and_uses_pipeline(
    raw_client, auth_context, db_session, monkeypatch
):
    from app.api.routes import internal_whatsapp
    from app.core.config import get_settings

    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    calls = {}

    async def fake_process(db, **kwargs):
        calls.update(kwargs)
        class Result:
            outbound_messages = []
        return Result()

    monkeypatch.setattr(internal_whatsapp, "process_inbound_message", fake_process)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-message-0002",
            "text": "Bonjour BizSense",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 200, response.text
    assert calls["authenticated_user"].id == user.id
    assert calls["conversation"].business_id == business.id
    assert calls["payload"].from_number == "22890000001"


def test_internal_whatsapp_allows_production_with_long_token_and_mapping(
    raw_client, auth_context, db_session, monkeypatch
):
    """Production : gateway Baileys accepté uniquement avec jeton dédié long
    (48+) et mapping explicite par numéro — même logique métier qu'en wa-test."""
    from app.api.routes import internal_whatsapp

    settings = _configure_gateway(monkeypatch, token="p" * 64)
    monkeypatch.setattr(settings, "app_env", "production", raising=False)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    calls = {}

    async def fake_process(db, **kwargs):
        calls.update(kwargs)

        class Result:
            outbound_messages = []

        return Result()

    monkeypatch.setattr(internal_whatsapp, "process_inbound_message", fake_process)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-prod-0001",
            "text": "Bonjour BizSense",
        },
        headers={"X-BizSense-Internal-Token": "p" * 64},
    )

    assert response.status_code == 200, response.text
    assert calls["conversation"].business_id == business.id


def test_internal_whatsapp_rejects_production_with_short_token(raw_client, monkeypatch):
    """Production : un jeton de moins de 48 caractères reste refusé (404)."""
    settings = _configure_gateway(monkeypatch)  # jeton de test court (35 car.)
    monkeypatch.setattr(settings, "app_env", "production", raising=False)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-prod-0002",
            "text": "Bonjour BizSense",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 404


def test_internal_whatsapp_rejects_gateway_supplied_business_id(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-message-0003",
            "text": "Bonjour BizSense",
            "business_id": "attacker-controlled",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 422


def test_internal_whatsapp_onboards_unmapped_sender(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000099",
            "external_message_id": "BAE5-message-0004",
            "text": "Créer mon compte",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 200
    assert response.json()["messages"]


def test_internal_whatsapp_duplicate_message_is_not_reprocessed(
    raw_client, auth_context, db_session, monkeypatch
):
    from app.core.config import get_settings

    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    payload = {
        "from_number": "22890000001",
        "external_message_id": "BAE5-duplicate-0001",
        "text": "Bonjour BizSense",
    }
    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}

    first = raw_client.post("/api/internal/whatsapp/turn", json=payload, headers=headers)
    second = raw_client.post("/api/internal/whatsapp/turn", json=payload, headers=headers)

    assert first.status_code == second.status_code == 200
    assert first.json()["messages"]
    assert second.json() == {"messages": [], "duplicate": True}


def test_internal_whatsapp_rejects_business_owned_by_another_user(
    raw_client, auth_context, db_session, monkeypatch
):
    from app.core.config import get_settings

    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    other_user = User(display_name="Other demo", is_active=True, is_verified=True)
    db_session.add(other_user)
    db_session.flush()
    other_business = Business(owner_user_id=other_user.id, name="Other demo business")
    db_session.add(other_business)
    db_session.commit()
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": other_business.id}}),
    )

    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-cross-tenant-001",
            "text": "Bonjour BizSense",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )

    assert response.status_code == 403


def test_internal_whatsapp_rejects_malformed_phone(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}
    cases = ["123", "abc", "12345678901234567", "+00000000", "22890000001x"]
    for phone in cases:
        response = raw_client.post(
            "/api/internal/whatsapp/turn",
            json={"from_number": phone, "external_message_id": "BAE5-malformed-001", "text": "Bonjour"},
            headers=headers,
        )
        assert response.status_code == 422, f"phone={phone!r} got {response.status_code}"


def test_internal_whatsapp_rejects_empty_text(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={"from_number": "22890000001", "external_message_id": "BAE5-empty-001", "text": "   "},
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )
    assert response.status_code == 422


def test_internal_whatsapp_rejects_oversized_body(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-big-001",
            "text": "x" * 4097,
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )
    assert response.status_code == 422


def test_internal_whatsapp_rate_limits_sender(raw_client, auth_context, db_session, monkeypatch):
    from app.core.config import get_settings

    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    monkeypatch.setattr(settings, "baileys_rate_limit_per_minute", 2)
    from app.api.routes import internal_whatsapp

    internal_whatsapp._rate_limiter.max_attempts = 2
    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}
    statuses = []
    for i in range(4):
        r = raw_client.post(
            "/api/internal/whatsapp/turn",
            json={
                "from_number": "22890000001",
                "external_message_id": f"BAE5-rl-{i}",
                "text": "Bonjour",
            },
            headers=headers,
        )
        statuses.append(r.status_code)
    assert 429 in statuses, f"no 429 in {statuses}"


def test_internal_whatsapp_multiple_unknown_senders_onboard(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}
    for i, phone in enumerate(["22890000011", "22890000022", "22890000033"]):
        response = raw_client.post(
            "/api/internal/whatsapp/turn",
            json={
                "from_number": phone,
                "external_message_id": f"BAE5-multi-{i}",
                "text": "Bonjour, je veux créer mon compte",
            },
            headers=headers,
        )
        assert response.status_code == 200, f"phone={phone} got {response.status_code}: {response.text[:200]}"
        assert response.json().get("messages"), f"no messages for {phone}"


def test_internal_whatsapp_sale_flow_confirms_before_writing(
    client, auth_context, db_session, monkeypatch
):
    """Scénario cible : « J'ai vendu 25 000 FCFA » -> récap + confirmation -> vente."""
    from sqlalchemy import select

    from app.api.routes import internal_whatsapp
    from app.core.config import get_settings
    from app.models.finance import Transaction
    from app.models.sales import Sale

    # Le test de débit est couvert séparément ; ici on isole le flux métier.
    monkeypatch.setattr(internal_whatsapp._ip_limiter, "consume", lambda *a, **k: False)
    monkeypatch.setattr(internal_whatsapp._rate_limiter, "consume", lambda *a, **k: False)
    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}

    def send(text: str, message_id: str):
        return client.post(
            "/api/internal/whatsapp/turn",
            json={"from_number": "22890000001", "external_message_id": message_id, "text": text},
            headers=headers,
        )

    first = send("J'ai vendu 25 000 FCFA", "BAE5-sale-25000-001")
    assert first.status_code == 200, first.text
    # Le bot demande d'abord le mode d'encaissement avant de présenter le récap.
    clarify = send("cash", "BAE5-sale-25000-002")
    assert clarify.status_code == 200, clarify.text
    bodies = [m.get("body", "") for m in clarify.json()["messages"]]
    joined = "\n".join(bodies)
    assert "25 000" in joined or "25000" in joined, joined
    assert "confirm" in joined.lower(), joined
    # Aucune écriture avant la confirmation explicite.
    assert db_session.execute(select(Sale)).scalars().all() == []
    assert db_session.execute(select(Transaction)).scalars().all() == []

    second = send("1", "BAE5-sale-25000-003")
    assert second.status_code == 200, second.text
    # Vente générique sans produit : enregistrée comme opération financière.
    transactions = db_session.execute(select(Transaction)).scalars().all()
    assert len(transactions) == 1, (second.text, second.json())
    assert int(transactions[0].amount) == 25_000


def _audio_headers():
    return {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}


def _post_audio(client, *, message_id="BAE5-audio-0001", headers=None, **overrides):
    data = {
        "from_number": "22890000001",
        "external_message_id": message_id,
        "media_duration_seconds": "3",
    }
    data.update(overrides)
    files = {"audio": ("note.ogg", b"fake-ogg-bytes", "audio/ogg; codecs=opus")}
    return client.post(
        "/api/internal/whatsapp/audio-turn",
        data=data,
        files=files,
        headers=headers if headers is not None else _audio_headers(),
    )


def test_internal_whatsapp_audio_turn_requires_token(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    assert _post_audio(raw_client, headers={}).status_code == 401


def test_internal_whatsapp_audio_turn_passes_audio_to_processor(
    raw_client, auth_context, db_session, monkeypatch
):
    from app.api.routes import internal_whatsapp
    from app.core.config import get_settings
    from app.models.enums import MessageType

    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    sentinel_provider = object()
    monkeypatch.setattr(
        internal_whatsapp, "get_transcription_provider", lambda: sentinel_provider
    )
    calls = {}

    async def fake_process(db, **kwargs):
        calls.update(kwargs)

        class Result:
            duplicate = False

        return Result()

    monkeypatch.setattr(internal_whatsapp, "process_inbound_message", fake_process)
    response = _post_audio(raw_client)
    assert response.status_code == 200, response.text
    assert calls["authenticated_user"].id == user.id
    assert calls["transcription_provider"] is sentinel_provider
    assert calls["audio_bytes_override"] == b"fake-ogg-bytes"
    payload = calls["payload"]
    assert payload.message_type == MessageType.AUDIO
    assert payload.media_mime_type == "audio/ogg"
    assert payload.media_size_bytes == len(b"fake-ogg-bytes")
    assert payload.media_duration_seconds == 3.0

    # Un webm d'enregistreur (video/webm) est normalisé en audio/webm.
    calls.clear()
    webm_response = raw_client.post(
        "/api/internal/whatsapp/audio-turn",
        data={
            "from_number": "22890000001",
            "external_message_id": "BAE5-audio-webm-001",
        },
        files={"audio": ("note.webm", b"fake-webm-bytes", "video/webm")},
        headers=_audio_headers(),
    )
    assert webm_response.status_code == 200, webm_response.text
    assert calls["payload"].media_mime_type == "audio/webm"

    # Un client en octet-stream est rattrapé par l'extension du fichier.
    calls.clear()
    octet_response = raw_client.post(
        "/api/internal/whatsapp/audio-turn",
        data={
            "from_number": "22890000001",
            "external_message_id": "BAE5-audio-octet-001",
        },
        files={"audio": ("note.ogg", b"fake-ogg-bytes", "application/octet-stream")},
        headers=_audio_headers(),
    )
    assert octet_response.status_code == 200, octet_response.text
    assert calls["payload"].media_mime_type == "audio/ogg"


def test_internal_whatsapp_audio_turn_simulated_transcription_preview(
    client, auth_context, db_session, monkeypatch
):
    from app.api.routes import internal_whatsapp
    from app.core.config import get_settings

    monkeypatch.setattr(internal_whatsapp._ip_limiter, "consume", lambda *a, **k: False)
    monkeypatch.setattr(internal_whatsapp._rate_limiter, "consume", lambda *a, **k: False)
    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    monkeypatch.setattr(settings, "transcription_provider", "simulated", raising=False)
    monkeypatch.setattr(
        settings,
        "transcription_simulated_text",
        "J'ai payé 5000 FCFA de transport en espèces.",
        raising=False,
    )
    response = _post_audio(client, message_id="BAE5-audio-sim-001")
    assert response.status_code == 200, response.text
    joined = "\n".join(m.get("body", "") for m in response.json()["messages"])
    assert "transport" in joined.lower(), joined
    # Aucune écriture avant confirmation explicite.
    from sqlalchemy import select

    from app.models.finance import Transaction

    assert db_session.execute(select(Transaction)).scalars().all() == []


def test_proactive_sweep_requires_token(raw_client, monkeypatch):
    _configure_gateway(monkeypatch)
    assert raw_client.post("/api/internal/whatsapp/proactive-sweep", json={}).status_code == 401
    assert raw_client.post(
        "/api/internal/whatsapp/proactive-sweep",
        json={},
        headers={"X-BizSense-Internal-Token": "incorrect"},
    ).status_code == 401


def test_proactive_sweep_force_creates_daily_recap_once(raw_client, db_session, auth_context, monkeypatch):
    """Balayage forcé : un seul bilan quotidien créé, le second passage déduplique."""
    from datetime import datetime, time, timezone

    from sqlalchemy import select

    from app.core.config import get_settings
    from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
    from app.models.finance import Transaction
    from app.models.intelligence import BusinessNotification
    from app.models.merchant import FinancialAccount
    from app.services.whatsapp_proactive_engine import (
        reset_recap_sweep_state,
        set_whatsapp_proactive_consent,
    )

    settings = _configure_gateway(monkeypatch)
    monkeypatch.setattr(settings, "whatsapp_recap_enabled", True, raising=False)
    monkeypatch.setattr(settings, "whatsapp_recap_weekly_enabled", False, raising=False)
    business_id = auth_context["business_id"]
    now = datetime.now(timezone.utc)
    # Même forme que _seed_activity (test_mission13) : le rapport lit les ventes
    # depuis les tables Sale, pas les transactions brutes.
    from decimal import Decimal

    from app.models.enums import SaleStatus
    from app.models.sales import Sale, SaleLine

    when = datetime.combine(now.date(), time(12, 0), tzinfo=timezone.utc)
    sale = Sale(
        business_id=business_id,
        status=SaleStatus.CONFIRMED,
        sale_date=when,
        subtotal=2000,
        total_amount=2000,
        amount_paid=2000,
        amount_due=0,
        payment_method="cash",
    )
    db_session.add(sale)
    db_session.flush()
    db_session.add(
        SaleLine(
            business_id=business_id,
            sale_id=sale.id,
            description="Sac de riz",
            quantity=Decimal("1"),
            unit="sac",
            unit_price=2000,
            line_total=2000,
        )
    )
    db_session.add(
        Transaction(
            business_id=business_id,
            type=TransactionType.EXPENSE,
            status=TransactionStatus.CONFIRMED,
            amount=500,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            category="transport",
            description="transport",
            occurred_at=when,
        )
    )
    set_whatsapp_proactive_consent(db_session, business_id, True)
    db_session.commit()
    reset_recap_sweep_state()

    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}
    first = raw_client.post(
        "/api/internal/whatsapp/proactive-sweep", json={"force": True}, headers=headers
    )
    assert first.status_code == 200, first.text
    assert first.json()["recaps_created"] >= 1

    daily = db_session.execute(
        select(BusinessNotification).where(
            BusinessNotification.business_id == business_id,
            BusinessNotification.dedup_key.startswith("recap:daily:"),
        )
    ).scalars().all()
    assert len(daily) == 1

    second = raw_client.post(
        "/api/internal/whatsapp/proactive-sweep", json={"force": True}, headers=headers
    )
    assert second.status_code == 200, second.text
    assert second.json()["recaps_created"] == 0


def test_notification_sender_prefers_baileys_gateway(monkeypatch):
    """Gateway Baileys configurée : les notifications partent en texte libre
    via /send, jamais via un template Meta."""
    from types import SimpleNamespace

    import app.messaging.baileys as baileys_mod
    from app.core.config import get_settings
    from app.services.notification_worker import build_whatsapp_sender

    captured = {}

    class FakeBaileysProvider:
        def __init__(self, base_url=None, token=None, **_kwargs):
            captured["base_url"] = base_url
            captured["token"] = token

        async def send_text(self, to, body, metadata=None):
            captured["to"] = to
            captured["body"] = body
            return {"accepted": True, "external_message_id": "ext-1"}

    monkeypatch.setattr(baileys_mod, "BaileysGatewayProvider", FakeBaileysProvider)
    settings = get_settings()
    monkeypatch.setattr(settings, "baileys_internal_enabled", True, raising=False)
    monkeypatch.setattr(settings, "baileys_gateway_url", "https://gateway.example.com", raising=False)
    monkeypatch.setattr(settings, "baileys_internal_token", "t" * 64, raising=False)

    sender = build_whatsapp_sender()
    notification = SimpleNamespace(
        title="Bilan du jour",
        body="Chiffre d'affaires : 2 000 FCFA",
        data_json='{"whatsapp_template":"do_not_use"}',
    )
    result = sender(notification, "22890000000")
    assert captured["to"] == "22890000000"
    assert "Bilan du jour" in captured["body"]
    assert result["external_message_id"] == "ext-1"


def test_filter_menu_is_interactive_with_period_and_product_rows(
    raw_client, auth_context, db_session, monkeypatch
):
    """Menu « Consulter mes chiffres » : liste interactive avec filtres période/produit."""
    from app.core.config import get_settings

    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    response = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-filter-menu-01",
            "text": "menu:5",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )
    assert response.status_code == 200, response.text
    messages = response.json()["messages"]
    interactive = next((m for m in messages if m.get("kind") == "interactive"), None)
    assert interactive is not None
    row_ids = [
        row["id"]
        for section in interactive["interactive"]["sections"]
        for row in section["rows"]
    ]
    assert "filter:period:today" in row_ids
    assert "filter:period:week" in row_ids
    assert "filter:stock" in row_ids

    follow = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-filter-week-01",
            "text": "filter:period:week",
        },
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )
    assert follow.status_code == 200, follow.text
    joined = "\n".join(m.get("body", "") for m in follow.json()["messages"])
    assert "semaine" in joined.lower()


def test_language_and_reminders_menus_are_interactive(
    raw_client, auth_context, db_session, monkeypatch
):
    """Menu 9 = liste sélective de langue ; menu 10 = rappels à boutons."""
    from app.api.routes import internal_whatsapp

    # Quatre tours dans la même minute : on isole du limiteur (testé ailleurs).
    monkeypatch.setattr(internal_whatsapp._ip_limiter, "consume", lambda *a, **k: False)
    monkeypatch.setattr(internal_whatsapp._rate_limiter, "consume", lambda *a, **k: False)
    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )

    def turn(text, external_id):
        response = raw_client.post(
            "/api/internal/whatsapp/turn",
            json={"from_number": "22890000001", "external_message_id": external_id, "text": text},
            headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
        )
        assert response.status_code == 200, response.text
        return response.json()["messages"]

    def row_ids(messages):
        interactive = next((m for m in messages if m.get("kind") == "interactive"), None)
        assert interactive is not None
        return [
            row["id"]
            for section in interactive["interactive"]["sections"]
            for row in section["rows"]
        ]

    lang_ids = row_ids(turn("menu:9", "BAE6-lang-menu-01"))
    assert "lang:fr" in lang_ids
    assert "lang:en" in lang_ids
    assert "lang:mina" in lang_ids
    assert "menu:back" in lang_ids

    lang_follow = turn("lang:fr", "BAE6-lang-fr-01")
    joined_fr = "\n".join(m.get("body", "") for m in lang_follow)
    assert "français" in joined_fr

    remind_ids = row_ids(turn("menu:10", "BAE6-remind-menu-01"))
    assert "remind:on" in remind_ids
    assert "remind:off" in remind_ids
    assert "remind:status" in remind_ids
    assert "remind:receivables" in remind_ids

    remind_follow = turn("remind:on", "BAE6-remind-on-01")
    joined_on = "\n".join(m.get("body", "") for m in remind_follow)
    assert "Rappels activés" in joined_on


def test_turn_text_length_boundary(raw_client, monkeypatch):
    # WA-1 : limite harmonisée gateway/backend à 4096 caractères. Au-delà,
    # rejet explicite 422 — jamais de troncature silencieuse d'un message.
    _configure_gateway(monkeypatch)
    headers = {"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"}
    ok = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-limit-4096",
            "text": "a" * 4096,
        },
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    too_long = raw_client.post(
        "/api/internal/whatsapp/turn",
        json={
            "from_number": "22890000001",
            "external_message_id": "BAE5-limit-4097",
            "text": "a" * 4097,
        },
        headers=headers,
    )
    assert too_long.status_code == 422


def test_document_turn_extracts_then_proposes_preview(raw_client, auth_context, db_session, monkeypatch):
    """PDF facture simulée : le texte extrait suit le pipeline normal
    (proposition + aperçu, aucune écriture avant confirmation)."""
    settings = _configure_gateway(monkeypatch)
    user = db_session.get(User, auth_context["user"]["id"])
    business = db_session.get(Business, auth_context["business_id"])
    monkeypatch.setattr(
        settings,
        "baileys_demo_mappings_json",
        json.dumps({"22890000001": {"user_id": user.id, "business_id": business.id}}),
    )
    monkeypatch.setattr(
        "app.services.document_extraction.extract_document_text",
        lambda data, mime_type="", filename="": "acheté 10 sacs de riz à 4000, total 40000 payé cash",
    )
    response = raw_client.post(
        "/api/internal/whatsapp/document-turn",
        data={
            "from_number": "22890000001",
            "external_message_id": "BAE5-doc-facture-001",
        },
        files={"document": ("facture.pdf", b"%PDF-fake", "application/pdf")},
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )
    assert response.status_code == 200, response.text
    messages = response.json()["messages"]
    joined = "\n".join(m.get("body", "") for m in messages)
    assert "40 000" in joined
    assert "Confirmer" in joined or any(m.get("kind") == "interactive" for m in messages)


def test_document_turn_extraction_failure_replies_explicitly(raw_client, monkeypatch):
    from app.services.document_extraction import DocumentExtractionError

    _configure_gateway(monkeypatch)

    def _fail(data, mime_type="", filename=""):
        raise DocumentExtractionError("aucun_texte", "Je n'ai trouvé aucun texte lisible dans ce PDF.")

    monkeypatch.setattr(
        "app.services.document_extraction.extract_document_text", _fail
    )
    response = raw_client.post(
        "/api/internal/whatsapp/document-turn",
        data={
            "from_number": "22890000001",
            "external_message_id": "BAE5-doc-illisible-001",
        },
        files={"document": ("photo.jpg", b"\xff\xd8\xff-fake", "image/jpeg")},
        headers={"X-BizSense-Internal-Token": "test-internal-token-long-enough-32"},
    )
    assert response.status_code == 200, response.text
    messages = response.json()["messages"]
    assert any("aucun texte lisible" in m.get("body", "") for m in messages)
