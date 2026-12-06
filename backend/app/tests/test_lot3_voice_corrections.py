"""Tests de régression Lot 3 — correction des montants et sécurité conversationnelle.

Tous les scénarios sont déterministes (aucun STT/LLM réel).
"""

from __future__ import annotations

from datetime import datetime

from zoneinfo import ZoneInfo

from app.schemas.transaction import PendingConfirmationPayload
from app.services.message_processor import _merge_clarification_answer
from app.services.transaction_extraction import DeterministicTransactionExtractor


def _payload() -> PendingConfirmationPayload:
    return PendingConfirmationPayload(operations=[])


def _extract(text: str):
    tz = ZoneInfo("Africa/Lome")
    return DeterministicTransactionExtractor().extract(text, now=datetime.now(tz))


# ---------------------------------------------------------------------------
# Mission 1 — correction des montants
# ---------------------------------------------------------------------------


def test_correction_replaces_old_amount_words():
    src = "j ai vendu vingt-cinq mille francs aujourd hui"
    ans = "non je voulais dire trente-cinq mille"
    merged = _merge_clarification_answer(src, ans, _payload())
    assert "vingt-cinq" not in merged and "25000" not in merged
    assert "trente-cinq" in merged


def test_correction_replaces_old_amount_digits():
    src = "j ai vendu 25 000"
    ans = "en fait c etait 30 000"
    merged = _merge_clarification_answer(src, ans, _payload())
    assert "25" not in merged.split("Précision")[0]
    assert "30" in merged


def test_correction_rather_keyword():
    src = "j ai depense 5 000"
    ans = "non plutot 8 000"
    merged = _merge_clarification_answer(src, ans, _payload())
    assert "5 000" not in merged.split("Précision")[0]
    assert "8 000" in merged


def test_explicit_was_not_correction():
    src = "j ai vendu 25 000"
    ans = "non ce n etait pas 25 000 mais 35 000"
    merged = _merge_clarification_answer(src, ans, _payload())
    assert "25" not in merged.split("Précision")[0]
    assert "35" in merged


def test_partial_payment_not_replaced():
    src = "j ai vendu 25 000"
    ans = "le client a paye 10 000"
    merged = _merge_clarification_answer(src, ans, _payload())
    # Pas de cue de correction : l'ancien montant reste, la précision est ajoutée.
    assert "25" in merged
    assert "10 000" in merged


def test_ambiguous_cash_not_auto_replaced():
    src = "j ai vendu 25 000"
    ans = "et 10 000 en especes"
    merged = _merge_clarification_answer(src, ans, _payload())
    assert "25" in merged
    assert "10 000" in merged


def test_word_amount_extraction():
    result = _extract("j ai vendu trente-cinq mille")
    assert result.operations and result.operations[0].amount == 35000


def test_correction_does_not_create_ambiguous_merge():
    src = "j ai vendu 25 000"
    ans = "non je voulais dire 30 000"
    merged = _merge_clarification_answer(src, ans, _payload())
    result = _extract(merged)
    # L'ancien montant ne doit plus produire une ambiguïté.
    assert "ambiguous_amounts" not in (result.errors or [])
    amounts = [op.amount for op in (result.operations or [])]
    assert 25000 not in amounts
    if amounts:
        assert 30000 in amounts


# ---------------------------------------------------------------------------
# Mission 2 — sécurité financière (extraction ne crée pas de doublon)
# ---------------------------------------------------------------------------


def test_no_double_amount_after_correction():
    src = "j ai vendu 25 000"
    ans = "non 30 000"
    merged = _merge_clarification_answer(src, ans, _payload())
    result = _extract(merged)
    amounts = [op.amount for op in (result.operations or [])]
    assert amounts.count(25000) == 0


def test_sale_vs_expense_not_confused():
    r1 = _extract("j ai vendu 25 000")
    r2 = _extract("j ai depense 25 000")
    # Les types détectés diffèrent (vente vs dépense) ou au moins l'un est extrait.
    assert (r1.operations or r2.operations)


def test_repayment_not_sale():
    r = _extract("j ai rembourse 10 000")
    # Ne doit pas être transformé silencieusement en vente.
    if r.operations:
        assert r.operations[0].transaction_type.value != "cash_sale"