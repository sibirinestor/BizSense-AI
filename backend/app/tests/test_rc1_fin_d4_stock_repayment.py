"""RC1 — FIN-D4 (seaux nommés), sécurité stock, FIN-REPAYMENT (bot).

Les recommandations FIN-D4/FIN-REPAYMENT du registre de décisions produit
sont des propositions (statut PROPOSÉE) implémentées ici sans changement
de schéma : l'agrégateur reste le classifieur canonique et le snapshot en
dérive ses seaux.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.models.catalog import Product
from app.models.enums import (
    ConversationState,
    PaymentMethod,
    TransactionStatus,
    TransactionType,
)
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import Business, FinancialAccount, User
from app.models.sales import Sale, SaleLine
from app.models.stock import STOCK_MOVEMENT_IN, STOCK_MOVEMENT_OUT, StockMovement
from app.services.activity_aggregator import aggregate_activity
from app.services.financial_snapshot_service import _build_activity
from app.services.stock_service import (
    StockServiceError,
    deduct_sale_stock,
    validate_sale_stock,
)

UTC = timezone.utc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _tx(tx_type, amount, *, tx_id, category=None, reversal_of_id=None, occurred_at=None):
    return Transaction(
        id=tx_id,
        type=tx_type,
        amount=amount,
        reversal_of_id=reversal_of_id,
        category=category,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        description="fixture D.0",
        status=TransactionStatus.CONFIRMED,
        occurred_at=occurred_at or NOW,
    )


def _d0_transactions():
    """Fixture D.0 du registre : sortie cash totale 18 000."""
    return [
        _tx(TransactionType.EXPENSE, 3000, tx_id="d0-1", category="transport"),
        _tx(TransactionType.EXPENSE, 500, tx_id="d0-2", category="frais_mobile_money"),
        _tx(TransactionType.EXPENSE, 2000, tx_id="d0-3", category="remboursement_sortant"),
        _tx(TransactionType.EXPENSE, 1000, tx_id="d0-4", category="retour_vente"),
        _tx(TransactionType.STOCK_PURCHASE, 4000, tx_id="d0-5"),
        _tx(TransactionType.SUPPLIER_PAYMENT, 6000, tx_id="d0-6"),
        _tx(TransactionType.PERSONAL_WITHDRAWAL, 1500, tx_id="d0-7"),
    ]


def test_fin_d4_d0_named_buckets_and_derived_totals():
    totals = aggregate_activity(_d0_transactions())
    assert totals.operating_expenses == 3000
    assert totals.mobile_money_fees == 500
    assert totals.stock_purchases == 4000
    assert totals.supplier_payments == 6000
    assert totals.outgoing_refunds == 2000
    assert totals.accepted_returns == 1000
    assert totals.personal_withdrawals == 1500
    assert totals.owner_contributions == 0
    assert totals.sorties_professionnelles == 16500
    assert totals.sorties_totales_tresorerie == 18000
    assert totals.outflow_total == 18000
    # Alias historiques : sémantique inchangée (compatibilité).
    assert totals.expense_total == 5000  # fonctionnement + remboursements sortants
    assert totals.operating_expense_total == 5500  # + frais
    assert totals.returns == 1000


def test_fin_d4_snapshot_activity_matches_aggregator_on_d0():
    txs = [_tx(TransactionType.CASH_SALE, 10000, tx_id="d0-sale")] + _d0_transactions()
    totals = aggregate_activity(txs)
    activity, *_ = _build_activity(txs, period_dates=[NOW.date()])
    assert activity.expense_total == totals.expense_total
    assert activity.mobile_money_fee_total == totals.mobile_money_fee_total == 500
    assert activity.stock_purchase_total == totals.stock_purchase_total
    assert activity.supplier_payment_total == totals.supplier_payment_total
    assert activity.personal_withdrawal_total == totals.personal_withdrawal_total
    # Snapshot internement cohérent : sales_total est l'alias de sales_net.
    assert activity.sales_gross == 10000
    assert activity.returns == 1000
    assert activity.sales_net == 9000
    assert activity.sales_total == activity.sales_net


# ---------------------------------------------------------------------------
# Stock : lignes répétées agrégées
# ---------------------------------------------------------------------------


def _seed_product(db_session, auth_context, *, quantity):
    business_id = auth_context["business_id"]
    product = Product(
        business_id=business_id,
        name="Riz RC1",
        normalized_name="riz rc1",
        unit="sac",
        track_stock=True,
        quantity=Decimal(str(quantity)),
    )
    db_session.add(product)
    db_session.commit()
    return product


def _seed_sale(db_session, auth_context, product, quantities):
    sale = Sale(
        business_id=auth_context["business_id"],
        status="confirmed",
        sale_date=NOW,
        subtotal=0,
        total_amount=0,
        amount_paid=0,
        amount_due=0,
        currency="XOF",
        source_channel="api",
    )
    db_session.add(sale)
    db_session.flush()
    for qty in quantities:
        db_session.add(
            SaleLine(
                business_id=sale.business_id,
                sale_id=sale.id,
                product_id=product.id,
                description=product.name,
                quantity=Decimal(str(qty)),
                unit=product.unit,
                unit_price=1000,
                line_total=1000 * qty,
                cost_price_snapshot=700,
            )
        )
    db_session.commit()
    return sale


def test_stock_repeated_lines_aggregated_before_validation_and_deduction(
    client, db_session, auth_context
):
    product = _seed_product(db_session, auth_context, quantity=10)
    sale = _seed_sale(db_session, auth_context, product, [6, 6])

    # 6 + 6 = 12 > 10 : refusé à la validation comme à la déduction.
    message = validate_sale_stock(db_session, sale=sale)
    assert message is not None and "Stock insuffisant" in message
    with pytest.raises(StockServiceError):
        deduct_sale_stock(db_session, sale=sale)
    db_session.expire_all()
    assert float(db_session.get(Product, product.id).quantity) == 10
    assert (
        db_session.query(StockMovement)
        .filter(StockMovement.product_id == product.id)
        .count()
        == 0
    )


def test_stock_repeated_lines_single_aggregated_movement_and_idempotence(
    client, db_session, auth_context
):
    product = _seed_product(db_session, auth_context, quantity=20)
    sale = _seed_sale(db_session, auth_context, product, [6, 6])

    movements = deduct_sale_stock(db_session, sale=sale)
    assert len(movements) == 1
    assert float(movements[0].quantity) == 12
    assert movements[0].movement_type == STOCK_MOVEMENT_OUT
    assert float(db_session.get(Product, product.id).quantity) == 8

    # Rejeu : même mouvement retourné, aucune seconde déduction.
    replay = deduct_sale_stock(db_session, sale=sale)
    assert [m.id for m in replay] == [movements[0].id]
    assert float(db_session.get(Product, product.id).quantity) == 8


# ---------------------------------------------------------------------------
# Annulation d'achat de stock (transaction_service)
# ---------------------------------------------------------------------------


def _cancel_seed(db_session, *, product_quantity, linked_qty=None):
    user = User(phone_number="+22890000999", display_name="RC1 Cancel")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz RC1 Cancel")
    db_session.add(business)
    db_session.flush()
    account = FinancialAccount(
        business_id=business.id,
        name="Caisse cash",
        account_type="cash",
        currency="XOF",
        opening_balance=10000,
        current_balance=6000,
    )
    db_session.add(account)
    product = Product(
        business_id=business.id,
        name="Huile RC1",
        normalized_name="huile rc1",
        unit="bidon",
        track_stock=True,
        quantity=Decimal(str(product_quantity)),
    )
    db_session.add(product)
    db_session.flush()
    tx = Transaction(
        business_id=business.id,
        account_id=account.id,
        type=TransactionType.STOCK_PURCHASE,
        status=TransactionStatus.CONFIRMED,
        amount=4000,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        description="Achat huile",
        occurred_at=NOW,
    )
    db_session.add(tx)
    db_session.flush()
    if linked_qty is not None:
        db_session.add(
            StockMovement(
                business_id=business.id,
                product_id=product.id,
                movement_type=STOCK_MOVEMENT_IN,
                quantity=Decimal(str(linked_qty)),
                reason="Achat de stock confirmé",
                reference_type="stock_purchase",
                reference_id=tx.id,
                occurred_at=NOW,
            )
        )
    db_session.commit()
    return user, business, account, product, tx


def test_cancel_stock_purchase_without_linked_movement_refused_409(db_session):
    from app.schemas.transaction import TransactionCancellation
    from app.services.transaction_service import TransactionServiceError, cancel_transaction

    user, business, account, product, tx = _cancel_seed(db_session, product_quantity=10)

    with pytest.raises(TransactionServiceError) as excinfo:
        cancel_transaction(
            db_session,
            transaction=tx,
            payload=TransactionCancellation(reason="achat annulé"),
            actor=user,
        )
    assert excinfo.value.status_code == 409
    assert "mouvement" in excinfo.value.message

    db_session.expire_all()
    # Aucun stock fantôme, aucune reprise cash : tout est inchangé.
    assert float(db_session.get(Product, product.id).quantity) == 10
    assert db_session.get(FinancialAccount, account.id).current_balance == 6000
    assert (
        db_session.query(Transaction)
        .filter(Transaction.reversal_of_id == tx.id)
        .count()
        == 0
    )


def test_cancel_stock_purchase_with_linked_movement_reverses_stock(db_session):
    from app.schemas.transaction import TransactionCancellation
    from app.services.transaction_service import cancel_transaction

    user, business, account, product, tx = _cancel_seed(
        db_session, product_quantity=10, linked_qty=4
    )

    reversal = cancel_transaction(
        db_session,
        transaction=tx,
        payload=TransactionCancellation(reason="achat annulé"),
        actor=user,
    )
    assert reversal.reversal_of_id == tx.id
    db_session.expire_all()
    assert float(db_session.get(Product, product.id).quantity) == 6
    assert db_session.get(FinancialAccount, account.id).current_balance == 10000
    out = (
        db_session.query(StockMovement)
        .filter(
            StockMovement.reference_type == "purchase_cancel",
            StockMovement.reference_id == tx.id,
        )
        .one()
    )
    assert float(out.quantity) == 4
    assert out.movement_type == STOCK_MOVEMENT_OUT


# ---------------------------------------------------------------------------
# FIN-REPAYMENT (voie bot) : clarification sans écriture si ambigu
# ---------------------------------------------------------------------------


def _repayment_seed(db_session, *, amounts):
    from app.models.conversation import Conversation

    user = User(phone_number="+22890000111", display_name="RC1 Repay")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz RC1 Repay")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id,
        channel="whatsapp_simulated",
        channel_user_id="+22890000111",
    )
    db_session.add(conversation)
    customer = Customer(
        business_id=business.id, name="Awa", normalized_name="awa"
    )
    db_session.add_all([conversation, customer])
    db_session.flush()
    receivables = []
    for amount in amounts:
        row = CustomerReceivable(
            business_id=business.id,
            customer_id=customer.id,
            original_amount=amount,
            outstanding_amount=amount,
            currency="XOF",
            status="open",
            due_date=None,
        )
        db_session.add(row)
        receivables.append(row)
    db_session.flush()
    return business, conversation, customer, receivables


def _repayment_pending(db_session, business, conversation, *, amount, description="Remboursement client"):
    from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
    from app.services.confirmation_service import create_pending_confirmation

    op = TransactionOperationDraft(
        operation_index=1,
        transaction_type=TransactionType.CUSTOMER_REPAYMENT,
        amount=amount,
        currency="XOF",
        category="remboursement",
        payment_method=PaymentMethod.CASH,
        description=description,
        occurred_at=NOW,
        customer_name="Awa",
    )
    payload = PendingConfirmationPayload(source_text="Awa a remboursé", operations=[op])
    pending = create_pending_confirmation(
        db_session,
        business_id=business.id,
        conversation_id=conversation.id,
        payload=payload,
        now=NOW,
    )
    db_session.commit()
    return pending


def test_repayment_multiple_open_receivables_needs_clarification_zero_writes(db_session):
    from app.services.confirmation_service import confirm_pending

    business, conversation, customer, receivables = _repayment_seed(
        db_session, amounts=[4000, 3000]
    )
    pending = _repayment_pending(db_session, business, conversation, amount=2000)

    result = confirm_pending(db_session, pending=pending, now=NOW)

    assert result.ok is False
    assert result.new_state == ConversationState.AWAITING_TRANSACTION_CORRECTION
    assert "2 créances ouvertes" in result.message
    assert "Rien n'a été enregistré" in result.message

    db_session.expire_all()
    # Zéro écriture : aucune transaction, restes dus inchangés.
    assert (
        db_session.query(Transaction)
        .filter(Transaction.type == TransactionType.CUSTOMER_REPAYMENT)
        .count()
        == 0
    )
    for row, expected in zip(receivables, [4000, 3000]):
        assert db_session.get(CustomerReceivable, row.id).outstanding_amount == expected


def test_repayment_exact_amount_targets_single_receivable(db_session):
    from app.services.confirmation_service import confirm_pending

    business, conversation, customer, receivables = _repayment_seed(
        db_session, amounts=[4000, 3000]
    )
    pending = _repayment_pending(db_session, business, conversation, amount=3000)

    result = confirm_pending(db_session, pending=pending, now=NOW)

    assert result.ok is True, result.message
    db_session.expire_all()
    first, second = receivables
    assert db_session.get(CustomerReceivable, first.id).outstanding_amount == 4000
    settled = db_session.get(CustomerReceivable, second.id)
    assert settled.outstanding_amount == 0
    assert settled.status == "settled"
    tx = (
        db_session.query(Transaction)
        .filter(Transaction.type == TransactionType.CUSTOMER_REPAYMENT)
        .one()
    )
    assert tx.related_receivable_id == second.id
