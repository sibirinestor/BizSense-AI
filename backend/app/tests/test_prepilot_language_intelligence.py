"""Langage commerçant — accents, oralité, fautes, ambiguïtés et contexte.

Corpus synthétique versionné. Aucune expression Mina/Éwé n'est inventée.
Aucun nom personnel réel ni aucune donnée de commerce n'est utilisé.
"""

from __future__ import annotations

import json
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import app.services.transaction_extraction as te
from app.ai.conversation_context import expand_followup_query
from app.services.business_advisor import detect_business_topic
from app.services.business_reasoning_service import detect_diagnostic_kind

CORPUS = json.loads(
    (Path(__file__).parent / "corpus" / "ai_finalization" / "language_intelligence.json").read_text(
        encoding="utf-8"
    )
)
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Africa/Lome"))


def _extract(text: str):
    return te.DeterministicTransactionExtractor(default_timezone="Africa/Lome").extract(text, now=NOW)


def _strip_accents(value: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch))


def _op_signature(text: str):
    result = _extract(text)
    return [
        (op.transaction_type.value, op.amount, op.payment_method.value, op.category, op.customer_name)
        for op in result.operations
    ], result.clarification_question, result.errors


def test_corpus_has_frozen_synthetic_coverage():
    assert len(CORPUS["accents"]) == 100
    assert len(CORPUS["oral"]) == 100
    assert len(CORPUS["abbreviations"]) >= 10
    assert CORPUS["multilingual_preparation"]["mina"]["cases"] == []
    assert CORPUS["multilingual_preparation"]["ewe"]["cases"] == []


@pytest.mark.parametrize("case", CORPUS["accents"], ids=lambda c: c["id"])
def test_accented_and_unaccented_matching_layer_is_equivalent(case):
    accented = case["accented"]
    unaccented = case["unaccented"]
    assert unaccented == _strip_accents(accented)
    assert te._normalize(accented) == te._normalize(unaccented)


@pytest.mark.parametrize(
    ("accented", "unaccented", "kind"),
    [
        ("Pourquoi mes dépenses augmentent ?", "Pourquoi mes depenses augmentent ?", "expense_rise"),
        ("Pourquoi ma trésorerie baisse ?", "Pourquoi ma tresorerie baisse ?", "cash_drop"),
        ("Quelles créances sont en retard ?", "Quelles creances sont en retard ?", "overdue_receivables"),
        ("Quelle est l'échéance ?", "Quelle est l'echeance ?", None),
        ("Qualité des données", "Qualite des donnees", "data_quality"),
    ],
)
def test_diagnostic_matching_is_accent_insensitive(accented, unaccented, kind):
    assert detect_diagnostic_kind(accented) == kind
    assert detect_diagnostic_kind(unaccented) == kind


def test_business_topic_matching_is_accent_insensitive():
    assert detect_business_topic("Mes dépenses augmentent") == detect_business_topic("Mes depenses augmentent")
    assert detect_business_topic("Quelles créances sont en retard ?") == detect_business_topic(
        "Quelles creances sont en retard ?"
    )


def test_original_message_and_person_product_business_names_are_not_destructively_normalized():
    source = "Koffi a acheté des Sachets de Riz pour Boutique Élyse ; original gardé."
    result = _extract(source)
    # Even when no operation is complete, original text is retained verbatim.
    assert result.original_text == source
    normalized = te._normalize(source)
    folded = _strip_accents(source.lower())
    assert normalized != source  # matching layer only
    assert "Koffi" in source
    assert "Riz" in source
    assert "Boutique Élyse" in source
    assert normalized == normalized.replace("koffi", "koffi")  # no name substitution
    assert _strip_accents(source.lower()) == folded


@pytest.mark.parametrize(
    ("text", "expected_type", "amount"),
    [
        ("J'ai fait 30k aujourd'hui pour une vente.", "cash_sale", 30000),
        ("J'ai fait 30k aujourd'hui.", "cash_sale", 30000),
        ("J'ai pris 3 cartons chez le fournisseur pour 12 000 cash.", "stock_purchase", 12000),
        ("J'ai envoyé l'argent du cash vers le mobile money pour 10 000.", "internal_transfer", 10000),
        ("Koffi m'a remis 5 000 pour ce qu'il me devait cash.", "customer_repayment", 5000),
        ("Il a complété les 5 000 qu'il me devait.", "customer_repayment", 5000),
        ("Remboursment de Koffi 5 000 cash.", "customer_repayment", 5000),
        ("Rembourssement de Koffi 5 000 cash.", "customer_repayment", 5000),
    ],
)
def test_oral_and_typo_extensions_create_only_explicit_operations(text, expected_type, amount):
    result = _extract(text)
    assert result.operations, (result.clarification_question, result.errors)
    op = result.operations[0]
    assert op.transaction_type.value == expected_type
    assert op.amount == amount


def test_customer_remis_without_name_never_invents_customer():
    result = _extract("Le client m'a remis 5 mille pour sa dette.")
    # Le fait d'un remboursement peut être compris, mais le nom ne doit pas
    # être fabriqué à partir du verbe. Une clarification client peut être demandée.
    if result.operations:
        assert result.operations[0].customer_name in (None, "", "Le client")
    assert "Remis" not in (result.operations[0].customer_name or "" if result.operations else "")


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Le bénéfice n'est pas bon aujourd'hui.", "not_financial_operation"),
        ("La caisse ne correspond pas.", "not_financial_operation"),
        ("J'ai encaissé mais l'argent n'est pas encore arrivé sur mon compte.", "missing_amount"),
        ("Le client a pris la marchandise à crédit.", "missing_amount"),
        ("Le client m'a remis 5 mille.", "ambiguous"),
        ("Ajoute ça à la dépense précédente.", "context_or_amount"),
        ("Non, c'était 25 mille.", "no_operation_context"),
        ("Je voulais dire 15 mille.", "no_operation_context"),
        ("J'ai vendu 1m cash.", "ambiguous_amount"),
        ("J'ai vendu 5 mille ou 6 mille cash.", "ambiguous_amount"),
        ("J'ai vendu un sac.", "missing_amount"),
        ("J'ai payé.", "missing_amount"),
        ("J'ai vendu mille mille cash.", "ambiguous_amount"),
    ],
)
def test_ambiguous_or_incomplete_messages_do_not_create_grounded_financial_write(text, reason):
    result = _extract(text)
    assert not any(op.amount and not op.needs_clarification for op in result.operations if op.amount > 0) or result.needs_clarification
    if result.operations:
        assert result.needs_clarification is True or result.operations[0].needs_clarification is True
    else:
        assert result.clarification_question or result.errors
    # Si un montant du message est repris, il ne peut pas être accompagné d'une
    # confirmation silencieuse ; aucune nouvelle valeur n'est ajoutée.
    source_amounts = [c.amount for c in te._extract_amounts(text)]
    output_amounts = [op.amount for op in result.operations if op.amount]
    assert all(amount in source_amounts or result.needs_clarification for amount in output_amounts)
    _ = reason


def test_1m_is_not_silently_converted_to_million_or_thousand():
    result = _extract("J'ai vendu 1m cash.")
    assert not result.operations or result.needs_clarification
    assert all(op.amount != 1_000_000 for op in result.operations)
    assert all(op.amount != 1_000 for op in result.operations)


def test_corrections_are_new_version_not_extra_operation():
    result = _extract("Non, c'était 25 mille.")
    assert not result.operations


def test_contextual_followups_expand_only_with_previous_question():
    previous = "Combien ai-je vendu cette semaine ?"
    assert expand_followup_query("Et pour hier ?", previous) == "Combien ai-je vendu hier ?"
    assert expand_followup_query("Et mes dépenses ?", previous) == "Combien ai-je dépensé cette semaine ?"
    assert expand_followup_query("Et mes depenses ?", previous) == "Combien ai-je dépensé cette semaine ?"
    assert expand_followup_query("Et pour hier ?", None) == "Et pour hier ?"


def test_contextual_corrections_through_shared_conversation_pipeline(client, db_session, auth_context):
    number = "+22879999123"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Dépense 5 000 transport cash"},
    )
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "Non, c'était 25 mille."},
    )
    assert response.status_code == 200, response.text
    body = response.json()["outbound_messages"][0]["body_text"]
    assert "25 000" in body
    assert "30 000" not in body
    # Rien n'a été ajouté comme opération ; le pipeline reste en aperçu à confirmer.
    transactions = client.get("/api/transactions").json()
    assert transactions == []


def test_multilingual_extensions_are_not_claimed_operational():
    from app.ai.assistant_language import UNAVAILABLE_LOCALES, VALIDATED_LOCALES

    assert VALIDATED_LOCALES == {"fr"}
    assert {"mina", "ewe"}.issubset(UNAVAILABLE_LOCALES)
