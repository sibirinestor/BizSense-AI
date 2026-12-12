from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.enums import PaymentMethod, PendingConfirmationStatus, TransactionStatus, TransactionType


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_str() -> str:
    return str(uuid4())


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class CustomerReceivable(Base):
    __tablename__ = "customer_receivables"
    __table_args__ = (
        CheckConstraint("original_amount > 0", name="ck_receivable_original_positive"),
        CheckConstraint("outstanding_amount >= 0", name="ck_receivable_outstanding_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    sale_id: Mapped[str | None] = mapped_column(
        ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True
    )
    original_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    outstanding_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="XOF", nullable=False)
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)  # open, partially_paid, settled
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    customer: Mapped["Customer"] = relationship()

    @property
    def customer_name(self) -> str:
        return self.customer.name if self.customer is not None else ""

    @property
    def phone_number(self) -> str | None:
        return self.customer.phone_number if self.customer is not None else None

    @property
    def is_overdue(self) -> bool:
        # REG-M17 : même règle date que les compteurs backend
        # (receivable_rules.receivable_due_date / is_overdue_receivable) :
        # convertie en UTC si aware, date calendaire sinon, puis comparée
        # en dates — dû aujourd'hui = pas en retard, dû hier = en retard.
        # L'ancienne comparaison à l'instant marquait « en retard » dès le
        # matin du jour d'échéance.
        if self.due_date is None or self.outstanding_amount <= 0:
            return False
        due = self.due_date
        due_date = due.astimezone(timezone.utc).date() if due.tzinfo is not None else due.date()
        return due_date < utcnow().date()


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key", name="uq_transaction_business_idempotency"),
        Index("uq_transaction_reversal_of", "reversal_of_id", unique=True),
        CheckConstraint("amount > 0", name="ck_transaction_amount_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("financial_accounts.id"), nullable=True, index=True)
    # Counterpart account for internal transfers (destination when account_id is the debited account).
    counter_account_id: Mapped[str | None] = mapped_column(
        ForeignKey("financial_accounts.id"), nullable=True, index=True
    )
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"), nullable=True, index=True)
    # Lot 4b : fournisseur de l'achat/paiement (ligne Supplier persistée à la
    # confirmation). Nullable : la plupart des opérations n'ont pas de
    # fournisseur ; aucun backfill des écritures historiques.
    supplier_id: Mapped[str | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    related_receivable_id: Mapped[str | None] = mapped_column(
        ForeignKey("customer_receivables.id"), nullable=True, index=True
    )
    sale_id: Mapped[str | None] = mapped_column(ForeignKey("sales.id", ondelete="SET NULL"), nullable=True, index=True)
    type: Mapped[TransactionType] = mapped_column(
        SAEnum(TransactionType, name="transaction_type", native_enum=False), nullable=False
    )
    status: Mapped[TransactionStatus] = mapped_column(
        SAEnum(TransactionStatus, name="transaction_status", native_enum=False),
        default=TransactionStatus.CONFIRMED,
        nullable=False,
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="XOF", nullable=False)
    payment_method: Mapped[PaymentMethod] = mapped_column(
        SAEnum(PaymentMethod, name="payment_method", native_enum=False),
        default=PaymentMethod.UNKNOWN,
        nullable=False,
    )
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    source_message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"), nullable=True, index=True)
    # Annulation sécurisée : écriture de reversal liée à l'opération d'origine,
    # qui reste confirmée et historisée.
    reversal_of_id: Mapped[str | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class TransactionCorrection(Base):
    """Historique structuré des corrections d'une opération confirmée.

    La transaction corrigée reste confirmée et reste dans les agrégats : cette
    table conserve l'avant/après, le motif et l'auteur de chaque correction.
    """

    __tablename__ = "transaction_corrections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    transaction_id: Mapped[str] = mapped_column(
        ForeignKey("transactions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    before_json: Mapped[str] = mapped_column(Text, nullable=False)
    after_json: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PendingConfirmation(Base):
    __tablename__ = "pending_confirmations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(64), default="transaction_preview", nullable=False)
    status: Mapped[PendingConfirmationStatus] = mapped_column(
        SAEnum(PendingConfirmationStatus, name="pending_confirmation_status", native_enum=False),
        default=PendingConfirmationStatus.PENDING,
        nullable=False,
    )
    payload: Mapped[str] = mapped_column(Text, nullable=False)  # JSON string
    confirmation_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
