"""REG-C2 — membership permission on write endpoints.

Products/transactions/receivables already call
``require_membership_permission(..., Permission.FINANCE_WRITE)``. Sales,
pending-confirmations, customers, financial-accounts and whatsapp
link-code only used the *global* ``require_permission``: a user whose
global role grants FINANCE_WRITE but whose membership in the target
business is ``viewer`` (no FINANCE_WRITE) could still write.

Semantics (helper, not reinvented here):
- founder/owner -> implicit owner -> passes;
- active viewer member -> ``require_business_access`` passes (no 404
  leak), then membership check fails -> 403;
- non-member outsider -> 404 from the access checks (existing tenant
  isolation, existence is never revealed) — unchanged by REG-C2;
- collaborator member (FINANCE_WRITE) -> passes and keeps working.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.enums import PaymentMethod, PendingConfirmationStatus, TransactionType
from app.models.finance import PendingConfirmation, Transaction
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import create_pending_confirmation
from app.services.conversation_service import get_or_create_voice_conversation
from app.tests.conftest import register_user

SALE_PAYLOAD = {
    "lines": [{"description": "Sac", "quantity": 1, "unit_price": 2000}],
    "amount_paid": 2000,
    "payment_method": "cash",
}
PATCH_PENDING_PAYLOAD = {
    "operations": [{"operation_index": 1, "amount": 7000, "payment_method": "cash"}]
}


def _invite_member(raw_client, owner, *, email, role):
    invitee = register_user(raw_client, email=email)
    inv = raw_client.post(
        "/api/business-team/invitations",
        json={"email": email, "role": role},
        headers=owner["headers"],
    )
    assert inv.status_code == 201, inv.text
    accepted = raw_client.post(
        "/api/business-team/invitations/accept",
        json={"token": inv.json()["token"]},
        headers=invitee["headers"],
    )
    assert accepted.status_code == 200, accepted.text
    return invitee


def _setup(raw_client):
    owner = register_user(
        raw_client,
        email="rc1c2.owner@example.com",
        display_name="Owner",
        business_name="Boutique RC1C2",
    )
    viewer = _invite_member(
        raw_client, owner, email="rc1c2.viewer@example.com", role="viewer"
    )
    collaborator = _invite_member(
        raw_client, owner, email="rc1c2.collab@example.com", role="collaborator"
    )
    return owner, viewer, collaborator


def _sale(raw_client, owner):
    resp = raw_client.post(
        "/api/sales",
        params={"business_id": owner["business_id"]},
        json=SALE_PAYLOAD,
        headers=owner["headers"],
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _account(raw_client, owner, *, account_type="cash"):
    resp = raw_client.post(
        "/api/financial-accounts",
        params={"business_id": owner["business_id"]},
        json={"account_type": account_type, "opening_balance": 1000},
        headers=owner["headers"],
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _pending(db, *, business_id, user_id):
    conversation = get_or_create_voice_conversation(
        db, business_id=business_id, user_id=user_id
    )
    payload = PendingConfirmationPayload(
        source_message_id=None,
        source_text="J'ai vendu 5 000 FCFA de riz, payée en espèces.",
        operations=[
            TransactionOperationDraft(
                operation_index=1,
                transaction_type=TransactionType.CASH_SALE,
                amount=5000,
                currency="XOF",
                category="Vente",
                payment_method=PaymentMethod.CASH,
                description="Vente de riz",
                occurred_at=datetime.now(timezone.utc),
            )
        ],
    )
    pending = create_pending_confirmation(
        db, business_id=business_id, conversation_id=conversation.id, payload=payload
    )
    pending.expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.commit()
    db.refresh(pending)
    return pending


# --- Viewer member (global FINANCE_WRITE, membership without it) -> 403 ---


def test_viewer_member_cannot_create_sale(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    resp = raw_client.post(
        "/api/sales",
        params={"business_id": owner["business_id"]},
        json=SALE_PAYLOAD,
        headers=viewer["headers"],
    )
    assert resp.status_code == 403, resp.text
    sales = raw_client.get(
        "/api/sales",
        params={"business_id": owner["business_id"]},
        headers=owner["headers"],
    ).json()
    assert sales == []


def test_viewer_member_cannot_patch_confirm_or_cancel_sale(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    sale = _sale(raw_client, owner)

    patched = raw_client.patch(
        f"/api/sales/{sale['id']}", json={"notes": "hack"}, headers=viewer["headers"]
    )
    assert patched.status_code == 403, patched.text
    confirmed = raw_client.post(
        f"/api/sales/{sale['id']}/confirm", headers=viewer["headers"]
    )
    assert confirmed.status_code == 403, confirmed.text
    cancelled = raw_client.post(
        f"/api/sales/{sale['id']}/cancel", headers=viewer["headers"]
    )
    assert cancelled.status_code == 403, cancelled.text

    current = raw_client.get(
        f"/api/sales/{sale['id']}", headers=owner["headers"]
    ).json()
    assert current["status"] == "pending_confirmation"
    assert current["notes"] is None


def test_viewer_member_cannot_confirm_cancel_or_patch_pending(
    raw_client, db_session
):
    owner, viewer, _ = _setup(raw_client)
    pending = _pending(
        db_session,
        business_id=owner["business_id"],
        user_id=owner["user"]["id"],
    )

    for action in ("confirm", "cancel"):
        resp = raw_client.post(
            f"/api/pending-confirmations/{pending.id}/{action}",
            headers=viewer["headers"],
        )
        assert resp.status_code == 403, (action, resp.text)
    patched = raw_client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json=PATCH_PENDING_PAYLOAD,
        headers=viewer["headers"],
    )
    assert patched.status_code == 403, patched.text

    db_session.expire_all()
    stored = db_session.get(PendingConfirmation, pending.id)
    assert stored.status is PendingConfirmationStatus.PENDING
    assert db_session.query(Transaction).count() == 0


def test_viewer_member_cannot_create_customer(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    resp = raw_client.post(
        "/api/customers",
        params={"business_id": owner["business_id"]},
        json={"name": "Client interdit"},
        headers=viewer["headers"],
    )
    assert resp.status_code == 403, resp.text
    customers = raw_client.get(
        "/api/customers",
        params={"business_id": owner["business_id"]},
        headers=owner["headers"],
    ).json()
    assert customers == []


def test_viewer_member_cannot_create_patch_account_or_declare_balance(
    raw_client, db_session
):
    owner, viewer, _ = _setup(raw_client)
    account = _account(raw_client, owner)

    created = raw_client.post(
        "/api/financial-accounts",
        params={"business_id": owner["business_id"]},
        json={"account_type": "mobile_money", "opening_balance": 0},
        headers=viewer["headers"],
    )
    assert created.status_code == 403, created.text

    patched = raw_client.patch(
        f"/api/financial-accounts/{account['id']}",
        json={"name": "Compte détourné"},
        headers=viewer["headers"],
    )
    assert patched.status_code == 403, patched.text

    declared = raw_client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 42},
        headers={**viewer["headers"], "Idempotency-Key": "viewer-decl-0001"},
    )
    assert declared.status_code == 403, declared.text

    current = raw_client.get(
        f"/api/financial-accounts/{account['id']}", headers=owner["headers"]
    ).json()
    assert current["name"] != "Compte détourné"
    declarations = raw_client.get(
        f"/api/financial-accounts/{account['id']}/declarations",
        headers=owner["headers"],
    ).json()
    assert declarations == []


def test_viewer_member_cannot_create_whatsapp_link_code(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    resp = raw_client.post(
        "/api/whatsapp/link-code",
        json={"business_id": owner["business_id"]},
        headers=viewer["headers"],
    )
    assert resp.status_code == 403, resp.text


# --- Legitimate members / owner keep working ---


def test_collaborator_member_can_create_patch_and_confirm_sale(
    raw_client, db_session
):
    owner, _, collaborator = _setup(raw_client)
    created = raw_client.post(
        "/api/sales",
        params={"business_id": owner["business_id"]},
        json=SALE_PAYLOAD,
        headers=collaborator["headers"],
    )
    assert created.status_code == 201, created.text
    sale = created.json()
    assert sale["business_id"] == owner["business_id"]

    patched = raw_client.patch(
        f"/api/sales/{sale['id']}",
        json={"notes": "Livraison offerte"},
        headers=collaborator["headers"],
    )
    assert patched.status_code == 200, patched.text

    confirmed = raw_client.post(
        f"/api/sales/{sale['id']}/confirm", headers=collaborator["headers"]
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"


def test_collaborator_member_can_cancel_sale(raw_client, db_session):
    owner, _, collaborator = _setup(raw_client)
    sale = _sale(raw_client, owner)
    cancelled = raw_client.post(
        f"/api/sales/{sale['id']}/cancel", headers=collaborator["headers"]
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"


def test_collaborator_member_can_patch_and_confirm_pending(raw_client, db_session):
    owner, _, collaborator = _setup(raw_client)
    pending = _pending(
        db_session,
        business_id=owner["business_id"],
        user_id=owner["user"]["id"],
    )
    patched = raw_client.patch(
        f"/api/pending-confirmations/{pending.id}",
        json=PATCH_PENDING_PAYLOAD,
        headers=collaborator["headers"],
    )
    assert patched.status_code == 200, patched.text

    confirmed = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/confirm",
        headers=collaborator["headers"],
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["ok"] is True
    db_session.expire_all()
    tx = db_session.query(Transaction).one()
    assert tx.amount == 7000


def test_collaborator_member_can_cancel_pending(raw_client, db_session):
    owner, _, collaborator = _setup(raw_client)
    pending = _pending(
        db_session,
        business_id=owner["business_id"],
        user_id=owner["user"]["id"],
    )
    cancelled = raw_client.post(
        f"/api/pending-confirmations/{pending.id}/cancel",
        headers=collaborator["headers"],
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["ok"] is True
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0


def test_collaborator_member_can_create_customer(raw_client, db_session):
    owner, _, collaborator = _setup(raw_client)
    resp = raw_client.post(
        "/api/customers",
        params={"business_id": owner["business_id"]},
        json={"name": "Client collaborateur"},
        headers=collaborator["headers"],
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["business_id"] == owner["business_id"]


def test_collaborator_member_can_create_patch_account_and_declare_balance(
    raw_client, db_session
):
    owner, _, collaborator = _setup(raw_client)
    created = raw_client.post(
        "/api/financial-accounts",
        params={"business_id": owner["business_id"]},
        json={"account_type": "mobile_money", "opening_balance": 500},
        headers=collaborator["headers"],
    )
    assert created.status_code == 201, created.text
    account = created.json()

    patched = raw_client.patch(
        f"/api/financial-accounts/{account['id']}",
        json={"name": "Mobile Money principal"},
        headers=collaborator["headers"],
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Mobile Money principal"

    declared = raw_client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 500},
        headers={**collaborator["headers"], "Idempotency-Key": "collab-decl-001"},
    )
    assert declared.status_code == 201, declared.text


def test_owner_can_create_whatsapp_link_code(raw_client, db_session):
    owner, _, _ = _setup(raw_client)
    resp = raw_client.post(
        "/api/whatsapp/link-code",
        json={"business_id": owner["business_id"]},
        headers=owner["headers"],
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["business_id"] == owner["business_id"]


# --- Outsider without any membership: still 404 (no existence leak) ---


def test_outsider_without_membership_still_gets_404_on_writes(
    raw_client, db_session
):
    owner, _, _ = _setup(raw_client)
    outsider = register_user(raw_client, email="rc1c2.outsider@example.com")
    sale = _sale(raw_client, owner)
    account = _account(raw_client, owner)

    patched_sale = raw_client.patch(
        f"/api/sales/{sale['id']}",
        json={"notes": "hack"},
        headers=outsider["headers"],
    )
    assert patched_sale.status_code == 404, patched_sale.text

    created_customer = raw_client.post(
        "/api/customers",
        params={"business_id": owner["business_id"]},
        json={"name": "Client extérieur"},
        headers=outsider["headers"],
    )
    assert created_customer.status_code == 404, created_customer.text

    declared = raw_client.post(
        f"/api/financial-accounts/{account['id']}/declarations",
        json={"declared_balance": 1},
        headers={**outsider["headers"], "Idempotency-Key": "outsider-decl-01"},
    )
    assert declared.status_code == 404, declared.text


# --- Categories (REG-C2, complément orchestrateur) ---


def test_viewer_member_cannot_write_categories(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    created = raw_client.post(
        "/api/categories",
        params={"business_id": owner["business_id"]},
        json={"name": "Catégorie owner"},
        headers=owner["headers"],
    )
    assert created.status_code == 201, created.text
    category_id = created.json()["id"]

    assert raw_client.post(
        "/api/categories",
        params={"business_id": owner["business_id"]},
        json={"name": "Catégorie viewer"},
        headers=viewer["headers"],
    ).status_code == 403
    assert raw_client.patch(
        f"/api/categories/{category_id}",
        json={"name": "Renommée"},
        headers=viewer["headers"],
    ).status_code == 403
    assert raw_client.delete(
        f"/api/categories/{category_id}", headers=viewer["headers"]
    ).status_code == 403


def test_collaborator_member_can_write_categories(raw_client, db_session):
    owner, _, collaborator = _setup(raw_client)
    created = raw_client.post(
        "/api/categories",
        params={"business_id": owner["business_id"]},
        json={"name": "Catégorie collaborateur"},
        headers=collaborator["headers"],
    )
    assert created.status_code == 201, created.text
    category_id = created.json()["id"]

    patched = raw_client.patch(
        f"/api/categories/{category_id}",
        json={"name": "Catégorie renommée"},
        headers=collaborator["headers"],
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Catégorie renommée"


# --- Reconciliations close (REG-C2, complément orchestrateur) ---


def test_viewer_member_cannot_close_account(raw_client, db_session):
    owner, viewer, collaborator = _setup(raw_client)
    account = _account(raw_client, owner)
    payload = {
        "account_id": account["id"],
        "close_date": "2026-12-10",
        "declared_balance": 1000,
    }
    params = {"business_id": owner["business_id"]}

    denied = raw_client.post(
        "/api/reconciliations",
        params=params,
        json=payload,
        headers={**viewer["headers"], "Idempotency-Key": "viewer-close-01"},
    )
    assert denied.status_code == 403, denied.text

    # La matrice d'adhésion n'accorde RECONCILIATION_WRITE qu'à
    # owner/admin/manager : un collaborator est refusé (403), l'owner passe.
    assert raw_client.post(
        "/api/reconciliations",
        params=params,
        json=payload,
        headers={**collaborator["headers"], "Idempotency-Key": "collab-close-01"},
    ).status_code == 403

    allowed = raw_client.post(
        "/api/reconciliations",
        params=params,
        json=payload,
        headers={**owner["headers"], "Idempotency-Key": "owner-close-001"},
    )
    assert allowed.status_code == 201, allowed.text


# --- AI analyses (revue f25b8dd, MEDIUM-1) ---


def test_viewer_member_cannot_generate_paid_ai_analysis(raw_client, db_session):
    owner, viewer, _ = _setup(raw_client)
    params = {"business_id": owner["business_id"]}

    denied = raw_client.post(
        "/api/ai/explain-reconciliation",
        params=params,
        json={"close_id": "close-inexistante"},
        headers={**viewer["headers"], "Idempotency-Key": "viewer-ai-001"},
    )
    assert denied.status_code == 403, denied.text

    # L'owner passe le garde d'adhésion : l'erreur suivante vient du service
    # (clôture introuvable), jamais d'un 403 d'autorisation.
    allowed = raw_client.post(
        "/api/ai/explain-reconciliation",
        params=params,
        json={"close_id": "close-inexistante"},
        headers={**owner["headers"], "Idempotency-Key": "owner-ai-0001"},
    )
    assert allowed.status_code != 403, allowed.text
