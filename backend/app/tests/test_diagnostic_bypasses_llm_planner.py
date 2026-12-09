"""Un diagnostic structuré ne peut pas être court-circuité par un plan LLM."""

import pytest

import app.services.message_processor as message_processor_module


@pytest.mark.asyncio
async def test_diagnostic_is_answered_before_optional_llm_planner(
    client, db_session, auth_context, monkeypatch
):
    marker = "PLANIFICATEUR LLM NE DOIT PAS COURT-CIRCUITER LE DIAGNOSTIC"

    async def _fake_planner(db, **kwargs):  # pragma: no cover - must not be called
        return marker

    monkeypatch.setattr(
        message_processor_module, "run_conversation_planner", _fake_planner
    )

    response = client.post(
        "/api/assistant/text/turn",
        json={"text": "Pourquoi mes dépenses augmentent ?"},
    )
    assert response.status_code == 200, response.text
    reply = response.json()["reply"]
    assert marker not in reply
    assert "Diagnostic" in reply
    assert "Période" in reply
    assert "Preuves" in reply
    assert "Confiance" in reply
    assert "Action recommandée" in reply


@pytest.mark.asyncio
async def test_non_diagnostic_still_uses_optional_planner(
    client, db_session, auth_context, monkeypatch
):
    marker = "réponse du planificateur"

    async def _fake_planner(db, **kwargs):
        return marker

    monkeypatch.setattr(
        message_processor_module, "run_conversation_planner", _fake_planner
    )
    response = client.post(
        "/api/assistant/text/turn", json={"text": "Quels sont mes produits ?"}
    )
    assert response.status_code == 200, response.text
    assert marker in response.json()["reply"]
