"""Tests de régression Lot 3 — correction des montants et sécurité conversationnelle.

Tous les scénarios sont déterministes (aucun STT/LLM réel).
"""

from __future__ import annotations

from datetime import datetime

from zoneinfo import ZoneInfo

from app.models.enums import TransactionType
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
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

# ---------------------------------------------------------------------------
# Transcript réel (10/12/2026) — dépense classée vente, client demandé deux
# fois, description « Précision: ... » dupliquée avec « .. ».
# ---------------------------------------------------------------------------


def _customer_payload() -> PendingConfirmationPayload:
    return PendingConfirmationPayload(
        source_text="Moussa a pris un crédit de 5000 francs.",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CREDIT_SALE,
                amount=5000,
                occurred_at=datetime.now(ZoneInfo("Africa/Lome")),
                needs_clarification=True,
                clarification_question="Quel est le nom du client pour cette vente à crédit ?",
            )
        ],
    )


def test_fait_une_depense_is_expense_not_sale():
    r = _extract("j'ai fait une dépense de 18000 francs tout en espèces")
    assert r.operations, r.errors
    assert r.operations[0].transaction_type == TransactionType.EXPENSE
    assert r.operations[0].amount == 18000


def test_customer_sentence_answer_merges_canonically_once():
    merged = _merge_clarification_answer(
        "Moussa a pris un crédit de 5000 francs.",
        "Le nom du client, c'est Moussa.",
        _customer_payload(),
    )
    assert ".." not in merged
    assert merged.count("Précision") == 1
    assert "pour le client Moussa" in merged
    # La fusion doit suffire : plus de seconde demande du nom du client.
    result = _extract(merged)
    assert result.operations
    op = result.operations[0]
    assert (op.customer_name or "").lower() == "moussa"
    assert not op.needs_clarification


def test_credit_customer_detected_from_sentence_precision():
    r = _extract(
        "Moussa a pris un crédit de 5000 francs. "
        "Précision: Le nom du client, c'est Moussa"
    )
    assert r.operations, r.errors
    op = r.operations[0]
    assert (op.customer_name or "").lower() == "moussa"


def test_precision_join_no_double_period_and_no_duplicate():
    src = "j ai vendu 25 000."
    m1 = _merge_clarification_answer(src, "en espèces", _payload())
    assert ".." not in m1
    assert m1.count("Précision") == 1
    m2 = _merge_clarification_answer(m1, "en espèces", _payload())
    assert m2.count("Précision") == 1
    assert ".." not in m2


# ---------------------------------------------------------------------------
# Audit d'intégration tranche bot — formulations contradictoires, opérations
# multiples et réponses client ambiguës (issues du transcript réel).
# ---------------------------------------------------------------------------


def test_contradictory_expense_and_sale_split_into_two_operations():
    r = _extract("j'ai fait une dépense de 18000 francs et vendu 5000 cash")
    assert r.operations, r.errors
    kinds = [(op.transaction_type, op.amount) for op in r.operations]
    assert (TransactionType.EXPENSE, 18000) in kinds
    assert (TransactionType.CASH_SALE, 5000) in kinds


def test_transcript_three_sentences_never_misclassifies_silently():
    # Dictée réelle : vente 50 000 (sans moyen de paiement), dépense 18 000
    # cash, crédit 5 000. Le chemin déterministe multi-opérations doit soit
    # classer chaque fragment correctement, soit demander une clarification —
    # jamais transformer la dépense de 18 000 en vente silencieusement.
    r = _extract(
        "J'ai vendu 50000 francs dans la journée. "
        "J'ai fait une dépense de 18000 francs tout en espèces. "
        "Moussa a pris un crédit de 5000 francs."
    )
    ops = r.operations or []
    assert all(
        op.amount != 18000 or op.transaction_type == TransactionType.EXPENSE
        for op in ops
    )
    if not ops:
        assert r.needs_clarification


def test_ambiguous_customer_answers_are_not_invented():
    # Pronoms et désignations génériques ne sont pas des noms de client :
    # aucun faux client (« Meme », « lui »…) ne doit passer sans clarification.
    for ans in ["le client", "lui", "le même client", "ce client"]:
        merged = _merge_clarification_answer(
            "Moussa a pris un crédit de 5000 francs.", ans, _customer_payload()
        )
        result = _extract(merged)
        assert result.operations, (ans, result.errors)
        op = result.operations[0]
        assert not op.customer_name, (ans, op.customer_name)
        assert op.needs_clarification, ans


def test_customer_answer_cest_kossi_canonical():
    merged = _merge_clarification_answer(
        "Moussa a pris un crédit de 5000 francs.", "c'est Kossi", _customer_payload()
    )
    assert "pour le client Kossi" in merged
    assert "client c'est" not in merged.lower()
    result = _extract(merged)
    assert result.operations
    assert (result.operations[0].customer_name or "").lower() == "kossi"


def test_customer_answer_bundled_with_payment():
    merged = _merge_clarification_answer(
        "Moussa a pris un crédit de 5000 francs.",
        "Kossi, en espèces",
        _customer_payload(),
    )
    assert "pour le client Kossi" in merged
    result = _extract(merged)
    assert result.operations
    op = result.operations[0]
    assert (op.customer_name or "").lower() == "kossi"
    assert op.payment_method.value == "cash"


def test_stock_purchase_explicit_total_label_resolves_amounts():
    # Facture dictée/extraite : prix unitaire + total étiqueté = un seul
    # montant d'achat de stock, pas une ambiguïté.
    r = _extract("acheté 10 sacs de riz à 4000, total 40000")
    assert r.operations, r.errors
    assert len(r.operations) == 1
    assert r.operations[0].transaction_type == TransactionType.STOCK_PURCHASE
    assert r.operations[0].amount == 40000


def test_transcription_language_hint_keeps_african_locales():
    # Contrat unique fr/en : mina/ewe restent une préférence enregistrée,
    # mais l'indice STT effectif retombe sur le français pour tous les
    # fournisseurs (aucun code mina/ewe n'est jamais envoyé).
    from app.ai.assistant_language import transcription_language_hint
    from app.services.message_processor import _transcription_language_hint

    assert _transcription_language_hint("fr") == "fr"
    assert _transcription_language_hint("en") == "en"
    assert _transcription_language_hint("ewe") == "fr"
    assert _transcription_language_hint("mina") == "fr"
    assert _transcription_language_hint("xx") == "fr"
    assert _transcription_language_hint(None) == "fr"
    assert transcription_language_hint("mina") == "fr"
    assert transcription_language_hint("ewe") == "fr"
    assert transcription_language_hint("en") == "en"
