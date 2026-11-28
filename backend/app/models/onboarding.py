"""Inscription WhatsApp-first : sessions et liens d'accès personnels.

Deux objets distincts, jamais confondus avec les objets métier :

- ``WhatsAppOnboardingSession`` : l'état d'une inscription en cours. Aucun
  compte, aucun commerce ni aucune conversation métier n'existe tant que le
  consentement explicite **et** la confirmation finale ne sont pas recueillis.
- ``WhatsAppAccessLink`` : un lien personnel, à usage unique, qui ouvre la page
  de première connexion Web. Seule son empreinte SHA-256 est stockée ; le lien
  ne donne jamais de session à lui seul (un code OTP reste obligatoire).

Aucune donnée sensible (code, lien en clair) n'est persistée.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class OnboardingState(str):
    """États d'une session d'inscription WhatsApp."""

    AWAITING_BUSINESS_NAME = "awaiting_business_name"
    AWAITING_SECTOR = "awaiting_sector"
    AWAITING_CITY = "awaiting_city"
    AWAITING_CONSENT = "awaiting_consent"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


ACTIVE_ONBOARDING_STATES = frozenset(
    {
        OnboardingState.AWAITING_BUSINESS_NAME,
        OnboardingState.AWAITING_SECTOR,
        OnboardingState.AWAITING_CITY,
        OnboardingState.AWAITING_CONSENT,
        OnboardingState.AWAITING_CONFIRMATION,
    }
)


def uuid_str() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WhatsAppOnboardingSession(Base):
    __tablename__ = "whatsapp_onboarding_sessions"
    __table_args__ = (
        # Une seule ligne par identité WhatsApp : une reprise réutilise la ligne
        # au lieu d'empiler des sessions concurrentes pour le même numéro.
        UniqueConstraint("wa_id", "phone_number_id", name="uq_whatsapp_onboarding_wa_phone"),
        # En SQL, NULL n'est jamais égal à NULL : la contrainte ci-dessus
        # n'empêche donc pas deux sessions sans phone_number_id (simulateur,
        # webhook incomplet). Cet index partiel ferme cette brèche.
        Index(
            "uq_whatsapp_onboarding_wa_without_phone_number_id",
            "wa_id",
            unique=True,
            sqlite_where=text("phone_number_id IS NULL"),
            postgresql_where=text("phone_number_id IS NULL"),
        ),
        Index("ix_whatsapp_onboarding_state", "state"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    wa_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    wa_id_e164: Mapped[str | None] = mapped_column(String(32), nullable=True)
    phone_number_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str] = mapped_column(
        String(32), nullable=False, default=OnboardingState.AWAITING_BUSINESS_NAME
    )
    sender_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    business_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    consent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    consent_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consent_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    final_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    completed_business_id: Mapped[str | None] = mapped_column(
        ForeignKey("businesses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    failure_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    # Plafond absolu : 7 jours après le début, quelle que soit l'activité.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WhatsAppAccessLink(Base):
    """Lien personnel d'accès Web, à usage unique et à durée courte."""

    __tablename__ = "whatsapp_access_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # ``unique=True`` crée déjà l'index nécessaire à la recherche : un index
    # supplémentaire serait redondant et coûteux en écriture.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False, default="first_login")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="whatsapp_onboarding")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


# Import tardif : évite un cycle au chargement des modèles.
from app.models.merchant import Business, User  # noqa: E402,F401
