"""Corpus finalisation — 20 diagnostics : type, structure, traçabilité, isolation."""

import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import pytest

from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import Business, FinancialAccount
from app.services.business_advisor import answer_business_intelligence
from app.services.business_reasoning_service import (
    detect_diagnostic_kind,
)
from app.services.financial_calendar import business_today

CORPUS_DIR = Path(__file__).parent / "corpus" / "ai_finalization"
CASES = json.loads((CORPUS_DIR / "diagnostics.json").read_text(encoding="utf-8"))["cases"]

REQUIRED_SECTIONS = (
    "Diagnostic",
    "Période",
    "Observation",
    "Preuves",
    "Causes possibles",
    "Confiance",
    "Limites",
    "Action recommandée",
)


def _seed_diagnostic_fixture(db, business_id: str) -> None:
    """Fixture stable : quelques mouvements confirmés, une créance échue."""
    business = db.get(Business, business_id)
    today = business_today(business)
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse",
        account_type="cash",
        currency="XOF",
        opening_balance=0,
        current_balance=0,
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(account)
    db.flush()
    moment = datetime.combine(today, time(9, 0), tzinfo=timezone.utc)
    db.add_all(
        [
            Transaction(
                business_id=business_id,
                account_id=account.id,
                type=TransactionType.CASH_SALE,
                status=TransactionStatus.CONFIRMED,
                amount=12000,
                currency="XOF",
                payment_method=PaymentMethod.CASH,
                category="vente",
                occurred_at=moment,
            ),
            Transaction(
                business_id=business_id,
                account_id=account.id,
                type=TransactionType.EXPENSE,
                status=TransactionStatus.CONFIRMED,
                amount=9000,
                currency="XOF",
                payment_method=PaymentMethod.CASH,
                category="transport",
                occurred_at=moment + timedelta(hours=1),
            ),
        ]
    )
    db.flush()


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_diagnostic_corpus(case, auth_context, db_session):
    business_id = auth_context["business_id"]
    _seed_diagnostic_fixture(db_session, business_id)

    kind = detect_diagnostic_kind(case["question"])
    assert kind == case["kind"], f"{case['id']}: kind={kind}"

    message = answer_business_intelligence(
        db_session, business_id=business_id, text=case["question"]
    )
    assert message, case["id"]
    for section in REQUIRED_SECTIONS:
        assert section in message, f"{case['id']}: section {section!r} manquante"
    # Traçabilité : période bornée, confiance explicitée, limites listées,
    # action recommandée non vide, causes présentées comme hypothèses.
    assert "à vérifier" in message
    assert "Confiance : " in message
    assert "Limites : " in message
    assert "uniquement les mouvements confirmés" in message
    # Les montants ne sont jamais présentés comme un bénéfice inventé.
    assert "bénéfice certain" not in message
