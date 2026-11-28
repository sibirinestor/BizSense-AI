from sqlalchemy import select

from app.core.rate_limit import LoginRateLimiter
from app.core.rbac import Permission, has_permission
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.merchant import User
from app.tests.conftest import register_user


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registered_user_gets_merchant_owner_role(raw_client):
    ctx = register_user(raw_client, email="owner-role@example.com", display_name="Owner")
    assert ctx["user"]["role"] == "merchant_owner"

    me = raw_client.get("/api/auth/me", headers=ctx["headers"])
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "merchant_owner"


def test_register_verify_and_login_are_audited(raw_client, db_session):
    ctx = register_user(raw_client, email="audited@example.com", display_name="Audited")
    login = raw_client.post(
        "/api/auth/login",
        json={"email": "audited@example.com", "password": "Password123!"},
    )
    assert login.status_code == 200

    actions = {
        row.action
        for row in db_session.execute(
            select(AuditLog).where(AuditLog.actor_user_id == ctx["user"]["id"])
        ).scalars().all()
    }
    assert {"auth.register", "auth.verify", "auth.login"} <= actions


def test_failed_login_is_audited_without_storing_password(raw_client, db_session):
    register_user(raw_client, email="failed-login@example.com")
    response = raw_client.post(
        "/api/auth/login",
        json={"email": "failed-login@example.com", "password": "definitely-wrong"},
    )
    assert response.status_code == 401

    log = db_session.execute(
        select(AuditLog).where(AuditLog.action == "auth.login", AuditLog.status == "failure")
    ).scalars().first()
    assert log is not None
    assert "definitely-wrong" not in (log.metadata_json or "")


def test_support_role_has_no_merchant_finance_permission(raw_client, db_session):
    ctx = register_user(raw_client, email="support-guard@example.com")
    user = db_session.get(User, ctx["user"]["id"])
    user.role = UserRole.SUPPORT
    db_session.commit()

    response = raw_client.get("/api/audit", headers=ctx["headers"])
    assert response.status_code == 403
    assert response.json()["detail"] == "Permission denied"


def test_audit_logs_are_isolated_between_businesses(raw_client):
    a = register_user(raw_client, email="audit-a@example.com", business_name="Commerce A")
    b = register_user(raw_client, email="audit-b@example.com", business_name="Commerce B")

    logs_a = raw_client.get("/api/audit", headers=a["headers"])
    assert logs_a.status_code == 200
    assert logs_a.json()

    logs_b = raw_client.get("/api/audit", headers=b["headers"])
    assert logs_b.status_code == 200
    assert all(row["business_id"] == b["business_id"] for row in logs_b.json())

    forbidden = raw_client.get(
        f"/api/audit?business_id={a['business_id']}", headers=b["headers"]
    )
    assert forbidden.status_code == 404


def test_permission_matrix_separates_platform_roles():
    assert has_permission(UserRole.MERCHANT_OWNER, Permission.FINANCE_WRITE) is True
    assert has_permission(UserRole.ADMIN, Permission.FINANCE_READ) is False
    assert has_permission(UserRole.SUPPORT, Permission.SUPPORT_CONTEXT_READ) is True
    assert has_permission(UserRole.SUPPORT, Permission.SUPPORT_FINANCE_ACCESS) is False
    assert has_permission("unknown", Permission.FINANCE_READ) is False


def test_login_rate_limiter_blocks_then_expires():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
    key = "127.0.0.1:test@example.com"
    assert limiter.is_blocked(key, now=10) is False
    limiter.record_failure(key, now=10)
    limiter.record_failure(key, now=11)
    assert limiter.is_blocked(key, now=12) is True
    assert limiter.is_blocked(key, now=72) is False

    limiter.reset(key)
    assert limiter.is_blocked(key, now=12) is False
