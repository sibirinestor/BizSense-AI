"""Gardes contenues RC1 : langue STT unique, liaison IA générale, grounding vente.

Aucun appel réseau réel : les transports sont des doubles mémoire.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.ai.assistant_language import transcription_language_hint
from app.services import assistant_insights
from app.services.ai_gateway.context import get_ai_context, get_ai_db
from app.transcription.openai_whisper import OpenAITranscriptionProvider


class _FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


# --- 2. Indice de langue STT : contrat unique fr/en pour tous les providers --


@pytest.mark.parametrize("provider_name", ["groq", "openai", "rodium"])
@pytest.mark.parametrize("requested", ["mina", "ewe", "min", "xx"])
def test_whisper_sends_french_hint_for_unvalidated_locales(provider_name, requested, monkeypatch):
    captured = {}

    async def _fake_execute(**kwargs):
        captured.update(kwargs)
        return _FakeResponse({"text": "bonjour"})

    monkeypatch.setattr(
        "app.transcription.openai_whisper._ai_gateway.execute_http_call", _fake_execute
    )
    provider = OpenAITranscriptionProvider(
        api_key="k",
        api_url="https://provider.test/v1/audio/transcriptions",
        model="some-stt-model",
        name=provider_name,
    )
    result = asyncio.run(
        provider.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", language=requested)
    )

    assert captured["data"]["language"] == "fr"
    assert transcription_language_hint(requested) == "fr"
    assert result.language == "fr"


@pytest.mark.parametrize("provider_name", ["groq", "openai", "rodium"])
def test_whisper_keeps_english_hint(provider_name, monkeypatch):
    captured = {}

    async def _fake_execute(**kwargs):
        captured.update(kwargs)
        return _FakeResponse({"text": "hello"})

    monkeypatch.setattr(
        "app.transcription.openai_whisper._ai_gateway.execute_http_call", _fake_execute
    )
    provider = OpenAITranscriptionProvider(
        api_key="k",
        api_url="https://provider.test/v1/audio/transcriptions",
        model="some-stt-model",
        name=provider_name,
    )
    asyncio.run(
        provider.transcribe(audio_bytes=b"audio", mime_type="audio/ogg", language="en")
    )
    assert captured["data"]["language"] == "en"


# --- 3. Liaison quota/usage de la réponse IA générale --------------------------


def test_general_question_ai_call_is_bound_to_merchant(monkeypatch):
    captured = {}

    async def _fake_execute(**kwargs):
        ctx = get_ai_context()
        captured["merchant_id"] = ctx.merchant_id
        captured["feature"] = ctx.feature
        captured["call_type"] = ctx.call_type
        captured["correlation_id"] = ctx.correlation_id
        captured["db"] = get_ai_db()
        captured["kwargs_feature"] = kwargs.get("feature")
        return _FakeResponse(
            {"choices": [{"message": {"content": "Ton bilan est stable."}}]}
        )

    sentinel_db = object()
    monkeypatch.setattr(assistant_insights._ai_gateway, "execute_http_call", _fake_execute)
    monkeypatch.setattr(
        assistant_insights,
        "get_settings",
        lambda: SimpleNamespace(
            financial_analysis_provider="rodium",
            rodium_api_key="k",
            rodium_model="google/gemini-3.8-flash",
            rodium_api_url="https://provider.test/v1",
        ),
    )
    monkeypatch.setattr(
        assistant_insights, "resolve_model", lambda feature: ("rodium", "google/gemini-3.8-flash")
    )
    monkeypatch.setattr(
        assistant_insights,
        "_build_period_context",
        lambda db, business_id, period: ("Contexte vérifié", "FCFA", ["aujourd'hui"]),
    )
    monkeypatch.setattr(
        assistant_insights, "_recent_conversation_context", lambda *a, **kw: []
    )

    result = asyncio.run(
        assistant_insights.answer_general_question_with_ai(
            sentinel_db,  # type: ignore[arg-type]
            business_id="business-123",
            text="Comment se porte mon commerce ?",
            conversation_id="conv-9",
        )
    )

    assert result == "Ton bilan est stable."
    assert captured["merchant_id"] == "business-123"
    assert captured["feature"] == "understand_message"
    assert captured["call_type"] == "llm"
    assert captured["correlation_id"] == "conv-9"
    assert captured["db"] is sentinel_db
    # Le contexte est restauré après l'appel.
    assert get_ai_context().merchant_id is None
    assert get_ai_db() is None


# --- 5. Grounding minimal du brouillon de vente (client / dates) --------------


def _sale_provider(payload: dict, monkeypatch) -> object:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    from app.ai.sale_extraction import OpenAISaleExtractionProvider
    from app.services.ai_gateway import gateway, registry

    def _settings(**overrides):
        values = {
            "ai_gateway_allowed_models": "rodium:google/gemini-3.8-flash",
            "ai_gateway_max_input_chars": 0,
            "ai_quota_timezone": "UTC",
            "rodium_timeout_seconds": 90.0,
            "rodium_fast_timeout_seconds": 25.0,
            "transcription_timeout_seconds": 60.0,
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    monkeypatch.setattr(gateway, "get_settings", lambda: _settings())
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    return OpenAISaleExtractionProvider(
        api_key="k",
        api_url="https://provider.test/v1/chat/completions",
        model="google/gemini-3.8-flash",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(_handler),
        provider="rodium",
    )


def _draft_payload(**overrides):
    payload = {
        "is_sale": True,
        "intent": "sale",
        "lines": [
            {
                "product_text": "sacs de riz",
                "quantity": 2,
                "unit": "sac",
                "unit_price": 18000,
                "line_total": None,
                "price_ambiguous": False,
                "raw_excerpt": "2 sacs de riz à 18000",
            }
        ],
        "amount_paid": None,
        "payment_received": None,
        "paid_in_full": True,
        "payment_method": "cash",
        "discount_total": 0,
        "customer_name": None,
        "currency": "XOF",
        "transaction_date": None,
        "due_date": None,
        "missing_fields": [],
        "ambiguity": [],
        "requires_confirmation": True,
        "notes": None,
        "confidence": 0.9,
    }
    payload.update(overrides)
    return payload


def test_sale_provider_drops_ungrounded_customer_and_dates(monkeypatch):
    provider = _sale_provider(
        _draft_payload(
            customer_name="Nabintou Kouassi",
            transaction_date="2026-01-05",
            due_date="2026-01-12",
        ),
        monkeypatch,
    )
    draft = asyncio.run(
        provider.extract_sale(  # type: ignore[attr-defined]
            "j'ai vendu 2 sacs de riz à 18000 cash",
            now=datetime(2026, 1, 10, tzinfo=timezone.utc),
        )
    )
    assert draft.customer_name is None
    assert draft.transaction_date is None
    assert draft.due_date is None


def test_sale_provider_keeps_grounded_customer_and_dates(monkeypatch):
    provider = _sale_provider(
        _draft_payload(
            customer_name="Kossi",
            transaction_date="2026-01-09",
            due_date="2026-01-11",
        ),
        monkeypatch,
    )
    draft = asyncio.run(
        provider.extract_sale(  # type: ignore[attr-defined]
            "hier, j'ai vendu 2 sacs de riz à 18000 à crédit pour Kossi, dans 2 jours",
            now=datetime(2026, 1, 10, tzinfo=timezone.utc),
        )
    )
    assert draft.customer_name == "Kossi"
    assert str(draft.transaction_date) == "2026-01-09"
    assert str(draft.due_date) == "2026-01-11"


def test_sale_provider_accents_do_not_break_customer_grounding(monkeypatch):
    provider = _sale_provider(
        _draft_payload(customer_name="Awa N'Diaye"), monkeypatch
    )
    draft = asyncio.run(
        provider.extract_sale(  # type: ignore[attr-defined]
            "j'ai vendu 2 sacs de riz à 18000 cash à Awa N'Diaye",
            now=datetime(2026, 1, 10, tzinfo=timezone.utc),
        )
    )
    assert draft.customer_name == "Awa N'Diaye"
