"""Faits de mémoire métier explicites (RC1 §15, migration 0045).

Un fait = une préférence déclarée par le commerçant lui-même (« Retiens
que… »), jamais déduite d'un historique. Table neuve uniquement : aucune
FK ajoutée aux tables existantes. L'unicité du fait actif par
(commerce, clé, sujet) est appliquée par le service (supersede), pas par
un index partiel — voir ``business_memory_service``.
"""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_str() -> str:
    return str(uuid4())


FACT_KEY_BUSINESS_DEFAULT_PAYMENT = "business.default_payment_method"
FACT_KEY_CUSTOMER_DEFAULT_PAYMENT = "customer.default_payment_method"
FACT_KEYS = (FACT_KEY_BUSINESS_DEFAULT_PAYMENT, FACT_KEY_CUSTOMER_DEFAULT_PAYMENT)
FACT_STATUSES = ("confirmed", "forgotten")


class BusinessMemoryFact(Base):
    __tablename__ = "business_memory_facts"
    __table_args__ = (
        CheckConstraint(
            "fact_key IN ('business.default_payment_method', "
            "'customer.default_payment_method')",
            name="ck_business_memory_facts_fact_key",
        ),
        CheckConstraint(
            "status IN ('confirmed', 'forgotten')",
            name="ck_business_memory_facts_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    subject_customer_id: Mapped[str | None] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    fact_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Forme validée par le service : {"payment_method": "cash"|"mobile_money"}.
    # Policy d'oubli : valeur réduite à "{}" (effacement dur, pas d'archivage).
    value_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="confirmed"
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
