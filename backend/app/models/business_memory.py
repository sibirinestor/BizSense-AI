"""Faits de mémoire métier par commerce (Phase 2, lecture seule financière).

Une ligne = un fait déclaré par le commerçant ou observé, avec sa source,
sa date, son niveau de confiance et son statut de cycle de vie
(provisional -> confirmed -> superseded/expired). Ces faits n'écrivent
jamais dans les tables financières : ils servent uniquement à mieux
comprendre et suggérer, les transactions confirmées restent la vérité.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid4())


class BusinessMemoryFact(Base):
    __tablename__ = "business_memory_facts"
    __table_args__ = (
        # Un seul fait actif par (commerce, clé active) : la correction
        # remplace l'ancien fait (superseded) plutôt que de le dupliquer.
        Index(
            "uq_bmf_business_active_key",
            "business_id",
            "active_key",
            unique=True,
            sqlite_where=text("status IN ('provisional', 'confirmed') AND active_key IS NOT NULL"),
            postgresql_where=text("status IN ('provisional', 'confirmed') AND active_key IS NOT NULL"),
        ),
        Index("uq_bmf_business_idempotency", "business_id", "idempotency_key", unique=True),
        Index("ix_bmf_business_category", "business_id", "category"),
        Index("ix_bmf_business_fact_key", "business_id", "fact_key"),
        CheckConstraint(
            "status IN ('provisional', 'confirmed', 'superseded', 'expired')",
            name="ck_bmf_status",
        ),
        CheckConstraint(
            "confidence_level IN ('high', 'medium', 'low')",
            name="ck_bmf_confidence",
        ),
        CheckConstraint(
            "category IN ('business_profile', 'product', 'customer', 'supplier', 'preference', 'context')",
            name="ck_bmf_category",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    fact_key: Mapped[str] = mapped_column(String(120), nullable=False)
    product_id: Mapped[str | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    customer_id: Mapped[str | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    supplier_id: Mapped[str | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subject_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    value_text: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="merchant_statement")
    source_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    source_transaction_id: Mapped[str | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    confidence_level: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="provisional", index=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supersedes_id: Mapped[str | None] = mapped_column(
        ForeignKey("business_memory_facts.id", ondelete="SET NULL"), nullable=True
    )
    active_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
