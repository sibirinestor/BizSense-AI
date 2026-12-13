"""RC1 — gating fournisseur centralisé dans ``apply_operation_to_accounts``.

Lot 4b/RC1 a exposé ``supplier_name`` sur la création manuelle et l'a limité
aux types ``stock_purchase`` / ``supplier_payment`` dans
``transaction_service._effective_supplier_name``. La primitive partagée
``apply_operation_to_accounts`` (confirmation bot, confirmation de vente,
création manuelle) liait encore un fournisseur dès que ``op.supplier_name``
était présent, quel que soit le type — son filtre ne portait que sur le repli
``counterparty_name``. Ce lot aligne la primitive sur la règle de la voie
manuelle :

* seuls ``STOCK_PURCHASE`` et ``SUPPLIER_PAYMENT`` créent/relient un
  ``Supplier`` (``supplier_name`` puis repli ``counterparty_name``) ;
* tout autre type ignore le nom : aucun ``Supplier`` créé ni lié.

Vérifie aussi que ``TransactionRead`` expose ``supplier_id`` (additif,
``null`` sans fournisseur) via ``GET /api/transactions``.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.models.enums import PaymentMethod, TransactionType
from app.models.merchant import Business, User
from app.models.suppliers import Supplier
from app.schemas.transaction import TransactionOperationDraft
from app.services.confirmation_service import apply_operation_to_accounts

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def _seed(db_session):
    user = User(phone_number="+22890001919", display_name="RC1 Supplier Gating")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz RC1 Supplier Gating")
    db_session.add(business)
    db_session.commit()
    return user, business


def _op(tx_type, amount, **kwargs) -> TransactionOperationDraft:
    return TransactionOperationDraft(
        operation_index=1,
        transaction_type=tx_type,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        occurred_at=NOW,
        **kwargs,
    )


def _suppliers(db_session, business_id: str) -> list[Supplier]:
    return list(
        db_session.execute(
            select(Supplier).where(Supplier.business_id == business_id)
        ).scalars().all()
    )


def _create(client, business_id: str, *, key: str, tx_type: str, amount: int, **extra):
    return client.post(
        f"/api/transactions?business_id={business_id}",
        json={"transaction_type": tx_type, "amount": amount, **extra},
        headers={"Idempotency-Key": key},
    )


def test_expense_with_supplier_name_applies_no_supplier(db_session):
    _, business = _seed(db_session)
    applied = apply_operation_to_accounts(
        db_session,
        business_id=business.id,
        op=_op(
            TransactionType.EXPENSE,
            2500,
            category="transport",
            supplier_name="Fournisseur Kossi",
            counterparty_name="Fournisseur Kossi",
        ),
    )

    assert applied.supplier is None
    db_session.commit()
    db_session.expire_all()
    assert _suppliers(db_session, business.id) == []
    assert db_session.query(Supplier).count() == 0


def test_stock_purchase_with_supplier_name_creates_and_links_supplier(db_session):
    _, business = _seed(db_session)
    applied = apply_operation_to_accounts(
        db_session,
        business_id=business.id,
        op=_op(
            TransactionType.STOCK_PURCHASE,
            4000,
            category="achat_stock",
            supplier_name="  Fournisseur   Kossi ",
        ),
    )

    assert applied.supplier is not None
    db_session.commit()
    db_session.expire_all()
    suppliers = _suppliers(db_session, business.id)
    assert len(suppliers) == 1
    assert suppliers[0].business_id == business.id
    assert suppliers[0].name == "Fournisseur   Kossi"
    assert suppliers[0].normalized_name == "fournisseur kossi"
    assert applied.supplier.id == suppliers[0].id


def test_supplier_payment_with_counterparty_name_fallback_still_links(db_session):
    _, business = _seed(db_session)
    applied = apply_operation_to_accounts(
        db_session,
        business_id=business.id,
        op=_op(
            TransactionType.SUPPLIER_PAYMENT,
            3000,
            category="paiement_fournisseur",
            counterparty_name="Ali Grossiste",
        ),
    )

    assert applied.supplier is not None
    db_session.commit()
    db_session.expire_all()
    suppliers = _suppliers(db_session, business.id)
    assert len(suppliers) == 1
    assert suppliers[0].normalized_name == "ali grossiste"
    assert applied.supplier.id == suppliers[0].id


def test_credit_sale_with_customer_and_supplier_name_creates_only_customer(
    db_session,
):
    _, business = _seed(db_session)
    applied = apply_operation_to_accounts(
        db_session,
        business_id=business.id,
        op=_op(
            TransactionType.CREDIT_SALE,
            10000,
            customer_name="Kossi Client",
            supplier_name="Fournisseur Kossi",
        ),
    )

    assert applied.customer is not None
    assert applied.receivable is not None
    assert applied.supplier is None
    db_session.commit()
    db_session.expire_all()
    assert applied.customer.name == "Kossi Client"
    assert _suppliers(db_session, business.id) == []
    assert db_session.query(Supplier).count() == 0


def test_same_supplier_name_reused_across_two_purchases(db_session):
    _, business = _seed(db_session)
    first = apply_operation_to_accounts(
        db_session,
        business_id=business.id,
        op=_op(
            TransactionType.STOCK_PURCHASE,
            4000,
            category="achat_stock",
            supplier_name="Ali Grossiste",
        ),
    )
    db_session.commit()
    second = apply_operation_to_accounts(
        db_session,
        business_id=business.id,
        op=_op(
            TransactionType.STOCK_PURCHASE,
            6000,
            category="achat_stock",
            supplier_name="  ALI   grossiste",
        ),
    )
    db_session.commit()

    assert first.supplier is not None
    assert second.supplier is not None
    assert first.supplier.id == second.supplier.id
    db_session.expire_all()
    suppliers = _suppliers(db_session, business.id)
    assert len(suppliers) == 1
    assert suppliers[0].normalized_name == "ali grossiste"


def test_api_exposes_supplier_id_for_linked_transaction_only(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    purchase = _create(
        client,
        business_id,
        key="rc1-gating-api-purchase-1",
        tx_type="stock_purchase",
        amount=8000,
        payment_method="cash",
        category="achat_stock",
        description="Achat marchandises",
        supplier_name="Fournisseur Kossi",
    )
    assert purchase.status_code == 201, purchase.text

    expense = _create(
        client,
        business_id,
        key="rc1-gating-api-expense-1",
        tx_type="expense",
        amount=2500,
        payment_method="cash",
        category="transport",
        description="Taxi",
        supplier_name="Fournisseur Kossi",
    )
    assert expense.status_code == 201, expense.text

    db_session.expire_all()
    suppliers = _suppliers(db_session, business_id)
    assert len(suppliers) == 1
    supplier_id = suppliers[0].id

    # La réponse de création expose déjà le lien (TransactionRead additif).
    assert purchase.json()["supplier_id"] == supplier_id
    assert expense.json()["supplier_id"] is None

    listed = client.get(f"/api/transactions?business_id={business_id}").json()
    by_id = {row["id"]: row for row in listed}
    assert set(by_id) == {purchase.json()["id"], expense.json()["id"]}
    assert by_id[purchase.json()["id"]]["supplier_id"] == supplier_id
    assert by_id[expense.json()["id"]]["supplier_id"] is None

    # Le nom porté par la dépense n'a créé aucun fournisseur supplémentaire.
    assert db_session.query(Supplier).count() == 1
