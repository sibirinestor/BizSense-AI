from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.enums import UserRole


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_str() -> str:
    return str(uuid4())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # Aligné sur la migration 0011 : unicité réelle en base (plusieurs NULL
        # restent autorisés). Si des doublons historiques ont empêché la création
        # de l'index en production, le contrôle applicatif reste la référence.
        Index("uq_users_phone_e164", "phone_e164", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    phone_number: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    # Unicité appliquée en migration quand aucun doublon historique n'est détecté.
    phone_e164: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    # Destination en attente ; l'ancien e-mail/numéro reste actif jusqu'à validation OTP.
    pending_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pending_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(
            UserRole,
            name="user_role",
            native_enum=False,
            values_callable=lambda enum: [member.value for member in enum],
        ),
        default=UserRole.MERCHANT_OWNER,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    phone_verification_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Numéro effectivement prouvé : une preuve ne se transfère jamais à un
    # autre numéro si le compte change de numéro plus tard.
    phone_verified_e164: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Incrémenté à chaque logout / révocation : un token admin porte la version
    # attendue et devient invalide dès que cette valeur change.
    admin_token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Vérification de session marchand : incrémentation = révocation de tous les JWT marchands.
    auth_token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Nonce courant de vérification e-mail, à usage unique et lié au mail courant.
    verification_nonce: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # MFA TOTP pour les comptes de la plateforme. Les codes de récupération
    # sont stockés uniquement sous forme d'empreintes.
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")
    mfa_secret: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Secret en attente : une rotation ne remplace le secret actif qu'après
    # preuve du nouveau code TOTP, sinon une session volée pourrait couper
    # l'accès du titulaire avant même d'avoir activé le nouveau facteur.
    mfa_pending_secret: Mapped[str | None] = mapped_column(String(128), nullable=True)
    mfa_recovery_codes_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    preferred_locale: Mapped[str | None] = mapped_column(String(8), nullable=True)
    consent_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    businesses: Mapped[list["Business"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    whatsapp_identities: Mapped[list["WhatsAppIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def phone_verified(self) -> bool:
        """Vrai seulement si une preuve a été enregistrée pour ce numéro."""
        return bool(
            self.phone_e164
            and self.phone_verified_at
            and self.phone_verification_method
            and self.phone_verified_e164 == self.phone_e164
        )


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160), default="Mon commerce")
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Secteur d'activité déclaré à l'inscription (facultatif, jamais déduit).
    sector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Lome", nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="XOF", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    owner: Mapped["User"] = relationship(back_populates="businesses")
    whatsapp_identities: Mapped[list["WhatsAppIdentity"]] = relationship(
        back_populates="business", cascade="all, delete-orphan"
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="business", cascade="all, delete-orphan"
    )


class WhatsAppIdentity(Base):
    __tablename__ = "whatsapp_identities"
    __table_args__ = (
        UniqueConstraint("wa_id", "phone_number_id", name="uq_whatsapp_identity_wa_phone"),
        UniqueConstraint("wa_id_e164", "phone_number_id", name="uq_whatsapp_identity_wa_e164_phone"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    wa_id: Mapped[str] = mapped_column(String(32), index=True)
    wa_id_e164: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    phone_number_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    display_phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    verification_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="whatsapp_identities")
    business: Mapped["Business"] = relationship(back_populates="whatsapp_identities")


class WhatsAppLinkCode(Base):
    """Code temporaire à usage unique pour lier un numéro WhatsApp vérifié.

    Le code en clair n'est jamais stocké : seule son empreinte SHA-256 est
    conservée. Le code expire et ne peut être consommé qu'une seule fois.
    """

    __tablename__ = "whatsapp_link_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    business_id: Mapped[str] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class IdentityPhoneConflict(Base):
    """Conflit d'identité téléphonique détecté, sans résolution automatique.

    Aucune fusion, aucune réattribution, aucune suppression automatique.
    """

    __tablename__ = "identity_phone_conflicts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    conflict_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    phone_e164: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    whatsapp_identity_id: Mapped[str | None] = mapped_column(
        ForeignKey("whatsapp_identities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    business_id: Mapped[str | None] = mapped_column(
        ForeignKey("businesses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancialAccount(Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (
        # Un commerce ne peut avoir qu'un compte par type (cash, mobile_money).
        # Protection en base contre deux créations concurrentes.
        UniqueConstraint(
            "business_id", "account_type", name="uq_financial_account_business_type"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False)  # cash, mobile_money
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="XOF", nullable=False)
    opening_balance: Mapped[int] = mapped_column(default=0, nullable=False)
    # Date à laquelle le solde initial devient valable. NULL conserve le
    # comportement historique (solde initial valable sur tout l'historique)
    # pour les comptes créés avant l'introduction de ce champ, ou lorsque
    # l'appelant ne fournit pas de date d'effet explicite.
    opening_balance_effective_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_balance: Mapped[int] = mapped_column(default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


from app.models.conversation import Conversation  # noqa: E402
