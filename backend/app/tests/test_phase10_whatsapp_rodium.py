"""WhatsApp réel (Meta simulé) : liaison, sécurité, acquittement, IA RodiumAI.

Aucun appel réseau : transports httpx simulés et fournisseurs injectés.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.ai.message_rewriter import (
    RodiumMessageRewriter,
    amounts_are_grounded,
    build_message_rewriter,
    may_contain_amount,
)
from app.ai.sale_extraction import OpenAISaleExtractionProvider, build_sale_extraction_provider
from app.api import deps
from app.api.routes import privacy, whatsapp_status
from app.core.config import Settings
from app.integrations.whatsapp_cloud import WhatsAppCloudError, WhatsAppCloudProvider
from app.models.conversation import Message, WebhookEvent
from app.models.enums import MessageStatus
from app.models.finance import Transaction
from app.models.merchant import User, WhatsAppIdentity
from app.models.onboarding import OnboardingState, WhatsAppOnboardingSession
from app.models.whatsapp_link import WhatsAppLinkCode
from app.services import message_processor
from app.services.conversation_service import get_or_create_merchant
from app.services.financial_analysis_provider import (
    FinancialAnalysisPaymentRequired,
    FinancialAnalysisRateLimited,
    FinancialAnalysisTimeout,
)
from app.services.financial_analysis_provider_factory import (
    _FallbackFinancialAnalysisProvider,
    build_financial_analysis_provider,
)
from app.services.transaction_extraction import get_transaction_extractor
from app.services.whatsapp_link_service import parse_link_command
from app.tests.conftest import register_user
from app.tests.test_phase6_whatsapp_webhook import _payload, _post, cloud  # noqa: F401

WA = "22890112233"


def _text(body: str, message_id: str, *, wa_id: str = WA) -> bytes:
    return _payload(
        {
            "id": message_id,
            "from": wa_id,
            "timestamp": "1700000000",
            "type": "text",
            "text": {"body": body},
        }
    )


@pytest.fixture
def link(client, cloud, monkeypatch):  # noqa: F811
    settings, provider, _ = cloud
    settings.whatsapp_display_phone_number = "+228 90 00 00 00"
    settings.transcription_provider = "none"
    monkeypatch.setattr(whatsapp_status, "get_settings", lambda: settings)

    def create(headers=None) -> dict:
        response = client.post("/api/whatsapp/link-code", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    return create


# --- Liaison du compte ------------------------------------------------------


def test_linked_number_writes_into_the_web_dashboard(client, cloud, link):  # noqa: F811
    settings, provider, _ = cloud
    created = link()
    assert created["wa_link"].startswith("https://wa.me/22890000000?text=LIER%20")

    _post(client, _text(created["message"], "wamid.link"), settings)
    assert "relié" in provider.sent[-1][1]
    assert client.get("/api/whatsapp/status").json()["linked_numbers"] == ["+228 ••• 233"]

    _post(client, _text("J'ai vendu 5000 cash", "wamid.sale"), settings)
    assert client.get("/api/transactions").json() == []
    _post(client, _text("1", "wamid.ok"), settings)
    assert [t["amount"] for t in client.get("/api/transactions").json()] == [5000]


def test_link_code_is_single_use_and_stored_hashed(client, cloud, link, db_session):  # noqa: F811
    settings, provider, _ = cloud
    created = link()
    stored = db_session.query(WhatsAppLinkCode).one()
    assert created["code"].replace("-", "") not in stored.code_hash

    _post(client, _text(created["message"], "wamid.l1"), settings)
    _post(client, _text(created["message"], "wamid.l2", wa_id="22899999999"), settings)
    assert "invalide ou expiré" in provider.sent[-1][1]
    assert db_session.query(WhatsAppIdentity).count() == 1


def test_expired_or_replaced_link_code_is_rejected(client, cloud, link, db_session):  # noqa: F811
    settings, provider, _ = cloud
    replaced = link()
    current = link()
    _post(client, _text(replaced["message"], "wamid.r"), settings)
    assert "invalide ou expiré" in provider.sent[-1][1]

    row = db_session.query(WhatsAppLinkCode).one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    _post(client, _text(current["message"], "wamid.e"), settings)
    assert "invalide ou expiré" in provider.sent[-1][1]
    assert db_session.query(WhatsAppIdentity).count() == 0


def test_unlink_revokes_access(client, cloud, link):  # noqa: F811
    settings, _, _ = cloud
    _post(client, _text(link()["message"], "wamid.l"), settings)
    assert client.delete("/api/whatsapp/link").json() == {"unlinked": 1}
    assert client.get("/api/whatsapp/status").json()["linked_numbers"] == []

    _post(client, _text("J'ai vendu 5000 cash", "wamid.s"), settings)
    _post(client, _text("1", "wamid.c"), settings)
    assert client.get("/api/transactions").json() == []


def test_link_code_requires_auth_and_cloud(client):
    assert client.post("/api/whatsapp/link-code").status_code == 503
    assert (
        client.post("/api/whatsapp/link-code", headers={"X-No-Auth": "1"}).status_code == 401
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("LIER ABCD-2345", "ABCD2345"),
        ("lier abcd 2345.", "ABCD2345"),
        ("LIERABCD2345", None),
        ("je veux lier ABCD-2345", None),
        ("LIER ABCD-23", None),
        (None, None),
    ],
)
def test_parse_link_command(text, expected):
    assert parse_link_command(text) == expected


def test_privacy_policy_is_public(raw_client):
    response = raw_client.get("/privacy")
    assert response.status_code == 200
    assert "Politique de confidentialité" in response.text
    assert "text/html" in response.headers["content-type"]


@pytest.mark.parametrize(
    ("support_phone", "expected"),
    [
        ("22890001234", "Assistance humaine : +228 90 00 12 34"),
        ("22873394050", None),
    ],
)
def test_privacy_policy_keeps_support_distinct_from_bot(
    raw_client, monkeypatch, support_phone, expected
):
    monkeypatch.setattr(
        privacy,
        "get_settings",
        lambda: SimpleNamespace(
            privacy_contact_email="",
            support_phone=support_phone,
            whatsapp_business_phone_number="22873394050",
            whatsapp_display_phone_number="",
        ),
    )
    text = raw_client.get("/privacy").text
    assert "Assistant WhatsApp automatisé BizSense AI : +228 73 39 40 50" in text
    if expected is None:
        assert "Assistance humaine" not in text
    else:
        assert expected in text


# --- Usurpation de numéro ---------------------------------------------------


@pytest.mark.parametrize("forged_phone_number_id", [None, "123456"])
def test_simulator_cannot_capture_someone_elses_whatsapp(
    client, cloud, db_session, auth_context, forged_phone_number_id  # noqa: F811
):
    settings, _, _ = cloud
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": WA, "text": "Bonjour", "phone_number_id": forged_phone_number_id},
    )
    assert response.status_code == 200, response.text

    _post(client, _text("J'ai vendu 5000 cash", "wamid.v1"), settings)
    _post(client, _text("1", "wamid.v2"), settings)
    assert client.get("/api/transactions").json() == []
    assert db_session.query(Transaction).count() == 0

    # La simulation ne crée qu'une identité "simulated" pour son propre compte.
    simulated = db_session.query(WhatsAppIdentity).filter_by(phone_number_id="simulated").one()
    assert simulated.user_id == auth_context["user"]["id"]
    # Aucune identité Meta réelle n'est capturée : le numéro entre en inscription.
    assert db_session.query(WhatsAppIdentity).filter_by(phone_number_id="123456").count() == 0
    assert db_session.query(WhatsAppOnboardingSession).one().state != OnboardingState.COMPLETED


def test_declared_phone_number_does_not_capture_whatsapp(raw_client, cloud, db_session):  # noqa: F811
    settings, provider, _ = cloud
    squatter = register_user(raw_client, email="squat@example.com", phone_number=WA)
    _post(raw_client, _text("J'ai vendu 5000 cash", "wamid.s1"), settings)
    _post(raw_client, _text("1", "wamid.s2"), settings)
    assert raw_client.get("/api/transactions", headers=squatter["headers"]).json() == []
    assert db_session.query(Transaction).count() == 0

    # Un numéro déjà déclaré sur un compte Web n'est ni créé ni rattaché ici :
    # le message renvoie vers la connexion sécurisée.
    assert db_session.query(WhatsAppIdentity).count() == 0
    assert db_session.query(WhatsAppOnboardingSession).count() == 0
    assert "déjà rattaché" in provider.sent[-1][1]
    db_session.expire_all()
    assert db_session.get(User, squatter["user"]["id"]).phone_e164 == f"+{WA}"


# --- Webhook ----------------------------------------------------------------


def test_failure_is_acknowledged_and_merchant_is_told(client, cloud, db_session, monkeypatch):  # noqa: F811
    settings, provider, _ = cloud

    async def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.api.routes.whatsapp_webhook.process_inbound_message", boom)
    response = _post(client, _text("J'ai vendu 5000 cash", "wamid.f"), settings)
    assert response.status_code == 200
    assert "rien n'a été enregistré" in provider.sent[-1][1]
    assert db_session.query(WebhookEvent).one().status == "failed"


def test_delivery_statuses_update_message_without_going_back(client, cloud, db_session):  # noqa: F811
    settings, provider, _ = cloud
    # Commerçant déjà inscrit : le message est traité dans sa conversation.
    get_or_create_merchant(
        db_session,
        wa_id=WA,
        display_phone_number=WA,
        sender_name="Awa",
        phone_number_id="123456",
    )
    db_session.commit()
    _post(client, _text("Bonjour", "wamid.b"), settings)

    def status(value: str, **extra) -> None:
        body = json.loads(_payload({}))
        change = body["entry"][0]["changes"][0]["value"]
        del change["messages"]
        change["statuses"] = [{"id": "wamid.out.1", "status": value, **extra}]
        assert _post(client, json.dumps(body).encode(), settings).status_code == 200

    def current() -> MessageStatus:
        db_session.expire_all()
        return db_session.query(Message).filter_by(external_message_id="wamid.out.1").one().status

    status("read")
    status("delivered")
    assert current() == MessageStatus.READ
    status("failed", errors=[{"code": 131042}])
    assert current() == MessageStatus.FAILED
    assert len(provider.sent) == 1


def test_reaction_does_not_consume_a_reply(client, cloud):  # noqa: F811
    settings, provider, _ = cloud
    raw = _payload({"id": "wamid.react", "from": WA, "type": "reaction", "reaction": {}})
    assert _post(client, raw, settings).status_code == 200
    assert provider.sent == []


def test_cloud_provider_marks_read_and_hides_error_body():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body.get("type") == "text":
            return httpx.Response(400, json={"error": {"code": 131047, "message": "secret body"}})
        return httpx.Response(200, json={"success": True})

    provider = WhatsAppCloudProvider(
        access_token="t", phone_number_id="1", transport=httpx.MockTransport(handler)
    )
    asyncio.run(provider.mark_read("wamid.x"))
    assert seen[0] == {
        "messaging_product": "whatsapp",
        "status": "read",
        "message_id": "wamid.x",
        "typing_indicator": {"type": "text"},
    }
    with pytest.raises(WhatsAppCloudError) as exc:
        asyncio.run(provider.send_text("228", "bonjour"))
    assert "131047" in str(exc.value) and "secret body" not in str(exc.value)


# --- IA : reformulation -----------------------------------------------------


def _rewriter(handler) -> RodiumMessageRewriter:
    return RodiumMessageRewriter(
        api_key="k",
        api_url="https://rodium.test/v1",
        model="google/gemini-3.8-flash",
        timeout_seconds=5,
        max_output_tokens=100,
        reasoning_effort="low",
        transport=httpx.MockTransport(handler),
    )


def _completion(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_rewriter_calls_rodium_and_returns_grounded_text(monkeypatch):
    from types import SimpleNamespace
    from app.services.ai_gateway import registry as _registry

    monkeypatch.setattr(
        _registry,
        "get_settings",
        lambda: SimpleNamespace(
            ai_gateway_allowed_models="rodium:google/gemini-3.8-flash",
            ai_quota_timezone="UTC",
        ),
    )
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return _completion('{"rewritten": "dépense 1500 transport en cash"}')

    result = asyncio.run(_rewriter(handler).rewrite("la moto m'a pris 1500 cash"))
    assert result == "dépense 1500 transport en cash"
    assert seen["url"] == "https://rodium.test/v1/chat/completions"
    assert seen["body"]["model"] == "google/gemini-3.8-flash"
    assert seen["body"]["reasoning_effort"] == "low"


@pytest.mark.parametrize(
    "response",
    [
        _completion('{"rewritten": "dépense 9000 transport en cash"}'),
        _completion('{"rewritten": null}'),
        _completion("not json"),
        httpx.Response(402, json={"error": {}}),
        httpx.Response(200, json={}),
    ],
)
def test_rewriter_rejects_invented_amounts_and_failures(response):
    assert asyncio.run(_rewriter(lambda _r: response).rewrite("la moto m'a pris 1500 cash")) is None


def test_amount_grounding_and_free_gate():
    assert amounts_are_grounded("donne moi 2k flooz", "vente 2000")
    assert amounts_are_grounded("5 mille de riz", "vente 5000")
    assert amounts_are_grounded("j'ai eu 12 500 f", "vente 12500")
    assert amounts_are_grounded("trois mille cinq cents au courant", "dépense 3500")
    assert not amounts_are_grounded("j'ai eu 12 500 f", "vente 125000")
    assert not may_contain_amount("1")
    assert not may_contain_amount("2000 cash")
    assert not may_contain_amount("bonjour mon ami")
    assert may_contain_amount("la moto m'a pris 1500")


def test_unknown_phrase_is_understood_but_never_written_without_confirmation(client, monkeypatch):
    class Fake:
        async def rewrite(self, text):
            return "dépense 1500 transport en cash"

    monkeypatch.setattr(message_processor, "build_message_rewriter", lambda _s: Fake())

    def send(text):
        response = client.post(
            "/api/simulate/whatsapp", json={"from_number": "+22870000001", "text": text}
        )
        return response.json()["outbound_messages"][-1]["body_text"]

    send("Bonjour")
    assert "1 500 FCFA" in send("le gars de la moto m'a pris 1500 cash")
    assert client.get("/api/transactions").json() == []
    send("1")
    assert [t["amount"] for t in client.get("/api/transactions").json()] == [1500]


def test_rewriter_is_not_called_for_messages_the_rules_understand(client, monkeypatch):
    class Forbidden:
        async def rewrite(self, text):
            raise AssertionError("unexpected paid call")

    monkeypatch.setattr(message_processor, "build_message_rewriter", lambda _s: Forbidden())
    for text in ("Bonjour", "J'ai vendu 5000 cash", "1", "1"):
        response = client.post(
            "/api/simulate/whatsapp", json={"from_number": "+22870000002", "text": text}
        )
        assert response.status_code == 200, response.text


def test_customer_name_stops_before_payment_words():
    extraction = get_transaction_extractor().extract(
        "remboursement de 2000 du client Kossi en mobile money"
    )
    assert extraction.operations[0].customer_name == "Kossi"


# --- IA : configuration et repli --------------------------------------------


def _settings(**values) -> Settings:
    return Settings(_env_file=None, rodium_api_key="rd_sk_test", **values)


def test_rodium_powers_transcription_sales_and_rewriting(monkeypatch):
    settings = _settings(
        transcription_provider="rodium",
        sale_extraction_provider="rodium",
        message_understanding_provider="rodium",
    )
    monkeypatch.setattr(deps, "get_settings", lambda: settings)
    stt = deps.get_transcription_provider()
    assert (stt.name, stt.model) == ("rodium", "google/gemini-3.5-transcribe")
    assert stt.api_url == "https://api.rodiumai.io/v1/audio/transcriptions"
    sale = deps.get_sale_extraction_provider()
    assert sale.primary.api_url == "https://api.rodiumai.io/v1/chat/completions"
    assert sale.primary.reasoning_effort == "low"
    assert build_message_rewriter(settings) is not None
    assert build_message_rewriter(_settings()) is None


def test_sale_extraction_falls_back_to_rules_when_rodium_is_down():
    provider = build_sale_extraction_provider(
        provider="rodium",
        api_key="k",
        api_url="https://rodium.test/v1/chat/completions",
        model="m",
        timeout_seconds=5,
    )
    assert isinstance(provider.primary, OpenAISaleExtractionProvider)
    provider.primary._transport = httpx.MockTransport(lambda _r: httpx.Response(503))
    draft = asyncio.run(provider.extract_sale("j'ai vendu 2 sacs de riz à 18000"))
    assert draft.is_sale and draft.lines[0].unit_price == 18000


class _FakeAnalysis:
    name = "rodium"

    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = 0

    async def analyze(self, snapshot):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def test_analysis_never_falls_back_after_quota_payment_timeout_or_auth_error():
    limited, backup = _FakeAnalysis(FinancialAnalysisRateLimited("429")), _FakeAnalysis("ok")
    with pytest.raises(FinancialAnalysisRateLimited):
        asyncio.run(_FallbackFinancialAnalysisProvider([limited, backup]).analyze(None))
    assert backup.calls == 0

    paid, backup = _FakeAnalysis(FinancialAnalysisPaymentRequired("402")), _FakeAnalysis("ok")
    with pytest.raises(FinancialAnalysisPaymentRequired):
        asyncio.run(_FallbackFinancialAnalysisProvider([paid, backup]).analyze(None))
    assert backup.calls == 0

    slow, backup = _FakeAnalysis(FinancialAnalysisTimeout("slow")), _FakeAnalysis("ok")
    with pytest.raises(FinancialAnalysisTimeout):
        asyncio.run(_FallbackFinancialAnalysisProvider([slow, backup]).analyze(None))
    assert backup.calls == 0


def test_analysis_factory_builds_the_configured_chain():
    provider = build_financial_analysis_provider(
        _settings(
            financial_analysis_provider="rodium",
            rodium_model="anthropic/claude-fable-5-2",
            rodium_fallback_models="google/gemini-3.1-pro-preview, anthropic/claude-fable-5-2",
        )
    )
    assert [p._model for p in provider._providers] == [
        "anthropic/claude-fable-5-2",
        "google/gemini-3.1-pro-preview",
    ]
