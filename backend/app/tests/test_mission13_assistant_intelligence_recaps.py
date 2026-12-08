"""Mission 13 — assistant intelligent (Claude Haiku 5.5) et relances bilan.

Deux garanties sont vérifiées ici :

1. le planificateur conversationnel Claude Haiku 5.5 est réellement branché
   (canal WhatsApp et canal web) et s'active dès qu'une clé existe, sans
   jamais tenter d'appel sans clé ni autoriser un modèle hors liste blanche ;
2. les relances « bilan du jour » et « bilan de la semaine » sont générées
   par le worker à partir des rapports backend, avec consentement explicite,
   sans doublon et sans jamais inventer de chiffre.

Aucun appel réseau réel : les doubles de test remplacent le planificateur.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.models.conversation import Conversation
from app.models.enums import (
    PaymentMethod,
    SaleStatus,
    TransactionStatus,
    TransactionType,
)
from app.models.finance import Transaction
from app.models.intelligence import BusinessNotification
from app.models.sales import Sale, SaleLine
from app.services import conversation_orchestrator as orchestrator
from app.services import message_processor as message_processor_module
from app.services.ai_gateway import registry as model_registry
from app.services.answer_composer import build_answer_composer
from app.services.conversation_planner import (
    ConversationPlan,
    ConversationPlannerError,
    build_conversation_planner,
)
from app.services.conversation_tools import ToolCall
from app.services.financial_calendar import business_timezone
from app.services.notification_worker import run_worker_batch
from app.services.whatsapp_proactive_engine import (
    build_daily_recap,
    build_weekly_recap,
    generate_scheduled_recaps,
    reset_recap_sweep_state,
    set_whatsapp_proactive_consent,
)

PLANNER_MODEL = "anthropic/claude-haiku-5-5"


def _settings(**values) -> Settings:
    return Settings(_env_file=None, **values)


# --------------------------------------------------------------------------- #
# 1. Activation de Claude Haiku 5.5
# --------------------------------------------------------------------------- #


def test_planner_auto_activates_as_soon_as_key_exists():
    settings = _settings(
        conversation_planner_provider="auto",
        rodium_api_key="test-key",
        conversation_planner_model=PLANNER_MODEL,
    )
    assert build_conversation_planner(settings) is not None
    assert build_answer_composer(settings) is not None


def test_planner_auto_without_key_never_attempts_a_call():
    settings = _settings(
        conversation_planner_provider="auto",
        rodium_api_key="",
        conversation_planner_model=PLANNER_MODEL,
    )
    assert build_conversation_planner(settings) is None
    assert build_answer_composer(settings) is None


def test_planner_none_disables_explicitly_even_with_a_key():
    settings = _settings(
        conversation_planner_provider="none",
        rodium_api_key="test-key",
        conversation_planner_model=PLANNER_MODEL,
    )
    assert build_conversation_planner(settings) is None
    assert build_answer_composer(settings) is None


def test_gateway_refuses_every_model_without_explicit_allowlist(monkeypatch):
    # Politique du dépôt conservée : liste blanche vide = aucun appel possible.
    monkeypatch.setattr(model_registry, "get_settings", lambda: _settings())
    assert model_registry.model_is_allowed("rodium", PLANNER_MODEL) is False


def test_gateway_allows_only_the_pinned_conversation_model(monkeypatch):
    monkeypatch.setattr(
        model_registry,
        "get_settings",
        lambda: _settings(ai_gateway_allowed_models=f"rodium:{PLANNER_MODEL}"),
    )
    assert model_registry.model_is_allowed("rodium", PLANNER_MODEL) is True
    # Échec fermé conservé : tout autre modèle reste refusé.
    assert model_registry.model_is_allowed("rodium", "openai/gpt-4o-mini") is False
    assert model_registry.model_is_allowed("groq", "whisper-large-v3") is False


def test_startup_reports_the_assistant_state_without_leaking_the_key(
    monkeypatch, caplog
):
    from app.main import _log_assistant_configuration

    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: _settings(
            conversation_planner_provider="auto",
            rodium_api_key="secret-value",
            conversation_planner_model=PLANNER_MODEL,
            ai_gateway_allowed_models=f"rodium:{PLANNER_MODEL}",
        ),
    )
    monkeypatch.setattr(
        model_registry, "get_settings", lambda: _settings(ai_gateway_allowed_models=f"rodium:{PLANNER_MODEL}")
    )
    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: _settings(
            conversation_planner_provider="auto",
            rodium_api_key="secret-value",
            conversation_planner_model=PLANNER_MODEL,
            ai_gateway_allowed_models=f"rodium:{PLANNER_MODEL}",
        ),
    )

    with caplog.at_level("INFO"):
        _log_assistant_configuration()

    logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "active=yes" in logs
    assert "api_key=set" in logs
    assert "secret-value" not in logs


def test_startup_warns_when_the_gateway_blocks_the_assistant(monkeypatch, caplog):
    from app.main import _log_assistant_configuration

    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: _settings(
            conversation_planner_provider="auto",
            rodium_api_key="secret-value",
            conversation_planner_model=PLANNER_MODEL,
            ai_gateway_allowed_models="",
        ),
    )
    monkeypatch.setattr(model_registry, "get_settings", lambda: _settings())

    with caplog.at_level("INFO"):
        _log_assistant_configuration()

    logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "active=no" in logs
    assert "AI_GATEWAY_ALLOWED_MODELS" in logs


# --------------------------------------------------------------------------- #
# 2. Le planificateur est consulté sur WhatsApp et sur le web
# --------------------------------------------------------------------------- #


def _sim(client, number: str, text: str):
    payload = {"from_number": number, "text": text}
    response = client.post("/api/simulate/whatsapp", json=payload)
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return response, messages[0]["body_text"]


def test_whatsapp_question_is_answered_by_the_planner(client, monkeypatch):
    marker = "M13 · question comprise par le planificateur Claude Haiku 5.5"

    async def _fake_planner(db, **kwargs):
        return marker

    monkeypatch.setattr(
        message_processor_module, "run_conversation_planner", _fake_planner
    )
    _sim(client, "+22891000001", "Bonjour")
    _, body = _sim(
        client, "+22891000001", "Explique-moi pourquoi ma caisse baisse cette semaine"
    )
    assert marker in body


def test_web_question_is_answered_by_the_planner(client, monkeypatch):
    marker = "M13 · réponse du planificateur sur le canal web"

    async def _fake_planner(db, **kwargs):
        return marker

    monkeypatch.setattr(
        message_processor_module, "run_conversation_planner", _fake_planner
    )
    response = client.post(
        "/api/assistant/text/turn", json={"text": "Bonjour, comment va mon commerce ?"}
    )
    assert response.status_code == 200, response.text
    assert marker in response.json()["reply"]


class _WriteIntentPlanner:
    async def plan(self, **_kwargs) -> ConversationPlan:
        return ConversationPlan(
            intent="record_sale",
            tool_calls=[],
            needs_clarification=False,
            confidence=0.9,
            response_mode="short",
        )


def test_write_intent_stays_with_the_deterministic_confirmation_flow(
    client, db_session, monkeypatch
):
    _sim(client, "+22891000002", "Bonjour")
    conversation = db_session.execute(select(Conversation)).scalars().first()
    assert conversation is not None

    fake = _WriteIntentPlanner()
    monkeypatch.setattr(
        orchestrator, "build_conversation_planner", lambda settings=None: fake
    )
    answer = asyncio.run(
        orchestrator.run_conversation_planner(
            db_session,
            business_id=conversation.business_id,
            conversation=conversation,
            text="J'ai vendu 2 sacs de riz à 5 000 francs",
            locale="fr",
            user=None,
            correlation_id="m13-write",
            source_message_id=None,
        )
    )
    # Le plan ne répond rien : l'aperçu + confirmation restent la seule voie.
    assert answer is None


class _FailingPlanner:
    async def plan(self, **_kwargs) -> ConversationPlan:
        raise ConversationPlannerError("indisponible")


def test_planner_failure_falls_back_to_deterministic_pipeline(client, monkeypatch):
    marker = "M13 · repli déterministe"

    # Le vrai orchestrateur est conservé : il attrape l'échec du planificateur
    # et renvoie None, ce qui laisse le pipeline déterministe répondre.
    monkeypatch.setattr(
        orchestrator, "build_conversation_planner", lambda settings=None: _FailingPlanner()
    )
    monkeypatch.setattr(
        message_processor_module, "_consultation_answer", lambda *a, **k: marker
    )
    _sim(client, "+22891000003", "Bonjour")
    _, body = _sim(client, "+22891000003", "Combien ai-je vendu cette semaine ?")
    assert marker in body


# --------------------------------------------------------------------------- #
# 3. Relances : bilan du jour et bilan de la semaine
# --------------------------------------------------------------------------- #


def _seed_activity(db, business_id: str, when: datetime) -> None:
    sale = Sale(
        business_id=business_id,
        status=SaleStatus.CONFIRMED,
        sale_date=when,
        subtotal=30000,
        total_amount=30000,
        amount_paid=30000,
        amount_due=0,
        payment_method="cash",
    )
    db.add(sale)
    db.flush()
    db.add(
        SaleLine(
            business_id=business_id,
            sale_id=sale.id,
            description="Sac d'eau 25 kg",
            quantity=Decimal("1"),
            unit="sac",
            unit_price=30000,
            line_total=30000,
        )
    )
    db.add(
        Transaction(
            business_id=business_id,
            type=TransactionType.EXPENSE,
            status=TransactionStatus.CONFIRMED,
            amount=3000,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            category="transport",
            description="transport",
            occurred_at=when,
        )
    )
    db.commit()


def _local_monday_noon(business) -> datetime:
    tz = business_timezone(business)
    today = datetime.now(tz).date()
    monday = today - timedelta(days=today.weekday())
    return datetime(monday.year, monday.month, monday.day, 12, 0, tzinfo=tz)


def test_daily_recap_uses_backend_figures(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_activity(db_session, business_id, datetime.now(timezone.utc))

    text, activity = build_daily_recap(db_session, business_id=business_id)
    assert activity is True
    assert "Bilan du jour" in text
    assert "30000" in text or "30 000" in text
    assert "créances" in text.lower()


def test_daily_recap_is_honest_without_activity(client, db_session, auth_context):
    text, activity = build_daily_recap(
        db_session, business_id=auth_context["business_id"]
    )
    assert activity is False
    assert "aucune vente" in text
    assert "Rien n'est inventé" in text


def test_weekly_recap_summarises_the_week(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    from app.models.merchant import Business

    business = db_session.get(Business, business_id)
    monday_noon = _local_monday_noon(business)
    _seed_activity(db_session, business_id, monday_noon)

    text, activity = build_weekly_recap(
        db_session, business_id=business_id, week_start=monday_noon.date()
    )
    assert activity is True
    assert "Bilan de la semaine" in text
    assert "3000" in text or "3 000" in text


def test_recaps_require_explicit_whatsapp_consent(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_activity(db_session, business_id, datetime.now(timezone.utc))
    reset_recap_sweep_state()

    assert generate_scheduled_recaps(
        db_session, force=True,
        settings=Settings(
            _env_file=None,
            whatsapp_recap_enabled=True,
            whatsapp_recap_weekly_enabled=True,
        ),
    ) == []
    assert (
        db_session.execute(select(BusinessNotification)).scalars().all() == []
    )


def test_daily_recap_is_created_once_and_never_duplicated(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    from app.models.merchant import Business

    business = db_session.get(Business, business_id)
    tz = business_timezone(business)
    now_local = datetime.now(tz).replace(hour=21, minute=0, second=0, microsecond=0)
    _seed_activity(db_session, business_id, now_local)
    set_whatsapp_proactive_consent(db_session, business_id, True)
    db_session.commit()
    reset_recap_sweep_state()

    created = generate_scheduled_recaps(
        db_session, now=now_local, force=True, business_ids=[business_id],
        settings=Settings(
            _env_file=None,
            whatsapp_recap_enabled=True,
            # Hebdo désactivé ici : le lundi, il se déclencherait aussi et
            # fausserait le comptage « une seule relance quotidienne ».
            whatsapp_recap_weekly_enabled=False,
        ),
    )
    assert len(created) == 1

    rows = (
        db_session.execute(
            select(BusinessNotification).where(
                BusinessNotification.business_id == business_id
            )
        )
        .scalars()
        .all()
    )
    daily = [row for row in rows if row.dedup_key.startswith("recap:daily:")]
    assert len(daily) == 1
    assert "Bilan du jour" in daily[0].title

    # Deuxième passage : la dedup_key empêche tout second envoi.
    again = generate_scheduled_recaps(
        db_session, now=now_local, force=True, business_ids=[business_id],
        settings=Settings(
            _env_file=None,
            whatsapp_recap_enabled=True,
            whatsapp_recap_weekly_enabled=False,
        ),
    )
    assert again == []


def test_recap_is_not_sent_before_the_configured_hour(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    from app.models.merchant import Business

    business = db_session.get(Business, business_id)
    tz = business_timezone(business)
    early = datetime.now(tz).replace(hour=8, minute=0, second=0, microsecond=0)
    _seed_activity(db_session, business_id, early)
    set_whatsapp_proactive_consent(db_session, business_id, True)
    db_session.commit()
    reset_recap_sweep_state()

    assert (
        generate_scheduled_recaps(
            db_session, now=early, force=True, business_ids=[business_id],
            settings=Settings(
                _env_file=None,
                whatsapp_recap_enabled=True,
                whatsapp_recap_weekly_enabled=True,
            ),
        )
        == []
    )


def test_weekly_recap_is_sent_on_the_configured_weekday(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    from app.models.merchant import Business

    business = db_session.get(Business, business_id)
    tz = business_timezone(business)
    today = datetime.now(tz)
    monday = (today - timedelta(days=today.weekday())).replace(
        hour=21, minute=0, second=0, microsecond=0
    )
    _seed_activity(db_session, business_id, monday.replace(hour=12))
    set_whatsapp_proactive_consent(db_session, business_id, True)
    db_session.commit()
    reset_recap_sweep_state()

    generate_scheduled_recaps(
        db_session, now=monday, force=True, business_ids=[business_id],
        settings=Settings(
            _env_file=None,
            whatsapp_recap_enabled=True,
            whatsapp_recap_weekly_enabled=True,
        ),
    )
    rows = (
        db_session.execute(
            select(BusinessNotification).where(
                BusinessNotification.business_id == business_id
            )
        )
        .scalars()
        .all()
    )
    weekly = [row for row in rows if row.dedup_key.startswith("recap:weekly:")]
    assert len(weekly) == 1
    assert "Bilan de la semaine" in weekly[0].title


def test_worker_batch_runs_the_recap_sweep(client, db_session, auth_context, monkeypatch):
    from app.core.config import Settings

    monkeypatch.setattr(
        "app.services.whatsapp_proactive_engine.get_settings",
        lambda: Settings(
            _env_file=None,
            whatsapp_recap_enabled=True,
            whatsapp_recap_weekly_enabled=True,
        ),
    )
    business_id = auth_context["business_id"]
    from app.models.merchant import Business

    business = db_session.get(Business, business_id)
    tz = business_timezone(business)
    now_local = datetime.now(tz).replace(hour=21, minute=30, second=0, microsecond=0)
    _seed_activity(db_session, business_id, now_local)
    set_whatsapp_proactive_consent(db_session, business_id, True)
    db_session.commit()
    reset_recap_sweep_state()

    result = run_worker_batch(
        db_session, sender=lambda notification, recipient: {}, now=now_local
    )
    assert "recaps_created" in result
    assert result["recaps_created"] >= 1


# --------------------------------------------------------------------------- #
# Proactivité renforcée : suggestion après confirmation + bilan quotidien
# --------------------------------------------------------------------------- #


def _seed_customer_receivable(db, business_id, *, status, outstanding, original=10000):
    from app.models.finance import Customer, CustomerReceivable

    customer = Customer(
        business_id=business_id,
        name="Kossi Proactif",
        normalized_name="kossi proactif",
    )
    db.add(customer)
    db.flush()
    receivable = CustomerReceivable(
        business_id=business_id,
        customer_id=customer.id,
        original_amount=original,
        outstanding_amount=outstanding,
        currency="XOF",
        status=status,
    )
    db.add(receivable)
    db.flush()
    return customer, receivable


def test_post_confirmation_suggestion_after_partial_repayment(
    db_session, auth_context
):
    from app.models.finance import Transaction
    from app.services.whatsapp_proactive_engine import post_confirmation_suggestion

    business_id = auth_context["business_id"]
    customer, receivable = _seed_customer_receivable(
        db_session, business_id, status="partially_paid", outstanding=4000
    )
    tx = Transaction(
        business_id=business_id,
        type=TransactionType.CUSTOMER_REPAYMENT,
        status=TransactionStatus.CONFIRMED,
        amount=6000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="remboursement",
        customer_id=customer.id,
        related_receivable_id=receivable.id,
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.add(tx)
    db_session.commit()

    suggestion = post_confirmation_suggestion(
        db_session, business_id=business_id, transactions=[tx]
    )
    assert suggestion is not None
    assert "Kossi Proactif" in suggestion
    assert "4 000" in suggestion
    # Lecture seule : la créance n'a pas été modifiée par le helper.
    db_session.expire_all()
    assert db_session.get(type(receivable), receivable.id).outstanding_amount == 4000


def test_post_confirmation_suggestion_after_credit_sale(db_session, auth_context):
    from app.models.finance import Transaction
    from app.services.whatsapp_proactive_engine import post_confirmation_suggestion

    business_id = auth_context["business_id"]
    customer, receivable = _seed_customer_receivable(
        db_session, business_id, status="open", outstanding=6000
    )
    tx = Transaction(
        business_id=business_id,
        type=TransactionType.CREDIT_SALE,
        status=TransactionStatus.CONFIRMED,
        amount=6000,
        currency="XOF",
        payment_method=PaymentMethod.UNKNOWN,
        category="vente_credit",
        customer_id=customer.id,
        related_receivable_id=receivable.id,
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.add(tx)
    db_session.commit()

    suggestion = post_confirmation_suggestion(
        db_session, business_id=business_id, transactions=[tx]
    )
    assert suggestion is not None
    assert "te doit maintenant" in suggestion
    assert "6 000" in suggestion


def test_post_confirmation_suggestion_low_stock_after_sale(
    db_session, auth_context
):
    from app.models.catalog import Product
    from app.models.finance import Transaction
    from app.services.whatsapp_proactive_engine import post_confirmation_suggestion

    business_id = auth_context["business_id"]
    product = Product(
        business_id=business_id,
        name="Ventilateur",
        normalized_name="ventilateur",
        unit="pièce",
        sale_price=15000,
        track_stock=True,
        quantity=Decimal("1"),
        low_stock_threshold=Decimal("5"),
    )
    db_session.add(product)
    db_session.flush()
    sale = Sale(
        business_id=business_id,
        status=SaleStatus.CONFIRMED,
        sale_date=datetime.now(timezone.utc),
        subtotal=15000,
        total_amount=15000,
        amount_paid=15000,
        amount_due=0,
        payment_method="cash",
    )
    db_session.add(sale)
    db_session.flush()
    db_session.add(
        SaleLine(
            business_id=business_id,
            sale_id=sale.id,
            product_id=product.id,
            description="Ventilateur",
            quantity=Decimal("1"),
            unit="pièce",
            unit_price=15000,
            line_total=15000,
        )
    )
    tx = Transaction(
        business_id=business_id,
        type=TransactionType.CASH_SALE,
        status=TransactionStatus.CONFIRMED,
        amount=15000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="vente",
        sale_id=sale.id,
        occurred_at=datetime.now(timezone.utc),
    )
    db_session.add(tx)
    db_session.commit()

    suggestion = post_confirmation_suggestion(
        db_session, business_id=business_id, transactions=[tx]
    )
    assert suggestion is not None
    assert "Stock faible" in suggestion
    assert "Ventilateur" in suggestion


def test_daily_recap_sent_without_activity_for_consenting_merchant(
    db_session, auth_context
):
    from app.models.merchant import Business

    business_id = auth_context["business_id"]
    business = db_session.get(Business, business_id)
    tz = business_timezone(business)
    now_local = datetime.now(tz).replace(hour=21, minute=0, second=0, microsecond=0)
    set_whatsapp_proactive_consent(db_session, business_id, True)
    db_session.commit()
    reset_recap_sweep_state()

    created = generate_scheduled_recaps(
        db_session,
        now=now_local,
        force=True,
        business_ids=[business_id],
        settings=Settings(
            _env_file=None,
            whatsapp_recap_enabled=True,
            whatsapp_recap_weekly_enabled=False,
        ),
    )
    assert len(created) == 1
    row = db_session.get(BusinessNotification, created[0])
    assert "Bilan du jour" in row.title
    assert "aucune vente" in row.body.lower()
