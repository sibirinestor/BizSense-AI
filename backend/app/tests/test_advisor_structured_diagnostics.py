"""Advisor 1.0 — diagnostics structurés, bornés et traçables.

Chaque diagnostic doit contenir une observation, des preuves chiffrées, une
période, des causes possibles présentées comme hypothèses, un niveau de
confiance, des limites et une action. Les montants proviennent uniquement des
transactions confirmées du commerce interrogé.
"""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount
from app.services.business_advisor import answer_business_intelligence
from app.services.business_reasoning_service import (
    build_diagnostic,
    detect_diagnostic_kind,
)
from app.services.financial_calendar import business_today, week_bounds


def _account(db, business_id: str, *, account_type: str = "cash") -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse" if account_type == "cash" else "Mobile Money",
        account_type=account_type,
        currency="XOF",
        opening_balance=0,
        current_balance=0,
        created_at=datetime.now(timezone.utc) - timedelta(days=30),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(account)
    db.flush()
    return account


def _customer(db, business_id: str, name: str) -> Customer:
    customer = Customer(
        business_id=business_id,
        name=name,
        normalized_name=name.lower(),
    )
    db.add(customer)
    db.flush()
    return customer


def _receivable(
    db,
    *,
    business_id: str,
    customer_id: str,
    outstanding: int,
    status: str = "open",
    due_date: datetime | None = None,
) -> CustomerReceivable:
    row = CustomerReceivable(
        business_id=business_id,
        customer_id=customer_id,
        original_amount=max(outstanding, 1),
        outstanding_amount=outstanding,
        due_date=due_date,
        status=status,
        created_at=datetime.now(timezone.utc) - timedelta(days=20),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.flush()
    return row


def _transaction(
    db,
    *,
    business_id: str,
    account_id: str,
    transaction_type: TransactionType,
    amount: int,
    occurred_at: datetime,
    category: str = "divers",
) -> Transaction:
    row = Transaction(
        business_id=business_id,
        account_id=account_id,
        type=transaction_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category=category,
        occurred_at=occurred_at,
    )
    db.add(row)
    db.flush()
    return row


def _at(day: date, hour: int = 10) -> datetime:
    return datetime.combine(day, time(hour, 0), tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Pourquoi ma caisse baisse cette semaine ?", "cash_drop"),
        ("Explique-moi cet écart de caisse", "cash_gap"),
        ("Quelles créances sont en retard ?", "overdue_receivables"),
        ("Mes créances augmentent trop", "receivables_accumulation"),
        ("Pourquoi mes dépenses augmentent ?", "expense_rise"),
        ("Mes ventes baissent, comment faire ?", "activity_drop"),
        ("Est-ce que mes données sont fiables ?", "data_quality"),
        ("Quels sont mes meilleurs produits ?", None),
    ],
)
def test_detect_diagnostic_kind(text: str, expected: str | None):
    assert detect_diagnostic_kind(text) == expected


def test_cash_diagnostic_is_structured_and_isolated_by_business(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    business = db_session.get(Business, business_id)
    today = business_today(business)
    account = _account(db_session, business_id)
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=10000,
        occurred_at=_at(today),
        category="vente",
    )
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=12000,
        occurred_at=_at(today, 11),
        category="transport",
    )

    # Deuxième commerce : ses montants ne doivent jamais apparaître.
    other_business = Business(
        owner_user_id=auth_context["user"]["id"],
        name="Autre boutique",
        timezone="Africa/Lome",
        currency="XOF",
    )
    db_session.add(other_business)
    db_session.flush()
    other_account = _account(db_session, other_business.id)
    _transaction(
        db_session,
        business_id=other_business.id,
        account_id=other_account.id,
        transaction_type=TransactionType.CASH_SALE,
        amount=999999,
        occurred_at=_at(today),
        category="vente",
    )

    diagnostic = build_diagnostic(
        db_session, business_id=business_id, kind="cash_drop", today=today
    )

    assert diagnostic is not None
    message = diagnostic.as_message()
    assert "Diagnostic" in message
    assert "Observation" in message
    assert "Preuves" in message
    assert "Causes possibles" in message
    assert "Confiance" in message
    assert "Limites" in message
    assert "Action recommandée" in message
    assert "10 000 FCFA" in message
    assert "12 000 FCFA" in message
    assert "999 999" not in message
    assert diagnostic.period_start <= today <= diagnostic.period_end


def test_expense_diagnostic_names_the_top_category(auth_context, db_session):
    business_id = auth_context["business_id"]
    business = db_session.get(Business, business_id)
    today = business_today(business)
    account = _account(db_session, business_id)
    week_start, _ = week_bounds(today)
    previous_day = week_start - timedelta(days=7)
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=5000,
        occurred_at=_at(today),
        category="transport",
    )
    _transaction(
        db_session,
        business_id=business_id,
        account_id=account.id,
        transaction_type=TransactionType.EXPENSE,
        amount=1000,
        occurred_at=_at(previous_day),
        category="transport",
    )

    diagnostic = build_diagnostic(
        db_session, business_id=business_id, kind="expense_rise", today=today
    )

    assert diagnostic is not None
    message = diagnostic.as_message()
    assert "Hausse des dépenses" in message
    assert "transport" in message
    assert "5 000 FCFA" in message
    assert "1 000 FCFA" in message
    assert any(
        "dépense" in cause.lower() or "facture" in cause.lower()
        for cause in diagnostic.possible_causes
    )


def test_overdue_receivables_use_outstanding_amount_and_ignore_settled(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    koffi = _customer(db_session, business_id, "Koffi")
    ama = _customer(db_session, business_id, "Ama")
    _receivable(
        db_session,
        business_id=business_id,
        customer_id=koffi.id,
        outstanding=7000,
        status="open",
        due_date=datetime.now(timezone.utc) - timedelta(days=2),
    )
    # Réglée : ne doit plus être comptée.
    _receivable(
        db_session,
        business_id=business_id,
        customer_id=ama.id,
        outstanding=3000,
        status="settled",
        due_date=datetime.now(timezone.utc) - timedelta(days=2),
    )

    other_business = Business(
        owner_user_id=auth_context["user"]["id"],
        name="Boutique voisine",
        timezone="Africa/Lome",
        currency="XOF",
    )
    db_session.add(other_business)
    db_session.flush()
    other_customer = _customer(db_session, other_business.id, "Inconnu")
    _receivable(
        db_session,
        business_id=other_business.id,
        customer_id=other_customer.id,
        outstanding=9000,
        status="open",
        due_date=datetime.now(timezone.utc) - timedelta(days=2),
    )

    diagnostic = build_diagnostic(
        db_session,
        business_id=business_id,
        kind="overdue_receivables",
        today=business_today(db_session.get(Business, business_id)),
    )

    assert diagnostic is not None
    message = diagnostic.as_message()
    assert "Koffi" in message
    assert "7 000 FCFA" in message
    assert "3 000 FCFA" not in message
    assert "9 000 FCFA" not in message
    assert "Aucune cause unique" not in message


def test_data_quality_diagnostic_does_not_invent_missing_figures(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    diagnostic = build_diagnostic(
        db_session,
        business_id=business_id,
        kind="data_quality",
        today=business_today(db_session.get(Business, business_id)),
    )

    assert diagnostic is not None
    message = diagnostic.as_message()
    assert "Qualité des données" in message
    assert "ventes" in message
    assert diagnostic.confidence == "faible"
    assert "ne complète jamais un chiffre manquant" in message


def test_answer_business_intelligence_routes_diagnostic_before_descriptive_answers(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    answer = answer_business_intelligence(
        db_session,
        business_id=business_id,
        text="Pourquoi mes dépenses augmentent-elles ?",
    )
    assert answer is not None
    assert "Diagnostic" in answer
    assert "Hausse des dépenses" in answer

    descriptive = answer_business_intelligence(
        db_session,
        business_id=business_id,
        text="Quels sont mes meilleurs produits ?",
    )
    assert descriptive is None or "Diagnostic" not in descriptive
