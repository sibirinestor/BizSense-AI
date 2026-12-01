"""Compatibilité entre le code déployé et le schéma PostgreSQL de production.

Ces tests couvrent les situations du contrôle de readiness — base à jour,
migration manquante, base en avance, révision étrangère, table de version
absente, base inaccessible, scripts Alembic illisibles — ainsi que la garantie
« lecture seule » de ``python -m scripts.migrate --check`` : le diagnostic ne
doit jamais appliquer de migration et ne doit jamais répondre 500.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.api.routes import health as health_route
from app.db.session import engine
from app.services import schema_compat

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _set_revision(revision: str | None) -> None:
    """Force la révision enregistrée dans la base de test."""
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM alembic_version"))
        if revision:
            connection.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
                {"revision": revision},
            )


def _current_revision() -> str | None:
    with engine.begin() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _behind_revision() -> str:
    """Une révision connue du code, mais plus ancienne que la tête."""
    head = schema_compat.expected_revision()
    candidates = sorted(revision for revision in schema_compat.known_revisions() if revision != head)
    assert candidates, "la chaîne de migrations doit contenir au moins deux révisions"
    return candidates[-1]


def test_expected_revision_is_the_single_alembic_head():
    from alembic.script import ScriptDirectory

    cfg = schema_compat._alembic_config()
    heads = ScriptDirectory.from_config(cfg).get_heads()

    assert len(heads) == 1, f"une seule tête attendue, trouvée : {heads}"
    assert schema_compat.expected_revision() == heads[0]


def test_readiness_is_ready_when_database_is_at_head(raw_client):
    response = raw_client.get("/health/ready")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"] is True
    assert body["checks"]["schema"] is True
    assert "schema" not in body["missing"]


def test_readiness_returns_503_when_a_migration_is_missing(raw_client, caplog):
    behind = _behind_revision()
    _set_revision(behind)
    schema_compat.reset_log_state()

    with caplog.at_level(logging.WARNING, logger="app.services.schema_compat"):
        response = raw_client.get("/health/ready")

    assert response.status_code == 503, response.text
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"]["schema"] is False
    assert "schema" in body["missing"]

    # Aucune migration n'a été appliquée par le healthcheck.
    assert _current_revision() == behind

    # Les révisions sont journalisées côté serveur, jamais renvoyées au public.
    serialized = json.dumps(body)
    assert behind not in serialized
    assert schema_compat.expected_revision() not in serialized
    assert "révision courante" not in serialized

    warnings = " ".join(record.getMessage() for record in caplog.records)
    assert behind in warnings
    assert schema_compat.expected_revision() in warnings


def test_readiness_returns_503_when_the_revision_is_unknown(raw_client, caplog):
    _set_revision("deadbeefcafe")
    schema_compat.reset_log_state()

    with caplog.at_level(logging.WARNING, logger="app.services.schema_compat"):
        response = raw_client.get("/health/ready")
        unit = schema_compat.check_schema_compatibility()

    assert response.status_code == 503, response.text
    assert response.json()["checks"]["schema"] is False
    assert unit.status == schema_compat.SCHEMA_UNKNOWN_REVISION
    assert unit.current == "deadbeefcafe"
    assert "unknown_revision" in " ".join(record.getMessage() for record in caplog.records)


def test_ahead_revision_is_distinguished_from_a_foreign_one(raw_client):
    # La révision simulée doit rester strictement au-delà de la tête réelle du
    # code, sinon elle redeviendrait une révision inconnue au même ordinal.
    head = schema_compat.expected_revision() or "0000_head"
    next_ordinal = int(head.split("_")[0]) + 1
    _set_revision(f"{next_ordinal:04d}_later_migration")
    ahead = schema_compat.check_schema_compatibility()

    assert ahead.status == schema_compat.SCHEMA_AHEAD
    # Une base plus récente ne rend jamais l'ancien backend « prêt ».
    assert ahead.ok is False
    assert raw_client.get("/health/ready").status_code == 503

    _set_revision("deadbeefcafe")
    foreign = schema_compat.check_schema_compatibility()

    assert foreign.status == schema_compat.SCHEMA_UNKNOWN_REVISION
    assert foreign.ok is False
    assert raw_client.get("/health/ready").status_code == 503


def test_readiness_returns_503_when_alembic_scripts_cannot_be_loaded(
    raw_client, monkeypatch, caplog
):
    def _broken():
        raise RuntimeError("alembic.ini illisible")

    monkeypatch.setattr(schema_compat, "expected_revision", _broken)
    schema_compat.reset_log_state()

    with caplog.at_level(logging.WARNING, logger="app.services.schema_compat"):
        unit = schema_compat.check_schema_compatibility()
        response = raw_client.get("/health/ready")

    assert unit.status == schema_compat.SCHEMA_UNKNOWN_REVISION
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["checks"]["schema"] is False
    serialized = json.dumps(body)
    assert "RuntimeError" not in serialized
    assert "alembic.ini" not in serialized

    warnings = " ".join(record.getMessage() for record in caplog.records)
    assert "RuntimeError" in warnings


def test_schema_check_is_skipped_when_the_database_is_unreachable(raw_client, monkeypatch):
    calls: list[int] = []

    def _unreachable():
        raise OperationalError("SELECT 1", {}, Exception("down"))

    def _spy():
        calls.append(1)
        raise AssertionError("le contrôle de schéma ne doit pas être tenté")

    monkeypatch.setattr(health_route, "SessionLocal", _unreachable)
    monkeypatch.setattr(health_route, "check_schema_compatibility", _spy)

    response = raw_client.get("/health/ready")

    assert response.status_code == 503
    assert calls == [], "aucune seconde tentative de connexion quand la base est déjà KO"
    body = response.json()
    assert body["checks"]["database"] is False
    assert body["checks"]["schema"] is False


def test_readiness_returns_503_when_the_version_table_is_missing(raw_client):
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE alembic_version"))

    unit = schema_compat.check_schema_compatibility()

    assert unit.status == schema_compat.SCHEMA_BEHIND
    assert unit.current is None
    assert raw_client.get("/health/ready").status_code == 503


def test_readiness_returns_503_when_the_database_is_unreachable(raw_client, monkeypatch, caplog):
    def _unreachable():
        raise OperationalError("SELECT version_num FROM alembic_version", {}, Exception("down"))

    monkeypatch.setattr(schema_compat, "SessionLocal", _unreachable)
    schema_compat.reset_log_state()

    with caplog.at_level(logging.WARNING, logger="app.services.schema_compat"):
        response = raw_client.get("/health/ready")

    assert response.status_code == 503, response.text
    body = response.json()
    assert body["checks"]["schema"] is False
    # La base elle-même reste joignable : seul le contrôle de schéma échoue.
    assert body["checks"]["database"] is True

    serialized = json.dumps(body).lower()
    assert "operationalerror" not in serialized
    assert "sqlite" not in serialized
    assert "traceback" not in serialized

    warnings = " ".join(record.getMessage() for record in caplog.records)
    assert "OperationalError" in warnings


def test_liveness_stays_healthy_when_the_schema_is_behind(raw_client):
    _set_revision(_behind_revision())

    assert raw_client.get("/health/ready").status_code == 503
    liveness = raw_client.get("/health")

    assert liveness.status_code == 200
    assert liveness.json() == {"status": "ok", "service": "bizsense-ai-backend"}


def _run_migrate_check(database_url: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "PYTHONDONTWRITEBYTECODE": "1",
        # Sortie accentuée : UTF-8 imposé des deux côtés, sinon Windows décode en
        # cp1252 et « à jour » devient « Ã  jour ».
        "PYTHONIOENCODING": "utf-8",
    }
    return subprocess.run(
        [sys.executable, "-m", "scripts.migrate", "--check"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _tables(database_url: str) -> list[str]:
    path = database_url.replace("sqlite:///", "")
    with sqlite3.connect(path) as connection:
        return sorted(
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        )


def test_migrate_check_is_read_only_on_an_empty_database(tmp_path):
    url = f"sqlite:///{tmp_path / 'empty.db'}"

    result = _run_migrate_check(url)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "en retard" in result.stdout
    # Aucune table n'a été créée : `--check` n'applique rien.
    assert _tables(url) == []


def test_migrate_check_is_read_only_on_an_up_to_date_database(tmp_path):
    url = f"sqlite:///{tmp_path / 'head.db'}"
    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": url, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
    )
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr
    before = _tables(url)

    result = _run_migrate_check(url)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "à jour" in result.stdout
    assert _tables(url) == before
    with sqlite3.connect(str(tmp_path / "head.db")) as connection:
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    assert revision == schema_compat.expected_revision()


@pytest.mark.parametrize("kind", ["behind", "ahead", "foreign"])
def test_public_readiness_never_leaks_revision_names(kind, raw_client):
    revisions = {
        "behind": _behind_revision(),
        "ahead": "0019_later_migration",
        "foreign": "deadbeefcafe",
    }
    _set_revision(revisions[kind])

    response = raw_client.get("/health/ready")

    assert response.status_code == 503
    payload = json.dumps(response.json())
    # Valeurs réelles du code courant, jamais des littéraux qui se périment.
    forbidden = {revisions[kind], schema_compat.expected_revision()}
    forbidden.update(sorted(schema_compat.known_revisions())[:3])
    for revision in forbidden - {None}:
        assert revision not in payload


class _CapturingReport:
    """Remplace le rapport de ``scripts.verify_production`` pour inspecter les libellés."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, str]] = []

    def ok(self, label: str, detail: str = "") -> None:
        self.lines.append(("ok", label))

    def fail(self, label: str, detail: str = "") -> None:
        self.lines.append(("fail", label))

    def skip(self, label: str, reason: str) -> None:
        self.lines.append(("skip", label))


class _StubResponse:
    def __init__(self, status_code: int, body: dict | None) -> None:
        self.status_code = status_code
        self._body = body

    def json(self) -> dict:
        if self._body is None:
            raise ValueError("corps non JSON")
        return self._body


def _operator_report(monkeypatch, response) -> _CapturingReport:
    from scripts import verify_production

    monkeypatch.setattr(verify_production, "_get", lambda client, url: response)
    report = _CapturingReport()
    verify_production.check_readiness(None, "https://example.test", report)
    return report


def test_operator_script_reports_a_schema_failure_as_a_schema_problem(monkeypatch):
    report = _operator_report(
        monkeypatch,
        _StubResponse(
            503,
            {
                "status": "degraded",
                "checks": {"database": True, "schema": False, "email": False},
                "missing": ["schema", "email"],
            },
        ),
    )

    labels = [label for _, label in report.lines]
    assert "schéma de base" in labels
    # `schema` n'est pas une variable d'environnement : il ne doit pas apparaître
    # dans le bloc des réglages `config:`.
    assert "config:schema" not in labels
    assert "config:email" in labels


def test_operator_script_reports_a_healthy_schema(monkeypatch):
    report = _operator_report(
        monkeypatch,
        _StubResponse(
            200,
            {"status": "ready", "checks": {"database": True, "schema": True}, "missing": []},
        ),
    )

    assert ("ok", "schéma de base") in report.lines
    assert all(label != "config:schema" for _, label in report.lines)


def test_operator_script_survives_a_non_json_readiness_body(monkeypatch):
    report = _operator_report(monkeypatch, _StubResponse(503, None))

    assert ("fail", "/health/ready") in report.lines
