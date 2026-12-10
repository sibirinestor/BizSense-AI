"""Lot D — plans/abonnements/facturation honnête.

Preuves sur base SQLite jetable, gardes existantes :
- prix non rétroactif : changer le prix d'un plan ne modifie ni
  `amount_xof` ni le snapshot des abonnements déjà assignés ;
- cycle observable : un abonnement actif dont la période est terminée est
  exposé `lifecycle.state == "expired_pending"` SANS réécriture du statut
  stocké par la lecture (aucun effet de bord paresseux) ;
- clôture explicite motivée et auditée (`expired|cancelled|suspended`),
  refus sans motif, refus sur abonnement non actif ;
- renouvellement explicite motivé/audité qui prolonge la période sans
  toucher au montant snapshoté ;
- billing toujours honnête (`provider_configured=False`, aucun paiement),
  compteurs incluant `expired_pending` dérivé ;
- écritures refusées sans `admin:subscription:write` (rôle admin simple).
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.security import hash_password
from app.models.admin_extra import BusinessSubscription
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import Business, User
from app.tests.conftest import register_user
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _login(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed_super(db_session, email="lotd.super@example.com"):
    return bootstrap_super_admin(
        db_session, email=email, display_name="Super Admin Lot D",
        password=PASSWORD, confirmation=PASSWORD,
    )


def _seed_business(db_session, name="Commerce Lot D"):
    session_user = User(
        email="lotd.owner@example.com", display_name="Propriétaire Lot D",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER, is_active=True, is_verified=True,
    )
    db_session.add(session_user)
    db_session.flush()
    business = Business(owner_user_id=session_user.id, name=name, city="Lomé", currency="XOF")
    db_session.add(business)
    db_session.commit()
    db_session.refresh(business)
    return business


def _seed_plan_and_subscription(raw_client, db_session, headers, business, *, end):
    plan = raw_client.post(
        "/api/admin/superadmin/plans",
        json={"code": "pro", "name": "Pro", "price_xof": 5000, "period": "monthly"},
        headers=headers,
    )
    assert plan.status_code == 201, plan.text
    sub = raw_client.post(
        "/api/admin/superadmin/subscriptions",
        json={
            "business_id": business.id, "plan_code": "pro", "status": "active",
            "source": "manual", "reason": "Assignation Lot D",
            "current_period_end": end.isoformat(),
        },
        headers=headers,
    )
    assert sub.status_code == 201, sub.text
    return sub.json()


def test_price_change_is_not_retroactive(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotd.super@example.com")
    business = _seed_business(db_session)
    future = datetime.now(timezone.utc) + timedelta(days=20)
    body = _seed_plan_and_subscription(raw_client, db_session, headers, business, end=future)
    assert body["amount_xof"] == 5000
    assert body["lifecycle"]["state"] == "in_period"

    patch = raw_client.patch(
        "/api/admin/superadmin/plans/pro",
        json={"price_xof": 9000},
        headers=headers,
    )
    assert patch.status_code == 200, patch.text

    listing = raw_client.get("/api/admin/superadmin/subscriptions", headers=headers)
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    assert item["amount_xof"] == 5000  # snapshot inchangé
    stored = db_session.get(BusinessSubscription, body["id"])
    assert stored.amount_xof == 5000


def test_expired_pending_is_observable_without_lazy_mutation(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotd.super@example.com")
    business = _seed_business(db_session)
    past = datetime.now(timezone.utc) - timedelta(days=2)
    body = _seed_plan_and_subscription(raw_client, db_session, headers, business, end=past)

    listing = raw_client.get("/api/admin/superadmin/subscriptions", headers=headers)
    item = listing.json()["items"][0]
    assert item["lifecycle"]["state"] == "expired_pending"
    assert item["lifecycle"]["expired"] is True
    assert item["status"] == "active"  # statut stocké inchangé par la lecture

    stored = db_session.get(BusinessSubscription, body["id"])
    assert stored.status == "active"

    billing = raw_client.get("/api/admin/superadmin/billing", headers=headers)
    assert billing.json()["counts"]["expired_pending"] == 1
    assert billing.json()["provider_configured"] is False
    assert billing.json()["payments"] == []


def test_close_requires_reason_is_audited_and_terminal(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotd.super@example.com")
    business = _seed_business(db_session)
    past = datetime.now(timezone.utc) - timedelta(days=1)
    body = _seed_plan_and_subscription(raw_client, db_session, headers, business, end=past)

    no_reason = raw_client.post(
        f"/api/admin/superadmin/subscriptions/{body['id']}/close",
        json={"reason": "x"},
        headers=headers,
    )
    assert no_reason.status_code == 400

    closed = raw_client.post(
        f"/api/admin/superadmin/subscriptions/{body['id']}/close",
        json={"reason": "Période terminée constatée Lot D"},
        headers=headers,
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "expired"
    assert closed.json()["lifecycle"]["state"] == "expired"

    again = raw_client.post(
        f"/api/admin/superadmin/subscriptions/{body['id']}/close",
        json={"reason": "Période terminée constatée Lot D"},
        headers=headers,
    )
    assert again.status_code == 400

    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.subscription.closed")
    ).scalars().all()
    assert len(rows) == 1


def test_renew_extends_period_keeps_snapshot_amount(raw_client, db_session):
    _seed_super(db_session)
    headers = _login(raw_client, "lotd.super@example.com")
    business = _seed_business(db_session)
    patch_end = datetime.now(timezone.utc) + timedelta(days=5)
    body = _seed_plan_and_subscription(raw_client, db_session, headers, business, end=patch_end)

    renewed = raw_client.post(
        f"/api/admin/superadmin/subscriptions/{body['id']}/renew",
        json={"reason": "Renouvellement manuel Lot D"},
        headers=headers,
    )
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["amount_xof"] == 5000
    assert renewed.json()["lifecycle"]["state"] == "in_period"
    previous = datetime.fromisoformat(body["current_period_end"].replace("Z", "+00:00"))
    new_end = datetime.fromisoformat(renewed.json()["current_period_end"].replace("Z", "+00:00"))
    assert new_end > previous + timedelta(days=20)

    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.subscription.renewed")
    ).scalars().all()
    assert len(rows) == 1


def test_writes_require_subscription_write_permission(raw_client, db_session):
    _seed_super(db_session)
    super_headers = _login(raw_client, "lotd.super@example.com")
    business = _seed_business(db_session)
    future = datetime.now(timezone.utc) + timedelta(days=20)
    body = _seed_plan_and_subscription(raw_client, db_session, super_headers, business, end=future)

    created = raw_client.post(
        "/api/admin/roles/admins",
        json={
            "email": "lotd.admin@example.com", "display_name": "Admin Lot D",
            "password": PASSWORD, "role": "admin",
        },
        headers=super_headers,
    )
    assert created.status_code in (200, 201), created.text
    admin_headers = _login(raw_client, "lotd.admin@example.com")

    for path in ("close", "renew"):
        denied = raw_client.post(
            f"/api/admin/superadmin/subscriptions/{body['id']}/{path}",
            json={"reason": "Action Lot D sans permission requise"},
            headers=admin_headers,
        )
        assert denied.status_code == 403, (path, denied.text)
