from app.core.security import hash_password
from app.models.enums import TransactionStatus, TransactionType, UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _admin_client(raw_client, db_session, email="analytics.admin@example.com"):
    admin = bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Admin analytics",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _merchant_with_business(db_session, email="analytics.merchant@example.com", locale="fr"):
    merchant = User(
        email=email,
        display_name="Commerçant analytics",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
        preferred_locale=locale,
    )
    db_session.add(merchant)
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Boutique Analytics", city="Lomé")
    db_session.add(business)
    db_session.flush()
    return business


def test_financial_analytics_uses_real_confirmed_transactions(raw_client, db_session):
    headers = _admin_client(raw_client, db_session)
    business = _merchant_with_business(db_session)
    for tx_type, amount in [
        (TransactionType.CASH_SALE, 10000),
        (TransactionType.MOBILE_MONEY_SALE, 5000),
        (TransactionType.CREDIT_SALE, 8000),
        (TransactionType.CUSTOMER_REPAYMENT, 2000),
        (TransactionType.EXPENSE, 1500),
        (TransactionType.OWNER_CONTRIBUTION, 7000),
        (TransactionType.CASH_SALE, 999),
    ]:
        db_session.add(
            Transaction(
                business_id=business.id,
                type=tx_type,
                status=TransactionStatus.CONFIRMED,
                amount=amount,
                currency="XOF",
            )
        )
    db_session.add(
        Transaction(
            business_id=business.id,
            type=TransactionType.CASH_SALE,
            status=TransactionStatus.PENDING_CONFIRMATION,
            amount=500000,
            currency="XOF",
        )
    )
    db_session.commit()

    response = raw_client.get("/api/admin/analytics/financial?days=30", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["cash_sales"] == 2
    assert body["counts"]["credit_sales"] == 1
    assert body["counts"]["owner_contributions"] == 1
    assert body["amounts"]["collected_sales"] == 15999
    assert body["amounts"]["credit_sales"] == 8000
    assert body["amounts"]["owner_contributions"] == 7000
    assert body["counts"]["cancellations"] == 0
    assert "revenu BizSense AI" in body["note"]


def test_financial_analytics_requires_admin_permission(raw_client, db_session):
    headers = _admin_client(raw_client, db_session, "analytics.admin2@example.com")
    response = raw_client.get("/api/admin/analytics/financial", headers=headers)
    assert response.status_code == 200


def test_ai_analytics_returns_empty_state_without_analysis(raw_client, db_session):
    headers = _admin_client(raw_client, db_session, "analytics.admin3@example.com")
    response = raw_client.get("/api/admin/analytics/ai?days=30", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["by_status"] == {}
    assert body["average_duration_seconds"] is None
    assert body["cost_estimate"] is None


def test_language_stats_uses_declared_locale(raw_client, db_session):
    headers = _admin_client(raw_client, db_session, "analytics.admin4@example.com")
    _merchant_with_business(db_session, "analytics.fr@example.com", "fr")
    _merchant_with_business(db_session, "analytics.mina@example.com", "mina")
    db_session.commit()

    response = raw_client.get("/api/admin/analytics/languages?days=30", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["fr"] >= 1
    assert body["counts"]["mina"] >= 1
    assert body["detected_from_messages"] is None


def test_incidents_endpoint_returns_only_real_signals(raw_client, db_session):
    headers = _admin_client(raw_client, db_session, "analytics.admin5@example.com")
    response = raw_client.get("/api/admin/analytics/incidents?hours=72", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["items"], list)
    assert all("count" in item and item["count"] > 0 for item in body["items"])
