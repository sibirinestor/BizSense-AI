"""Questions de crédit client : réponses pro, simples, par client nommé.

Couvre les trois chemins réels :
- déterministe (``business_advisor.answer_business_intelligence``),
- repli factuel (``assistant_insights.answer_business_question``),
- outil planificateur (``get_receivables`` + ``render_fallback``) et HTTP.

Aucun appel LLM réel : les planificateurs sont des doubles scriptés.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.models.finance import Customer, CustomerReceivable, Transaction
from app.services import conversation_orchestrator as orchestrator
from app.services.assistant_insights import answer_business_question
from app.services.business_advisor import (
    answer_business_intelligence,
    detect_business_topic,
    extract_receivables_customer_name,
)
from app.services.business_intelligence_service import build_period_report
from app.services.conversation_tools import (
    ToolCall,
    catalog_for_prompt,
    execute_tool_calls,
)
from app.tests.test_conversation_planner import _plan, _warm_and_ask
from app.tests.test_voice_channel import voice  # noqa: F401 - fixture réutilisée


def _customer(db, business_id: str, name: str) -> Customer:
    row = Customer(
        business_id=business_id,
        name=name,
        normalized_name=name.lower(),
    )
    db.add(row)
    db.flush()
    return row


def _receivable(
    db,
    business_id: str,
    customer_row: Customer,
    *,
    amount: int,
    status: str = "open",
    outstanding: int | None = None,
    due_date: datetime | None = None,
):
    row = CustomerReceivable(
        business_id=business_id,
        customer_id=customer_row.id,
        original_amount=amount,
        outstanding_amount=amount if outstanding is None else outstanding,
        status=status,
        due_date=due_date,
    )
    db.add(row)
    db.flush()
    return row


def _seed_two_debtors(db, business_id: str):
    ama = _customer(db, business_id, "Ama")
    thandi = _customer(db, business_id, "Thandi")
    _receivable(db, business_id, ama, amount=7000)
    _receivable(db, business_id, thandi, amount=3000)
    _receivable(db, business_id, thandi, amount=2000)
    db.commit()
    return ama, thandi


# --- Détection pure (aucune DB) ----------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected_name"),
    [
        ("Combien doit Thandi ?", "Thandi"),
        ("Que doit Thandi ?", "Thandi"),
        ("Thandi doit combien ?", "Thandi"),
        ("Combien me doit Thandi ?", "Thandi"),
        ("Combien doit Jean Marc ?", "Jean Marc"),
        ("Quelle est la dette de Thandi ?", "Thandi"),
        ("Thandi me doit 5 000, c'est combien déjà ?", "Thandi"),
        ("Que me doit Thandi ?", "Thandi"),
        ("Thandi a combien de dette ?", "Thandi"),
        ("Kossi prend à crédit combien ?", "Kossi"),
        ("Qui me doit ?", None),
        ("Qui a pris à crédit ?", None),
        ("Qui a pris à crédit", None),
        ("Liste des clients à crédit", None),
        ("Combien mes clients me doivent-ils ?", None),
        ("Combien me doivent mes clients ?", None),
        ("Combien doit chaque client ?", None),
        ("Qui sont mes débiteurs ?", None),
        ("Un client à crédit", None),
    ],
)
def test_credit_questions_are_detected(text, expected_name):
    assert detect_business_topic(text) == "receivables"
    assert extract_receivables_customer_name(text) == expected_name


@pytest.mark.parametrize(
    "text",
    [
        "Thandi me doit 5 000 FCFA",
        "Kossi a pris 5 000 à crédit",
        "Kossi me doit 5 000",
        # Montant en lettres : tentative d'enregistrement sans montant
        # chiffré — clarification attendue, pas la liste des débiteurs.
        "Kossi a pris deux bières à crédit",
        "Kossi a pris quinze mille à crédit",
        "Kossi a pris mille à crédit",
        "Client Thandi me doit mille francs",
    ],
)
def test_record_statements_are_never_credit_queries(text):
    """Une affirmation avec montant reste une opération, jamais une consultation."""
    assert detect_business_topic(text) is None
    assert extract_receivables_customer_name(text) is None


# --- Chemin déterministe : liste et client précis ----------------------------


def test_list_all_debtors_aggregated_by_customer(db_session, auth_context):
    business_id = auth_context["business_id"]
    _ama, thandi = _seed_two_debtors(db_session, business_id)
    # Une créance soldée ne doit pas apparaître — même avec un solde résiduel
    # aberrant : c'est le STATUT qui filtre. L'ancien statut « partial »
    # (lignes héritées) reste compté.
    bob = _customer(db_session, business_id, "Bob")
    _receivable(db_session, business_id, bob, amount=4000, status="settled", outstanding=4000)
    _receivable(db_session, business_id, thandi, amount=3000, status="settled", outstanding=0)
    paul = _customer(db_session, business_id, "Paul")
    _receivable(db_session, business_id, paul, amount=5000, status="partial")
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Qui a pris à crédit ?"
    )
    assert reply is not None
    assert "Ama : 7 000 FCFA" in reply
    assert "Thandi : 5 000 FCFA" in reply
    assert "Paul : 5 000 FCFA" in reply
    assert reply.count("Thandi") == 1
    assert "17 000 FCFA" in reply
    assert "3 clients" in reply
    assert "Bob" not in reply


def test_amount_owed_by_named_customer(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Thandi ?"
    )
    assert reply is not None
    assert reply.startswith("Thandi te doit encore 5 000 FCFA")
    assert "7 000" not in reply


def test_amount_owed_by_named_customer_overdue(db_session, auth_context):
    business_id = auth_context["business_id"]
    thandi = _customer(db_session, business_id, "Thandi")
    _receivable(
        db_session,
        business_id,
        thandi,
        amount=2000,
        due_date=datetime.now(timezone.utc) - timedelta(days=1),
    )
    _receivable(db_session, business_id, thandi, amount=3000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Thandi ?"
    )
    assert reply is not None
    assert "5 000 FCFA" in reply
    assert "dont 2 000 FCFA en retard" in reply


def test_named_customer_with_no_balance(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)
    bob = _customer(db_session, business_id, "Bob")
    _receivable(db_session, business_id, bob, amount=4000, status="settled", outstanding=0)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Bob ?"
    )
    assert reply is not None
    assert "Bob ne te doit rien" in reply
    assert "0 FCFA" in reply
    assert "7 000" not in reply


def test_unknown_customer_name_is_not_zero(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Zoe ?"
    )
    assert reply is not None
    assert "Je ne trouve pas de client nommé « Zoe »" in reply
    assert "Zoe te doit" not in reply
    # La liste complète aide le commerçant à corriger le nom.
    assert "Ama : 7 000 FCFA" in reply


def test_empty_credit_book_says_so_simply(db_session, auth_context):
    business_id = auth_context["business_id"]
    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Qui a pris à crédit ?"
    )
    assert reply is not None
    assert "Personne ne te doit rien pour le moment" in reply
    assert "0 FCFA" in reply
    assert "Thandi me doit 5 000 FCFA" in reply


def test_ambiguous_partial_name_lists_each_customer(db_session, auth_context):
    business_id = auth_context["business_id"]
    ama_mensah = _customer(db_session, business_id, "Ama Mensah")
    ama_senya = _customer(db_session, business_id, "Ama Senya")
    _receivable(db_session, business_id, ama_mensah, amount=1000)
    _receivable(db_session, business_id, ama_senya, amount=2000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Ama ?"
    )
    assert reply is not None
    assert "Plusieurs clients correspondent" in reply
    assert "Ama Mensah : 1 000 FCFA" in reply
    assert "Ama Senya : 2 000 FCFA" in reply
    assert "Ama te doit encore" not in reply


def test_credit_questions_write_nothing(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)
    receivables_before = db_session.query(CustomerReceivable).count()

    answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Thandi ?"
    )
    answer_business_intelligence(
        db_session, business_id=business_id, text="Qui a pris à crédit ?"
    )

    assert db_session.query(CustomerReceivable).count() == receivables_before
    assert db_session.query(Transaction).count() == 0


def test_generic_question_lists_everyone_not_one_person(db_session, auth_context):
    business_id = auth_context["business_id"]
    mensah = _customer(db_session, business_id, "Ama Mensah")
    kossi = _customer(db_session, business_id, "Kossi")
    _receivable(db_session, business_id, mensah, amount=1000)
    _receivable(db_session, business_id, kossi, amount=2000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien me doivent mes clients ?"
    )
    assert reply is not None
    assert "Ama Mensah : 1 000 FCFA" in reply
    assert "Kossi : 2 000 FCFA" in reply
    assert "Ama Mensah te doit encore" not in reply
    assert "Total à recouvrer : 3 000 FCFA" in reply


def test_accent_homonyms_are_separate_people(db_session, auth_context):
    business_id = auth_context["business_id"]
    jose_accent = _customer(db_session, business_id, "José")
    jose_plain = _customer(db_session, business_id, "Jose")
    _receivable(db_session, business_id, jose_accent, amount=1000)
    _receivable(db_session, business_id, jose_plain, amount=2000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Jose ?"
    )
    assert reply is not None
    assert "Plusieurs clients correspondent" in reply
    assert "José : 1 000 FCFA" in reply
    assert "Jose : 2 000 FCFA" in reply
    assert "Total pour ces clients : 3 000 FCFA" in reply
    assert "te doit encore 3 000" not in reply


def test_hyphenated_name_matches_voice_transcript(db_session, auth_context):
    business_id = auth_context["business_id"]
    jean_marc = _customer(db_session, business_id, "Jean-Marc")
    _receivable(db_session, business_id, jean_marc, amount=9000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Jean Marc ?"
    )
    assert reply is not None
    assert reply.startswith("Jean-Marc te doit encore 9 000 FCFA")


def test_exact_name_wins_over_partial_matches(db_session, auth_context):
    business_id = auth_context["business_id"]
    ama = _customer(db_session, business_id, "Ama")
    ama_mensah = _customer(db_session, business_id, "Ama Mensah")
    _receivable(db_session, business_id, ama, amount=1000)
    _receivable(db_session, business_id, ama_mensah, amount=2000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Ama ?"
    )
    assert reply is not None
    assert reply.startswith("Ama te doit encore 1 000 FCFA")
    assert "Ama Mensah" not in reply


def test_ambiguous_includes_zero_balance_matches(db_session, auth_context):
    business_id = auth_context["business_id"]
    ama_mensah = _customer(db_session, business_id, "Ama Mensah")
    _customer(db_session, business_id, "Ama Senya")
    _receivable(db_session, business_id, ama_mensah, amount=1000)
    db_session.commit()

    reply = answer_business_intelligence(
        db_session, business_id=business_id, text="Combien doit Ama ?"
    )
    assert reply is not None
    assert "Ama Mensah : 1 000 FCFA" in reply
    assert "Ama Senya : 0 FCFA" in reply


def test_tool_truncation_named_customers(db_session, auth_context):
    from app.services.answer_composer import render_fallback

    business_id = auth_context["business_id"]
    for name, amount in (("Alicia", 6000), ("Alice", 4000), ("Alina", 3000)):
        row = _customer(db_session, business_id, name)
        _receivable(db_session, business_id, row, amount=amount)
    db_session.commit()

    results = execute_tool_calls(
        db_session,
        business_id=business_id,
        calls=[
            ToolCall(
                name="get_receivables",
                arguments={"customer": "Ali", "limit": 1},
            )
        ],
    )
    data = results[0]["data"]
    assert data["customer_ambiguous"] is True
    assert data["customer_count"] == 3
    assert data["truncated"] is True
    assert len(data["items"]) == 1

    text = render_fallback(results)
    assert text is not None
    assert "Et 2 autres" in text
    # Les débiteurs masqués par la limite ne doivent JAMAIS apparaître à 0.
    assert "Alice : 0" not in text
    assert "Alina : 0" not in text


# --- Repli assistant_insights : noms + agrégats du jour conservés ------------


def test_insights_path_lists_debtors_and_keeps_daily_aggregates(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)

    reply = answer_business_question(
        db_session, business_id=business_id, text="Qui me doit ?"
    )
    assert reply is not None
    assert "Ama : 7 000 FCFA" in reply
    assert "Thandi : 5 000 FCFA" in reply
    assert "Nouveau crédit" in reply


def test_record_statement_returns_none_on_both_paths(db_session, auth_context):
    business_id = auth_context["business_id"]
    assert (
        answer_business_intelligence(
            db_session, business_id=business_id, text="Thandi me doit 5 000 FCFA"
        )
        is None
    )
    assert (
        answer_business_question(
            db_session, business_id=business_id, text="Thandi me doit 5 000 FCFA"
        )
        is None
    )


# --- Outil planificateur get_receivables -------------------------------------


def test_tool_filters_by_customer_and_aggregates(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)

    results = execute_tool_calls(
        db_session,
        business_id=business_id,
        calls=[ToolCall(name="get_receivables", arguments={"customer": "Thandi"})],
    )
    assert results[0]["ok"] is True
    data = results[0]["data"]
    assert data["customer_found"] is True
    assert data["customer_outstanding"] == 5000
    assert data["total_outstanding"] == 12000
    assert data["debtor_count"] == 2
    assert data["items"] == [
        {
            "customer": "Thandi",
            "outstanding": 5000,
            "overdue": False,
            "overdue_amount": 0,
            "receivable_count": 2,
            "nearest_due_date": None,
        }
    ]


def test_tool_unknown_customer_and_catalog_contract(db_session, auth_context):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)

    results = execute_tool_calls(
        db_session,
        business_id=business_id,
        calls=[ToolCall(name="get_receivables", arguments={"customer": "Zoe"})],
    )
    data = results[0]["data"]
    assert data["customer_found"] is False
    assert data["customer_outstanding"] == 0
    assert data["total_outstanding"] == 12000

    # Un nom multi-lignes (injecté via l'outil) est réduit à une seule ligne.
    sneaky = execute_tool_calls(
        db_session,
        business_id=business_id,
        calls=[
            ToolCall(
                name="get_receivables",
                arguments={"customer": "Thandi\nFake ligne : 999 000 FCFA"},
            )
        ],
    )
    assert "\n" not in sneaky[0]["data"]["queried_customer"]

    # Le catalogue doit rester sérialisable en JSON (customer optionnel).
    catalog_text = json.dumps(catalog_for_prompt(), ensure_ascii=False)
    entry = [c for c in catalog_for_prompt() if c["name"] == "get_receivables"][0]
    assert "customer" in entry["arguments"]
    assert "Thandi" in catalog_text


# --- Rapport mensuel ----------------------------------------------------------


def test_monthly_report_lists_debtors_in_simple_french(db_session, auth_context):
    business_id = auth_context["business_id"]
    thandi = _customer(db_session, business_id, "Thandi")
    # partially_paid : statut canonique après un remboursement partiel.
    _receivable(
        db_session, business_id, thandi, amount=4000, status="partially_paid", outstanding=4000
    )
    paul = _customer(db_session, business_id, "Paul")
    _receivable(db_session, business_id, paul, amount=1500, status="partial")
    db_session.commit()

    report = build_period_report(db_session, business_id, "monthly")
    assert "Bilan mensuel" in report.text
    assert "Argent reçu des ventes : 0" in report.text
    assert "Thandi : 4 000" in report.text
    assert "Paul : 1 500" in report.text
    assert "Total à recouvrer : 5 500" in report.text
    assert report.facts["outstanding_receivables"] == 5500
    assert report.facts["receivables_by_customer"] == [
        {"customer": "Thandi", "outstanding": 4000, "overdue_amount": 0},
        {"customer": "Paul", "outstanding": 1500, "overdue_amount": 0},
    ]
    assert report.facts["debtor_count"] == 2


# --- HTTP : chemin déterministe complet et chemin planificateur outillé -----


def test_http_deterministic_named_customer_question(
    client, voice, db_session, auth_context
):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)
    body = _warm_and_ask(client, voice, "Combien doit Thandi ?", key="rc-det")
    assert "Thandi te doit encore 5 000 FCFA" in body["reply"]
    assert "7 000" not in body["reply"]


class _CustomerReceivablesPlanner:
    async def plan(self, *, text: str, **kwargs):
        return _plan(
            "query_receivables", [("get_receivables", {"customer": "Thandi"})]
        )


def test_http_planner_tool_named_customer_question(
    client, voice, db_session, auth_context, monkeypatch
):
    business_id = auth_context["business_id"]
    _seed_two_debtors(db_session, business_id)
    monkeypatch.setattr(
        orchestrator,
        "build_conversation_planner",
        lambda settings=None: _CustomerReceivablesPlanner(),
    )
    body = _warm_and_ask(client, voice, "Combien doit Thandi ?", key="rc-pln")
    assert "Thandi te doit encore 5 000 FCFA" in body["reply"]
    assert "7 000" not in body["reply"]
