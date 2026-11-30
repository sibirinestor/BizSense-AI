"""Chaîne Alembic : linéarité, installation neuve et upgrade depuis 0027.

Ces tests travaillent toujours sur une base SQLite temporaire isolée. Ils ne
touchent jamais ``DATABASE_URL`` de l'environnement courant ni une base de
production : chaque appel Alembic reçoit sa propre URL en variable
d'environnement.

Le bootstrap ``create_all`` de la révision 0001 est volontairement conservé
(voir docs/TECHNICAL_DECISIONS.md) : il crée le schéma applicatif complet dès la
première révision. Les tests ci-dessous vérifient le comportement observable qui
compte pour une installation neuve et pour une base déjà en 0027, sans réécrire
l'historique des migrations appliquées.
"""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

from app.services.schema_compat import expected_revision

BACKEND_DIR = Path(__file__).resolve().parents[2]
PREVIOUS_REVISION = "0027_admin_mfa_pending"

REQUIRED_TABLES = {
    "users",
    "businesses",
    "transactions",
    "sales",
    "financial_accounts",
    "ai_usage_records",
    "ai_quotas",
    "ai_prices",
    "alembic_version",
}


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
        timeout=300,
    )


def _tables(db_path: Path) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }


def _revision(db_path: Path) -> str | None:
    with sqlite3.connect(db_path) as conn:
        try:
            return conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        except sqlite3.OperationalError:
            return None


def test_heads_are_linear():
    """Une seule tête : une tête multiple rendrait `upgrade head` ambigu."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "heads"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    heads = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
    assert len(heads) == 1, heads
    assert heads[0] == expected_revision()


def test_fresh_database_upgrades_to_head(tmp_path):
    db_path = tmp_path / "fresh.db"
    db_url = f"sqlite:///{db_path}"

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    assert _revision(db_path) == expected_revision()
    missing = REQUIRED_TABLES - _tables(db_path)
    assert not missing, sorted(missing)


def test_upgrade_from_previous_revision_preserves_existing_ai_data(tmp_path):
    db_path = tmp_path / "upgrade.db"
    db_url = f"sqlite:///{db_path}"

    up = _alembic(db_url, "upgrade", PREVIOUS_REVISION)
    assert up.returncode == 0, up.stderr

    quota_id = str(uuid4())
    usage_id = str(uuid4())
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO ai_quotas "
            "(id, merchant_id, feature, period_start, period_end, period_timezone, "
            " \"limit\", used, created_at, updated_at) "
            "VALUES (?, 'merchant-1', 'message_understanding', "
            "'2026-11-01 00:00:00.000000', '2026-12-01 00:00:00.000000', 'UTC', "
            "500, 42, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (quota_id,),
        )
        conn.execute(
            "INSERT INTO ai_usage_records "
            "(id, provider, model, feature, call_type, status, measurement, "
            "token_measurement, cost_kind, created_at) "
            "VALUES (?, 'rodium', 'google/gemini-3.8-flash', 'message_understanding', "
            "'llm', 'success', 'estimated', 'measured', 'estimated', CURRENT_TIMESTAMP)",
            (usage_id,),
        )

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    with sqlite3.connect(db_path) as conn:
        quota = conn.execute(
            "SELECT used, \"limit\", period_timezone FROM ai_quotas WHERE id = ?",
            (quota_id,),
        ).fetchone()
        usage_count = conn.execute(
            "SELECT COUNT(*) FROM ai_usage_records WHERE id = ?", (usage_id,)
        ).fetchone()[0]
        cost_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(ai_usage_records)")
        }
    assert quota == (42, 500, "UTC")
    assert usage_count == 1
    assert {"actual_cost", "cost_kind", "billing_reference", "token_measurement"} <= cost_columns


def test_downgrade_removes_ai_tables_and_reupgrade_restores_them(tmp_path):
    """Le downgrade 0028 est défensif : il supprime les tables qu'il a créées."""
    db_path = tmp_path / "roundtrip.db"
    db_url = f"sqlite:///{db_path}"

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    down = _alembic(db_url, "downgrade", PREVIOUS_REVISION)
    assert down.returncode == 0, down.stderr
    assert _revision(db_path) == PREVIOUS_REVISION
    assert not ({"ai_prices", "ai_quotas", "ai_usage_records"} & _tables(db_path))

    up = _alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert _revision(db_path) == expected_revision()
    assert {"ai_prices", "ai_quotas", "ai_usage_records"} <= _tables(db_path)
