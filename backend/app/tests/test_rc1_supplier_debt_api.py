"""RC1 — API HTTP fournisseurs et dettes fournisseurs.

Couvre le contrat exposé par ``backend/app/api/routes/suppliers.py`` :
création/liste de fournisseurs avec ``outstanding_total``, dettes et règle
``is_overdue`` en date métier, paiements partiels/soldés, idempotence stricte,
refus de surpaiement, permissions d'adhésion et isolation multi-tenant.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.enums import TransactionType
from app.models.finance import Transaction
from app.models.suppliers import SupplierDebt, SupplierDebtPayment
from app.tests.conftest import register_user


def _create_supplier(raw_client, ctx, name: str, *, business_id: str | None = None):
    return raw_client.post(
        "/api/suppliers",
        params={"business_id": business_id or ctx["business_id"]},
        json={"name": name},
        headers=ctx["headers"],
    )


def _supplier_id(raw_client, ctx, name: str = "Fournisseur Kossi") -> str:
    response = _create_supplier(raw_client, ctx, name)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _create_debt(
    raw_client,
    ctx,
    supplier_id: str,
    *,
    amount: int = 10000,
    due_date=None,
    description: str | None = None,
    business_id: str | None = None,
):
    payload: dict[str, object] = {"original_amount": amount}
    if due_date is not None:
        payload["due_date"] = due_date
    if description is not None:
        payload["description"] = description
    return raw_client.post(
        f"/api/suppliers/{supplier_id}/debts",
        params={"business_id": business_id or ctx["business_id"]},
        json=payload,
        headers=ctx["headers"],
    )


def _debt_id(raw_client, ctx, supplier_id: str, **kwargs) -> str:
    response = _create_debt(raw_client, ctx, supplier_id, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _pay(raw_client, ctx, debt_id: str, *, key: str, amount: int, **extra):
    payload = {"amount": amount, "payment_method": "cash", **extra}
    return raw_client.post(
        f"/api/supplier-debts/{debt_id}/payments",
        json=payload,
        headers={**ctx["headers"], "Idempotency-Key": key},
    )


def _transactions(db_session, business_id: str) -> list[Transaction]:
    db_session.expire_all()
    return list(
        db_session.execute(
            select(Transaction).where(
                Transaction.business_id == business_id,
                Transaction.type == TransactionType.SUPPLIER_PAYMENT,
            )
        )
        .scalars()
        .all()
    )


def _debt(db_session, debt_id: str) -> SupplierDebt:
    db_session.expire_all()
    return db_session.get(SupplierDebt, debt_id)


def _invite_viewer(raw_client, owner):
    email = "rc1-supplier-viewer@example.com"
    invitee = register_user(raw_client, email=email)
    invitation = raw_client.post(
        "/api/business-team/invitations",
        json={"email": email, "role": "viewer"},
        headers=owner["headers"],
    )
    assert invitation.status_code == 201, invitation.text
    accepted = raw_client.post(
        "/api/business-team/invitations/accept",
        json={"token": invitation.json()["token"]},
        headers=invitee["headers"],
    )
    assert accepted.status_code == 200, accepted.text
    return invitee


# ---------------------------------------------------------------------------
# 1. Fournisseurs
# ---------------------------------------------------------------------------


def test_create_supplier_then_list_with_zero_outstanding(raw_client, auth_context):
    business_id = auth_context["business_id"]
    created = _create_supplier(raw_client, auth_context, "  Fournisseur   Kossi ")
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["business_id"] == business_id
    assert body["name"] == "Fournisseur Kossi"
    assert body["outstanding_total"] == 0
    assert body["is_active"] is True

    listed = raw_client.get(
        "/api/suppliers",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert [row["id"] for row in rows] == [body["id"]]
    assert rows[0]["outstanding_total"] == 0

    # Le nom est unique par commerce, sous forme normalisée.
    duplicate = _create_supplier(raw_client, auth_context, "  fournisseur kossi ")
    assert duplicate.status_code == 409, duplicate.text


# ---------------------------------------------------------------------------
# 2. Dettes, total fournisseur et règle is_overdue
# ---------------------------------------------------------------------------


def test_debt_totals_and_overdue_rule_uses_business_date(raw_client, auth_context):
    business_id = auth_context["business_id"]
    supplier_id = _supplier_id(raw_client, auth_context)

    future = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    future_debt = _create_debt(
        raw_client,
        auth_context,
        supplier_id,
        amount=10000,
        due_date=future,
        description="Achat à crédit",
    )
    assert future_debt.status_code == 201, future_debt.text
    future_body = future_debt.json()
    assert future_body["supplier_id"] == supplier_id
    assert future_body["supplier_name"] == "Fournisseur Kossi"
    assert future_body["original_amount"] == 10000
    assert future_body["outstanding_amount"] == 10000
    assert future_body["status"] == "open"
    assert future_body["is_overdue"] is False

    supplier = raw_client.get(
        f"/api/suppliers/{supplier_id}",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert supplier.status_code == 200, supplier.text
    assert supplier.json()["outstanding_total"] == 10000

    detail = raw_client.get(
        f"/api/supplier-debts/{future_body['id']}",
        headers=auth_context["headers"],
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["supplier_name"] == "Fournisseur Kossi"
    assert detail.json()["is_overdue"] is False

    # Sans échéance : jamais en retard.
    no_due_body = _create_debt(
        raw_client, auth_context, supplier_id, amount=5000, description="Sans échéance"
    )
    assert no_due_body.status_code == 201, no_due_body.text
    assert no_due_body.json()["due_date"] is None
    assert no_due_body.json()["is_overdue"] is False

    # Échéance passée : en retard.
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    past_body = _create_debt(
        raw_client, auth_context, supplier_id, amount=3000, due_date=past
    )
    assert past_body.status_code == 201, past_body.text
    past_detail = raw_client.get(
        f"/api/supplier-debts/{past_body.json()['id']}",
        headers=auth_context["headers"],
    )
    assert past_detail.status_code == 200, past_detail.text
    assert past_detail.json()["is_overdue"] is True

    supplier = raw_client.get(
        f"/api/suppliers/{supplier_id}",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert supplier.json()["outstanding_total"] == 18000

    debts = raw_client.get(
        f"/api/suppliers/{supplier_id}/debts",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert debts.status_code == 200, debts.text
    rows = debts.json()
    assert len(rows) == 3
    assert all(row["supplier_id"] == supplier_id for row in rows)
    assert all(row["supplier_name"] == "Fournisseur Kossi" for row in rows)

    open_only = raw_client.get(
        f"/api/suppliers/{supplier_id}/debts",
        params={"business_id": business_id, "status": "open"},
        headers=auth_context["headers"],
    )
    assert open_only.status_code == 200, open_only.text
    assert len(open_only.json()) == 3

    settled_only = raw_client.get(
        f"/api/suppliers/{supplier_id}/debts",
        params={"business_id": business_id, "status": "settled"},
        headers=auth_context["headers"],
    )
    assert settled_only.status_code == 200, settled_only.text
    assert settled_only.json() == []


# ---------------------------------------------------------------------------
# 3. Paiements partiel puis soldé
# ---------------------------------------------------------------------------


def test_partial_then_full_payment_updates_debt_supplier_and_transaction(
    raw_client, auth_context, db_session
):
    business_id = auth_context["business_id"]
    supplier_id = _supplier_id(raw_client, auth_context)
    debt_id = _debt_id(raw_client, auth_context, supplier_id, amount=10000)

    partial = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-partial-01", amount=4000
    )
    assert partial.status_code == 201, partial.text
    partial_body = partial.json()
    assert partial_body["idempotent_replay"] is False
    assert partial_body["payment"]["amount"] == 4000
    assert partial_body["payment"]["payment_method"] == "cash"
    assert partial_body["debt"]["outstanding_amount"] == 6000
    assert partial_body["debt"]["status"] == "partially_paid"

    payment_rows = db_session.execute(
        select(SupplierDebtPayment).where(
            SupplierDebtPayment.supplier_debt_id == debt_id
        )
    ).scalars().all()
    assert len(payment_rows) == 1
    assert payment_rows[0].id == partial_body["payment"]["id"]
    assert payment_rows[0].transaction_id == partial_body["payment"]["transaction_id"]

    transactions = _transactions(db_session, business_id)
    assert len(transactions) == 1
    assert transactions[0].id == partial_body["payment"]["transaction_id"]
    assert transactions[0].type == TransactionType.SUPPLIER_PAYMENT
    assert transactions[0].amount == 4000

    payments = raw_client.get(
        f"/api/supplier-debts/{debt_id}/payments",
        headers=auth_context["headers"],
    )
    assert payments.status_code == 200, payments.text
    assert [row["id"] for row in payments.json()] == [partial_body["payment"]["id"]]

    detail = raw_client.get(
        f"/api/supplier-debts/{debt_id}", headers=auth_context["headers"]
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["outstanding_amount"] == 6000
    assert detail.json()["status"] == "partially_paid"

    supplier = raw_client.get(
        f"/api/suppliers/{supplier_id}",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert supplier.json()["outstanding_total"] == 6000

    full = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-full-01", amount=6000
    )
    assert full.status_code == 201, full.text
    assert full.json()["debt"]["outstanding_amount"] == 0
    assert full.json()["debt"]["status"] == "settled"
    assert full.json()["debt"]["is_overdue"] is False

    assert len(_transactions(db_session, business_id)) == 2
    settled = _debt(db_session, debt_id)
    assert settled.outstanding_amount == 0
    assert settled.status == "settled"

    supplier = raw_client.get(
        f"/api/suppliers/{supplier_id}",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert supplier.json()["outstanding_total"] == 0

    db_session.expire_all()
    audit_actions = db_session.execute(
        select(AuditLog.action).where(
            AuditLog.business_id == business_id,
            AuditLog.action == "supplier_debt.payment",
        )
    ).scalars().all()
    assert len(audit_actions) == 2


# ---------------------------------------------------------------------------
# 4. Rejeu idempotent
# ---------------------------------------------------------------------------


def test_payment_replay_with_same_key_moves_no_extra_money(
    raw_client, auth_context, db_session
):
    business_id = auth_context["business_id"]
    supplier_id = _supplier_id(raw_client, auth_context)
    debt_id = _debt_id(raw_client, auth_context, supplier_id, amount=10000)

    first = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-replay-01", amount=2500
    )
    assert first.status_code == 201, first.text
    first_body = first.json()

    replay = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-replay-01", amount=2500
    )
    assert replay.status_code == 200, replay.text
    replay_body = replay.json()
    assert replay_body["idempotent_replay"] is True
    assert replay_body["payment"]["id"] == first_body["payment"]["id"]
    assert replay_body["payment"]["transaction_id"] == first_body["payment"]["transaction_id"]
    assert replay_body["debt"]["outstanding_amount"] == 7500

    assert len(_transactions(db_session, business_id)) == 1
    db_session.expire_all()
    assert db_session.query(SupplierDebtPayment).count() == 1
    assert _debt(db_session, debt_id).outstanding_amount == 7500

    supplier = raw_client.get(
        f"/api/suppliers/{supplier_id}",
        params={"business_id": business_id},
        headers=auth_context["headers"],
    )
    assert supplier.json()["outstanding_total"] == 7500


# ---------------------------------------------------------------------------
# 5. Conflit d'idempotence
# ---------------------------------------------------------------------------


def test_same_key_with_different_amount_or_debt_is_conflict(
    raw_client, auth_context, db_session
):
    business_id = auth_context["business_id"]
    supplier_id = _supplier_id(raw_client, auth_context)
    debt_id = _debt_id(raw_client, auth_context, supplier_id, amount=10000)
    other_debt_id = _debt_id(
        raw_client, auth_context, supplier_id, amount=10000, description="Autre dette"
    )

    first = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-conflict-01", amount=1000
    )
    assert first.status_code == 201, first.text

    different_amount = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-conflict-01", amount=2000
    )
    assert different_amount.status_code == 409, different_amount.text
    assert "idempotence" in different_amount.json()["detail"].lower()

    different_debt = _pay(
        raw_client, auth_context, other_debt_id, key="supplier-payment-conflict-01", amount=1000
    )
    assert different_debt.status_code == 409, different_debt.text
    assert "idempotence" in different_debt.json()["detail"].lower()

    assert len(_transactions(db_session, business_id)) == 1
    db_session.expire_all()
    assert db_session.query(SupplierDebtPayment).count() == 1
    assert _debt(db_session, debt_id).outstanding_amount == 9000
    assert _debt(db_session, other_debt_id).outstanding_amount == 10000


# ---------------------------------------------------------------------------
# 6. Surpaiement
# ---------------------------------------------------------------------------


def test_overpayment_is_rejected_without_money_movement(
    raw_client, auth_context, db_session
):
    business_id = auth_context["business_id"]
    supplier_id = _supplier_id(raw_client, auth_context)
    debt_id = _debt_id(raw_client, auth_context, supplier_id, amount=5000)

    too_much = _pay(
        raw_client, auth_context, debt_id, key="supplier-payment-over-01", amount=5001
    )
    assert too_much.status_code == 422, too_much.text
    assert "reste dû" in too_much.json()["detail"].lower()

    assert _transactions(db_session, business_id) == []
    db_session.expire_all()
    assert db_session.query(SupplierDebtPayment).count() == 0
    assert _debt(db_session, debt_id).outstanding_amount == 5000


# ---------------------------------------------------------------------------
# 7. Permissions d'adhésion et business hors périmètre
# ---------------------------------------------------------------------------


def test_viewer_can_read_but_not_write_suppliers_and_debts(
    raw_client, auth_context, db_session
):
    owner = auth_context
    viewer = _invite_viewer(raw_client, owner)
    supplier_id = _supplier_id(raw_client, owner)

    listed = raw_client.get(
        "/api/suppliers",
        params={"business_id": owner["business_id"]},
        headers=viewer["headers"],
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()] == [supplier_id]

    detail = raw_client.get(
        f"/api/suppliers/{supplier_id}", headers=viewer["headers"]
    )
    assert detail.status_code == 200, detail.text

    denied_create = _create_supplier(
        raw_client, viewer, "Fournisseur interdit", business_id=owner["business_id"]
    )
    assert denied_create.status_code == 403, denied_create.text

    denied_patch = raw_client.patch(
        f"/api/suppliers/{supplier_id}",
        json={"notes": "modification viewer"},
        headers=viewer["headers"],
    )
    assert denied_patch.status_code == 403, denied_patch.text

    denied_debt = _create_debt(
        raw_client, viewer, supplier_id, business_id=owner["business_id"]
    )
    assert denied_debt.status_code == 403, denied_debt.text

    debt_id = _debt_id(raw_client, owner, supplier_id, amount=2000)
    denied_payment = _pay(
        raw_client,
        viewer,
        debt_id,
        key="supplier-viewer-payment-01",
        amount=1000,
    )
    assert denied_payment.status_code == 403, denied_payment.text

    assert db_session.query(SupplierDebt).count() == 1
    assert db_session.query(SupplierDebtPayment).count() == 0
    assert db_session.query(Transaction).count() == 0

    outsider = register_user(raw_client, email="rc1-supplier-outsider@example.com")
    forbidden_business = raw_client.get(
        "/api/suppliers",
        params={"business_id": owner["business_id"]},
        headers=outsider["headers"],
    )
    assert forbidden_business.status_code == 404, forbidden_business.text


# ---------------------------------------------------------------------------
# 8. Isolation multi-tenant et absence de fuite de nom
# ---------------------------------------------------------------------------


def test_cross_business_ids_are_404_and_never_leak_names(
    raw_client, db_session
):
    owner_a = register_user(
        raw_client, email="rc1-supplier-a@example.com", business_name="Commerce A"
    )
    owner_b = register_user(
        raw_client, email="rc1-supplier-b@example.com", business_name="Commerce B"
    )
    supplier_name = "Grossiste Secret A"
    supplier_id = _supplier_id(raw_client, owner_a, supplier_name)
    debt_id = _debt_id(
        raw_client,
        owner_a,
        supplier_id,
        amount=4500,
        description="Dette confidentielle A",
    )

    supplier_attempt = raw_client.get(
        f"/api/suppliers/{supplier_id}", headers=owner_b["headers"]
    )
    assert supplier_attempt.status_code == 404, supplier_attempt.text
    assert supplier_name not in supplier_attempt.text

    patch_attempt = raw_client.patch(
        f"/api/suppliers/{supplier_id}",
        json={"notes": "intrusion"},
        headers=owner_b["headers"],
    )
    assert patch_attempt.status_code == 404, patch_attempt.text
    assert supplier_name not in patch_attempt.text

    nested_attempt = raw_client.get(
        f"/api/suppliers/{supplier_id}/debts",
        params={"business_id": owner_b["business_id"]},
        headers=owner_b["headers"],
    )
    assert nested_attempt.status_code == 404, nested_attempt.text
    assert supplier_name not in nested_attempt.text

    create_attempt = _create_debt(
        raw_client,
        owner_b,
        supplier_id,
        business_id=owner_b["business_id"],
    )
    assert create_attempt.status_code == 404, create_attempt.text
    assert supplier_name not in create_attempt.text

    debt_attempt = raw_client.get(
        f"/api/supplier-debts/{debt_id}", headers=owner_b["headers"]
    )
    assert debt_attempt.status_code == 404, debt_attempt.text
    assert supplier_name not in debt_attempt.text
    assert "Dette confidentielle" not in debt_attempt.text

    payments_attempt = raw_client.get(
        f"/api/supplier-debts/{debt_id}/payments", headers=owner_b["headers"]
    )
    assert payments_attempt.status_code == 404, payments_attempt.text
    assert supplier_name not in payments_attempt.text

    pay_attempt = _pay(
        raw_client,
        owner_b,
        debt_id,
        key="supplier-cross-tenant-pay-01",
        amount=1000,
    )
    assert pay_attempt.status_code == 404, pay_attempt.text
    assert supplier_name not in pay_attempt.text

    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(SupplierDebtPayment).count() == 0

    # Le propriétaire légitime conserve l'accès complet.
    still_visible = raw_client.get(
        f"/api/supplier-debts/{debt_id}", headers=owner_a["headers"]
    )
    assert still_visible.status_code == 200, still_visible.text
    assert still_visible.json()["supplier_name"] == supplier_name
