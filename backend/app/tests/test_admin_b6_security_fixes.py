"""B6 - Corrections ciblées V-01, V-02, V-03 (audit Phase B5)."""

from __future__ import annotations

import json

from sqlalchemy import select

from app.api.routes.admin_auth import admin_login_limiter
from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType, UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _bootstrap_super(db_session, email="b6.super@example.com"):
    return bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Super B6",
        password=PASSWORD,
        confirmation=PASSWORD,
    )


def _make_user(db_session, *, email, role, is_active=True):
    user = User(
        email=email,
        display_name=email.split("@")[0],
        hashed_password=hash_password(PASSWORD),
        role=role,
        is_active=is_active,
        is_verified=True,
        admin_token_version=0,
    )
    db_session.add(user)
    db_session.flush()
    db_session.commit()
    return user


def _login(raw_client, email, password=PASSWORD):
    return raw_client.post("/api/admin/auth/login", json={"email": email, "password": password})


def _auth(raw_client, email):
    resp = _login(raw_client, email)
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _audit_rows(db_session, **filters):
    stmt = select(AuditLog)
    for key, value in filters.items():
        stmt = stmt.where(getattr(AuditLog, key) == value)
    return db_session.execute(stmt).scalars().all()


# ---------- V-01 ----------


def test_v01_support_rbac_denial_is_audited(raw_client, db_session):
    _bootstrap_super(db_session)
    support = _make_user(db_session, email="b6.support@example.com", role=UserRole.SUPPORT)
    headers = _auth(raw_client, support.email)

    resp = raw_client.get("/api/admin/transactions", headers=headers)
    assert resp.status_code == 403

    rows = _audit_rows(db_session, action="admin.rbac.denied", actor_user_id=support.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.status == "denied"
    meta = json.loads(row.metadata_json or "{}")
    assert meta["permission"] == "admin:transaction:read"
    assert meta["path"] == "/api/admin/transactions"
    assert meta["method"] == "GET"
    # No sensitive leakage
    serialized = json.dumps(meta).lower()
    for forbidden in ("token", "password", "otp", "secret", "authorization", "conversation"):
        assert forbidden not in serialized


def test_v01_admin_rbac_denial_is_audited_when_permission_missing(raw_client, db_session):
    _bootstrap_super(db_session)
    admin = _make_user(db_session, email="b6.admin@example.com", role=UserRole.ADMIN)
    headers = _auth(raw_client, admin.email)

    resp = raw_client.get("/api/admin/roles", headers=headers)
    assert resp.status_code == 403

    rows = _audit_rows(db_session, action="admin.rbac.denied", actor_user_id=admin.id)
    assert len(rows) == 1
    assert json.loads(rows[0].metadata_json)["permission"] == "admin:role:manage"


def test_v01_granted_permission_creates_no_denial_audit(raw_client, db_session):
    _bootstrap_super(db_session)
    admin = _make_user(db_session, email="b6.admin2@example.com", role=UserRole.ADMIN)
    headers = _auth(raw_client, admin.email)

    resp = raw_client.get("/api/admin/transactions", headers=headers)
    assert resp.status_code == 200
    rows = _audit_rows(db_session, action="admin.rbac.denied", actor_user_id=admin.id)
    assert rows == []


def test_v01_no_duplicate_denial_audit_for_single_request(raw_client, db_session):
    _bootstrap_super(db_session)
    support = _make_user(db_session, email="b6.dup@example.com", role=UserRole.SUPPORT)
    headers = _auth(raw_client, support.email)

    assert raw_client.get("/api/admin/settings", headers=headers).status_code == 403
    rows = _audit_rows(db_session, action="admin.rbac.denied", actor_user_id=support.id)
    assert len(rows) == 1


# ---------- V-02 ----------


def _seed_transactions(db_session):
    owner = User(
        email="b6.owner@example.com",
        display_name="Owner",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add(owner)
    db_session.flush()
    biz = Business(owner_user_id=owner.id, name="B6 Biz", city="Lome")
    db_session.add(biz)
    db_session.flush()
    rows = [
        Transaction(
            business_id=biz.id,
            type=TransactionType.CASH_SALE,
            status=TransactionStatus.CONFIRMED,
            amount=1000,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            category="vente",
            description="sale",
        ),
        Transaction(
            business_id=biz.id,
            type=TransactionType.EXPENSE,
            status=TransactionStatus.PENDING_CONFIRMATION,
            amount=500,
            currency="XOF",
            payment_method=PaymentMethod.CASH,
            category="depense",
            description="expense",
        ),
    ]
    db_session.add_all(rows)
    db_session.commit()
    return biz, rows


def test_v02_transaction_filters_valid_and_invalid(raw_client, db_session):
    _bootstrap_super(db_session)
    headers = _auth(raw_client, "b6.super@example.com")
    _seed_transactions(db_session)

    ok_type = raw_client.get("/api/admin/transactions?type_filter=cash_sale", headers=headers)
    assert ok_type.status_code == 200
    assert ok_type.json()["pagination"]["total"] == 1

    ok_type_alias = raw_client.get("/api/admin/transactions?type=cash_sale", headers=headers)
    assert ok_type_alias.status_code == 200
    assert ok_type_alias.json()["pagination"]["total"] == 1

    bad_type = raw_client.get("/api/admin/transactions?type=not-a-type", headers=headers)
    assert bad_type.status_code == 400

    bad_type_filter = raw_client.get("/api/admin/transactions?type_filter=not-a-type", headers=headers)
    assert bad_type_filter.status_code == 400

    ok_status = raw_client.get("/api/admin/transactions?status_filter=confirmed", headers=headers)
    assert ok_status.status_code == 200
    assert ok_status.json()["pagination"]["total"] == 1

    ok_status_alias = raw_client.get("/api/admin/transactions?status=confirmed", headers=headers)
    assert ok_status_alias.status_code == 200
    assert ok_status_alias.json()["pagination"]["total"] == 1

    bad_status = raw_client.get("/api/admin/transactions?status=not-a-status", headers=headers)
    assert bad_status.status_code == 400

    bad_status_filter = raw_client.get("/api/admin/transactions?status_filter=not-a-status", headers=headers)
    assert bad_status_filter.status_code == 400


def test_v02_transaction_filter_combinations_and_pagination(raw_client, db_session):
    _bootstrap_super(db_session)
    headers = _auth(raw_client, "b6.super@example.com")
    _seed_transactions(db_session)

    combo_ok = raw_client.get("/api/admin/transactions?type=cash_sale&status=confirmed", headers=headers)
    assert combo_ok.status_code == 200
    assert combo_ok.json()["pagination"]["total"] == 1

    combo_bad = raw_client.get("/api/admin/transactions?type=cash_sale&status=nope", headers=headers)
    assert combo_bad.status_code == 400

    page = raw_client.get("/api/admin/transactions?page=1&page_size=1", headers=headers)
    assert page.status_code == 200
    body = page.json()
    assert body["pagination"]["page_size"] == 1
    assert body["pagination"]["total"] == 2
    assert len(body["items"]) == 1


# ---------- V-03 ----------


def test_v03_admin_login_invalid_credentials_generic(raw_client, db_session):
    admin_login_limiter.clear()
    _bootstrap_super(db_session)
    resp = _login(raw_client, "b6.super@example.com", password="wrong")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid email or password"


def test_v03_admin_login_merchant_account_is_generic(raw_client, db_session):
    admin_login_limiter.clear()
    merchant = _make_user(db_session, email="b6.merchant.login@example.com", role=UserRole.MERCHANT_OWNER)
    resp = _login(raw_client, merchant.email)
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid email or password"
    low = resp.text.lower()
    assert "merchant" not in low
    assert "inactive" not in low
    assert "role" not in low
    assert "compt" not in low


def test_v03_admin_login_inactive_admin_is_generic(raw_client, db_session):
    admin_login_limiter.clear()
    _bootstrap_super(db_session, email="b6.super2@example.com")
    inactive = _make_user(db_session, email="b6.inactive@example.com", role=UserRole.ADMIN, is_active=False)
    resp = _login(raw_client, inactive.email)
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid email or password"
    low = resp.text.lower()
    assert "inactive" not in low
    assert "désactiv" not in low
    assert "merchant" not in low


def test_v03_admin_login_active_admin_still_works(raw_client, db_session):
    admin_login_limiter.clear()
    _bootstrap_super(db_session, email="b6.super3@example.com")
    resp = _login(raw_client, "b6.super3@example.com")
    assert resp.status_code == 200
    assert resp.json()["token_type"] == "admin_access"


def test_v03_merchant_login_not_regressed(raw_client, db_session):
    # Merchant login endpoint must still behave normally and not be impacted by admin login hardening.
    admin_login_limiter.clear()
    merchant = User(
        email="b6.merchant.web@example.com",
        display_name="Merchant B6",
        hashed_password=hash_password(PASSWORD),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    db_session.add(merchant)
    db_session.commit()

    resp = raw_client.post("/api/auth/login", json={"email": merchant.email, "password": PASSWORD})
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert body.get("token_type", "bearer").lower() in ("bearer", "access")
