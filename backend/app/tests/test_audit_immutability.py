import pytest
from sqlalchemy import delete, text, update

from app.models.audit import AuditLog

CREATE_SQL = [
    """
    CREATE TRIGGER audit_logs_no_update
    BEFORE UPDATE ON audit_logs
    BEGIN
      SELECT RAISE(ABORT, 'audit_logs est en lecture seule');
    END;
    """,
    """
    CREATE TRIGGER audit_logs_no_delete
    BEFORE DELETE ON audit_logs
    BEGIN
      SELECT RAISE(ABORT, 'audit_logs est en lecture seule');
    END;
    """,
]


def test_audit_logs_reject_update_and_delete(db_session):
    if db_session.bind.dialect.name != "sqlite":
        pytest.skip("Ce test cible les déclencheurs SQLite de la migration 0024")

    for statement in CREATE_SQL:
        db_session.execute(text(statement))
    db_session.commit()

    row = AuditLog(
        actor_role="system",
        action="test.immutability",
        resource_type="test",
        status="success",
        metadata_json="{}",
    )
    db_session.add(row)
    db_session.commit()

    try:
        with pytest.raises(Exception):
            db_session.execute(update(AuditLog).where(AuditLog.id == row.id).values(status="failure"))
            db_session.commit()
        db_session.rollback()

        with pytest.raises(Exception):
            db_session.execute(delete(AuditLog).where(AuditLog.id == row.id))
            db_session.commit()
        db_session.rollback()

        assert db_session.get(AuditLog, row.id) is not None
    finally:
        db_session.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_update"))
        db_session.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_delete"))
        db_session.commit()
