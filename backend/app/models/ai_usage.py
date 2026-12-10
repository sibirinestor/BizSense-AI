"""Traçabilité des appels IA, quotas et tarifs versionnés.

Aucune donnée de prompt, de réponse ou de secret n'est stockée ici : seules
les métadonnées nécessaires à la facturation, au diagnostic et au contrôle des
quotas. Les identifiants marchand/utilisateur sont des références souples
(pas de contrainte de clé étrangère) afin qu'un appel système puisse être
tracé même quand l'objet métier n'existe plus (ou n'a jamais été créé).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, DateTime, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_str() -> str:
    return str(uuid4())


def quota_timezone_name(tz_name: str | None = None) -> str:
    """Nom de fuseau configuré pour les périodes de quota.

    ``tz_name`` (utilisé par les tests) est prioritaire sur la configuration.
    Un fuseau inconnu ou vide retombe sur UTC : un quota ne doit jamais
    empêcher un appel à cause d'une valeur de configuration invalide.
    """
    raw = tz_name if tz_name is not None else getattr(get_settings(), "ai_quota_timezone", "UTC")
    name = str(raw or "UTC").strip() or "UTC"
    try:
        ZoneInfo(name)
    except Exception:
        return "UTC"
    return name


def quota_period_bounds(
    now: datetime | None = None, tz_name: str | None = None
) -> tuple[datetime, datetime, str]:
    """Début UTC du mois courant, début UTC du mois suivant et fuseau utilisé.

    Le mois calendaire est calculé dans le fuseau configuré puis converti en
    UTC. La fin est exclusive, ce qui permet de changer de période sans jamais
    réinitialiser ni supprimer les lignes des mois précédents.
    """
    name = quota_timezone_name(tz_name)
    zone = ZoneInfo(name)
    current = now if now is not None else utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    local = current.astimezone(zone)
    start_local = datetime(local.year, local.month, 1, tzinfo=zone)
    if local.month == 12:
        end_local = datetime(local.year + 1, 1, 1, tzinfo=zone)
    else:
        end_local = datetime(local.year, local.month + 1, 1, tzinfo=zone)
    return (
        start_local.astimezone(timezone.utc),
        end_local.astimezone(timezone.utc),
        name,
    )


def quota_period_now_start() -> datetime:
    """Factory ORM : début UTC de la période courante."""
    return quota_period_bounds()[0]


def quota_period_now_end() -> datetime:
    """Factory ORM : fin exclusive UTC de la période courante."""
    return quota_period_bounds()[1]


def quota_period_default_timezone() -> str:
    """Factory ORM : fuseau de la période courante."""
    return quota_period_bounds()[2]


class AIUsageRecord(Base):
    """Un appel IA termine (succès ou échec), sans contenu sensible."""

    __tablename__ = "ai_usage_records"
    __table_args__ = (
        Index("ix_ai_usage_records_merchant_created", "merchant_id", "created_at"),
        Index("ix_ai_usage_records_user_created", "user_id", "created_at"),
        Index("ix_ai_usage_records_provider_model_created", "provider", "model", "created_at"),
        Index("ix_ai_usage_records_feature_created", "feature", "created_at"),
        Index("ix_ai_usage_records_correlation_id", "correlation_id"),
        Index("ix_ai_usage_records_provider_request_id", "provider_request_id"),
        Index("ix_ai_usage_records_billing_reference", "billing_reference"),
        Index("ix_ai_usage_records_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    access_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    merchant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    feature: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    call_type: Mapped[str] = mapped_column(String(16), nullable=False, default="llm")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="success")
    # ``measurement`` est conservé pour compatibilité et reste un miroir exact
    # de ``cost_kind`` (reported/estimated/unavailable côté tokens).
    measurement: Mapped[str] = mapped_column(String(16), nullable=False, default="estimated")
    token_measurement: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unavailable"
    )  # reported | estimated | unavailable
    cost_kind: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unavailable"
    )  # unavailable | estimated | actual
    actual_cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    # Devise du coût réel, distincte de ``currency`` (celle du coût estimé) afin
    # qu'un montant facturé dans une autre devise n'écrase jamais l'estimation.
    actual_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    audio_duration_seconds: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    billing_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AIQuota(Base):
    """Compteur de quota par marchand, fonctionnalité et mois calendaire.

    ``merchant_id = ""`` représente le quota global (appels sans marchand) et
    ``feature = "__all__"`` le plafond global de l'application (réservable avec
    ``merchant_id=None``). ``limit = None`` signifie illimité.

    Une nouvelle ligne est créée à chaque période : les compteurs des mois
    précédents ne sont jamais remis à zéro ni supprimés, et les lignes
    d'usage restent intactes.
    """

    __tablename__ = "ai_quotas"
    __table_args__ = (
        UniqueConstraint(
            "merchant_id", "feature", "period_start", name="uq_ai_quotas_merchant_feature_period"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    merchant_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    feature: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    period_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=quota_period_now_start
    )
    period_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=quota_period_now_end
    )
    period_timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=quota_period_default_timezone
    )
    limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Archivage logique après la fenêtre de rétention : la ligne et son
    # historique restent en base, elle n'est simplement plus présentée comme
    # une période récente par la maintenance. Aucune suppression n'a lieu.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AIPrice(Base):
    """Tarif versionné d'un modèle.

    ``pricing_unit = "per_million_tokens"`` (défaut) : les prix input/output/
    cache sont exprimés pour un million de tokens. ``pricing_unit =
    "per_minute_audio"`` : ``unit_price`` est le prix par minute d'audio
    transcrit (les prix par million restent alors à 0 et sont ignorés).
    ``pricing_unit = "per_call"`` : ``unit_price`` est le prix par appel.
    Aucun tarif n'existe par défaut : les coûts restent indisponibles tant
    qu'un Super Admin n'a pas publié de grille réelle.
    """

    __tablename__ = "ai_prices"
    __table_args__ = (
        UniqueConstraint(
            "provider", "model", "effective_from", name="uq_ai_prices_provider_model_effective_from"
        ),
        Index("ix_ai_prices_effective", "provider", "model", "is_active", "effective_from"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    input_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    output_price_per_million: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    # Cached input : None = même prix que l'input normal (pas de remise).
    cached_price_per_million: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    pricing_unit: Mapped[str] = mapped_column(
        String(32), nullable=False, default="per_million_tokens", server_default="per_million_tokens"
    )
    # Prix par unité tarifaire pour per_minute_audio / per_call (None = le
    # mode par minute/appel n'a pas de prix publié : coût indisponible).
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AIBudget(Base):
    """Budget financier mensuel complémentaire aux quotas d'appels.

    Les montants sont conservés dans la devise configurée par l'administrateur.
    Aucune conversion implicite n'est effectuée : un budget n'est appliqué qu'aux
    coûts exprimés dans la même devise. ``limit_amount = None`` signifie aucun
    budget (contrôle désactivé pour ce périmètre).
    """

    __tablename__ = "ai_budgets"
    __table_args__ = (
        UniqueConstraint(
            "scope_type",
            "merchant_id",
            "feature",
            "period_start",
            name="uq_ai_budgets_scope_period",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False, default="global")
    merchant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    feature: Mapped[str | None] = mapped_column(String(64), nullable=True)
    period_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=quota_period_now_start
    )
    period_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=quota_period_now_end
    )
    period_timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=quota_period_default_timezone
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    limit_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    consumed_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    reserved_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    warning_threshold_percent: Mapped[int] = mapped_column(
        Integer, nullable=False, default=70
    )
    critical_threshold_percent: Mapped[int] = mapped_column(
        Integer, nullable=False, default=90
    )
    block_on_exceed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AIBudgetReservation(Base):
    """Réservation idempotente d'un budget IA.

    Une ligne est créée lors de ``reserve_budget`` et transitionne une seule
    fois vers ``regularized``, ``released`` ou ``expired``. Les transitions
    sont atomiques (``UPDATE ... WHERE status='reserved'``) afin qu'une même
    réservation ne puisse jamais être réglée deux fois, même en concurrence.
    """

    __tablename__ = "ai_budget_reservations"
    __table_args__ = (
        Index("ix_ai_budget_reservations_budget_status", "budget_id", "status"),
        Index("ix_ai_budget_reservations_created", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    budget_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False, default="global")
    merchant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    feature: Mapped[str | None] = mapped_column(String(64), nullable=True)
    period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    amount_reserved: Mapped[Decimal] = mapped_column(
        Numeric(20, 8), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="reserved")
    consumed_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    regularized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


__all__ = ["AIUsageRecord", "AIQuota", "AIPrice", "AIBudget", "AIBudgetReservation"]
