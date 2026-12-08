import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from app.tests.conftest import register_user


def test_create_and_list_category(client):
    r = client.post("/api/categories", json={"name": "Boissons"})
    assert r.status_code == 201
    cat = r.json()
    assert cat["name"] == "Boissons"
    assert cat["is_active"] is True
    assert cat["business_id"]

    lst = client.get("/api/categories")
    assert lst.status_code == 200
    names = [c["name"] for c in lst.json()]
    assert "Boissons" in names


def test_update_and_deactivate_category(client):
    r = client.post("/api/categories", json={"name": "Epicerie"})
    cat_id = r.json()["id"]

    upd = client.patch(f"/api/categories/{cat_id}", json={"name": "Épicerie fine"})
    assert upd.status_code == 200
    assert upd.json()["name"] == "Épicerie fine"

    deact = client.delete(f"/api/categories/{cat_id}")
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # still readable in list (inactive included by list endpoint? we list all by default)
    lst = client.get("/api/categories").json()
    found = [c for c in lst if c["id"] == cat_id][0]
    assert found["is_active"] is False


def test_create_and_update_product(client):
    cat = client.post("/api/categories", json={"name": "Laitiers"}).json()
    r = client.post(
        "/api/products",
        json={
            "name": "Lait Nido",
            "category_id": cat["id"],
            "unit": "boîte",
            "purchase_price": 2500,
            "sale_price": 3000,
        },
    )
    assert r.status_code == 201
    prod = r.json()
    assert prod["name"] == "Lait Nido"
    assert prod["category_id"] == cat["id"]
    assert prod["unit"] == "boîte"
    assert prod["purchase_price"] == 2500
    assert prod["sale_price"] == 3000
    assert prod["normalized_name"] == "lait nido"
    assert prod["is_active"] is True

    get_r = client.get(f"/api/products/{prod['id']}")
    assert get_r.status_code == 200
    assert get_r.json()["id"] == prod["id"]

    upd = client.patch(
        f"/api/products/{prod['id']}",
        json={"name": "Lait Nido 400g", "sale_price": 3200, "purchase_price": None},
    )
    assert upd.status_code == 200
    body = upd.json()
    assert body["name"] == "Lait Nido 400g"
    assert body["sale_price"] == 3200
    assert body["purchase_price"] is None


def test_negative_price_rejected(client):
    r = client.post(
        "/api/products",
        json={"name": "Savon", "unit": "pièce", "sale_price": -100},
    )
    assert r.status_code == 422

    r2 = client.post(
        "/api/products",
        json={"name": "Savon", "unit": "pièce", "purchase_price": -1},
    )
    assert r2.status_code == 422

    # update negative
    ok = client.post("/api/products", json={"name": "Savon OK", "unit": "pièce", "sale_price": 100}).json()
    upd = client.patch(f"/api/products/{ok['id']}", json={"sale_price": -5})
    assert upd.status_code == 422


def test_category_from_other_business_rejected(raw_client):
    a = register_user(raw_client, email="cat-a@example.com", password="Password123!")
    b = register_user(raw_client, email="cat-b@example.com", password="Password123!")

    cat_a = raw_client.post("/api/categories", json={"name": "Cat A"}, headers=a["headers"])
    assert cat_a.status_code == 201
    cat_a_id = cat_a.json()["id"]

    # B tries to create product using A's category
    r = raw_client.post(
        "/api/products",
        json={"name": "Produit B", "unit": "pièce", "category_id": cat_a_id},
        headers=b["headers"],
    )
    assert r.status_code == 404

    # B creates own product then tries to move it to A's category
    prod_b = raw_client.post("/api/products", json={"name": "Produit B2", "unit": "pièce"}, headers=b["headers"]).json()
    upd = raw_client.patch(f"/api/products/{prod_b['id']}", json={"category_id": cat_a_id}, headers=b["headers"])
    assert upd.status_code == 404


def test_unauthorized_access_rejected(raw_client):
    a = register_user(raw_client, email="unauth-a@example.com", password="Password123!")
    cat = raw_client.post("/api/categories", json={"name": "Privée"}, headers=a["headers"]).json()
    prod = raw_client.post("/api/products", json={"name": "Secret", "unit": "pièce"}, headers=a["headers"]).json()

    # no auth
    assert raw_client.get("/api/categories").status_code == 401
    assert raw_client.post("/api/categories", json={"name": "X"}).status_code == 401
    assert raw_client.get("/api/products").status_code == 401
    assert raw_client.post("/api/products", json={"name": "X", "unit": "u"}).status_code == 401
    assert raw_client.get(f"/api/products/{prod['id']}").status_code == 401
    assert raw_client.patch(f"/api/categories/{cat['id']}", json={"name": "Y"}).status_code == 401
    assert raw_client.delete(f"/api/products/{prod['id']}").status_code == 401


def test_isolation_between_two_businesses(raw_client):
    a = register_user(raw_client, email="iso-a@example.com", password="Password123!")
    b = register_user(raw_client, email="iso-b@example.com", password="Password123!")

    cat_a = raw_client.post("/api/categories", json={"name": "A-cat"}, headers=a["headers"]).json()
    prod_a = raw_client.post("/api/products", json={"name": "A-prod", "unit": "pièce", "category_id": cat_a["id"]}, headers=a["headers"]).json()

    # B cannot see A's resources by list
    cats_b = raw_client.get("/api/categories", headers=b["headers"]).json()
    prods_b = raw_client.get("/api/products", headers=b["headers"]).json()
    assert all(c["business_id"] != cat_a["business_id"] for c in cats_b)
    assert all(p["business_id"] != prod_a["business_id"] for p in prods_b)

    # B cannot read/modify/delete A's resources
    assert raw_client.get(f"/api/products/{prod_a['id']}", headers=b["headers"]).status_code == 404
    assert raw_client.patch(f"/api/products/{prod_a['id']}", json={"name": "hack"}, headers=b["headers"]).status_code == 404
    assert raw_client.delete(f"/api/products/{prod_a['id']}", headers=b["headers"]).status_code == 404
    assert raw_client.patch(f"/api/categories/{cat_a['id']}", json={"name": "hack"}, headers=b["headers"]).status_code == 404
    assert raw_client.delete(f"/api/categories/{cat_a['id']}", headers=b["headers"]).status_code == 404

    # A still sees its own
    assert raw_client.get(f"/api/products/{prod_a['id']}", headers=a["headers"]).status_code == 200


def test_deactivate_product(client):
    p = client.post("/api/products", json={"name": "Temp", "unit": "pièce", "sale_price": 100}).json()
    r = client.delete(f"/api/products/{p['id']}")
    assert r.status_code == 200
    assert r.json()["is_active"] is False

    # default list excludes inactive
    lst = client.get("/api/products").json()
    assert all(x["id"] != p["id"] for x in lst)
    lst_all = client.get("/api/products?include_inactive=true").json()
    assert any(x["id"] == p["id"] for x in lst_all)


def test_migration_head_on_existing_db_preserves_data(tmp_path):
    """Task 6 migration runs on an existing DB and preserves existing rows; new tables exist."""
    backend_dir = Path(__file__).resolve().parents[2]
    db_path = tmp_path / "legacy_task6.db"

    # Reuse legacy DB builder from Task 2 tests to ensure prior data remains.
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
    cur.execute("SELECT COUNT(*) FROM businesses")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT COUNT(*) FROM transactions")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT amount, status, type FROM transactions WHERE id='t1'")
    assert cur.fetchone() == (5000, "confirmed", "cash_sale")

    # New tables exist
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('categories','products')")
    tables = {r[0] for r in cur.fetchall()}
    assert "categories" in tables
    assert "products" in tables

    cur.execute("PRAGMA table_info(products)")
    cols = {r[1] for r in cur.fetchall()}
    for col in ["id", "business_id", "category_id", "name", "normalized_name", "unit", "purchase_price", "sale_price", "image_url", "is_active", "created_at", "updated_at"]:
        assert col in cols

    conn.close()


def test_product_image_url_roundtrip_and_clear(client):
    r = client.post(
        "/api/products",
        json={
            "name": "Riz local 25 kg",
            "unit": "sac",
            "image_url": "https://example.com/riz.jpg",
        },
    )
    assert r.status_code == 201, r.text
    prod = r.json()
    assert prod["image_url"] == "https://example.com/riz.jpg"

    upd = client.patch(f"/api/products/{prod['id']}", json={"image_url": "/media/riz.jpg"})
    assert upd.status_code == 200, upd.text
    assert upd.json()["image_url"] == "/media/riz.jpg"

    cleared = client.patch(f"/api/products/{prod['id']}", json={"image_url": "   "})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["image_url"] is None


def test_product_image_url_rejects_unsafe_values(client):
    for bad in ("javascript:alert(1)", "data:image/png;base64,AAAA", "//evil.example.com/x.jpg"):
        r = client.post(
            "/api/products",
            json={"name": "Produit test", "unit": "pièce", "image_url": bad},
        )
        assert r.status_code == 422, bad
