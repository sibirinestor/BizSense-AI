"""RC1 Lot 4b — transactions.supplier_id + snapshot FIN-D4 completion.

* ``transactions.supplier_id`` (nullable FK suppliers, indexée) : posée à la
  confirmation bot (``AppliedOperation.supplier``) et sur la voie manuelle,
  après flush comme le mouvement de stock (REG-H5). Aucun backfill.
* Snapshot : seaux canoniques ``activity_aggregator`` exposés
  (``operating_expenses``, ``outgoing_refunds``, ``accepted_returns``,
  ``sorties_professionnelles``, ``sorties_totales_tresorerie``) +
  référence ``period.owner_contribution_total`` ; alias legacy conservés
  (``expense_total``, ``mobile_money_fee_total``…) et anciens JSON lisibles
  (champs additifs avec défaut 0).
* Chaîne Alembic : une seule révision 0043 chaînée sur le head 0042
  (vérifiée par inspection de fichiers, aucune migration exécutée).
"""

from __future__ import annotations

import ast
from datetime import date, datetime, time, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from app.models.accounting import DailyAccountClose
from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import Business, FinancialAccount, User
from app.models.suppliers import Supplier
from app.schemas.financial_analysis import FinancialSnapshot, SnapshotActivity
from app.schemas.transaction import TransactionCreate
from app.services.confirmation_service import confirm_pending, create_pending_confirmation
from app.services.financial_snapshot_service import build_reconciliation_snapshot
from app.services.transaction_service import create_manual_transaction

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 1. transactions.supplier_id
# ---------------------------------------------------------------------------


def _seed(db_session, *, suffix: str):
    user = User(phone_number=f"+22890001{suffix}", display_name="RC1 Lot4b")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name=f"Biz RC1 Lot4b {suffix}")
    db_session.add(business)
    db_session.flush()
    conversation = Conversation(
        business_id=business.id,
        channel="whatsapp_simulated",
        channel_user_id=f"+22890001{suffix}",
    )
    db_session.add(conversation)
    db_session.commit()
    return user, business, conversation


def _confirm_bot_op(db_session, business, conversation, *, tx_type, amount, supplier_name):
    from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft

    op = TransactionOperationDraft(
        operation_index=1,
        transaction_type=tx_type,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        description="Achat marchandises",
        occurred_at=NOW,
        supplier_name=supplier_name,
    )
    payload = PendingConfirmationPayload(source_text="achat", operations=[op])
    pending = create_pending_confirmation(
        db_session,
        business_id=business.id,
        conversation_id=conversation.id,
        payload=payload,
        now=NOW,
    )
    db_session.commit()
    result = confirm_pending(db_session, pending=pending, now=NOW)
    db_session.commit()
    return result


def test_supplier_id_column_is_nullable_fk_to_suppliers():
    column = Transaction.__table__.c.supplier_id
    assert column.nullable is True
    fk_targets = {fk.target_fullname for fk in column.foreign_keys}
    assert fk_targets == {"suppliers.id"}
    index_columns = {
        tuple(col.name for col in idx.columns)
        for idx in Transaction.__table__.indexes
    }
    assert ("supplier_id",) in index_columns


def test_bot_confirmation_links_supplier_id(db_session):
    _, business, conversation = _seed(db_session, suffix="1")

    result = _confirm_bot_op(
        db_session,
        business,
        conversation,
        tx_type=TransactionType.STOCK_PURCHASE,
        amount=4000,
        supplier_name="Fournisseur Kossi",
    )
    assert result.ok is True, result.message
    assert len(result.transactions) == 1

    db_session.expire_all()
    supplier = db_session.execute(
        select(Supplier).where(Supplier.business_id == business.id)
    ).scalar_one()
    tx = db_session.get(Transaction, result.transactions[0].id)
    assert tx.supplier_id == supplier.id


def test_bot_confirmation_without_supplier_keeps_supplier_id_null(db_session):
    _, business, conversation = _seed(db_session, suffix="2")
    result = _confirm_bot_op(
        db_session,
        business,
        conversation,
        tx_type=TransactionType.SUPPLIER_PAYMENT,
        amount=1500,
        supplier_name=None,
    )
    assert result.ok is True, result.message
    db_session.expire_all()
    assert db_session.get(Transaction, result.transactions[0].id).supplier_id is None


def test_manual_transaction_links_supplier_id(db_session):
    # TransactionCreate n'expose pas supplier_name dans ce lot (schéma hors
    # périmètre) : le service lit le champ en passthrough getattr. On injecte
    # l'attribut directement pour exercer ce câblage de bout en bout.
    user, business, _ = _seed(db_session, suffix="3")
    payload = TransactionCreate(
        transaction_type=TransactionType.SUPPLIER_PAYMENT,
        amount=2500,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        description="Paiement fournisseur manuel",
    )
    object.__setattr__(payload, "supplier_name", "Fournisseur Manuel")

    tx, created = create_manual_transaction(
        db_session,
        business_id=business.id,
        payload=payload,
        idempotency_key="lot4b-manual-supplier",
        actor=user,
    )
    assert created is True
    db_session.commit()
    db_session.expire_all()
    supplier = db_session.execute(
        select(Supplier).where(Supplier.business_id == business.id)
    ).scalar_one()
    refreshed = db_session.get(Transaction, tx.id)
    assert refreshed.supplier_id == supplier.id


def test_alembic_single_head_0043_chained_on_0042():
    versions = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    revisions: dict[str, str | None] = {}
    downs: set[str] = set()
    for path in sorted(versions.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        revision = down = None
        for node in tree.body:
            name = value = None
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                name, value = node.target.id, node.value
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name, value = node.targets[0].id, node.value
            if value is None:
                continue
            try:
                literal = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                continue
            if name == "revision":
                revision = literal
            elif name == "down_revision":
                down = literal
        assert isinstance(revision, str) and revision, path
        revisions[revision] = down  # type: ignore[assignment]
        if isinstance(down, str):
            downs.add(down)
        elif isinstance(down, (list, tuple)):
            downs.update(d for d in down if isinstance(d, str))
    heads = [rev for rev in revisions if rev not in downs]
    # Tête unique (quelle que soit la révision courante) + chaînage 0043->0042
    # propre à ce lot (0044_product_packaging a depuis pris la tête).
    assert len(heads) == 1
    assert revisions["0043_transactions_supplier_id"] == "0042_business_memberships_invitations"


# ---------------------------------------------------------------------------
# 2. Snapshot FIN-D4
# ---------------------------------------------------------------------------


def _snapshot_fixture(db_session, auth_context):
    business_id = auth_context["business_id"]
    today = date.today()
    at = datetime.combine(today, time(9, 0), tzinfo=timezone.utc)
    account = FinancialAccount(
        business_id=business_id,
        name="Caisse snapshot Lot4b",
        account_type="cash",
        currency="XOF",
        opening_balance=50000,
        current_balance=50000,
    )
    db_session.add(account)
    db_session.flush()

    def tx(tx_type, amount, category):
        row = Transaction(
            business_id=business_id,
            account_id=account.id,
            type=tx_type,
            status=TransactionStatus.CONFIRMED,
            amount=amount,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            category=category,
            description="lot4b",
            occurred_at=at,
        )
        db_session.add(row)
        db_session.flush()
        return row

    tx(TransactionType.EXPENSE, 3000, "transport")  # operating
    tx(TransactionType.EXPENSE, 500, "frais_mobile_money")  # frais MoMo
    tx(TransactionType.EXPENSE, 700, "remboursement_sortant")  # outgoing refund
    tx(TransactionType.EXPENSE, 900, "retour_vente")  # accepted return
    tx(TransactionType.STOCK_PURCHASE, 4000, "achat_stock")
    tx(TransactionType.SUPPLIER_PAYMENT, 1500, "paiement_fournisseur")
    tx(TransactionType.PERSONAL_WITHDRAWAL, 2000, "retrait_personnel")
    tx(TransactionType.OWNER_CONTRIBUTION, 10000, "apport_personnel")

    close = DailyAccountClose(
        business_id=business_id,
        account_id=account.id,
        close_date=today,
        theoretical_balance=47400,
        declared_balance=47400,
        difference=0,
        currency="XOF",
        status="closed",
        idempotency_key=f"lot4b-close-{uuid4().hex}",
        closed_at=datetime.now(timezone.utc),
    )
    db_session.add(close)
    db_session.commit()
    return business_id, close


def test_snapshot_fin_d4_buckets_partition_canonical(auth_context, db_session):
    business_id, close = _snapshot_fixture(db_session, auth_context)
    snapshot = build_reconciliation_snapshot(
        db_session, business_id=business_id, close_id=close.id
    )
    activity = snapshot.activity

    assert activity.operating_expenses == 3000
    assert activity.outgoing_refunds == 700
    assert activity.accepted_returns == 900
    assert activity.sorties_professionnelles == 10600
    assert activity.sorties_totales_tresorerie == 12600
    assert activity.sorties_totales_tresorerie == activity.outflow_total

    # Alias legacy inchangés.
    assert activity.expense_total == 3700  # operating + outgoing (historique)
    assert activity.mobile_money_fee_total == 500
    assert activity.stock_purchase_total == 4000
    assert activity.supplier_payment_total == 1500
    assert activity.personal_withdrawal_total == 2000
    assert activity.owner_contribution_total == 10000

    # Références exposées pour l'analyse (dont apport propriétaire canonique).
    assert snapshot.references["period.operating_expenses"] == 3000
    assert snapshot.references["period.outgoing_refunds"] == 700
    assert snapshot.references["period.accepted_returns"] == 900
    assert snapshot.references["period.sorties_professionnelles"] == 10600
    assert snapshot.references["period.sorties_totales_tresorerie"] == 12600
    assert snapshot.references["period.owner_contribution_total"] == 10000


def test_old_snapshot_payload_without_new_fields_is_readable():
    # JSON d'activité « ancien format » (avant les seaux FIN-D4) : les nouveaux
    # champs sont additifs avec défaut 0, l'ancien payload reste lisible.
    old_activity = {
        "transaction_count": 1,
        "cash_sales_total": 1000,
        "mobile_money_sales_total": 0,
        "credit_sales_total": 0,
        "sales_total": 1000,
        "repayments_total": 0,
        "expense_total": 200,
        "stock_purchase_total": 0,
        "supplier_payment_total": 0,
        "personal_withdrawal_total": 0,
        "internal_transfer_total": 0,
        "inflow_total": 1000,
        "outflow_total": 200,
        "net_treasury_delta": 800,
    }
    activity = SnapshotActivity.model_validate(old_activity)
    assert activity.expense_total == 200
    assert activity.operating_expenses == 0
    assert activity.outgoing_refunds == 0
    assert activity.accepted_returns == 0
    assert activity.sorties_professionnelles == 0
    assert activity.sorties_totales_tresorerie == 0
    assert activity.owner_contribution_total == 0
