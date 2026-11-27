from sqlalchemy import select

from app.core.security import hash_password
from app.models.enums import TransactionStatus, TransactionType, UserRole
from app.models.finance import Transaction
from app.models.merchant import Business, User
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _seed(db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="supervision.admin@example.com",
        display_name="Admin supervision",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    merchants = []
    for index in (1, 2):
        merchant = User(
            email=f"supervision.merchant{index}@example.com",
            display_name=f"Commerçant {index}",
            hashed_password=hash_password("MotDePasseCommercant1"),
            role=UserRole.MERCHANT_OWNER,
            is_active=True,
            is_verified=True,
        )
        db_session.add(merchant)
        db_session.flush()
        business = Business(
            owner_user_id=merchant.id,
            name=f"Boutique {index}",
            city="Lomé",
            currency="XOF",
        )
        db_session.add(business)
        db_session.flush()
        db_session.add(
            Transaction(
                business_id=business.id,
                type=TransactionType.CASH_SALE,
                status=TransactionStatus.CONFIRMED,
                amount=5000 * index,
            )
        )
        merchants.append((merchant, business))
    db_session.commit()
    return admin, merchants


def _admin_headers(raw_client, db_session):
    admin, _ = _seed(db_session)
    response = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_merchant_list_search_and_no_secret_fields(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session)
    response = raw_client.get("/api/admin/merchants?search=Commerçant", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["pagination"]["total"] == 2
    assert all("hashed_password" not in item for item in body["items"])
    assert all("password" not in item for item in body["items"])


def test_merchant_cannot_access_admin_merchants(client, auth_headers):
    response = client.get("/api/admin/merchants", headers=auth_headers)
    assert response.status_code in (401, 403)


def test_suspend_merchant_requires_reason(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session)
    merchant_id = db_session.execute(
        select(User.id).where(User.email.like("supervision.merchant%"))
    ).scalars().first()
    denied = raw_client.patch(
        f"/api/admin/merchants/{merchant_id}/status",
        json={"status": "suspended", "reason": "ab"},
        headers=headers,
    )
    assert denied.status_code == 422

    accepted = raw_client.patch(
        f"/api/admin/merchants/{merchant_id}/status",
        json={"status": "suspended", "reason": "Suspension de sécurité"},
        headers=headers,
    )
    assert accepted.status_code == 200
    assert accepted.json()["is_active"] is False


def test_businesses_and_transactions_are_cross_merchant_read_only(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session)
    businesses = raw_client.get("/api/admin/businesses", headers=headers)
    assert businesses.status_code == 200
    assert businesses.json()["pagination"]["total"] == 2

    transactions = raw_client.get("/api/admin/transactions", headers=headers)
    assert transactions.status_code == 200
    assert transactions.json()["pagination"]["total"] == 2
    assert {item["business_name"] for item in transactions.json()["items"]} == {
        "Boutique 1",
        "Boutique 2",
    }

    assert raw_client.post("/api/admin/transactions", json={}, headers=headers).status_code in (405, 404)
