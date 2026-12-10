"""Modèles Super Admin (lot additif) : plans, abonnements entreprise, annonces.

Conçus pour les tests (SQLite) et PostgreSQL: chaînes simples, aucun JSON natif
PG. Les plans sont versionnés par `is_active`; un changement de prix ne modifie
pas les abonnements existants (lien par `plan_code` + `plan_snapshot` texte).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
# noqa: F401  (conservé pour compatibilité des imports historiques)
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_str() -> str:
    return str(uuid4())


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    price_xof: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    period: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    limits_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    features_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    trial_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    def public(self) -> dict:
        try:
            limits = json.loads(self.limits_json or "{}")
        except Exception:
            limits = {}
        try:
            features = json.loads(self.features_json or "[]")
        except Exception:
            features = []
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "price_xof": int(self.price_xof or 0),
            "period": self.period,
            "active": bool(self.is_active),
            "is_active": bool(self.is_active),
            "limits": limits if isinstance(limits, dict) else {},
            "features": features if isinstance(features, list) else [],
            "description": self.description or "",
            "trial_days": int(self.trial_days or 0),
            "version": int(self.version or 1),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class BusinessSubscription(Base):
    """Abonnement d'une entreprise. `source` = manual|trial|comp (jamais payment
    tant qu'aucun prestataire n'est connecté).

    Règle produit : une entreprise ne peut pas avoir deux abonnements « actifs »
    (statuts trial/active/past_due) à la fois. L'unicité est portée par un index
    partiel unique (PostgreSQL et SQLite ; migration 0039) et l'API applique la
    même règle avant insertion pour un message 409 clair.
    """

    __tablename__ = "business_subscriptions"
    __table_args__ = (
        Index(
            "uq_business_subscriptions_active_business",
            "business_id",
            unique=True,
            postgresql_where=text("status IN ('trial','active','past_due')"),
            sqlite_where=text("status IN ('trial','active','past_due')"),
        ),
    )

    # Statuts considérés comme « en cours » pour l'unicité d'abonnement actif.
    ACTIVE_STATUSES = ("trial", "active", "past_due")

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    business_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    plan_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    plan_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="trial", index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    plan_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    amount_xof: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assigned_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    def public(self) -> dict:
        try:
            snap = json.loads(self.plan_snapshot_json or "{}")
        except Exception:
            snap = {}
        return {
            "id": self.id,
            "business_id": self.business_id,
            "plan_id": self.plan_id,
            "plan_code": self.plan_code,
            "plan_name": (snap.get("name") if isinstance(snap, dict) else None),
            "status": self.status,
            "source": self.source,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "current_period_end": self.current_period_end.isoformat() if self.current_period_end else None,
            "amount_xof": int(self.amount_xof or 0),
            "notes": self.notes or "",
        }


class PlatformAnnouncement(Base):
    __tablename__ = "platform_announcements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    target: Mapped[str] = mapped_column(String(64), nullable=False, default="all")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    def public(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "body": self.body,
            "kind": self.kind,
            "target": self.target,
            "status": self.status,
            "created_by_user_id": self.created_by_user_id,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


__all__ = ["SubscriptionPlan", "BusinessSubscription", "PlatformAnnouncement"]
