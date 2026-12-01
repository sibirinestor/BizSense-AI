from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.accounting import DailyAccountClose
from app.models.ai_analysis import AIFinancialAnalysis
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount, User
from app.services.financial_analysis_provider import (
    FinancialAnalysisConfigurationError,
    FinancialAnalysisInvalidResponse,
    FinancialAnalysisResult,
    FinancialAnalysisTimeout,
)
from app.services.financial_analysis_service import (
    STATUS_FAILED,
    STATUS_PROCESSING,
    explain_reconciliation,
)


def _actor(db, auth_context):
    return db.get(User, auth_context["user"]["id"])


def _now():
    return datetime.now(timezone.utc)


def _account(
    db, *, business_id: str, opening_balance: int = 5000, account_type: str = "cash"
):
    a = FinancialAccount(
        business_id=business_id,
        name="Caisse cash" if account_type == "cash" else "Mobile Money",
        account_type=account_type,
        currency="XOF",
        opening_balance=opening_balance,
        current_balance=opening_balance,
        created_at=_now() - timedelta(days=30),
        updated_at=_now(),
    )
    db.add(a)
    db.flush()
    return a


def _tx(db, *, business_id: str, account_id: str, amount: int, occurred_at: datetime):
    t = Transaction(
        business_id=business_id,
        account_id=account_id,
        type=TransactionType.CASH_SALE,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="test",
        description="vente test",
        occurred_at=occurred_at,
    )
    db.add(t)
    db.flush()
    return t


def _close(db, *, business_id: str, account_id: str, close_date: date, theoretical: int, declared: int):
    c = DailyAccountClose(
        business_id=business_id,
        account_id=account_id,
        close_date=close_date,
        theoretical_balance=theoretical,
        declared_balance=declared,
        difference=declared - theoretical,
        currency="XOF",
        status="closed",
        idempotency_key=f"test-close-{uuid4().hex}",
        closed_at=_now(),
    )
    db.add(c)
    db.flush()
    return c


def _seed_balanced(db, *, business_id: str):
    close_date = date.today()
    account = _account(db, business_id=business_id, opening_balance=5000)
    _tx(db, business_id=business_id, account_id=account.id, amount=2000, occurred_at=datetime.combine(close_date, time(9, 0), tzinfo=timezone.utc))
    close = _close(db, business_id=business_id, account_id=account.id, close_date=close_date, theoretical=7000, declared=7000)
    db.commit()
    return account, close


def _valid_payload(close):
    return {
        "summary": "Écart analysé.",
        "facts": [
            {"statement": "Solde théorique.", "reference": "close.theoretical_balance", "amount": close.theoretical_balance},
            {"statement": "Solde déclaré.", "reference": "close.declared_balance", "amount": close.declared_balance},
        ],
        "hypotheses": [],
        "missing_data": [],
        "recommendations": [{"action": "Continuer les clôtures quotidiennes.", "priority": "low"}],
        "confidence": {"level": "high", "score": 90, "reasons": ["ok"]},
    }


class FakeProvider:
    name = "fake"

    def __init__(self, payload=None, exc=None):
        self.payload = payload
        self.exc = exc
        self.calls = 0

    async def analyze(self, snapshot):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return FinancialAnalysisResult(provider="fake", model="fake-model", payload=self.payload)


def test_pre_call_config_error_allows_same_key_retry(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    from app.services import financial_analysis_service as svc

    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: (_ for _ in ()).throw(FinancialAnalysisConfigurationError("bad config"))
    try:
        with pytest.raises(Exception):
            explain_reconciliation(
                db_session,
                business_id=auth_context["business_id"],
                close_id=close.id,
                idempotency_key="idem-pre-call-001",
                actor=_actor(db_session, auth_context),
            )
    finally:
        svc.build_financial_analysis_provider = old

    failed = db_session.query(AIFinancialAnalysis).filter_by(idempotency_key="idem-pre-call-001").one()
    assert failed.status == STATUS_FAILED
    assert failed.error_code == "configuration_error"

    provider = FakeProvider(payload=_valid_payload(close))
    execution = explain_reconciliation(
        db_session,
        business_id=auth_context["business_id"],
        close_id=close.id,
        idempotency_key="idem-pre-call-001",
        actor=_actor(db_session, auth_context),
        provider=provider,
    )
    assert provider.calls == 1
    assert execution.analysis.status == "completed"
    assert execution.replayed is False


def test_disabled_provider_is_pre_call_and_retryable_with_same_key(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])

    with pytest.raises(Exception) as excinfo:
        explain_reconciliation(
            db_session,
            business_id=auth_context["business_id"],
            close_id=close.id,
            idempotency_key="idem-disabled-001",
            actor=_actor(db_session, auth_context),
        )
    assert getattr(excinfo.value, "error_code", None) == "provider_disabled"

    failed = db_session.query(AIFinancialAnalysis).filter_by(idempotency_key="idem-disabled-001").one()
    assert failed.status == STATUS_FAILED
    assert failed.error_code == "provider_disabled"

    provider = FakeProvider(payload=_valid_payload(close))
    execution = explain_reconciliation(
        db_session,
        business_id=auth_context["business_id"],
        close_id=close.id,
        idempotency_key="idem-disabled-001",
        actor=_actor(db_session, auth_context),
        provider=provider,
    )
    assert provider.calls == 1
    assert execution.analysis.status == "completed"
    assert execution.replayed is False


def test_timeout_is_not_reclaimed_with_same_key(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=FinancialAnalysisTimeout("timeout"))
    with pytest.raises(Exception):
        explain_reconciliation(
            db_session,
            business_id=auth_context["business_id"],
            close_id=close.id,
            idempotency_key="idem-timeout-001",
            actor=_actor(db_session, auth_context),
            provider=provider,
        )

    failed = db_session.query(AIFinancialAnalysis).filter_by(idempotency_key="idem-timeout-001").one()
    assert failed.status == STATUS_FAILED
    assert failed.error_code == "timeout"

    provider2 = FakeProvider(payload=_valid_payload(close))
    execution = explain_reconciliation(
        db_session,
        business_id=auth_context["business_id"],
        close_id=close.id,
        idempotency_key="idem-timeout-001",
        actor=_actor(db_session, auth_context),
        provider=provider2,
    )
    # Résultat incertain: pas de nouvel appel externe, on rejoue l'échec.
    assert provider2.calls == 0
    assert execution.replayed is True
    assert execution.analysis.status == STATUS_FAILED
    assert execution.analysis.error_code == "timeout"


def test_invalid_response_certain_after_call_not_reclaimed(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=FinancialAnalysisInvalidResponse("bad json"))
    with pytest.raises(Exception):
        explain_reconciliation(
            db_session,
            business_id=auth_context["business_id"],
            close_id=close.id,
            idempotency_key="idem-invalid-001",
            actor=_actor(db_session, auth_context),
            provider=provider,
        )

    provider2 = FakeProvider(payload=_valid_payload(close))
    execution = explain_reconciliation(
        db_session,
        business_id=auth_context["business_id"],
        close_id=close.id,
        idempotency_key="idem-invalid-001",
        actor=_actor(db_session, auth_context),
        provider=provider2,
    )
    assert provider2.calls == 0
    assert execution.replayed is True
    assert execution.analysis.status == STATUS_FAILED


def test_same_key_different_close_rejected(db_session, auth_context):
    _, close1 = _seed_balanced(db_session, business_id=auth_context["business_id"])
    # second close on different date
    close2_date = date.today() - timedelta(days=1)
    account2 = _account(
        db_session,
        business_id=auth_context["business_id"],
        opening_balance=1000,
        account_type="mobile_money",
    )
    _tx(db_session, business_id=auth_context["business_id"], account_id=account2.id, amount=500, occurred_at=datetime.combine(close2_date, time(9, 0), tzinfo=timezone.utc))
    close2 = _close(db_session, business_id=auth_context["business_id"], account_id=account2.id, close_date=close2_date, theoretical=1500, declared=1500)
    db_session.commit()

    provider = FakeProvider(payload=_valid_payload(close1))
    explain_reconciliation(
        db_session,
        business_id=auth_context["business_id"],
        close_id=close1.id,
        idempotency_key="idem-conflict-001",
        actor=_actor(db_session, auth_context),
        provider=provider,
    )

    with pytest.raises(Exception) as excinfo:
        explain_reconciliation(
            db_session,
            business_id=auth_context["business_id"],
            close_id=close2.id,
            idempotency_key="idem-conflict-001",
            actor=_actor(db_session, auth_context),
            provider=FakeProvider(payload=_valid_payload(close2)),
        )
    assert "idempotence" in str(excinfo.value).lower() or excinfo.value.status_code == 409


def test_stale_processing_marked_failed_unknown(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    stale = AIFinancialAnalysis(
        business_id=auth_context["business_id"],
        analysis_type="reconciliation_explanation",
        close_id=close.id,
        account_id=close.account_id,
        period_start=close.close_date,
        period_end=close.close_date,
        status=STATUS_PROCESSING,
        snapshot_hash="stale-hash",
        snapshot_json="{}",
        idempotency_key="idem-stale-001",
        created_by_user_id=auth_context["user"]["id"],
        created_at=_now() - timedelta(minutes=11),
    )
    db_session.add(stale)
    db_session.commit()

    execution = explain_reconciliation(
        db_session,
        business_id=auth_context["business_id"],
        close_id=close.id,
        idempotency_key="idem-stale-001",
        actor=_actor(db_session, auth_context),
        provider=FakeProvider(payload=_valid_payload(close)),
    )
    assert execution.replayed is True
    assert execution.analysis.status == STATUS_FAILED
    assert execution.analysis.error_code == "stale_processing_unknown"
