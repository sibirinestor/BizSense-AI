"""RC1 — ``supplier_name`` sur la voie manuelle (``POST /api/transactions``).

Avant ce lot, ``TransactionCreate`` n'exposait pas ``supplier_name`` : le
service le lisait en passthrough ``getattr`` (inactif via l'API), donc un
client API ne pouvait ni créer ni lier un fournisseur sur une création
manuelle, alors que la voie bot le faisait déjà (Lot 4b).

Vérifie ici, via le client API (patron de ``test_phase3_transaction_creation``) :

* ``stock_purchase`` + ``supplier_name`` : 201, ``tx.supplier_id`` posé,
  ligne ``Supplier`` créée et scopée au commerce ;
* rejeu même clé + même payload (variante casse/espaces incluse) : même
  écriture, aucun doublon transaction ni fournisseur ;
* même clé + autre fournisseur (ou aucun) : 409, rien de créé ;
* ``supplier_payment`` + ``supplier_name`` : fournisseur lié aussi ;
* ``expense`` + ``supplier_name`` : aucun fournisseur créé ni lié. La voie
  manuelle limite le nom effectif à ``stock_purchase``/``supplier_payment``
  avant le brouillon ; ``apply_operation_to_accounts`` (confirmation_service,
  inchangé) créerait sinon un fournisseur dès que ``supplier_name`` est
  présent sur le brouillon, quel que soit le type — son filtrage ne porte
  que sur le repli ``counterparty_name`` ;
* ``supplier_name`` blanc : normalisé à ``None`` par le schéma, aucun lien.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models.enums import TransactionType
from app.models.finance import Transaction
from app.models.suppliers import Supplier
from app.schemas.transaction import TransactionCreate
from app.tests.conftest import register_user


def _create(
    client,
    business_id: str,
    *,
    key: str,
    tx_type: str = "stock_purchase",
    amount: int = 8000,
    **extra,
):
    payload = {"transaction_type": tx_type, "amount": amount, **extra}
    return client.post(
        f"/api/transactions?business_id={business_id}",
        json=payload,
        headers={"Idempotency-Key": key},
    )


def _suppliers(db_session, business_id: str) -> list[Supplier]:
    return (
        db_session.query(Supplier)
        .filter(Supplier.business_id == business_id)
        .all()
    )


def test_stock_purchase_with_supplier_name_links_supplier(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    response = _create(
        client,
        business_id,
        key="rc1-supplier-purchase-1",
        payment_method="cash",
        category="achat_stock",
        description="Achat marchandises",
        supplier_name="  Fournisseur   Kossi  ",
    )
    assert response.status_code == 201, response.text
    tx_id = response.json()["id"]

    db_session.expire_all()
    tx = db_session.get(Transaction, tx_id)
    assert tx is not None
    assert tx.supplier_id is not None

    suppliers = _suppliers(db_session, business_id)
    assert len(suppliers) == 1
    supplier = suppliers[0]
    assert supplier.business_id == business_id
    # Le nom est stripé par le schéma ; la normalisation (casse, espaces
    # répétés) est celle de ``get_or_create_supplier``.
    assert supplier.name == "Fournisseur   Kossi"
    assert supplier.normalized_name == "fournisseur kossi"
    assert tx.supplier_id == supplier.id


def test_stock_purchase_replay_same_supplier_is_idempotent(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    kwargs = {
        "payment_method": "cash",
        "category": "achat_stock",
        "description": "Achat marchandises",
        "supplier_name": "Fournisseur Kossi",
    }
    first = _create(client, business_id, key="rc1-supplier-replay-01", **kwargs)
    assert first.status_code == 201, first.text

    # Même clé, même fournisseur sous une autre présentation (casse/espaces) :
    # la comparaison normalisée reconnaît le même payload.
    second = _create(
        client,
        business_id,
        key="rc1-supplier-replay-01",
        **{**kwargs, "supplier_name": "  FOURNISSEUR   kossi "},
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1
    assert len(_suppliers(db_session, business_id)) == 1


def test_same_key_with_different_supplier_name_is_conflict(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    kwargs = {
        "payment_method": "cash",
        "category": "achat_stock",
        "description": "Achat marchandises",
    }
    first = _create(
        client,
        business_id,
        key="rc1-supplier-conflict-1",
        supplier_name="Fournisseur Kossi",
        **kwargs,
    )
    assert first.status_code == 201, first.text

    different = _create(
        client,
        business_id,
        key="rc1-supplier-conflict-1",
        supplier_name="Autre Fournisseur",
        **kwargs,
    )
    assert different.status_code == 409, different.text
    assert "idempotence" in different.json()["detail"].lower()

    # Même clé sans fournisseur alors que l'écriture en a un : conflit aussi,
    # jamais de renvoi silencieux de l'écriture existante.
    missing = _create(client, business_id, key="rc1-supplier-conflict-1", **kwargs)
    assert missing.status_code == 409, missing.text

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 1
    suppliers = _suppliers(db_session, business_id)
    assert len(suppliers) == 1
    assert suppliers[0].normalized_name == "fournisseur kossi"


def test_supplier_payment_with_supplier_name_links_supplier(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    response = _create(
        client,
        business_id,
        key="rc1-supplier-payment-1",
        tx_type="supplier_payment",
        amount=3000,
        payment_method="cash",
        category="paiement_fournisseur",
        description="Paiement fournisseur",
        supplier_name="Grossiste Awa",
    )
    assert response.status_code == 201, response.text

    db_session.expire_all()
    tx = db_session.get(Transaction, response.json()["id"])
    suppliers = _suppliers(db_session, business_id)
    assert len(suppliers) == 1
    assert tx.supplier_id == suppliers[0].id


def test_expense_with_supplier_name_creates_no_supplier(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    response = _create(
        client,
        business_id,
        key="rc1-supplier-expense-01",
        tx_type="expense",
        amount=2500,
        payment_method="cash",
        category="transport",
        description="Taxi",
        supplier_name="Fournisseur Kossi",
    )
    assert response.status_code == 201, response.text

    db_session.expire_all()
    tx = db_session.get(Transaction, response.json()["id"])
    assert tx is not None
    assert tx.supplier_id is None
    assert _suppliers(db_session, business_id) == []
    assert db_session.query(Supplier).count() == 0

    # Le rejeu à l'identique reste idempotent malgré le nom ignoré : le
    # fournisseur effectif vaut None des deux côtés de la comparaison.
    replay = _create(
        client,
        business_id,
        key="rc1-supplier-expense-01",
        tx_type="expense",
        amount=2500,
        payment_method="cash",
        category="transport",
        description="Taxi",
        supplier_name="Fournisseur Kossi",
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == tx.id

    db_session.expire_all()
    assert db_session.query(Supplier).count() == 0


def test_blank_supplier_name_is_normalized_to_none_and_not_linked(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    response = _create(
        client,
        business_id,
        key="rc1-supplier-blank-001",
        payment_method="cash",
        description="Achat sans fournisseur nommé",
        supplier_name="   ",
    )
    assert response.status_code == 201, response.text

    db_session.expire_all()
    tx = db_session.get(Transaction, response.json()["id"])
    assert tx.supplier_id is None
    assert _suppliers(db_session, business_id) == []


def test_supplier_name_is_scoped_per_business(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    response = _create(
        client,
        business_id,
        key="rc1-supplier-scope-001",
        payment_method="cash",
        description="Achat marchandises",
        supplier_name="Fournisseur Kossi",
    )
    assert response.status_code == 201, response.text

    other = register_user(client, email="other-supplier-scope@example.com")
    other_response = client.post(
        f"/api/transactions?business_id={other['business_id']}",
        json={
            "transaction_type": "stock_purchase",
            "amount": 8000,
            "payment_method": "cash",
            "description": "Achat marchandises",
            "supplier_name": "Fournisseur Kossi",
        },
        headers={
            **other["headers"],
            "Idempotency-Key": "rc1-supplier-scope-002",
        },
    )
    assert other_response.status_code == 201, other_response.text

    db_session.expire_all()
    mine = _suppliers(db_session, business_id)
    theirs = _suppliers(db_session, other["business_id"])
    assert len(mine) == 1
    assert len(theirs) == 1
    assert mine[0].id != theirs[0].id
    assert mine[0].business_id == business_id
    assert theirs[0].business_id == other["business_id"]


def test_supplier_name_schema_normalization_and_length():
    base = {"transaction_type": TransactionType.STOCK_PURCHASE, "amount": 1000}

    assert TransactionCreate(**base).supplier_name is None
    assert TransactionCreate(**base, supplier_name=None).supplier_name is None
    assert TransactionCreate(**base, supplier_name="   ").supplier_name is None
    assert (
        TransactionCreate(**base, supplier_name="  Fournisseur Kossi ").supplier_name
        == "Fournisseur Kossi"
    )

    with pytest.raises(ValidationError):
        TransactionCreate(**base, supplier_name="x" * 161)
