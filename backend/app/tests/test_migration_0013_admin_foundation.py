"""Migration 0013 sur SQLite et PostgreSQL.

Vérifie que l'ajout de la contrainte d'unicité des overrides de permissions
fonctionne hors du chemin « base neuve » (où la migration 0001 crée déjà toutes
les tables), sans perte de données ni de contraintes.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parents[2]
TABLE = "role_permission_overrides"
UNIQUE = "uq_role_permission_override"


def _alembic(db_url: str, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def _insert_row(engine, table: str, values: dict) -> None:
    """Insère une ligne avec toutes les valeurs connues de la table cible."""
    columns = inspect(engine).get_columns(table)
    existing = {column["name"] for column in columns}
    missing = [
        column["name"]
        for column in columns
        if not column["nullable"]
        and column.get("default") is None
        and column["name"] not in values
    ]
    assert not missing, f"{table}: valeurs obligatoires manquantes {missing}"
    selected = [name for name in values if name in existing]
    with engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO {table} ({', '.join(selected)}) "
                f"VALUES ({', '.join(':' + c for c in selected)})"
            ),
            {name: values[name] for name in selected},
        )


def _insert_legacy_user_and_business(engine) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    user_id = str(uuid4())
    business_id = str(uuid4())
    user_values = {
        "id": user_id,
        "email": f"legacy-{user_id[:8]}@example.com",
        "role": "merchant_owner",
        "is_active": True,
        "is_verified": False,
        "created_at": now,
        "updated_at": now,
        "admin_token_version": 0,
    }
    business_values = {
        "id": business_id,
        "owner_user_id": user_id,
        "name": "Boutique historique",
        "timezone": "Africa/Lome",
        "currency": "XOF",
        "created_at": now,
        "updated_at": now,
    }
    _insert_row(engine, "users", user_values)
    _insert_row(engine, "businesses", business_values)
    return user_id, business_id


def _assert_constraints(engine) -> None:
    inspector = inspect(engine)
    uniques = {u["name"] for u in inspector.get_unique_constraints(TABLE)}
    assert UNIQUE in uniques
    columns = {
        u["name"]: u["column_names"] for u in inspector.get_unique_constraints(TABLE)
    }
    assert columns[UNIQUE] == ["role", "permission"]
    indexes = {i["name"] for i in inspector.get_indexes(TABLE)}
    assert {"ix_role_permission_overrides_role", "ix_role_permission_overrides_permission"} <= indexes
    foreign_keys = inspector.get_foreign_keys(TABLE)
    target = [
        fk for fk in foreign_keys if fk["referred_table"] == "users"
    ]
    assert len(target) == 1
    assert target[0]["constrained_columns"] == ["updated_by_user_id"]
    assert target[0]["options"].get("ondelete") == "SET NULL"


def _insert_override(engine, *, role: str, permission: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO {TABLE} (id, role, permission, enabled, updated_at) "
                "VALUES (:id, :role, :permission, true, :now)"
            ),
            {
                "id": str(uuid4()),
                "role": role,
                "permission": permission,
                "now": datetime.now(timezone.utc),
            },
        )


def test_sqlite_fresh_upgrade_has_unique_constraint_and_foreign_key(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'fresh.db'}"
    result = _alembic(db_url, "upgrade", "head")
    assert result.returncode == 0, result.stderr

    engine = create_engine(db_url, future=True)
    try:
        _assert_constraints(engine)
        _insert_override(engine, role="merchant_owner", permission="sales.create")
        with pytest.raises(IntegrityError):
            _insert_override(engine, role="merchant_owner", permission="sales.create")
    finally:
        engine.dispose()


def test_sqlite_batch_upgrade_preserves_existing_override_rows(tmp_path):
    db_path = tmp_path / "batch.db"
    db_url = f"sqlite:///{db_path}"
    result = _alembic(db_url, "upgrade", "0012_phase2_phone_verification")
    assert result.returncode == 0, result.stderr

    # Table préexistante sans contrainte (installation partielle antérieure).
    # La migration 0001 applique `metadata.create_all`, donc la table existe
    # déjà ici : on la remplace par sa variante historique pour reproduire
    # le scénario réel sans contrainte d'unicité.
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            f"""
            DROP TABLE {TABLE};
            CREATE TABLE {TABLE} (
                id VARCHAR(36) NOT NULL,
                role VARCHAR(32) NOT NULL,
                permission VARCHAR(64) NOT NULL,
                enabled BOOLEAN NOT NULL DEFAULT 1,
                updated_by_user_id VARCHAR(36),
                updated_at DATETIME NOT NULL,
                PRIMARY KEY (id),
                FOREIGN KEY(updated_by_user_id) REFERENCES users (id) ON DELETE SET NULL
            );
            INSERT INTO {TABLE} (id, role, permission, updated_at)
            VALUES ('override-1', 'merchant_owner', 'sales.create', '2026-01-01 00:00:00');
            INSERT INTO {TABLE} (id, role, permission, updated_at)
            VALUES ('override-2', 'admin', 'users.read', '2026-01-01 00:00:00');
            """
        )

    result = _alembic(db_url, "upgrade", "head")
    assert result.returncode == 0, result.stderr

    engine = create_engine(db_url, future=True)
    try:
        _assert_constraints(engine)
        with engine.connect() as conn:
            rows = conn.execute(
                text(f"SELECT id FROM {TABLE} ORDER BY id")
            ).scalars().all()
            assert rows == ["override-1", "override-2"]
        _insert_override(engine, role="merchant_owner", permission="customers.read")
        with pytest.raises(IntegrityError):
            _insert_override(engine, role="merchant_owner", permission="customers.read")
    finally:
        engine.dispose()


def test_sqlite_roundtrip_to_0011_preserves_user_data(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'roundtrip.db'}"
    assert _alembic(db_url, "upgrade", "0012_phase2_phone_verification").returncode == 0

    engine = create_engine(db_url, future=True)
    try:
        user_id, business_id = _insert_legacy_user_and_business(engine)
    finally:
        engine.dispose()

    down = _alembic(db_url, "downgrade", "0011_phase1_identity_canonicalization")
    assert down.returncode == 0, down.stderr
    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_engine(db_url, future=True)
    try:
        _assert_constraints(engine)
        with engine.connect() as conn:
            assert conn.execute(
                text("SELECT email FROM users WHERE id = :id"), {"id": user_id}
            ).scalar_one().startswith("legacy-")
            assert conn.execute(
                text("SELECT name FROM businesses WHERE id = :id"), {"id": business_id}
            ).scalar_one() == "Boutique historique"
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            heads = _alembic(db_url, "heads")
            assert heads.returncode == 0, heads.stderr
            assert version == heads.stdout.strip().split()[0]
    finally:
        engine.dispose()


@pytest.mark.skipif(
    os.environ.get("BIZSENSE_TEST_POSTGRES_URL") is None,
    reason="BIZSENSE_TEST_POSTGRES_URL not set",
)
def test_postgres_upgrade_downgrade_roundtrip_and_constraints():
    db_url = os.environ["BIZSENSE_TEST_POSTGRES_URL"]
    assert _alembic(db_url, "upgrade", "head").returncode == 0

    down = _alembic(db_url, "downgrade", "0011_phase1_identity_canonicalization")
    assert down.returncode == 0, down.stderr

    engine = create_engine(db_url, future=True)
    try:
        user_id, business_id = _insert_legacy_user_and_business(engine)
    finally:
        engine.dispose()

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_engine(db_url, future=True)
    try:
        _assert_constraints(engine)
        with engine.connect() as conn:
            assert conn.execute(
                text("SELECT email FROM users WHERE id = :id"), {"id": user_id}
            ).scalar_one().startswith("legacy-")
            assert conn.execute(
                text("SELECT name FROM businesses WHERE id = :id"), {"id": business_id}
            ).scalar_one() == "Boutique historique"
        _insert_override(engine, role="merchant_owner", permission="sales.create")
        with pytest.raises(IntegrityError):
            _insert_override(engine, role="merchant_owner", permission="sales.create")
    finally:
        engine.dispose()
