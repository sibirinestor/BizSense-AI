"""Migration 0029/0030 : upgrade, downgrade et données existantes.

La révision 0001 crée le schéma courant sur une base neuve ; ce test simule donc
une base déjà en 0028 (donc sans ``verification_requests`` ni colonnes
``pending_*``) afin d'exercer réellement 0029 puis 0030.
"""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from sqlalchemy import create_engine, inspect, text

from app.services.schema_compat import expected_revision

BACKEND_DIR = Path(__file__).resolve().parents[2]
REVISION_0028 = "0028_ai_usage_costs"


def _alembic(db_url: str, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    env["APP_ENV"] = "development"
    env["WHATSAPP_PROVIDER"] = "simulated"
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def _bootstrap_0028(path: Path) -> None:
    """Base minimale déjà migrée jusqu'à 0028, sans le schéma OTP."""
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE alembic_version "
            "(version_num VARCHAR(128) NOT NULL PRIMARY KEY)"
        )
        conn.execute(
            "INSERT INTO alembic_version (version_num) VALUES (?)",
            (REVISION_0028,),
        )
        conn.execute(
            "CREATE TABLE users ("
            "id VARCHAR(36) PRIMARY KEY, "
            "email VARCHAR(255), "
            "phone_number VARCHAR(32), "
            "phone_e164 VARCHAR(32))"
        )
        conn.execute(
            "INSERT INTO users (id, email, phone_number, phone_e164) "
            "VALUES ('user-existing', 'old@example.com', '+22890000000', '+22890000000')"
        )


def _seed_verification_row(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO verification_requests ("
            "id, user_id, channel, purpose, destination_hash, destination_masked, "
            "ip_hash, otp_hash, status, attempts, max_attempts, expires_at, "
            "last_sent_at, resend_available_at, verified_at, cancelled_at, "
            "created_at, updated_at) "
            "VALUES (?, 'user-existing', 'email', 'verify_channel', ?, ?, ?, ?, "
            "'pending', 0, 5, '2026-12-01 10:05:00.000000', "
            "'2026-12-01 10:00:00.000000', '2026-12-01 10:01:00.000000', "
            "NULL, NULL, '2026-12-01 10:00:00.000000', '2026-12-01 10:00:00.000000')",
            ("verification-existing", "a" * 64, "o***@example.com", "b" * 64, "c" * 64),
        )


def _columns(path: Path, table: str) -> set[str]:
    engine = create_engine(f"sqlite:///{path}", future=True)
    try:
        return {column["name"] for column in inspect(engine).get_columns(table)}
    finally:
        engine.dispose()


def _tables(path: Path) -> set[str]:
    engine = create_engine(f"sqlite:///{path}", future=True)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def _revision(path: Path) -> str | None:
    with sqlite3.connect(path) as conn:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        return row[0] if row else None


def test_0029_0030_roundtrip_preserves_existing_user_data(tmp_path):
    db_path = tmp_path / "otp-migration.db"
    db_url = f"sqlite:///{db_path}"
    _bootstrap_0028(db_path)
    assert _tables(db_path) == {"alembic_version", "users"}

    up = _alembic(db_url, "upgrade", "0029_verification_requests")
    assert up.returncode == 0, up.stderr
    assert _revision(db_path) == "0029_verification_requests"
    assert "verification_requests" in _tables(db_path)
    assert "pending_email" not in _columns(db_path, "users")
    _seed_verification_row(db_path)

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert _revision(db_path) == expected_revision()
    assert {"pending_email", "pending_phone"} <= _columns(db_path, "users")

    engine = create_engine(db_url, future=True)
    try:
        inspector = inspect(engine)
        checks = {
            check["name"]
            for check in inspector.get_check_constraints("verification_requests")
        }
        indexes = {
            index["name"]
            for index in inspector.get_indexes("verification_requests")
        }
        assert "ck_verification_requests_purpose" in checks
        assert "ck_verification_requests_purpose_channel" in checks
        assert "ck_verification_requests_max_attempts_cap" in checks
        assert "ck_verification_requests_expiry_order" in checks
        assert "ck_verification_requests_sent_order" in checks
        assert "ck_verification_requests_resend_order" in checks
        assert "uq_verification_requests_active_pending" in indexes
        with engine.connect() as conn:
            assert conn.execute(
                text(
                    "SELECT status FROM verification_requests "
                    "WHERE id = 'verification-existing'"
                )
            ).scalar_one() == "pending"
            assert conn.execute(
                text("SELECT email FROM users WHERE id = 'user-existing'")
            ).scalar_one() == "old@example.com"
    finally:
        engine.dispose()

    # Downgrade 0030 → 0029 : les colonnes et contraintes ajoutées disparaissent,
    # mais la table 0029 et les données OTP existantes restent intactes.
    down = _alembic(db_url, "downgrade", "0029_verification_requests")
    assert down.returncode == 0, down.stderr
    assert _revision(db_path) == "0029_verification_requests"
    assert not ({"pending_email", "pending_phone"} & _columns(db_path, "users"))
    assert "verification_requests" in _tables(db_path)
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT status FROM verification_requests WHERE id = 'verification-existing'"
        ).fetchone() == ("pending",)
        assert conn.execute(
            "SELECT email FROM users WHERE id = 'user-existing'"
        ).fetchone() == ("old@example.com",)

    # Downgrade 0029 : suppression propre de la table OTP, sans toucher users.
    down = _alembic(db_url, "downgrade", REVISION_0028)
    assert down.returncode == 0, down.stderr
    assert _revision(db_path) == REVISION_0028
    assert "verification_requests" not in _tables(db_path)
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT email FROM users WHERE id = 'user-existing'"
        ).fetchone() == ("old@example.com",)

    # Ré-upgrade : la chaîne reste jouable après un downgrade complet.
    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert _revision(db_path) == expected_revision()
    assert "verification_requests" in _tables(db_path)
    assert {"pending_email", "pending_phone"} <= _columns(db_path, "users")
