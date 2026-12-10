"""Adhésions et invitations d’équipe par commerce (Lot B).

Additive : crée `business_memberships` et `business_invitations`, puis
backfill une adhésion `owner` active pour chaque propriétaire fondateur
(`businesses.owner_user_id`). Ne modifie ni `users` ni `businesses`.
Downgrade symétrique : supprime les deux tables.

Chaînée après le head constaté dans l’arbre courant ; à rechaîner par le
mainteneur si la décision migrations A1/B modifie le graphe à l’intégration.
"""

from __future__ import annotations

from typing import Sequence, Union
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "0040_business_memberships_invitations"
down_revision: Union[str, Sequence[str], None] = "0039_subscription_active_uniqueness"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_table("business_memberships"):
        op.create_table(
            "business_memberships",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(32), nullable=False, server_default="collaborator"),
            sa.Column("status", sa.String(32), nullable=False, server_default="active"),
            sa.Column("invited_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("suspended_reason", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("business_id", "user_id", name="uq_business_membership_business_user"),
        )
        op.create_index("ix_business_memberships_business_id", "business_memberships", ["business_id"])
        op.create_index("ix_business_memberships_user_id", "business_memberships", ["user_id"])
        op.create_index("ix_business_memberships_business_role", "business_memberships", ["business_id", "role"])
        op.create_index("ix_business_memberships_status", "business_memberships", ["status"])
    if not _has_table("business_invitations"):
        op.create_table(
            "business_invitations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("email_normalized", sa.String(255), nullable=False),
            sa.Column("role", sa.String(32), nullable=False, server_default="collaborator"),
            sa.Column("token_hash", sa.String(64), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
            sa.Column("invited_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("accepted_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("token_hash", name="uq_business_invitation_token_hash"),
        )
        op.create_index("ix_business_invitations_business_id", "business_invitations", ["business_id"])
        op.create_index("ix_business_invitations_email_normalized", "business_invitations", ["email_normalized"])
        op.create_index("ix_business_invitations_status", "business_invitations", ["status"])
        op.create_index(
            "ix_business_invitations_business_email_status",
            "business_invitations",
            ["business_id", "email_normalized", "status"],
        )
    # Backfill fondateurs : une adhésion owner active par commerce existant.
    if _has_table("businesses") and _has_table("business_memberships"):
        existing = {
            (bid, uid)
            for bid, uid in bind.execute(
                sa.text("SELECT business_id, user_id FROM business_memberships")
            ).fetchall()
        }
        owners = bind.execute(
            sa.text("SELECT id, owner_user_id FROM businesses WHERE owner_user_id IS NOT NULL")
        ).fetchall()
        for business_id, owner_user_id in owners:
            if (business_id, owner_user_id) in existing:
                continue
            bind.execute(
                sa.text(
                    "INSERT INTO business_memberships "
                    "(id, business_id, user_id, role, status, invited_by_user_id, suspended_reason, created_at, updated_at) "
                    "VALUES (:id, :bid, :uid, 'owner', 'active', NULL, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"id": str(uuid4()), "bid": business_id, "uid": owner_user_id},
            )


def downgrade() -> None:
    if _has_table("business_invitations"):
        op.drop_table("business_invitations")
    if _has_table("business_memberships"):
        op.drop_table("business_memberships")
