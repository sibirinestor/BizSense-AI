"""Codes de preuve de possession téléphonique.

Seule l'empreinte HMAC du code est stockée. Aucun code en clair, ni en base,
ni dans les journaux. Aucune fusion ni association automatique de compte.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def uuid_str() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PhoneVerificationCode(Base):
    __tablename__ = "phone_verification_codes"
    __table_args__ = (
        Index("ix_phone_verification_codes_user_purpose", "user_id", "purpose"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Numéro visé au moment de l'émission : un code ne peut jamais vérifier un
    # autre numéro que celui pour lequel il a été envoyé.
    phone_e164: Mapped[str] = mapped_column(String(32), nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False, default="verify_phone")
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="whatsapp")
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
