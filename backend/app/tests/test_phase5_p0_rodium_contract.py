from __future__ import annotations

import pytest

from app.services.financial_analysis_service import (
    AIAnalysisServiceError,
    _validate_and_normalize_result,
)
from app.services.financial_snapshot_service import build_reconciliation_snapshot
from app.tests.test_phase5_p0_ai_analysis import _seed_balanced


def _snapshot(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    snap = build_reconciliation_snapshot(
        db_session, business_id=auth_context["business_id"], close_id=close.id
    )
    return close, snap


def _payload(close):
    return {
        "summary": "Écart de clôture analysé.",
        "facts": [
            {"statement": "Solde théorique.", "reference": "close.theoretical_balance", "amount": close.theoretical_balance},
            {"statement": "Solde déclaré.", "reference": "close.declared_balance", "amount": close.declared_balance},
        ],
        "hypotheses": [
            {"statement": "Aucune anomalie détectée.", "reason": "Les soldes concordent.", "confidence": "low"}
        ],
        "missing_data": [],
        "recommendations": [{"action": "Poursuivre les clôtures quotidiennes.", "priority": "low"}],
        "confidence": {"level": "high", "score": 95, "reasons": ["coherent"]},
    }


def test_realistic_contract_accepted(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    result = _validate_and_normalize_result(_payload(close), snapshot=snap)
    assert result.summary
    assert len(result.facts) == 2
    # La confiance est recalculée côté backend.
    assert result.confidence.level in {"low", "medium", "high"}


def test_missing_fact_amount_filled_from_reference(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["facts"][0].pop("amount")
    result = _validate_and_normalize_result(payload, snapshot=snap)
    assert result.facts[0].amount == close.theoretical_balance


def test_hypothesis_justification_alias_accepted(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["hypotheses"] = [{"statement": "Hypothèse.", "justification": "Raison fournie."}]
    result = _validate_and_normalize_result(payload, snapshot=snap)
    assert result.hypotheses[0].reason == "Raison fournie."
    assert result.hypotheses[0].confidence == "low"


def test_missing_data_strings_normalized(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["missing_data"] = ["Relevé bancaire manquant"]
    result = _validate_and_normalize_result(payload, snapshot=snap)
    assert result.missing_data[0].label == "Relevé bancaire manquant"
    assert result.missing_data[0].code


def test_missing_recommendations_and_confidence_normalized(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload.pop("recommendations")
    payload.pop("confidence")
    result = _validate_and_normalize_result(payload, snapshot=snap)
    assert result.recommendations == []
    assert result.confidence.score >= 0


def test_incomplete_business_payload_rejected(db_session, auth_context):
    _, snap = _snapshot(db_session, auth_context)
    with pytest.raises(AIAnalysisServiceError) as exc:
        _validate_and_normalize_result({"summary": "x"}, snapshot=snap)
    assert exc.value.status_code == 502


def test_unknown_reference_rejected(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["facts"][0]["reference"] = "close.unknown"
    with pytest.raises(AIAnalysisServiceError) as exc:
        _validate_and_normalize_result(payload, snapshot=snap)
    assert exc.value.error_code == "unknown_reference"


def test_amount_mismatch_rejected(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["facts"][0]["amount"] = close.theoretical_balance + 1
    with pytest.raises(AIAnalysisServiceError) as exc:
        _validate_and_normalize_result(payload, snapshot=snap)
    assert exc.value.error_code == "amount_mismatch"


def test_extra_property_rejected(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["unexpected_field"] = "nope"
    with pytest.raises(AIAnalysisServiceError) as exc:
        _validate_and_normalize_result(payload, snapshot=snap)
    assert exc.value.error_code == "invalid_provider_payload"


def test_unverified_amount_in_text_rejected(db_session, auth_context):
    close, snap = _snapshot(db_session, auth_context)
    payload = _payload(close)
    payload["summary"] = "L'écart de 45000 est inexpliqué."
    with pytest.raises(AIAnalysisServiceError) as exc:
        _validate_and_normalize_result(payload, snapshot=snap)
    assert exc.value.error_code == "unverified_amount_in_text"
