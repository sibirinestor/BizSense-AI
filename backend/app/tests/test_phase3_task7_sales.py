from decimal import Decimal

from sqlalchemy import select

from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.merchant import FinancialAccount
from app.tests.conftest import register_user


def _product(client, *, name: str, sale_price: int | None, purchase_price: int | None = None, unit: str = "pièce", headers=None):
    payload = {"name": name, "unit": unit, "sale_price": sale_price, "purchase_price": purchase_price}
    r = client.post("/api/products", json=payload, headers=headers) if headers else client.post("/api/products", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def _customer(db_session, business_id: str, name: str) -> Customer:
    customer = Customer(business_id=business_id, name=name, normalized_name=name.strip().lower())
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _cash_account(db_session, business_id: str) -> FinancialAccount | None:
    return db_session.execute(
        select(FinancialAccount).where(
            FinancialAccount.business_id == business_id, FinancialAccount.account_type == "cash"
        )
    ).scalars().first()


def _sale_transactions(db_session, sale_id: str) -> list[Transaction]:
    return list(
        db_session.execute(select(Transaction).where(Transaction.sale_id == sale_id)).scalars().all()
    )


def _receivables(db_session, business_id: str) -> list[CustomerReceivable]:
    return list(
        db_session.execute(
            select(CustomerReceivable).where(CustomerReceivable.business_id == business_id)
        ).scalars().all()
    )


# 1. Creation with one product (and price snapshot stability)
def test_create_sale_with_single_product(client, auth_context):
    product = _product(client, name="Sac de riz", sale_price=18000, purchase_price=15000, unit="sac")

    r = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 2, "unit_price": 18000}],
            "amount_paid": 36000,
            "payment_method": "cash",
        },
    )
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["status"] == "pending_confirmation"
    assert sale["business_id"] == auth_context["business_id"]
    assert sale["subtotal"] == 36000
    assert sale["total_amount"] == 36000
    assert sale["amount_due"] == 0
    assert len(sale["lines"]) == 1
    line = sale["lines"][0]
    assert line["description"] == "Sac de riz"
    assert Decimal(str(line["quantity"])) == Decimal("2")
    assert line["unit_price"] == 18000
    assert line["unit"] == "sac"
    assert line["cost_price_snapshot"] == 15000
    assert line["line_total"] == 36000

    # Later catalogue price change must not alter the historical sale line.
    upd = client.patch(f"/api/products/{product['id']}", json={"sale_price": 20000})
    assert upd.status_code == 200
    reread = client.get(f"/api/sales/{sale['id']}").json()
    assert reread["lines"][0]["unit_price"] == 18000
    assert reread["total_amount"] == 36000


# 2. Several products with exact subtotal / total
def test_create_sale_with_multiple_products_and_exact_totals(client, auth_context, db_session):
    rice = _product(client, name="Riz", sale_price=18000)
    oil = _product(client, name="Huile", sale_price=5000)
    sugar = _product(client, name="Sucre", sale_price=1000)
    customer = _customer(db_session, auth_context["business_id"], "Client Riz")

    r = client.post(
        "/api/sales",
        json={
            "lines": [
                {"product_id": rice["id"], "quantity": 2},
                {"product_id": oil["id"], "quantity": 3},
                {"product_id": sugar["id"], "quantity": 2},
            ],
            "customer_id": customer.id,
            "discount_total": 1000,
            "amount_paid": 50000,
            "payment_method": "cash",
        },
    )
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["subtotal"] == 2 * 18000 + 3 * 5000 + 2 * 1000
    assert sale["subtotal"] == 53000
    assert sale["discount_total"] == 1000
    assert sale["total_amount"] == 52000
    assert sale["amount_paid"] == 50000
    assert sale["amount_due"] == 2000
    assert len(sale["lines"]) == 3
    assert sum(l["line_total"] for l in sale["lines"]) == 53000


# 3. Decimal quantities rounded explicitly to whole FCFA
def test_decimal_quantity_line_total_rounded(client):
    product = _product(client, name="Tomates", sale_price=1000, unit="kg")
    r = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1.5}],
            "amount_paid": 1500,
            "payment_method": "cash",
        },
    )
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["lines"][0]["line_total"] == 1500
    assert sale["total_amount"] == 1500
    assert isinstance(sale["total_amount"], int)


# 4. Fully paid sale: cash in, no receivable
def test_full_cash_sale_confirmation_creates_treasury_entry_only(client, auth_context, db_session):
    product = _product(client, name="Savon", sale_price=10000)
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "amount_paid": 10000,
            "payment_method": "cash",
        },
    ).json()

    r = client.post(f"/api/sales/{sale['id']}/confirm")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "confirmed"
    assert body["amount_due"] == 0

    txs = _sale_transactions(db_session, sale["id"])
    assert len(txs) == 1
    assert txs[0].type.value == "cash_sale"
    assert txs[0].amount == 10000
    assert txs[0].status.value == "confirmed"
    assert txs[0].related_receivable_id is None

    account = _cash_account(db_session, auth_context["business_id"])
    assert account is not None
    assert account.current_balance == 10000
    assert _receivables(db_session, auth_context["business_id"]) == []


# 5. Partially paid sale: treasury + receivable for the remainder
def test_partial_payment_creates_correct_receivable(client, auth_context, db_session):
    product = _product(client, name="Carton", sale_price=10000)
    customer = _customer(db_session, auth_context["business_id"], "Mme Kossi")
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "customer_id": customer.id,
            "amount_paid": 4000,
            "payment_method": "cash",
        },
    ).json()
    assert sale["amount_due"] == 6000

    r = client.post(f"/api/sales/{sale['id']}/confirm")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "confirmed"

    txs = _sale_transactions(db_session, sale["id"])
    assert len(txs) == 2
    by_type = {t.type.value: t for t in txs}
    assert by_type["cash_sale"].amount == 4000
    assert by_type["credit_sale"].amount == 6000

    receivables = _receivables(db_session, auth_context["business_id"])
    assert len(receivables) == 1
    assert receivables[0].customer_id == customer.id
    assert receivables[0].original_amount == 6000
    assert receivables[0].outstanding_amount == 6000
    assert by_type["credit_sale"].related_receivable_id == receivables[0].id

    account = _cash_account(db_session, auth_context["business_id"])
    assert account is not None and account.current_balance == 4000


# 6. Full credit sale
def test_full_credit_sale(client, auth_context, db_session):
    product = _product(client, name="Table", sale_price=10000)
    customer = _customer(db_session, auth_context["business_id"], "M. Amegan")
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "customer_id": customer.id,
            "amount_paid": 0,
        },
    ).json()
    assert sale["amount_paid"] == 0
    assert sale["amount_due"] == 10000

    r = client.post(f"/api/sales/{sale['id']}/confirm")
    assert r.status_code == 200, r.text

    txs = _sale_transactions(db_session, sale["id"])
    assert len(txs) == 1
    assert txs[0].type.value == "credit_sale"
    assert txs[0].amount == 10000
    assert txs[0].account_id is None
    assert _cash_account(db_session, auth_context["business_id"]) is None
    receivables = _receivables(db_session, auth_context["business_id"])
    assert len(receivables) == 1 and receivables[0].outstanding_amount == 10000


# 7. Credit sale without customer is refused
def test_credit_sale_without_customer_rejected(client):
    product = _product(client, name="Chaise", sale_price=5000)
    r = client.post(
        "/api/sales",
        json={"lines": [{"product_id": product["id"], "quantity": 1}], "amount_paid": 2000, "payment_method": "cash"},
    )
    assert r.status_code == 400
    assert "customer" in r.json()["detail"].lower()


# 8. Cash sale without customer is allowed
def test_cash_sale_without_customer_allowed(client):
    product = _product(client, name="Pain", sale_price=200)
    r = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 3}],
            "amount_paid": 600,
            "payment_method": "cash",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["customer_id"] is None
    confirmed = client.post(f"/api/sales/{r.json()['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text


# 9. Product from another business is refused
def test_product_from_other_business_rejected(raw_client):
    a = register_user(raw_client, email="sales-a@example.com", password="Password123!")
    b = register_user(raw_client, email="sales-b@example.com", password="Password123!")
    product_b = _product(raw_client, name="Produit B", sale_price=1000, headers=b["headers"])

    r = raw_client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product_b["id"], "quantity": 1}],
            "amount_paid": 1000,
            "payment_method": "cash",
        },
        headers=a["headers"],
    )
    assert r.status_code == 400
    assert "product" in r.json()["detail"].lower()

    # Explicit business_id of another owner is never an authorization proof.
    r2 = raw_client.post(
        "/api/sales",
        params={"business_id": b["business_id"]},
        json={
            "lines": [{"product_id": product_b["id"], "quantity": 1}],
            "amount_paid": 1000,
            "payment_method": "cash",
        },
        headers=a["headers"],
    )
    assert r2.status_code == 404


# 10. Customer from another business is refused
def test_customer_from_other_business_rejected(raw_client, db_session):
    a = register_user(raw_client, email="sales-c@example.com", password="Password123!")
    b = register_user(raw_client, email="sales-d@example.com", password="Password123!")
    product_a = _product(raw_client, name="Produit A", sale_price=1000, headers=a["headers"])
    customer_b = _customer(db_session, b["business_id"], "Client B")

    r = raw_client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product_a["id"], "quantity": 1}],
            "customer_id": customer_b.id,
            "amount_paid": 500,
            "payment_method": "cash",
        },
        headers=a["headers"],
    )
    assert r.status_code == 400
    assert "customer" in r.json()["detail"].lower()


# 11. Inactive product refused
def test_inactive_product_rejected(client):
    product = _product(client, name="Ancien produit", sale_price=1000)
    assert client.delete(f"/api/products/{product['id']}").status_code == 200
    r = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "amount_paid": 1000,
            "payment_method": "cash",
        },
    )
    assert r.status_code == 400
    assert "inactive" in r.json()["detail"].lower()


# 12. Invalid quantity refused
def test_invalid_quantity_rejected(client):
    product = _product(client, name="Bidon", sale_price=5000)
    for quantity in [0, -1, "abc"]:
        r = client.post(
            "/api/sales",
            json={
                "lines": [{"product_id": product["id"], "quantity": quantity}],
                "amount_paid": 5000,
                "payment_method": "cash",
            },
        )
        assert r.status_code == 422, f"quantity={quantity} -> {r.status_code}"


# 13. Negative price refused
def test_negative_price_rejected(client):
    product = _product(client, name="Article", sale_price=1000)
    r = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1, "unit_price": -100}],
            "amount_paid": 0,
        },
    )
    assert r.status_code == 422

    # Negative discount / negative paid amount too
    r2 = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "discount_total": -5,
        },
    )
    assert r2.status_code == 422


# 14. Confirmation required before any financial effect
def test_confirmation_required_before_financial_effects(client, auth_context, db_session):
    product = _product(client, name="Machine", sale_price=7000)
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "amount_paid": 7000,
            "payment_method": "cash",
        },
    ).json()

    assert sale["status"] == "pending_confirmation"
    assert _sale_transactions(db_session, sale["id"]) == []
    assert _cash_account(db_session, auth_context["business_id"]) is None

    r = client.post(f"/api/sales/{sale['id']}/confirm")
    assert r.status_code == 200
    assert len(_sale_transactions(db_session, sale["id"])) == 1
    assert _cash_account(db_session, auth_context["business_id"]).current_balance == 7000


# 15. No double accounting on repeated confirmation
def test_no_double_counting_when_confirming_twice(client, auth_context, db_session):
    product = _product(client, name="Vélo", sale_price=45000)
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "amount_paid": 45000,
            "payment_method": "cash",
        },
    ).json()

    assert client.post(f"/api/sales/{sale['id']}/confirm").status_code == 200
    second = client.post(f"/api/sales/{sale['id']}/confirm")
    assert second.status_code == 409
    assert "déjà confirmée" in second.json()["detail"].lower()

    assert len(_sale_transactions(db_session, sale["id"])) == 1
    assert _cash_account(db_session, auth_context["business_id"]).current_balance == 45000
    assert client.get(f"/api/sales/{sale['id']}").json()["status"] == "confirmed"


# 16. Cancelling a pending sale has no financial effect
def test_cancel_pending_sale_without_financial_impact(client, auth_context, db_session):
    product = _product(client, name="Tapis", sale_price=8000)
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "amount_paid": 8000,
            "payment_method": "cash",
        },
    ).json()

    r = client.post(f"/api/sales/{sale['id']}/cancel")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled"
    assert _sale_transactions(db_session, sale["id"]) == []
    assert _cash_account(db_session, auth_context["business_id"]) is None

    # Confirming a cancelled sale must fail
    assert client.post(f"/api/sales/{sale['id']}/confirm").status_code == 400


# 17. Business isolation
def test_sales_isolated_between_businesses(raw_client, db_session):
    a = register_user(raw_client, email="sales-e@example.com", password="Password123!")
    b = register_user(raw_client, email="sales-f@example.com", password="Password123!")
    product_a = _product(raw_client, name="Produit A2", sale_price=3000, headers=a["headers"])
    sale_a = raw_client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product_a["id"], "quantity": 1}],
            "amount_paid": 3000,
            "payment_method": "cash",
        },
        headers=a["headers"],
    ).json()

    assert raw_client.get("/api/sales", headers=b["headers"]).json() == []
    assert raw_client.get(f"/api/sales/{sale_a['id']}", headers=b["headers"]).status_code == 404
    assert raw_client.patch(f"/api/sales/{sale_a['id']}", json={"notes": "hack"}, headers=b["headers"]).status_code == 404
    assert raw_client.post(f"/api/sales/{sale_a['id']}/confirm", headers=b["headers"]).status_code == 404
    assert raw_client.post(f"/api/sales/{sale_a['id']}/cancel", headers=b["headers"]).status_code == 404

    # No authentication at all
    assert raw_client.get("/api/sales", headers={"X-No-Auth": "1"}).status_code == 401

    # Owner still has access
    assert raw_client.get(f"/api/sales/{sale_a['id']}", headers=a["headers"]).status_code == 200


# 18. Pending sale can be edited, confirmed sale cannot
def test_patch_only_pending_sale(client, auth_context, db_session):
    product = _product(client, name="Lampe", sale_price=2000)
    customer = _customer(db_session, auth_context["business_id"], "Client Lampe")
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "customer_id": customer.id,
            "amount_paid": 2000,
            "payment_method": "cash",
        },
    ).json()

    upd = client.patch(f"/api/sales/{sale['id']}", json={"notes": "Livraison offerte", "amount_paid": 1500})
    assert upd.status_code == 200, upd.text
    body = upd.json()
    assert body["notes"] == "Livraison offerte"
    assert body["amount_paid"] == 1500
    # Totals are always recomputed by the business engine from the lines.
    assert body["total_amount"] == 2000
    assert body["amount_due"] == 500

    client.patch(f"/api/sales/{sale['id']}", json={"amount_paid": 2000})
    assert client.post(f"/api/sales/{sale['id']}/confirm").status_code == 200
    locked = client.patch(f"/api/sales/{sale['id']}", json={"notes": "après confirmation"})
    assert locked.status_code == 409
    assert "déjà confirmée" in locked.json()["detail"].lower()


# 19. Migration on a legacy DB preserves data and adds Task 7 structures
def test_migration_head_on_legacy_db_preserves_data(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    from pathlib import Path

    backend_dir = Path(__file__).resolve().parents[2]
    db_path = tmp_path / "legacy_task7.db"

    from app.tests.test_phase3_task2_auth_security import _create_legacy_db

    _create_legacy_db(db_path)

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    # Le binaire alembic du venv local n existe pas en CI : repli sur
    # l interpreteur courant, qui a les memes paquets installes.
    alembic_bin = backend_dir / ".venv" / "bin" / "alembic"
    base_cmd = [str(alembic_bin)] if alembic_bin.exists() else [sys.executable, "-m", "alembic"]
    cmd = base_cmd + ["-c", str(backend_dir / "alembic.ini"), "upgrade", "head"]
    proc = subprocess.run(cmd, cwd=str(backend_dir), env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, f"alembic failed\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT COUNT(*) FROM transactions")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT amount, status, type, sale_id FROM transactions WHERE id='t1'")
    assert cur.fetchone() == (5000, "confirmed", "cash_sale", None)

    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('sales','sale_lines')")
    tables = {r[0] for r in cur.fetchall()}
    assert tables == {"sales", "sale_lines"}

    cur.execute("PRAGMA table_info(transactions)")
    assert "sale_id" in {r[1] for r in cur.fetchall()}
    cur.execute("PRAGMA table_info(sale_lines)")
    cols = {r[1] for r in cur.fetchall()}
    for col in ["id", "business_id", "sale_id", "product_id", "description", "quantity", "unit", "unit_price", "line_total"]:
        assert col in cols
    conn.close()


# 20. Existing conversational pipeline still works and stays Sale-free
def test_conversational_pipeline_compatibility(client):
    number = "+22879990001"
    client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "Bonjour"})
    preview = client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "J'ai vendu 5000 cash"})
    assert preview.status_code == 200
    confirmed = client.post("/api/simulate/whatsapp", json={"from_number": number, "text": "1"})
    assert confirmed.status_code == 200

    txs = client.get("/api/transactions").json()
    assert len(txs) == 1
    assert txs[0]["amount"] == 5000
    assert txs[0]["sale_id"] is None
    # No sale document was invented by the simple pipeline.
    assert client.get("/api/sales").json() == []


# 21. Draft line replacement recomputes the commercial document
def test_patch_replaces_lines_and_recomputes_totals(client):
    product = _product(client, name="Café", sale_price=1200)
    sale = client.post(
        "/api/sales",
        json={
            "lines": [{"product_id": product["id"], "quantity": 1}],
            "amount_paid": 1200,
            "payment_method": "cash",
        },
    ).json()
    assert sale["total_amount"] == 1200

    upd = client.patch(
        f"/api/sales/{sale['id']}",
        json={
            "lines": [{"product_id": product["id"], "quantity": 3, "unit_price": 1000}],
            "amount_paid": 3000,
        },
    )
    assert upd.status_code == 200, upd.text
    body = upd.json()
    assert len(body["lines"]) == 1
    assert body["lines"][0]["quantity"] == "3.000"
    assert body["subtotal"] == 3000
    assert body["total_amount"] == 3000
    assert body["amount_due"] == 0
