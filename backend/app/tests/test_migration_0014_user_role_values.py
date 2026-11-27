"""Régression : les rôles stockés en minuscules doivent rester lisibles.

La migration 0004 créait ``users.role`` avec le defaut serveur
``merchant_owner`` alors que le modèle Enum persistait les noms. La migration
0014 aligne le stockage sur les valeurs et le modèle doit pouvoir requêter
aussi bien les lignes historiques que les lignes créées après la migration.
"""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.merchant import User

BACKEND_DIR = Path(__file__).resolve().parents[2]
PREVIOUS_REVISION = "0013_admin_foundation"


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


def _insert_user(db_path: Path, role: str) -> str:
    now = "2026-01-01 00:00:00"
    uid = str(uuid4())
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO users "
            "(id, email, role, is_active, is_verified, created_at, updated_at, admin_token_version) "
            "VALUES (?, ?, ?, 1, 0, ?, ?, 0)",
            (uid, f"{role.lower()}-{uuid4().hex[:6]}@example.com", role, now, now),
        )
    return uid


def test_role_values_are_normalized_and_queryable(tmp_path):
    db_path = tmp_path / "roles.db"
    db_url = f"sqlite:///{db_path}"

    up = _alembic(db_url, "upgrade", PREVIOUS_REVISION)
    assert up.returncode == 0, up.stderr
    _insert_user(db_path, "MERCHANT_OWNER")
    _insert_user(db_path, "merchant_owner")

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT role FROM users ORDER BY role").fetchall()
        assert [row[0] for row in rows] == ["merchant_owner", "merchant_owner"]
        default_row = conn.execute(
            "SELECT dflt_value FROM pragma_table_info('users') WHERE name = 'role'"
        ).fetchone()
        assert default_row is not None
        assert "merchant_owner" in str(default_row[0]).lower()

    engine = create_engine(db_url, future=True)
    try:
        with Session(engine) as db:
            users = db.execute(
                select(User).where(User.role == UserRole.MERCHANT_OWNER)
            ).scalars().all()
            assert len(users) == 2
            assert all(user.role == UserRole.MERCHANT_OWNER for user in users)
    finally:
        engine.dispose()

    down = _alembic(db_url, "downgrade", PREVIOUS_REVISION)
    assert down.returncode == 0, down.stderr
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT role FROM users ORDER BY role").fetchall()
        assert [row[0] for row in rows] == ["MERCHANT_OWNER", "MERCHANT_OWNER"]

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT role FROM users ORDER BY role").fetchall()
        assert [row[0] for row in rows] == ["merchant_owner", "merchant_owner"]


@pytest.mark.skipif(
    os.environ.get("BIZSENSE_TEST_POSTGRES_URL") is None,
    reason="BIZSENSE_TEST_POSTGRES_URL not set",
)
def test_role_values_postgres_upgrade_downgrade_reupgrade():
    db_url = os.environ["BIZSENSE_TEST_POSTGRES_URL"]

    # Sur une base PG persistante, il faut descendre explicitement à 0013
    # (upgrade vers une révision antérieure ne rétrograde pas).
    down = _alembic(db_url, "downgrade", PREVIOUS_REVISION)
    assert down.returncode == 0, down.stderr

    engine = create_engine(db_url, future=True)
    ids: list[str] = []
    try:
        now = "2026-01-01 00:00:00+00"
        with engine.begin() as conn:
            for role in ("MERCHANT_OWNER", "merchant_owner", "ADMIN", "support"):
                uid = str(uuid4())
                ids.append(uid)
                conn.execute(
                    text(
                        "INSERT INTO users "
                        "(id, email, role, is_active, is_verified, created_at, updated_at, admin_token_version) "
                        "VALUES (:id, :email, :role, true, false, :now, :now, 0)"
                    ),
                    {"id": uid, "email": f"role-{uid[:8]}@example.com", "role": role, "now": now},
                )
    finally:
        engine.dispose()

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_engine(db_url, future=True)
    try:
        with Session(engine) as db:
            users = db.execute(select(User).where(User.id.in_(ids))).scalars().all()
            assert len(users) == 4
            by_id = {u.id: u for u in users}
            assert by_id[ids[0]].role == UserRole.MERCHANT_OWNER
            assert by_id[ids[1]].role == UserRole.MERCHANT_OWNER
            assert by_id[ids[2]].role == UserRole.ADMIN
            assert by_id[ids[3]].role == UserRole.SUPPORT
    finally:
        engine.dispose()

    down = _alembic(db_url, "downgrade", PREVIOUS_REVISION)
    assert down.returncode == 0, down.stderr
    engine = create_engine(db_url, future=True)
    try:
        with engine.connect() as conn:
            stmt = text("SELECT role FROM users WHERE id IN :ids ORDER BY role").bindparams(
                sa.bindparam("ids", expanding=True)
            )
            rows = conn.execute(stmt, {"ids": ids}).fetchall()
            assert {r[0] for r in rows} == {"MERCHANT_OWNER", "ADMIN", "SUPPORT"}
    finally:
        engine.dispose()

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    engine = create_engine(db_url, future=True)
    try:
        with Session(engine) as db:
            users = db.execute(select(User).where(User.id.in_(ids))).scalars().all()
            assert {u.role for u in users} == {UserRole.MERCHANT_OWNER, UserRole.ADMIN, UserRole.SUPPORT}
        with engine.begin() as conn:
            stmt = text("DELETE FROM users WHERE id IN :ids").bindparams(
                sa.bindparam("ids", expanding=True)
            )
            conn.execute(stmt, {"ids": ids})
    finally:
        engine.dispose()
