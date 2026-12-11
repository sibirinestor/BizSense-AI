from datetime import date, datetime, timezone
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base

if TYPE_CHECKING:  # pragma: no cover - uniquement pour les vérificateurs de types
    from app.models.merchant import FinancialAccount


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_str() -> str:
    return str(uuid4())


class AccountBalanceDeclaration(Base):
    """A merchant-declared real balance for one account.

    This is a snapshot: it never mutates the account balance and never edits a
    previous declaration.
    """

    __tablename__ = "account_balance_declarations"
    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key", name="uq_balance_declaration_business_idempotency"),
        CheckConstraint("declared_balance >= 0", name="ck_balance_declaration_non_negative"),
        CheckConstraint("theoretical_balance IS NOT NULL", name="ck_balance_declaration_theoretical_present"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    declared_balance: Mapped[int] = mapped_column(Integer, nullable=False)
    theoretical_balance: Mapped[int] = mapped_column(Integer, nullable=False)
    difference: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="XOF")
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="api")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DailyAccountClose(Base):
    """Immutable daily reconciliation of one account.

    One close per business/account/date. A correction must be a new, explicit
    operation (P1); this table is never updated or deleted by the API.
    """

    __tablename__ = "daily_account_closes"
    __table_args__ = (
        UniqueConstraint("business_id", "account_id", "close_date", name="uq_daily_close_business_account_date"),
        UniqueConstraint("business_id", "idempotency_key", name="uq_daily_close_business_idempotency"),
        CheckConstraint("declared_balance >= 0", name="ck_daily_close_declared_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    declaration_id: Mapped[str | None] = mapped_column(
        ForeignKey("account_balance_declarations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    close_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    theoretical_balance: Mapped[int] = mapped_column(Integer, nullable=False)
    declared_balance: Mapped[int] = mapped_column(Integer, nullable=False)
    difference: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="XOF")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="closed")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    closed_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    account: Mapped["FinancialAccount"] = relationship()
