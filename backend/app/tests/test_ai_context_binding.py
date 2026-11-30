"""Liaison du contexte IA (commerce, session, fonctionnalité) et isolation.

Aucun appel réseau : les providers sont des bouchons qui lisent les contextvars
au moment de l'appel, exactement comme le fait la passerelle IA.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.models.enums import ConversationState, MessageType
from app.schemas.conversation import SimulatedInboundMessage
from app.schemas.sale_extraction import SaleExtractionDraft
from app.services import financial_analysis_service as fas
from app.services import message_processor as mp
from app.services.ai_gateway import context as ai_ctx
from app.services.financial_analysis_provider import FinancialAnalysisResult

SALE_TEXT = "j'ai vendu 2 sacs de riz à 18000"


class _SaleProvider:
    name = "stub"

    def __init__(self, seen: list):
        self.seen = seen

    async def extract_sale(self, text, *, now=None):
        self.seen.append((ai_ctx.get_ai_context(), ai_ctx.get_ai_db()))
        return SaleExtractionDraft(is_sale=False)


class _Transcriber:
    name = "stub"

    def __init__(self, seen: list):
        self.seen = seen

    async def transcribe(self, *, audio_bytes, mime_type, filename, language):
        self.seen.append((ai_ctx.get_ai_context(), ai_ctx.get_ai_db()))
        return SimpleNamespace(text=SALE_TEXT)


class _FinancialProvider:
    name = "stub"

    def __init__(self, seen: list):
        self.seen = seen

    def analyze(self, snapshot):
        self.seen.append((ai_ctx.get_ai_context(), ai_ctx.get_ai_db()))
        return FinancialAnalysisResult(provider="stub", model="stub-model", payload={})


def test_extract_sale_binds_merchant_context_and_restores(db_session):
    seen: list = []
    conversation = SimpleNamespace(id="conv-1", business_id="biz-1", channel="whatsapp")
    inbound = SimpleNamespace(id="msg-1", external_message_id="ext-1")

    outcome = asyncio.run(
        mp._handle_new_sale_attempt(
            db_session,
            None,
            conversation,
            "+22800000000",
            SALE_TEXT,
            inbound,
            _SaleProvider(seen),
            user=SimpleNamespace(id="user-1"),
            channel="whatsapp",
            correlation_id="ext-1",
        )
    )

    assert outcome is None
    assert len(seen) == 1
    ctx, bound_db = seen[0]
    assert ctx.merchant_id == "biz-1"
    assert ctx.user_id == "user-1"
    assert ctx.feature == "extract_sale"
    assert ctx.call_type == "llm"
    assert ctx.channel == "whatsapp"
    assert ctx.correlation_id == "ext-1"
    assert ctx.source_message_id == "msg-1"
    assert bound_db is db_session
    assert ai_ctx.get_ai_db() is None
    assert ai_ctx.get_ai_context().feature == "unknown"


def test_transcribe_audio_is_bound_as_stt(db_session):
    seen: list = []
    payload = SimulatedInboundMessage(
        from_number="+22800000000",
        message_type=MessageType.AUDIO,
        media_id="audio-id",
        media_mime_type="audio/ogg",
        external_message_id="ext-audio",
    )

    text, error = asyncio.run(
        mp._transcribe_audio_message(
            payload,
            _Transcriber(seen),
            audio_bytes_override=b"audio",
            db=db_session,
            merchant_id="biz-1",
            user_id="user-1",
            channel="whatsapp",
            correlation_id="ext-audio",
        )
    )

    assert error is None
    assert text == SALE_TEXT
    ctx, bound_db = seen[0]
    assert ctx.feature == "transcribe_audio"
    assert ctx.call_type == "stt"
    assert ctx.merchant_id == "biz-1"
    assert ctx.user_id == "user-1"
    assert ctx.channel == "whatsapp"
    assert ctx.correlation_id == "ext-audio"
    assert bound_db is db_session
    assert ai_ctx.get_ai_db() is None
    assert ai_ctx.get_ai_context().feature == "unknown"


def test_understand_message_is_bound_to_the_merchant(monkeypatch, db_session):
    seen: list = []

    class _Rewriter:
        async def rewrite(self, text):
            seen.append((ai_ctx.get_ai_context(), ai_ctx.get_ai_db()))
            return SALE_TEXT

    class _Extractor:
        def __init__(self):
            self.calls = 0

        def extract(self, text):
            self.calls += 1
            return SimpleNamespace(
                operations=[],
                needs_clarification=False,
                success=False,
                errors=["non_financial_message"],
                original_text=text,
                clarification_question=None,
            )

    async def _no_ai_answer(*args, **kwargs):
        return None

    async def _no_extraction_result(*args, **kwargs):
        return [], ConversationState.IDLE

    monkeypatch.setattr(mp, "handle_language_command", lambda *a, **kw: None)
    monkeypatch.setattr(mp, "get_active_pending_confirmation", lambda *a, **kw: None)
    monkeypatch.setattr(mp, "set_conversation_state", lambda *a, **kw: None)
    monkeypatch.setattr(mp, "answer_balance_declaration", lambda *a, **kw: None)
    monkeypatch.setattr(mp, "answer_business_question_with_ai", _no_ai_answer)
    monkeypatch.setattr(mp, "answer_business_question", lambda *a, **kw: None)
    monkeypatch.setattr(mp, "get_transaction_extractor", lambda tz: _Extractor())
    monkeypatch.setattr(mp, "build_message_rewriter", lambda settings: _Rewriter())
    monkeypatch.setattr(mp, "_handle_extraction_result", _no_extraction_result)

    conversation = SimpleNamespace(
        id="conv-2", business_id="biz-2", channel="whatsapp", state=ConversationState.IDLE
    )
    inbound = SimpleNamespace(id="msg-2", external_message_id="ext-2", message_type=MessageType.TEXT)
    asyncio.run(
        mp._handle_turn(
            db_session,
            provider=None,
            conversation=conversation,
            wa_id="+22800000000",
            text="j'ai eu 12 500 f",
            inbound=inbound,
            sale_extraction_provider=None,
            user=SimpleNamespace(id="user-2", preferred_locale="fr"),
        )
    )

    assert len(seen) == 1
    ctx, bound_db = seen[0]
    assert ctx.feature == "understand_message"
    assert ctx.call_type == "llm"
    assert ctx.merchant_id == "biz-2"
    assert ctx.user_id == "user-2"
    assert ctx.channel == "whatsapp"
    assert ctx.correlation_id == "ext-2"
    assert bound_db is db_session
    assert ai_ctx.get_ai_db() is None
    assert ai_ctx.get_ai_context().feature == "unknown"


def test_financial_snapshot_analysis_is_bound_to_the_merchant(monkeypatch, db_session):
    seen: list = []
    monkeypatch.setattr(
        fas,
        "build_reconciliation_snapshot",
        lambda db, business_id, close_id: SimpleNamespace(
            quality=SimpleNamespace(sufficient_for_analysis=True)
        ),
    )
    monkeypatch.setattr(
        fas,
        "_validate_and_normalize_result",
        lambda payload, snapshot: payload,
    )

    result = asyncio.run(
        fas.explain_snapshot_for_chat(
            db_session,
            business_id="biz-finance",
            close_id="close-1",
            provider=_FinancialProvider(seen),
        )
    )

    assert result == {}
    ctx, bound_db = seen[0]
    assert ctx.feature == "analyze_financial_snapshot"
    assert ctx.call_type == "llm"
    assert ctx.merchant_id == "biz-finance"
    assert ctx.channel == "chat"
    assert ctx.correlation_id == "close-1"
    assert bound_db is db_session
    assert ai_ctx.get_ai_db() is None
    assert ai_ctx.get_ai_context().feature == "unknown"


def test_context_is_restored_after_provider_error():
    context_token = ai_ctx.set_ai_context(
        ai_ctx.AIContext(feature="outer", merchant_id="outer-merchant")
    )
    db_token = ai_ctx.bind_ai_db("outer-db")
    try:
        with pytest.raises(RuntimeError, match="boom"):
            with mp._bound_ai_call(
                "inner-db",
                feature="extract_sale",
                merchant_id="inner-merchant",
                call_type="llm",
            ):
                assert ai_ctx.get_ai_context().merchant_id == "inner-merchant"
                raise RuntimeError("boom")
        assert ai_ctx.get_ai_context().feature == "outer"
        assert ai_ctx.get_ai_context().merchant_id == "outer-merchant"
        assert ai_ctx.get_ai_db() == "outer-db"
    finally:
        ai_ctx.reset_ai_context(context_token)
        ai_ctx.reset_ai_db(db_token)


def test_concurrent_tasks_keep_their_own_merchant_context():
    captured: list = []

    async def _call(merchant_id):
        with mp._bound_ai_call(
            f"db-{merchant_id}",
            feature="extract_sale",
            merchant_id=merchant_id,
            call_type="llm",
        ):
            await asyncio.sleep(0)
            captured.append(
                (merchant_id, ai_ctx.get_ai_context().merchant_id, ai_ctx.get_ai_db())
            )
        return ai_ctx.get_ai_context().feature

    async def _main():
        return await asyncio.gather(_call("merchant-a"), _call("merchant-b"))

    assert asyncio.run(_main()) == ["unknown", "unknown"]
    assert sorted(captured) == [
        ("merchant-a", "merchant-a", "db-merchant-a"),
        ("merchant-b", "merchant-b", "db-merchant-b"),
    ]
    assert ai_ctx.get_ai_db() is None
    assert ai_ctx.get_ai_context().feature == "unknown"
