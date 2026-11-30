"""Tests de concurrence financière sur PostgreSQL 16 réel.

Ces tests ne s'exécutent que si ``BIZSENSE_TEST_POSTGRES_URL`` est défini et
pointent vers une base de test isolée. Ils créent leur propre schéma, le
suppriment à la fin, et utilisent des sessions SQL indépendantes avec de vraies
transactions concurrentes (``ThreadPoolExecutor`` + ``Barrier``).

Ils ne remplacent pas les tests SQLite (comportement fonctionnel) : ils
vérifient les garanties ``SELECT ... FOR UPDATE`` et l'absence de corruption
sous concurrence.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import Base
from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, PendingConfirmationStatus, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, PendingConfirmation, Transaction
from app.models.merchant import Business, FinancialAccount, User
from app.schemas.receivable import RepaymentCreate
from app.schemas.transaction import (
    PendingConfirmationPayload,
    TransactionCancellation,
    TransactionCorrection,
    TransactionCreate,
    TransactionOperationDraft,
)
from app.services import transaction_service
from app.services.confirmation_service import (
    confirm_pending,
    create_pending_confirmation,
    create_receivable,
    get_or_create_default_account,
)
from app.services.financial_integrity import audit_business_balances
from app.services.receivable_service import ReceivableServiceError, repay_receivable
from app.services.transaction_service import (
    TransactionServiceError,
    cancel_transaction,
    correct_transaction,
    create_manual_transaction,
)

PG_URL = os.environ.get("BIZSENSE_TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="BIZSENSE_TEST_POSTGRES_URL non défini : tests PostgreSQL non exécutés",
)

NOW = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Schéma isolé
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def pg_engine():
    schema = f"bizsense_conc_{uuid4().hex[:10]}"
    admin = create_engine(PG_URL, future=True)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(
        PG_URL,
        future=True,
        connect_args={"options": f"-csearch_path={schema}"},
    )
    import app.models  # noqa: F401  (peuple Base.metadata)

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture()
def session_factory(pg_engine):
    with pg_engine.begin() as conn:
        tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return sessionmaker(bind=pg_engine, autoflush=False, autocommit=False, future=True)


@pytest.fixture()
def seed(session_factory):
    """Un commerce avec ses deux comptes et son propriétaire."""
    session = session_factory()
    try:
        user = User(phone_number=f"+2289{uuid4().int % 10**7:07d}", display_name="Concurrence")
        session.add(user)
        session.flush()
        business = Business(owner_user_id=user.id, name="Boutique concurrence")
        session.add(business)
        session.flush()
        cash = FinancialAccount(
            business_id=business.id,
            name="Caisse cash",
            account_type="cash",
            currency="XOF",
            opening_balance=10000,
            current_balance=10000,
        )
        momo = FinancialAccount(
            business_id=business.id,
            name="Mobile Money",
            account_type="mobile_money",
            currency="XOF",
            opening_balance=5000,
            current_balance=5000,
        )
        session.add_all([cash, momo])
        session.commit()
        return {
            "user_id": user.id,
            "business_id": business.id,
            "cash_id": cash.id,
            "momo_id": momo.id,
        }
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _op_draft(
    tx_type: TransactionType,
    amount: int,
    *,
    payment_method: PaymentMethod = PaymentMethod.CASH,
    source_account: str | None = None,
    destination_account: str | None = None,
) -> TransactionOperationDraft:
    return TransactionOperationDraft(
        operation_index=1,
        transaction_type=tx_type,
        amount=amount,
        currency="XOF",
        payment_method=payment_method,
        occurred_at=NOW,
        source_account=source_account,
        destination_account=destination_account,
    )


def _create_tx(
    session_factory,
    seed,
    *,
    tx_type: TransactionType,
    amount: int,
    key: str,
    payment_method: PaymentMethod = PaymentMethod.CASH,
    source_account: str | None = None,
    destination_account: str | None = None,
) -> str:
    session = session_factory()
    try:
        actor = session.get(User, seed["user_id"])
        payload = TransactionCreate(
            transaction_type=tx_type,
            amount=amount,
            payment_method=payment_method,
            source_account=source_account,
            destination_account=destination_account,
        )
        tx, _ = create_manual_transaction(
            session,
            business_id=seed["business_id"],
            payload=payload,
            idempotency_key=key,
            actor=actor,
        )
        session.commit()
        return tx.id
    finally:
        session.close()


def _run_pair(worker):
    """Exécute ``worker(session, index)`` dans deux sessions concurrentes."""
    barrier = Barrier(2)
    results: dict[int, object] = {}

    def run(index: int) -> None:
        session = worker.session_factory()
        try:
            barrier.wait(timeout=10)
            results[index] = worker.fn(session, index)
            session.commit()
        except Exception as exc:  # noqa: BLE001 - le résultat attendu peut être une erreur métier
            session.rollback()
            results[index] = exc
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run, [0, 1]))
    return results


class _Worker:
    def __init__(self, session_factory, fn):
        self.session_factory = session_factory
        self.fn = fn


def _balance(session_factory, account_id) -> int:
    session = session_factory()
    try:
        return session.get(FinancialAccount, account_id).current_balance
    finally:
        session.close()


def _assert_ledger_consistent(session_factory, business_id):
    session = session_factory()
    try:
        audit = audit_business_balances(session, business_id)
        assert audit.consistent is True, audit.differences
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Scénarios obligatoires
# ---------------------------------------------------------------------------


def test_two_simultaneous_corrections(session_factory, seed):
    tx_id = _create_tx(
        session_factory, seed, tx_type=TransactionType.EXPENSE, amount=1000, key="conc-corrections"
    )

    def correct(session, index):
        actor = session.get(User, seed["user_id"])
        tx = session.get(Transaction, tx_id)
        payload = TransactionCorrection(amount=1500 if index == 0 else 2000, reason=f"correction {index}")
        return correct_transaction(session, transaction=tx, payload=payload, actor=actor, request=None).amount

    results = _run_pair(_Worker(session_factory, correct))
    assert all(isinstance(value, (int, Exception)) for value in results.values())

    session = session_factory()
    try:
        tx = session.get(Transaction, tx_id)
        assert tx.status == TransactionStatus.CONFIRMED
        final_amount = tx.amount
    finally:
        session.close()

    # Le solde suit exactement la dernière correction, sans perte d'écriture.
    assert _balance(session_factory, seed["cash_id"]) == 10000 - final_amount
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_two_simultaneous_cancellations_of_same_operation(session_factory, seed):
    tx_id = _create_tx(
        session_factory, seed, tx_type=TransactionType.EXPENSE, amount=1000, key="conc-cancel-same"
    )

    def cancel(session, index):
        actor = session.get(User, seed["user_id"])
        tx = session.get(Transaction, tx_id)
        payload = TransactionCancellation(reason=f"annulation {index}")
        return cancel_transaction(session, transaction=tx, payload=payload, actor=actor).id

    results = _run_pair(_Worker(session_factory, cancel))
    assert not any(isinstance(value, Exception) for value in results.values()), results
    # Les deux requêtes retournent la même écriture d'annulation.
    assert len(set(results.values())) == 1

    session = session_factory()
    try:
        reversals = session.execute(
            select(Transaction).where(Transaction.reversal_of_id == tx_id)
        ).scalars().all()
        assert len(reversals) == 1
    finally:
        session.close()
    assert _balance(session_factory, seed["cash_id"]) == 10000
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_two_simultaneous_cancellations_on_same_account(session_factory, seed):
    first = _create_tx(
        session_factory, seed, tx_type=TransactionType.EXPENSE, amount=1000, key="conc-cancel-a"
    )
    second = _create_tx(
        session_factory, seed, tx_type=TransactionType.EXPENSE, amount=2000, key="conc-cancel-b"
    )
    assert _balance(session_factory, seed["cash_id"]) == 7000

    def cancel(session, index):
        actor = session.get(User, seed["user_id"])
        tx = session.get(Transaction, first if index == 0 else second)
        return cancel_transaction(
            session,
            transaction=tx,
            payload=TransactionCancellation(reason="annulation"),
            actor=actor,
        ).id

    results = _run_pair(_Worker(session_factory, cancel))
    assert not any(isinstance(value, Exception) for value in results.values()), results
    assert _balance(session_factory, seed["cash_id"]) == 10000
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_simultaneous_correction_and_cancellation(session_factory, seed):
    tx_id = _create_tx(
        session_factory, seed, tx_type=TransactionType.EXPENSE, amount=1000, key="conc-mixed"
    )

    def worker(session, index):
        actor = session.get(User, seed["user_id"])
        tx = session.get(Transaction, tx_id)
        if index == 0:
            return correct_transaction(
                session,
                transaction=tx,
                payload=TransactionCorrection(amount=1500, reason="correction"),
                actor=actor,
            ).id
        return cancel_transaction(
            session,
            transaction=tx,
            payload=TransactionCancellation(reason="annulation"),
            actor=actor,
        ).id

    results = _run_pair(_Worker(session_factory, worker))
    # L'un des deux peut être refusé (409) : jamais de corruption partielle.
    for value in results.values():
        assert not isinstance(value, Exception) or isinstance(value, TransactionServiceError)

    session = session_factory()
    try:
        original = session.get(Transaction, tx_id)
        reversal = session.execute(
            select(Transaction).where(Transaction.reversal_of_id == tx_id)
        ).scalars().first()
        if reversal is not None:
            # Si l'annulation a gagné, le reversal couvre exactement le montant final.
            assert reversal.amount == original.amount
    finally:
        session.close()

    audit_session = session_factory()
    try:
        audit = audit_business_balances(audit_session, seed["business_id"])
        assert audit.consistent is True, audit.differences
    finally:
        audit_session.close()


def test_two_opposite_transfers(session_factory, seed):
    def transfer(session, index):
        actor = session.get(User, seed["user_id"])
        if index == 0:
            payload = TransactionCreate(
                transaction_type=TransactionType.INTERNAL_TRANSFER,
                amount=3000,
                source_account="cash",
                destination_account="mobile_money",
            )
            key = "conc-transfer-cash-momo"
        else:
            payload = TransactionCreate(
                transaction_type=TransactionType.INTERNAL_TRANSFER,
                amount=1000,
                source_account="mobile_money",
                destination_account="cash",
            )
            key = "conc-transfer-momo-cash"
        return create_manual_transaction(
            session, business_id=seed["business_id"], payload=payload, idempotency_key=key, actor=actor
        )[0].id

    results = _run_pair(_Worker(session_factory, transfer))
    assert not any(isinstance(value, Exception) for value in results.values()), results
    assert _balance(session_factory, seed["cash_id"]) == 10000 - 3000 + 1000
    assert _balance(session_factory, seed["momo_id"]) == 5000 + 3000 - 1000
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_same_idempotency_key_concurrently(session_factory, seed):
    def create(session, index):
        actor = session.get(User, seed["user_id"])
        payload = TransactionCreate(
            transaction_type=TransactionType.EXPENSE,
            amount=1000,
            payment_method=PaymentMethod.CASH,
        )
        tx, created = create_manual_transaction(
            session,
            business_id=seed["business_id"],
            payload=payload,
            idempotency_key="conc-same-key",
            actor=actor,
        )
        return tx.id, created

    results = _run_pair(_Worker(session_factory, create))
    assert not any(isinstance(value, Exception) for value in results.values()), results
    ids = {value[0] for value in results.values()}
    assert len(ids) == 1
    assert sorted(value[1] for value in results.values()) == [False, True]
    assert _balance(session_factory, seed["cash_id"]) == 9000
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_failure_in_the_middle_rolls_everything_back(session_factory, seed, monkeypatch):
    tx_id = _create_tx(
        session_factory, seed, tx_type=TransactionType.EXPENSE, amount=1000, key="conc-failure"
    )
    original = transaction_service.record_audit

    def boom(*args, **kwargs):
        raise RuntimeError("panne simulée au milieu de la transaction")

    monkeypatch.setattr(transaction_service, "record_audit", boom)
    session = session_factory()
    try:
        actor = session.get(User, seed["user_id"])
        tx = session.get(Transaction, tx_id)
        with pytest.raises(RuntimeError):
            cancel_transaction(
                session,
                transaction=tx,
                payload=TransactionCancellation(reason="panne"),
                actor=actor,
            )
        session.rollback()
    finally:
        session.close()
        monkeypatch.setattr(transaction_service, "record_audit", original)

    assert _balance(session_factory, seed["cash_id"]) == 9000
    session = session_factory()
    try:
        assert session.execute(
            select(Transaction).where(Transaction.reversal_of_id == tx_id)
        ).scalars().first() is None
    finally:
        session.close()
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_cross_business_account_access_is_refused(session_factory, seed):
    session = session_factory()
    try:
        other_user = User(phone_number=f"+2288{uuid4().int % 10**7:07d}", display_name="Autre")
        session.add(other_user)
        session.flush()
        other_business = Business(owner_user_id=other_user.id, name="Autre commerce")
        session.add(other_business)
        session.flush()
        other_account = FinancialAccount(
            business_id=other_business.id,
            name="Caisse cash",
            account_type="cash",
            currency="XOF",
            opening_balance=1000,
            current_balance=1000,
        )
        session.add(other_account)
        session.flush()
        foreign_tx = Transaction(
            business_id=seed["business_id"],
            account_id=other_account.id,
            type=TransactionType.EXPENSE,
            status=TransactionStatus.CONFIRMED,
            amount=500,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            occurred_at=NOW,
            idempotency_key="conc-cross-business",
        )
        session.add(foreign_tx)
        session.commit()
        actor = session.get(User, seed["user_id"])
        with pytest.raises(TransactionServiceError) as excinfo:
            cancel_transaction(
                session,
                transaction=foreign_tx,
                payload=TransactionCancellation(reason="tentative"),
                actor=actor,
            )
        assert excinfo.value.status_code == 409
        session.rollback()
    finally:
        session.close()
    assert _balance(session_factory, seed["cash_id"]) == 10000


def test_two_simultaneous_repayments(session_factory, seed):
    session = session_factory()
    try:
        customer = Customer(
            business_id=seed["business_id"], name="Client", normalized_name="client"
        )
        session.add(customer)
        session.flush()
        receivable = create_receivable(
            session, business_id=seed["business_id"], customer_id=customer.id, amount=5000
        )
        session.commit()
        receivable_id = receivable.id
    finally:
        session.close()

    def repay(session, index):
        actor = session.get(User, seed["user_id"])
        receivable = session.get(CustomerReceivable, receivable_id)
        return repay_receivable(
            session,
            receivable=receivable,
            payload=RepaymentCreate(amount=5000, payment_method="cash"),
            idempotency_key=f"conc-repay-{index}",
            actor=actor,
        )[0].id

    results = _run_pair(_Worker(session_factory, repay))
    successes = [v for v in results.values() if not isinstance(v, Exception)]
    failures = [v for v in results.values() if isinstance(v, Exception)]
    assert len(successes) == 1, results
    assert all(isinstance(v, ReceivableServiceError) for v in failures), failures

    session = session_factory()
    try:
        receivable = session.get(CustomerReceivable, receivable_id)
        assert receivable.outstanding_amount == 0
        assert receivable.status == "settled"
        repayments = session.execute(
            select(Transaction).where(Transaction.related_receivable_id == receivable_id)
        ).scalars().all()
        assert len(repayments) == 1
    finally:
        session.close()
    assert _balance(session_factory, seed["cash_id"]) == 15000
    _assert_ledger_consistent(session_factory, seed["business_id"])


def test_simultaneous_account_creation(session_factory, seed):
    # Comptes existants supprimés pour forcer la création concurrente.
    session = session_factory()
    try:
        for account in session.execute(
            select(FinancialAccount).where(FinancialAccount.business_id == seed["business_id"])
        ).scalars().all():
            session.delete(account)
        session.commit()
    finally:
        session.close()

    def create_account(session, index):
        account = get_or_create_default_account(
            session,
            business_id=seed["business_id"],
            payment_method=PaymentMethod.CASH,
            for_update=True,
        )
        return account.id

    results = _run_pair(_Worker(session_factory, create_account))
    assert not any(isinstance(value, Exception) for value in results.values()), results
    assert len(set(results.values())) == 1

    session = session_factory()
    try:
        accounts = session.execute(
            select(FinancialAccount).where(FinancialAccount.business_id == seed["business_id"])
        ).scalars().all()
        assert len(accounts) == 1
    finally:
        session.close()


def test_double_pending_confirmation(session_factory, seed):
    session = session_factory()
    try:
        conversation = Conversation(
            business_id=seed["business_id"],
            channel="whatsapp_simulated",
            channel_user_id="+22890000999",
        )
        session.add(conversation)
        session.flush()
        pending = create_pending_confirmation(
            session,
            business_id=seed["business_id"],
            conversation_id=conversation.id,
            payload=PendingConfirmationPayload(
                source_text="vente 5000",
                operations=[_op_draft(TransactionType.CASH_SALE, 5000)],
            ),
            now=NOW,
        )
        session.commit()
        pending_id = pending.id
    finally:
        session.close()

    def confirm(session, index):
        pending = session.get(PendingConfirmation, pending_id)
        result = confirm_pending(session, pending=pending, now=NOW + timedelta(minutes=index + 1))
        return result.ok

    results = _run_pair(_Worker(session_factory, confirm))
    assert not any(isinstance(value, Exception) for value in results.values()), results
    assert sorted(results.values()) == [False, True]

    session = session_factory()
    try:
        assert session.get(PendingConfirmation, pending_id).status == PendingConfirmationStatus.CONFIRMED
        transactions = session.execute(
            select(Transaction).where(Transaction.business_id == seed["business_id"])
        ).scalars().all()
        assert len(transactions) == 1
    finally:
        session.close()
    assert _balance(session_factory, seed["cash_id"]) == 15000
    _assert_ledger_consistent(session_factory, seed["business_id"])
