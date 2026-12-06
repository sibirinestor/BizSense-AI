"""Configuration SQLite du moteur applicatif (tests + dev local uniquement).

Le mode WAL et le busy_timeout long évitent les erreurs
« database is locked » quand plusieurs threads écrivent en parallèle
(test OTP concurrent en suite complète). PostgreSQL n’est pas concerné :
le listener n’est enregistré que pour les URLs sqlite.
"""

import pytest

from app.db.session import engine


@pytest.fixture()
def _require_sqlite_engine():
    if engine.dialect.name != "sqlite":
        pytest.skip("moteur applicatif non-SQLite (PostgreSQL)")
    yield


def test_sqlite_connections_use_wal_and_long_busy_timeout(_require_sqlite_engine):
    with engine.connect() as connection:
        journal_mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()
        busy_timeout = connection.exec_driver_sql("PRAGMA busy_timeout").scalar()
    # Base fichier des tests : WAL attendu. (« memory » si jamais la suite
    # repassait en mémoire volatile : WAL n’y a pas de sens et reste neutre.)
    assert journal_mode in {"wal", "memory"}
    assert int(busy_timeout) == 30000
