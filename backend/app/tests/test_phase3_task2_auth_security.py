import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.tests.conftest import register_user


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_access_without_auth_rejected(raw_client):
    endpoints = [
        ("get", "/api/transactions"),
        ("get", "/api/conversations"),
        ("get", "/api/pending-confirmations"),
        ("get", "/api/auth/me"),
    ]
    for method, url in endpoints:
        resp = getattr(raw_client, method)(url)
        assert resp.status_code == 401, (url, resp.status_code, resp.text)

    resp = raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22890000001", "text": "Bonjour"})
    assert resp.status_code == 401


def test_authenticated_user_can_access_own_business(raw_client):
    ctx = register_user(raw_client, email="a@example.com", password="Password123!", display_name="A", business_name="Biz A")
    headers = ctx["headers"]

    # Simulate creates data in user's own business
    sim = raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22891000001", "text": "Bonjour"},
        headers=headers,
    )
    assert sim.status_code == 200, sim.text
    conv_id = sim.json()["conversation"]["id"]

    r = raw_client.get("/api/conversations", headers=headers)
    assert r.status_code == 200
    assert any(c["id"] == conv_id for c in r.json())

    r = raw_client.get(f"/api/conversations/{conv_id}", headers=headers)
    assert r.status_code == 200

    r = raw_client.get("/api/transactions", headers=headers)
    assert r.status_code == 200

    r = raw_client.get("/api/pending-confirmations", headers=headers)
    assert r.status_code == 200


def _create_pending_for_user(raw_client, headers, from_number: str) -> dict:
    r1 = raw_client.post("/api/simulate/whatsapp", json={"from_number": from_number, "text": "Bonjour"}, headers=headers)
    assert r1.status_code == 200
    r2 = raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": from_number, "text": "Vente 1000 cash"},
        headers=headers,
    )
    assert r2.status_code == 200
    return r2.json()


def test_user_a_cannot_access_user_b_transactions(raw_client):
    a = register_user(raw_client, email="a2@example.com", password="Password123!", display_name="A2")
    b = register_user(raw_client, email="b2@example.com", password="Password123!", display_name="B2")

    sim_a = raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22892000001", "text": "Bonjour"}, headers=a["headers"])
    assert sim_a.status_code == 200
    raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22892000001", "text": "Vente 5000 cash"},
        headers=a["headers"],
    )
    raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22892000001", "text": "1"},
        headers=a["headers"],
    )
    txs_a = raw_client.get("/api/transactions", headers=a["headers"]).json()
    assert len(txs_a) >= 1
    tx_id = txs_a[0]["id"]

    # B cannot see A's transactions
    txs_b = raw_client.get("/api/transactions", headers=b["headers"]).json()
    assert all(t["id"] != tx_id for t in txs_b)
    r = raw_client.get(f"/api/transactions/{tx_id}", headers=b["headers"])
    assert r.status_code == 404

    # B cannot filter by A's business_id
    r = raw_client.get(f"/api/transactions?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404


def test_user_a_cannot_access_user_b_conversations(raw_client):
    a = register_user(raw_client, email="a3@example.com", password="Password123!", display_name="A3")
    b = register_user(raw_client, email="b3@example.com", password="Password123!", display_name="B3")

    sim_a = raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22893000001", "text": "Bonjour"}, headers=a["headers"])
    conv_id = sim_a.json()["conversation"]["id"]

    convs_b = raw_client.get("/api/conversations", headers=b["headers"]).json()
    assert all(c["id"] != conv_id for c in convs_b)
    r = raw_client.get(f"/api/conversations/{conv_id}", headers=b["headers"])
    assert r.status_code == 404
    r = raw_client.get(f"/api/conversations?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404


def test_user_a_cannot_access_user_b_pending_confirmations(raw_client):
    a = register_user(raw_client, email="a4@example.com", password="Password123!", display_name="A4")
    b = register_user(raw_client, email="b4@example.com", password="Password123!", display_name="B4")

    _create_pending_for_user(raw_client, a["headers"], "+22894000001")
    pendings_a = raw_client.get("/api/pending-confirmations", headers=a["headers"]).json()
    assert len(pendings_a) >= 1
    pending_id = pendings_a[0]["id"]

    pendings_b = raw_client.get("/api/pending-confirmations", headers=b["headers"]).json()
    assert all(p["id"] != pending_id for p in pendings_b)
    r = raw_client.get(f"/api/pending-confirmations/{pending_id}", headers=b["headers"])
    assert r.status_code == 404
    r = raw_client.get(f"/api/pending-confirmations?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404


def test_user_a_cannot_confirm_user_b_pending(raw_client):
    """Confirmation happens through simulate flow; B must not be able to confirm A's pending by reusing A's wa_id."""
    a = register_user(raw_client, email="a5@example.com", password="Password123!", display_name="A5")
    b = register_user(raw_client, email="b5@example.com", password="Password123!", display_name="B5")

    _create_pending_for_user(raw_client, a["headers"], "+22895000001")
    pendings_a = raw_client.get("/api/pending-confirmations", headers=a["headers"]).json()
    assert pendings_a[0]["status"] == "pending"

    # B tries to send "1" on the same wa_id - should be rejected (wa_id belongs to A's business)
    r = raw_client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22895000001", "text": "1"},
        headers=b["headers"],
    )
    assert r.status_code == 404

    # A's pending still pending
    pendings_a_after = raw_client.get("/api/pending-confirmations", headers=a["headers"]).json()
    assert pendings_a_after[0]["status"] == "pending"


def test_user_a_cannot_access_user_b_receivables_indirectly(raw_client):
    """No dedicated receivables endpoint exists; verify no transaction/confirmation leakage and business filter rejected."""
    a = register_user(raw_client, email="a6@example.com", password="Password123!", display_name="A6")
    b = register_user(raw_client, email="b6@example.com", password="Password123!", display_name="B6")

    # Create credit sale for A
    raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22896000001", "text": "Bonjour"}, headers=a["headers"])
    raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22896000001", "text": "Kossi me doit 5000"}, headers=a["headers"])
    raw_client.post("/api/simulate/whatsapp", json={"from_number": "+22896000001", "text": "1"}, headers=a["headers"])
    txs_a = raw_client.get("/api/transactions", headers=a["headers"]).json()
    assert any(t["type"] == "credit_sale" for t in txs_a)
    # B sees nothing
    txs_b = raw_client.get("/api/transactions", headers=b["headers"]).json()
    assert txs_b == []
    r = raw_client.get(f"/api/transactions?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404


def test_user_a_cannot_modify_user_b_accounts(raw_client):
    """No account modification endpoint exists; ensure B cannot access A's business-scoped resources."""
    a = register_user(raw_client, email="a7@example.com", password="Password123!", display_name="A7")
    b = register_user(raw_client, email="b7@example.com", password="Password123!", display_name="B7")
    # B cannot query A's business
    r = raw_client.get(f"/api/transactions?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404
    r = raw_client.get(f"/api/conversations?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404
    r = raw_client.get(f"/api/pending-confirmations?business_id={a['business_id']}", headers=b["headers"])
    assert r.status_code == 404


def test_incorrect_business_id_filter_rejected(raw_client):
    a = register_user(raw_client, email="a8@example.com", password="Password123!", display_name="A8")
    b = register_user(raw_client, email="b8@example.com", password="Password123!", display_name="B8")
    # A tries to pass B's business_id - must be rejected (not just filtered silently)
    for path in ["/api/transactions", "/api/conversations", "/api/pending-confirmations"]:
        r = raw_client.get(f"{path}?business_id={b['business_id']}", headers=a["headers"])
        assert r.status_code == 404, (path, r.status_code, r.text)


def test_auth_register_login_me_and_verification(raw_client):
    reg = raw_client.post(
        "/api/auth/register",
        json={
            "email": "new@example.com",
            "password": "Password123!",
            "display_name": "New",
            "business_name": "Biz",
            "accept_terms": True,
        },
    )
    assert reg.status_code == 200
    data = reg.json()
    assert data["user"]["email"] == "new@example.com"
    assert data["user"]["is_verified"] is False
    assert data["verification_token"]

    login = raw_client.post("/api/auth/login", json={"email": "new@example.com", "password": "Password123!"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = raw_client.get("/api/auth/me", headers=_auth_header(token))
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "new@example.com"
    assert data["business_id"] in me.json()["business_ids"]

    verify = raw_client.post("/api/auth/verify", json={"token": data["verification_token"]})
    assert verify.status_code == 200
    assert verify.json()["user"]["is_verified"] is True

    bad_login = raw_client.post("/api/auth/login", json={"email": "new@example.com", "password": "wrong"})
    assert bad_login.status_code == 401


def _create_legacy_db(db_path: Path) -> None:
    """Create a minimal pre-Task1/Task2 SQLite DB with data."""
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE users (
        id VARCHAR(36) PRIMARY KEY,
        phone_number VARCHAR(32) NOT NULL UNIQUE,
        display_name VARCHAR(120),
        is_active BOOLEAN NOT NULL DEFAULT 1,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    );
    CREATE TABLE businesses (
        id VARCHAR(36) PRIMARY KEY,
        owner_user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name VARCHAR(160) NOT NULL,
        city VARCHAR(120),
        timezone VARCHAR(64) NOT NULL,
        currency VARCHAR(8) NOT NULL,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    );
    CREATE TABLE whatsapp_identities (
        id VARCHAR(36) PRIMARY KEY,
        user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        wa_id VARCHAR(32) NOT NULL,
        phone_number_id VARCHAR(64),
        display_phone_number VARCHAR(32),
        is_primary BOOLEAN NOT NULL DEFAULT 1,
        created_at DATETIME NOT NULL,
        CONSTRAINT uq_whatsapp_identity_wa_phone UNIQUE (wa_id, phone_number_id)
    );
    CREATE TABLE financial_accounts (
        id VARCHAR(36) PRIMARY KEY,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        name VARCHAR(120) NOT NULL,
        account_type VARCHAR(32) NOT NULL,
        provider VARCHAR(64),
        currency VARCHAR(8) NOT NULL,
        opening_balance INTEGER NOT NULL DEFAULT 0,
        current_balance INTEGER NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    );
    CREATE TABLE customers (
        id VARCHAR(36) PRIMARY KEY,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        name VARCHAR(160) NOT NULL,
        normalized_name VARCHAR(160) NOT NULL,
        phone_number VARCHAR(32),
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    );
    CREATE TABLE customer_receivables (
        id VARCHAR(36) PRIMARY KEY,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        customer_id VARCHAR(36) NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
        original_amount INTEGER NOT NULL,
        outstanding_amount INTEGER NOT NULL,
        currency VARCHAR(8) NOT NULL,
        due_date DATETIME,
        status VARCHAR(32) NOT NULL,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    );
    CREATE TABLE conversations (
        id VARCHAR(36) PRIMARY KEY,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        channel VARCHAR(32) NOT NULL,
        channel_user_id VARCHAR(64) NOT NULL,
        state VARCHAR(64) NOT NULL,
        state_expires_at DATETIME,
        last_message_at DATETIME,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL,
        CONSTRAINT uq_conversation_channel_user UNIQUE (business_id, channel, channel_user_id)
    );
    CREATE TABLE messages (
        id VARCHAR(36) PRIMARY KEY,
        conversation_id VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        direction VARCHAR(16) NOT NULL,
        message_type VARCHAR(16) NOT NULL,
        status VARCHAR(16) NOT NULL,
        external_message_id VARCHAR(128),
        body_text TEXT,
        media_id VARCHAR(128),
        media_mime_type VARCHAR(128),
        transcription_text TEXT,
        raw_payload TEXT,
        error_message TEXT,
        created_at DATETIME NOT NULL,
        CONSTRAINT uq_message_external_id UNIQUE (conversation_id, external_message_id)
    );
    CREATE TABLE transactions (
        id VARCHAR(36) PRIMARY KEY,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        account_id VARCHAR(36) REFERENCES financial_accounts(id),
        customer_id VARCHAR(36) REFERENCES customers(id),
        related_receivable_id VARCHAR(36) REFERENCES customer_receivables(id),
        type VARCHAR(64) NOT NULL,
        status VARCHAR(32) NOT NULL,
        amount INTEGER NOT NULL,
        currency VARCHAR(8) NOT NULL,
        payment_method VARCHAR(32) NOT NULL,
        category VARCHAR(120),
        description TEXT,
        occurred_at DATETIME NOT NULL,
        source_message_id VARCHAR(36) REFERENCES messages(id),
        idempotency_key VARCHAR(255),
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL,
        CONSTRAINT uq_transaction_business_idempotency UNIQUE (business_id, idempotency_key)
    );
    CREATE TABLE pending_confirmations (
        id VARCHAR(36) PRIMARY KEY,
        business_id VARCHAR(36) NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
        conversation_id VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        kind VARCHAR(64) NOT NULL,
        status VARCHAR(32) NOT NULL,
        payload TEXT NOT NULL,
        confirmation_prompt TEXT,
        expires_at DATETIME,
        resolved_at DATETIME,
        created_at DATETIME NOT NULL
    );
    CREATE TABLE webhook_events (
        id VARCHAR(36) PRIMARY KEY,
        provider VARCHAR(32) NOT NULL,
        idempotency_key VARCHAR(255) NOT NULL,
        event_type VARCHAR(64),
        payload TEXT,
        status VARCHAR(32) NOT NULL,
        error_message TEXT,
        received_at DATETIME NOT NULL,
        processed_at DATETIME,
        CONSTRAINT uq_webhook_provider_key UNIQUE (provider, idempotency_key)
    );
    """)
    now = "2026-11-20T10:00:00+00:00"
    cur.execute("INSERT INTO users VALUES (?,?,?,?,?,?)", ("u1", "+22890000000", "Legacy", 1, now, now))
    cur.execute("INSERT INTO businesses VALUES (?,?,?,?,?,?,?,?)", ("b1", "u1", "Legacy Biz", "Lome", "Africa/Lome", "XOF", now, now))
    cur.execute("INSERT INTO whatsapp_identities VALUES (?,?,?,?,?,?,?,?)", ("w1", "u1", "b1", "+22890000000", None, "+22890000000", 1, now))
    cur.execute("INSERT INTO financial_accounts VALUES (?,?,?,?,?,?,?,?,?,?)", ("a1", "b1", "Caisse cash", "cash", None, "XOF", 0, 5000, now, now))
    cur.execute("INSERT INTO customers VALUES (?,?,?,?,?,?,?)", ("c1", "b1", "Kossi", "kossi", None, now, now))
    cur.execute("INSERT INTO customer_receivables VALUES (?,?,?,?,?,?,?,?,?,?)", ("r1", "b1", "c1", 10000, 4000, "XOF", None, "partially_paid", now, now))
    cur.execute("INSERT INTO conversations VALUES (?,?,?,?,?,?,?,?,?)", ("conv1", "b1", "whatsapp_simulated", "+22890000000", "idle", None, now, now, now))
    cur.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("m1", "conv1", "b1", "inbound", "text", "processed", "ext1", "vente 5000", None, None, None, "{}", None, now))
    cur.execute(
        "INSERT INTO transactions (id,business_id,account_id,customer_id,related_receivable_id,type,status,amount,currency,payment_method,category,description,occurred_at,source_message_id,idempotency_key,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("t1", "b1", "a1", "c1", "r1", "cash_sale", "confirmed", 5000, "XOF", "cash", "vente", "vente test", now, "m1", "k1", now, now),
    )
    cur.execute("INSERT INTO pending_confirmations VALUES (?,?,?,?,?,?,?,?,?,?)", ("p1", "b1", "conv1", "transaction_preview", "pending", "{}", "confirm?", None, None, now))
    conn.commit()
    conn.close()


def test_migration_on_existing_db_preserves_data(tmp_path):
    backend_dir = Path(__file__).resolve().parents[2]
    db_path = tmp_path / "legacy.db"
    _create_legacy_db(db_path)

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    # Run alembic upgrade head on the legacy DB copy
    # Le binaire alembic du venv local n existe pas en CI : repli sur
    # l interpreteur courant, qui a les memes paquets installes.
    alembic_bin = backend_dir / ".venv" / "bin" / "alembic"
    base_cmd = [str(alembic_bin)] if alembic_bin.exists() else [sys.executable, "-m", "alembic"]
    cmd = base_cmd + ["-c", str(backend_dir / "alembic.ini"), "upgrade", "head"]
    proc = subprocess.run(cmd, cwd=str(backend_dir), env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, f"alembic failed\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys=ON")
    cur = conn.cursor()

    # Data preserved
    cur.execute("SELECT COUNT(*) FROM users")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT COUNT(*) FROM businesses")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT COUNT(*) FROM transactions")
    assert cur.fetchone()[0] == 1
    cur.execute("SELECT amount, status, type FROM transactions WHERE id='t1'")
    row = cur.fetchone()
    assert row == (5000, "confirmed", "cash_sale")

    # Task 1: counter_account_id present
    cur.execute("PRAGMA table_info(transactions)")
    cols = [r[1] for r in cur.fetchall()]
    assert "counter_account_id" in cols

    # Task 2: auth columns present on users
    cur.execute("PRAGMA table_info(users)")
    user_cols = [r[1] for r in cur.fetchall()]
    for col in ["email", "hashed_password", "is_verified", "verified_at"]:
        assert col in user_cols, col

    # SQL constraints still applied (fresh DB via migration has them; legacy retrofit depends on dialect)
    # Check idempotency key uniqueness is preserved
    try:
        cur.execute("INSERT INTO transactions (id,business_id,type,status,amount,currency,payment_method,occurred_at,created_at,updated_at,idempotency_key) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    ("t2", "b1", "cash_sale", "confirmed", 100, "XOF", "cash", "2026-11-20T10:00:00+00:00", "2026-11-20T10:00:00+00:00", "2026-11-20T10:00:00+00:00", "k1"))
        conn.commit()
        unique_ok = False
    except Exception:
        unique_ok = True
    assert unique_ok

    conn.close()
