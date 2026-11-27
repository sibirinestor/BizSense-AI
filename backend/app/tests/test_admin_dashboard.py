from datetime import date

from app.core.security import hash_password
from app.models.accounting import DailyAccountClose
from app.models.conversation import Conversation
from app.models.enums import TransactionStatus, TransactionType, UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, FinancialAccount, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def test_dashboard_returns_real_counts(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="dash.admin@example.com",
        display_name="Admin dashboard",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    merchant = User(
        email="dash.merchant@example.com",
        display_name="Commerçant",
        hashed_password=hash_password("MotDePasseCommercant1"),
        role=UserRole.MERCHANT_OWNER,
        is_active=True,
        is_verified=True,
    )
    suspended = User(
        email="dash.suspended@example.com",
        display_name="Suspendu",
        role=UserRole.MERCHANT_OWNER,
        is_active=False,
        is_verified=True,
    )
    db_session.add_all([merchant, suspended])
    db_session.flush()
    business = Business(owner_user_id=merchant.id, name="Boutique Dashboard", city="Lomé")
    db_session.add(business)
    db_session.flush()
    for amount in (1000, 2000, 3000):
        db_session.add(
            Transaction(
                business_id=business.id,
                type=TransactionType.CASH_SALE,
                status=TransactionStatus.CONFIRMED,
                amount=amount,
            )
        )
    account = FinancialAccount(
        business_id=business.id,
        name="Caisse",
        account_type="cash",
        currency="XOF",
        opening_balance=0,
        current_balance=0,
    )
    db_session.add(account)
    db_session.flush()
    db_session.add(
        DailyAccountClose(
            business_id=business.id,
            account_id=account.id,
            close_date=date(2026, 11, 25),
            theoretical_balance=1000,
            declared_balance=900,
            difference=100,
            currency="XOF",
            status="open",
            idempotency_key="admin-dashboard-test-close",
        )
    )
    db_session.add(
        Conversation(business_id=business.id, channel="whatsapp", channel_user_id="22890000001")
    )
    db_session.commit()

    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    ).json()["access_token"]
    response = raw_client.get(
        "/api/admin/dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    totals = response.json()["totals"]
    assert totals["merchants"] == 2
    assert totals["active_accounts"] == 1
    assert totals["suspended_accounts"] == 1
    assert totals["businesses"] == 1
    assert totals["transactions"] == 3
    assert totals["conversations"] == 1
    assert totals["incomplete_closes"] == 1
    series = response.json()["series"]
    assert len(series["registrations_7d"]) == 7
    assert len(series["activity_7d"]) == 7
    assert {row["type"] for row in series["transactions_by_type"]} == {"cash_sale"}
