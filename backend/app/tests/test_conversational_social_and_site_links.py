"""Régressions conversationnelles déterministes : petit talk et lien du site."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

import app.services.message_processor as message_processor
from app.models.finance import Transaction
from app.services.message_processor import _small_talk_reply
from app.tests.conftest import register_user

SOCIAL_RESPONSE = "Ça va bien, merci ! Comment puis-je vous aider aujourd'hui ?"
SITE_LINK_RESPONSE = "Voici le lien de BizSense AI : https://bizsense-ai.pages.dev"


def _sim(client, number: str, text: str):
    response = client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})
    assert response.status_code == 200, response.text
    return response


def _body(response) -> str:
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _transaction_count(db_session) -> int:
    return int(db_session.execute(select(func.count(Transaction.id))).scalar_one() or 0)


async def _forbidden_async(*args, **kwargs):  # pragma: no cover - called only on regression
    raise AssertionError("Aucun appel LLM ni traitement d'opération ne doit être déclenché")


def _forbidden_sync(*args, **kwargs):  # pragma: no cover - called only on regression
    raise AssertionError("Aucun appel LLM ni traitement d'opération ne doit être déclenché")


def _forbid_llm_and_operation(monkeypatch) -> None:
    monkeypatch.setattr(message_processor, "run_conversation_planner", _forbidden_async)
    monkeypatch.setattr(message_processor, "answer_business_question_with_ai", _forbidden_async)
    monkeypatch.setattr(message_processor, "answer_general_question_with_ai", _forbidden_async)
    monkeypatch.setattr(message_processor, "_handle_new_sale_attempt", _forbidden_async)
    monkeypatch.setattr(message_processor, "_handle_extraction_result", _forbidden_async)
    monkeypatch.setattr(message_processor, "build_message_rewriter", _forbidden_sync)


@pytest.mark.parametrize(
    "text",
    [
        "Comment vas-tu ?",
        "Comment vas-tu",
        "Comment vas-tu!",
        "Comment vas tu ?",
        "comment vas-tu ?",
        "COMMENT VAS-TU ?",
        "Comment tu vas ?",
    ],
)
def test_comment_vas_tu_variants_have_short_deterministic_social_response(text):
    assert _small_talk_reply(text, locale="fr") == SOCIAL_RESPONSE


@pytest.mark.parametrize(
    "text",
    [
        "Donne-moi le lien du site.",
        "Donne-moi le lien du site",
        "Donne-moi le lien du site!",
        "Donne moi le lien du site ?",
        "donne-moi le lien du site.",
        "DONNE-MOI LE LIEN DU SITE.",
    ],
)
def test_site_link_variants_are_deterministic(text):
    assert _small_talk_reply(text, locale="fr") == SITE_LINK_RESPONSE


def test_comment_vas_tu_processing_uses_no_llm_and_creates_no_transaction(client, db_session, monkeypatch):
    _forbid_llm_and_operation(monkeypatch)
    number = "+22881000780"
    register_user(client, email="social.no.llm@example.com", display_name="Social", business_name="Social Boutique")
    _sim(client, number, "Bonjour")
    before = _transaction_count(db_session)

    body = _body(_sim(client, number, "Comment vas-tu ?"))

    assert body == SOCIAL_RESPONSE
    assert _transaction_count(db_session) == before


def test_site_link_processing_uses_no_llm_and_creates_no_transaction(client, db_session, monkeypatch):
    _forbid_llm_and_operation(monkeypatch)
    number = "+22881000781"
    register_user(client, email="site.no.llm@example.com", display_name="Site", business_name="Site Boutique")
    _sim(client, number, "Bonjour")
    before = _transaction_count(db_session)

    body = _body(_sim(client, number, "Donne-moi le lien du site."))

    assert body == SITE_LINK_RESPONSE
    assert _transaction_count(db_session) == before


@pytest.mark.parametrize(
    "text",
    [
        "Bonjour",
        "Bonjour !",
        "Salut",
        "Merci",
        "Merci beaucoup",
        "Comment ça va ?",
    ],
)
def test_other_greetings_and_thanks_are_not_replaced_by_site_link(text):
    assert _small_talk_reply(text, locale="fr") != SITE_LINK_RESPONSE
