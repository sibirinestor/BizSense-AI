"""Protection des journaux d'audit contre UPDATE/DELETE.

Additive et réversible. Les privilèges de propriétaire de la base peuvent
toujours contourner ces déclencheurs : la protection est forte pour le
compte applicatif, pas absolue contre un administrateur DB.

Revision ID: 0024_audit_log_immutability
Revises: 0023_rate_limit_counters
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0024_audit_log_immutability"
down_revision: Union[str, Sequence[str], None] = "0023_rate_limit_counters"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    # Les bases historiques partielles (jeux de tests, anciennes installations)
    # peuvent ne pas encore posséder la table : on n'ajoute aucun déclencheur et
    # on ne crée aucune table ici.
    if not inspect(bind).has_table("audit_logs"):
        return
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
            RETURNS trigger AS $$
            BEGIN
              RAISE EXCEPTION 'audit_logs est en lecture seule';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_logs_no_update
            BEFORE UPDATE ON audit_logs
            FOR EACH ROW
            EXECUTE FUNCTION prevent_audit_log_mutation();
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_logs_no_delete
            BEFORE DELETE ON audit_logs
            FOR EACH ROW
            EXECUTE FUNCTION prevent_audit_log_mutation();
            """
        )
        return

    op.execute(
        """
        CREATE TRIGGER audit_logs_no_update
        BEFORE UPDATE ON audit_logs
        BEGIN
          SELECT RAISE(ABORT, 'audit_logs est en lecture seule');
        END;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_no_delete
        BEFORE DELETE ON audit_logs
        BEGIN
          SELECT RAISE(ABORT, 'audit_logs est en lecture seule');
        END;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if not inspect(bind).has_table("audit_logs"):
        return
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs")
        op.execute("DROP TRIGGER IF EXISTS audit_logs_no_delete ON audit_logs")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation()")
        return
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_update")
    op.execute("DROP TRIGGER IF EXISTS audit_logs_no_delete")
