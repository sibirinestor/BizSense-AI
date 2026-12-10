"""Tests console Super Admin : accès backend, permissions fines, audit, honnêteté facturation."""

from sqlalchemy import select

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _login(raw_client, email):
    response = raw_client.post(
        "/api/admin/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed_super(raw_client, db_session, email="sa.super@example.com"):
    admin = bootstrap_super_admin(
        db_session, email=email, display_name="Super Admin",
        password=PASSWORD, confirmation=PASSWORD,
    )
    return _login(raw_client, admin.email)


def _seed_business(db_session, email="sa.merchant@example.com", name="Boutique SA"):
    merchant = User(
        email=email, display_name="Commerçant SA",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER, is_active=True, is_verified=True,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name=name, city="Lomé", currency="XOF")
    db_session.add(business)
    db_session.commit()
    db_session.refresh(merchant)
    db_session.refresh(business)
    return merchant, business


def _seed_admin(raw_client, headers, db_session, email="sa.admin@example.com", role="admin"):
    resp = raw_client.post(
        "/api/admin/roles/admins",
        json={"email": email, "display_name": "Admin plain", "password": PASSWORD, "role": role},
        headers=headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return _login(raw_client, email)


def test_merchant_denied_superadmin_overview(client, auth_headers):
    response = client.get("/api/admin/superadmin/overview", headers=auth_headers)
    assert response.status_code in (401, 403)


def test_superadmin_plan_create_and_audit(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    resp = raw_client.post(
        "/api/admin/superadmin/plans",
        json={"code": "pro", "name": "Pro", "price_xof": 5000, "period": "monthly"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.subscription.plan_created")
    ).scalars().all()
    assert len(rows) == 1
    dup = raw_client.post(
        "/api/admin/superadmin/plans",
        json={"code": "pro", "name": "Pro bis", "price_xof": 5000, "period": "monthly"},
        headers=headers,
    )
    assert dup.status_code == 400


def test_admin_without_subscription_write_cannot_create_plan(raw_client, db_session):
    super_headers = _seed_super(raw_client, db_session)
    admin_headers = _seed_admin(raw_client, super_headers, db_session)
    resp = raw_client.post(
        "/api/admin/superadmin/plans",
        json={"code": "pro", "name": "Pro", "price_xof": 5000, "period": "monthly"},
        headers=admin_headers,
    )
    assert resp.status_code == 403


def test_subscription_assign_requires_reason_and_audit(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    _, business = _seed_business(db_session)
    plan_resp = raw_client.post(
        "/api/admin/superadmin/plans",
        json={"code": "pro", "name": "Pro", "price_xof": 5000, "period": "monthly"},
        headers=headers,
    )
    assert plan_resp.status_code == 201

    no_reason = raw_client.post(
        "/api/admin/superadmin/subscriptions",
        json={"business_id": business.id, "plan_code": "pro", "status": "trial", "source": "manual"},
        headers=headers,
    )
    assert no_reason.status_code == 400

    ok = raw_client.post(
        "/api/admin/superadmin/subscriptions",
        json={"business_id": business.id, "plan_code": "pro", "status": "trial", "source": "manual", "reason": "Essai accordé"},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["source"] == "manual"
    assert body["amount_xof"] == 5000

    rows = db_session.execute(
        select(AuditLog).where(AuditLog.action == "admin.subscription.assigned")
    ).scalars().all()
    assert len(rows) == 1

    listing = raw_client.get("/api/admin/superadmin/subscriptions", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["pagination"]["total"] == 1
    assert "hashed_password" not in listing.text


def test_billing_honest_no_provider(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    resp = raw_client.get("/api/admin/superadmin/billing", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider_configured"] is False
    assert body["status"] == "not_configured"
    assert body["payments"] == []


def test_global_search_permission_aware(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    _seed_business(db_session, name="Recherche Boutique")
    resp = raw_client.get("/api/admin/search?q=Boutique", headers=headers)
    assert resp.status_code == 200, resp.text


def test_export_csv_no_pii(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    _seed_business(db_session, email="csv.merchant@example.com")
    resp = raw_client.get("/api/admin/superadmin/exports/report.csv", headers=headers)
    assert resp.status_code == 200
    assert "csv.merchant@example.com" not in resp.text
    assert "hashed_password" not in resp.text


def test_overview_and_business_detail(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    _, business = _seed_business(db_session)
    overview = raw_client.get("/api/admin/superadmin/overview?days=30", headers=headers)
    assert overview.status_code == 200, overview.text
    detail = raw_client.get(f"/api/admin/superadmin/businesses/{business.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["general"]["id"] == business.id
    assert "transactions" not in detail.json()


def test_announcement_create_requires_content_write(raw_client, db_session):
    headers = _seed_super(raw_client, db_session)
    resp = raw_client.post(
        "/api/admin/superadmin/announcements",
        json={"title": "Maintenance", "body": "Fenêtre dimanche", "kind": "info", "status": "draft"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    admin_headers = _seed_admin(raw_client, headers, db_session)
    denied = raw_client.post(
        "/api/admin/superadmin/announcements",
        json={"title": "X", "body": "Y", "kind": "info", "status": "draft"},
        headers=admin_headers,
    )
    assert denied.status_code == 403
