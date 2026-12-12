"""REG-H5 — achat de stock bot : le mouvement d'entrée doit référencer
la transaction d'achat (``reference_id == tx.id``) et porter la date de
l'opération, sinon ``cancel_transaction`` refuse toujours en 409
(garde ``reference_id == tx.id`` inatteignable).

Testé de bout en bout sur la voie bot réelle :
``create_pending_confirmation`` -> ``confirm_pending`` (achat explicite
d'un produit suivi, montant cohérent) -> ``cancel_transaction``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.core.time_utils import as_utc
from app.models.catalog import Product
from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, TransactionType
from app.models.finance import Transaction
from app.models.merchant import Business, FinancialAccount, User
from app.models.stock import STOCK_MOVEMENT_IN, STOCK_MOVEMENT_OUT, StockMovement
from app.schemas.transaction import (
    PendingConfirmationPayload,
    TransactionCancellation,
    TransactionOperationDraft,
)
from app.services.confirmation_service import confirm_pending, create_pending_confirmation
from app.schemas.transaction import TransactionCreate
from app.services.transaction_service import cancel_transaction, create_manual_transaction

TZ = timezone.utc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)
# Date d'opération distincte de NOW : le mouvement doit porter celle-ci,
# pas la date par défaut du modèle (aujourd'hui).
OP_DATE = datetime(2026, 12, 1, 8, 30, tzinfo=TZ)


def _seed(db_session, *, phone="+22890000777"):
    user = User(phone_number=phone, display_name="REG-H5")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz REG-H5")
    db_session.add(business)
    db_session.flush()
    conv = Conversation(
        business_id=business.id, channel="whatsapp_simulated", channel_user_id=phone
    )
    db_session.add(conv)
    db_session.flush()
    product = Product(
        business_id=business.id,
        name="Riz",
        normalized_name="riz",
        unit="sac",
        track_stock=True,
        quantity=Decimal(5),
    )
    db_session.add(product)
    db_session.commit()
    return user, business, conv, product


def _pending_purchase(db_session, business, conv, *, amount=40000):
    op = TransactionOperationDraft(
        operation_index=1,
        transaction_type=TransactionType.STOCK_PURCHASE,
        amount=amount,
        currency="XOF",
        category="stock",
        payment_method=PaymentMethod.CASH,
        description="acheté 10 sacs de riz à 4000",
        occurred_at=OP_DATE,
    )
    payload = PendingConfirmationPayload(source_text="test", operations=[op])
    pending = create_pending_confirmation(
        db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW
    )
    db_session.commit()
    return pending


def _cash_balance(db_session, business_id):
    account = (
        db_session.query(FinancialAccount)
        .filter_by(business_id=business_id, account_type="cash")
        .one()
    )
    return account.current_balance


def test_bot_stock_purchase_movement_references_transaction_and_cancels(db_session):
    user, business, conv, product = _seed(db_session)
    pending = _pending_purchase(db_session, business, conv)

    result = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()
    assert result.ok is True, result.message
    tx = result.transactions[0]
    assert tx.type == TransactionType.STOCK_PURCHASE

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(15)
    assert _cash_balance(db_session, business.id) == -40000

    movements = (
        db_session.query(StockMovement).filter_by(product_id=product.id).all()
    )
    assert len(movements) == 1
    movement = movements[0]
    assert movement.movement_type == STOCK_MOVEMENT_IN
    assert movement.quantity == Decimal(10)
    assert movement.reference_type == "stock_purchase"
    # REG-H5 : le lien transaction <-> mouvement doit exister.
    assert movement.reference_id == tx.id
    assert as_utc(movement.occurred_at) == OP_DATE

    # Idempotence : une seconde confirmation ne crée ni transaction ni mouvement.
    replay = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=2))
    db_session.commit()
    assert replay.ok is False
    assert db_session.query(StockMovement).filter_by(product_id=product.id).count() == 1
    assert db_session.get(Product, product.id).quantity == Decimal(15)

    # Annulation : cash et stock intégralement repris, plus de 409 « mouvement introuvable ».
    reversal = cancel_transaction(
        db_session,
        transaction=db_session.get(Transaction, tx.id),
        payload=TransactionCancellation(reason="achat annulé"),
        actor=user,
    )
    db_session.commit()
    assert reversal.reversal_of_id == tx.id

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(5)
    assert _cash_balance(db_session, business.id) == 0
    out = (
        db_session.query(StockMovement)
        .filter(
            StockMovement.reference_type == "purchase_cancel",
            StockMovement.reference_id == tx.id,
        )
        .one()
    )
    assert out.movement_type == STOCK_MOVEMENT_OUT
    assert out.quantity == Decimal(10)


def test_incoherent_bot_stock_purchase_moves_no_stock(db_session):
    """Garde préservée : montant incohérent -> argent seul, aucun mouvement,
    donc rien à référencer (l'annulation reste refusée proprement, pas de
    stock fantôme)."""
    user, business, conv, product = _seed(db_session, phone="+22890000888")
    pending = _pending_purchase(db_session, business, conv, amount=9999)

    result = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()
    assert result.ok is True, result.message

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(5)
    assert db_session.query(StockMovement).filter_by(product_id=product.id).count() == 0
    assert _cash_balance(db_session, business.id) == -9999


def test_manual_stock_purchase_movement_references_transaction(db_session):
    """REG-H5 (voie manuelle API) : même liaison que la voie bot."""
    user, business, conv, product = _seed(db_session, phone="+22890000999")
    payload = TransactionCreate(
        transaction_type=TransactionType.STOCK_PURCHASE,
        amount=40000,
        payment_method=PaymentMethod.CASH,
        description="acheté 10 sacs de riz à 4000",
        occurred_at=OP_DATE,
    )
    tx, created = create_manual_transaction(
        db_session,
        business_id=business.id,
        payload=payload,
        idempotency_key="reg-h5-manual-001",
        actor=user,
    )
    db_session.commit()
    assert created is True

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(15)
    movement = db_session.query(StockMovement).filter_by(product_id=product.id).one()
    assert movement.reference_id == tx.id
    assert as_utc(movement.occurred_at) == OP_DATE
