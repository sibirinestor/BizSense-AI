"""Demandes de vérification OTP communes (e-mail + WhatsApp).

Sécurité :
- Aucun code en clair n'est stocké ; seule une empreinte HMAC-SHA256 du code,
  liée au contexte (canal, objet, destination) et à l'identifiant de la
  vérification, est persistée.
- Aucune adresse e-mail ni numéro de téléphone en clair : seule une empreinte
  de destination et une forme masquée sont conservées.
- L'adresse IP n'est jamais stockée en clair ; une empreinte est utilisée pour
  le rate limiting partagé.
- Chaque canal est séparé ; un code e-mail ne peut jamais valider WhatsApp.
- La protection contre les rejeux et les concurrences repose sur la base de
  données (``SELECT ... FOR UPDATE`` + ``UPDATE ... WHERE status='pending'``).
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def uuid_str() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Canaux de vérification.
CHANNEL_EMAIL = "email"
CHANNEL_WHATSAPP = "whatsapp"
VERIFICATION_CHANNELS = frozenset({CHANNEL_EMAIL, CHANNEL_WHATSAPP})

# Objets de vérification.
PURPOSE_VERIFY_CHANNEL = "verify_channel"
PURPOSE_LOGIN = "login"
PURPOSE_CHANGE_EMAIL = "change_email"
PURPOSE_CHANGE_PHONE = "change_phone"
VERIFICATION_PURPOSES = frozenset(
    {PURPOSE_VERIFY_CHANNEL, PURPOSE_LOGIN, PURPOSE_CHANGE_EMAIL, PURPOSE_CHANGE_PHONE}
)

# États.
STATUS_PENDING = "pending"
STATUS_VERIFIED = "verified"
STATUS_EXPIRED = "expired"
STATUS_LOCKED = "locked"
STATUS_CANCELLED = "cancelled"
VERIFICATION_STATUSES = frozenset(
    {STATUS_PENDING, STATUS_VERIFIED, STATUS_EXPIRED, STATUS_LOCKED, STATUS_CANCELLED}
)

DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_TTL_SECONDS = 300
DEFAULT_RESEND_DELAY_SECONDS = 60


class VerificationRequest(Base):
    __tablename__ = "verification_requests"
    __table_args__ = (
        CheckConstraint(
            "channel IN ('email','whatsapp')", name="ck_verification_requests_channel"
        ),
        CheckConstraint(
            "status IN ('pending','verified','expired','locked','cancelled')",
            name="ck_verification_requests_status",
        ),
        CheckConstraint(
            "purpose IN ('verify_channel','login','change_email','change_phone')",
            name="ck_verification_requests_purpose",
        ),
        CheckConstraint(
            "(purpose <> 'change_email' OR channel = 'email') "
            "AND (purpose <> 'change_phone' OR channel = 'whatsapp')",
            name="ck_verification_requests_purpose_channel",
        ),
        CheckConstraint("attempts >= 0", name="ck_verification_requests_attempts_nonneg"),
        CheckConstraint(
            "max_attempts BETWEEN 1 AND 5",
            name="ck_verification_requests_max_attempts_cap",
        ),
        CheckConstraint(
            "attempts <= max_attempts", name="ck_verification_requests_attempts_le_max"
        ),
        CheckConstraint(
            "expires_at > created_at", name="ck_verification_requests_expiry_order"
        ),
        CheckConstraint(
            "last_sent_at >= created_at", name="ck_verification_requests_sent_order"
        ),
        CheckConstraint(
            "resend_available_at >= last_sent_at",
            name="ck_verification_requests_resend_order",
        ),
        CheckConstraint(
            "length(otp_hash) = 64", name="ck_verification_requests_otp_hash_len"
        ),
        CheckConstraint(
            "length(destination_hash) = 64",
            name="ck_verification_requests_destination_hash_len",
        ),
        Index(
            "ix_verification_requests_user_channel_status",
            "user_id",
            "channel",
            "status",
        ),
        Index("ix_verification_requests_destination", "destination_hash", "created_at"),
        Index("ix_verification_requests_ip", "ip_hash", "created_at"),
        Index("ix_verification_requests_created", "created_at"),
        Index("ix_verification_requests_expires", "expires_at"),
        Index(
            "uq_verification_requests_active_pending",
            "user_id",
            "channel",
            "purpose",
            "destination_hash",
            unique=True,
            postgresql_where=text("status = 'pending' AND user_id IS NOT NULL"),
            sqlite_where=text("status = 'pending' AND user_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False, default=PURPOSE_VERIFY_CHANNEL)
    # Empreinte de destination normalisée ; jamais l'e-mail/téléphone en clair.
    destination_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    destination_masked: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Empreinte IP (jamais l'IP en clair) pour le rate limiting partagé.
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Empreinte HMAC-SHA256 du code, liée à id + canal + objet + destination.
    otp_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=STATUS_PENDING)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=DEFAULT_MAX_ATTEMPTS
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resend_available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
