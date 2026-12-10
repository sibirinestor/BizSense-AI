"""Quotas, estimation de coût et traçabilité des appels IA.

Ce module ne lance aucun appel réseau : il ne fait que lire/écrire les tables
``ai_quotas``, ``ai_prices`` et ``ai_usage_records`` dans la transaction fournie
par l'appelant. Aucun prompt, réponse ou secret n'est persisté.

Les quotas sont mensuels : chaque période possède sa propre ligne, datée en UTC
mais calculée dans un fuseau calendaire explicite. Le mois suivant crée une
nouvelle ligne ; l'historique des compteurs et des usages est conservé.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import case, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ai_usage import AIQuota, AIPrice, AIUsageRecord, quota_period_bounds


class AIQuotaExceeded(RuntimeError):
    code = "quota_exceeded"


# Plafond global de l'application, distinct des quotas par marchand et par
# fonctionnalité. Il est réservable avec ``merchant_id=None`` (clé ``""``).
GLOBAL_QUOTA_FEATURE = "__all__"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def quota_period(
    now: datetime | None = None, tz_name: str | None = None
) -> tuple[datetime, datetime, str]:
    """``(début UTC, fin exclusive UTC, fuseau)`` du mois de ``now``.

    Le fuseau vient de ``tz_name`` ou de la configuration ``ai_quota_timezone``
    (UTC par défaut, repli UTC si la valeur est invalide).
    """
    return quota_period_bounds(now, tz_name)


def _as_decimal(value: Any) -> Decimal:
    """Convertit une valeur numérique (ou ``None``) en ``Decimal``."""
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _carried_limit(
    db: Session, *, merchant_id: str, feature: str, current_start: datetime
) -> int | None:
    """Plafond de la période précédente, pour le report mensuel.

    ``None`` couvre deux cas distincts : aucune période antérieure (quota
    illimité historique) et plafond explicitement illimité. Dans les deux cas
    la nouvelle période reste illimitée, sans jamais réinitialiser ``used``.
    """
    previous = db.execute(
        select(AIQuota)
        .where(
            AIQuota.merchant_id == merchant_id,
            AIQuota.feature == feature,
            AIQuota.period_start < current_start,
        )
        .order_by(AIQuota.period_start.desc())
        .limit(1)
    ).scalar_one_or_none()
    return None if previous is None else previous.limit


def reserve_quota(
    db: Session,
    *,
    merchant_id: str | None,
    feature: str,
    amount: int = 1,
    now: datetime | None = None,
    tz_name: str | None = None,
) -> AIQuota:
    """Réserve ``amount`` appels dans la transaction courante.

    La réservation est un ``UPDATE ... WHERE used + amount <= limit`` : sur
    PostgreSQL la ligne est verrouillée jusqu'à la fin de la transaction, ce qui
    rend la réservation atomique même sous concurrence. ``limit = None`` signifie
    illimité. Si aucune ligne n'existe pour la période courante, une ligne est
    créée en **reconduisant le plafond de la période précédente** : un réglage
    Super Admin ne disparaît donc pas au changement de mois.

    Un changement de mois crée une nouvelle ligne : les compteurs des mois
    précédents sont conservés tels quels, comme les enregistrements d'usage.

    Lève :class:`AIQuotaExceeded` quand la limite de la période courante est
    atteinte. Le quota réservé doit être libéré avec :func:`release_quota`
    quand l'appel n'a finalement pas consommé sa réservation.
    """
    if amount <= 0:
        raise ValueError("amount must be positive")

    key = merchant_id or ""
    feature_key = feature or "unknown"
    start, end, name = quota_period(now=now, tz_name=tz_name)
    db.flush()

    conditions = (
        AIQuota.merchant_id == key,
        AIQuota.feature == feature_key,
        AIQuota.period_start == start,
    )
    reservation = (
        update(AIQuota)
        .where(
            *conditions,
            or_(AIQuota.limit.is_(None), AIQuota.limit >= AIQuota.used + amount),
        )
        .values(used=AIQuota.used + amount, updated_at=utcnow())
    )

    result = db.execute(reservation)
    if result.rowcount:
        db.flush()
        # L'UPDATE incrémente la colonne côté base ; la ligne déjà présente dans
        # la map d'identité peut avoir une valeur périmée. ``populate_existing``
        # garantit que le compteur renvoyé est celui réellement réservé.
        return db.execute(
            select(AIQuota).where(*conditions).execution_options(populate_existing=True)
        ).scalar_one()

    # rowcount == 0 : soit la limite est atteinte, soit la ligne n'existe pas
    # encore pour cette période.
    existing = db.execute(select(AIQuota).where(*conditions)).scalar_one_or_none()
    if existing is not None:
        raise AIQuotaExceeded(f"quota exceeded for merchant={key!r} feature={feature_key!r}")

    quota = AIQuota(
        merchant_id=key,
        feature=feature_key,
        period_start=start,
        period_end=end,
        period_timezone=name,
        limit=_carried_limit(
            db, merchant_id=key, feature=feature_key, current_start=start
        ),
        used=amount,
    )
    try:
        # Un autre thread a pu insérer la ligne entre le SELECT et l'INSERT :
        # le point de sauvegarde permet de réessayer sans annuler la transaction
        # de l'appelant.
        with db.begin_nested():
            db.add(quota)
            db.flush()
    except IntegrityError:
        if quota in db:
            db.expunge(quota)
        result = db.execute(reservation)
        if not result.rowcount:
            raise AIQuotaExceeded(
                f"quota exceeded for merchant={key!r} feature={feature_key!r}"
            ) from None
        db.flush()
        return db.execute(
            select(AIQuota).where(*conditions).execution_options(populate_existing=True)
        ).scalar_one()
    return quota


def release_quota(db: Session, quota: AIQuota, amount: int = 1) -> None:
    """Libère ``amount`` appels réservés, sans descendre sous zéro.

    Accepte une instance détachée (transaction comptable courte) : seul
    l'identifiant est nécessaire, la valeur est relue dans la session fournie.
    """
    if amount <= 0:
        raise ValueError("amount must be positive")
    quota_id = getattr(quota, "id", None)
    if quota_id is None:
        return
    db.execute(
        update(AIQuota)
        .where(AIQuota.id == quota_id)
        .values(
            used=case((AIQuota.used >= amount, AIQuota.used - amount), else_=0),
            updated_at=utcnow(),
        )
    )
    db.flush()
    refreshed = db.get(AIQuota, quota_id)
    if refreshed is not None:
        db.refresh(refreshed)


def set_quota_limit(
    db: Session,
    *,
    merchant_id: str | None,
    feature: str,
    limit: int | None,
    now: datetime | None = None,
) -> AIQuota:
    """Crée ou met à jour le plafond de la période courante, sans réinitialiser ``used``.

    ``limit=None`` signifie illimité. Une limite négative est refusée.
    """
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative or None")

    key = merchant_id or ""
    feature_key = feature or "unknown"
    start, end, name = quota_period(now=now)
    db.flush()

    conditions = (
        AIQuota.merchant_id == key,
        AIQuota.feature == feature_key,
        AIQuota.period_start == start,
    )
    quota = db.execute(select(AIQuota).where(*conditions)).scalar_one_or_none()
    if quota is not None:
        quota.limit = limit
        db.flush()
        return quota

    quota = AIQuota(
        merchant_id=key,
        feature=feature_key,
        period_start=start,
        period_end=end,
        period_timezone=name,
        limit=limit,
        used=0,
    )
    try:
        with db.begin_nested():
            db.add(quota)
            db.flush()
    except IntegrityError:
        # Concurrence : une autre transaction a créé la ligne entre-temps.
        if quota in db:
            db.expunge(quota)
        quota = db.execute(select(AIQuota).where(*conditions)).scalar_one()
        quota.limit = limit
        db.flush()
    return quota


def list_prices(
    db: Session,
    *,
    provider: str | None = None,
    model: str | None = None,
    active_only: bool = False,
    limit: int = 200,
) -> list[AIPrice]:
    """Tarifs versionnés connus, du plus récent au plus ancien.

    Aucun tarif n'est créé ici : la table peut rester vide, auquel cas les
    coûts restent explicitement indisponibles plutôt qu'inventés.
    """
    stmt = select(AIPrice)
    if provider:
        stmt = stmt.where(AIPrice.provider == provider)
    if model:
        stmt = stmt.where(AIPrice.model == model)
    if active_only:
        stmt = stmt.where(AIPrice.is_active.is_(True))
    stmt = stmt.order_by(
        AIPrice.provider, AIPrice.model, AIPrice.effective_from.desc()
    ).limit(max(1, min(int(limit), 500)))
    return list(db.execute(stmt).scalars())


def upsert_price(
    db: Session,
    *,
    provider: str,
    model: str,
    input_price_per_million: Any,
    output_price_per_million: Any,
    cached_price_per_million: Any = None,
    currency: str = "USD",
    effective_from: datetime | None = None,
    pricing_unit: str | None = None,
    unit_price: Any = None,
) -> AIPrice:
    """Publie un nouveau tarif versionné et clôt le précédent.

    Les tarifs ne sont jamais modifiés rétroactivement : un nouveau prix prend
    effet à ``effective_from`` et l'ancien est borné à cette date. Les lignes
    d'usage déjà enregistrées conservent le montant calculé au moment de l'appel.
    """
    provider_key = (provider or "").strip()
    model_key = (model or "").strip()
    if not provider_key or not model_key:
        raise ValueError("provider and model are required")
    currency_key = (currency or "USD").strip().upper()
    if not currency_key or len(currency_key) > 8:
        raise ValueError("invalid currency")
    unit_key = (pricing_unit or "per_million_tokens").strip() or "per_million_tokens"
    if unit_key not in {"per_million_tokens", "per_minute_audio", "per_call"}:
        raise ValueError(f"unsupported pricing_unit: {unit_key!r}")
    unit_amount = None if unit_price is None else _as_decimal(unit_price)
    if unit_amount is not None and unit_amount < 0:
        raise ValueError("prices must be non-negative")

    start = effective_from or utcnow()
    input_price = _as_decimal(input_price_per_million)
    output_price = _as_decimal(output_price_per_million)
    cached_price = (
        None
        if cached_price_per_million is None
        else _as_decimal(cached_price_per_million)
    )
    for value in (input_price, output_price, cached_price):
        if value is not None and value < 0:
            raise ValueError("prices must be non-negative")

    db.flush()
    previous = db.execute(
        select(AIPrice)
        .where(
            AIPrice.provider == provider_key,
            AIPrice.model == model_key,
            AIPrice.is_active.is_(True),
        )
        .order_by(AIPrice.effective_from.desc())
    ).scalars()
    for row in previous:
        if row.effective_from is not None and row.effective_from >= start:
            start = row.effective_from
        row.is_active = False
        row.effective_to = start

    existing = db.execute(
        select(AIPrice).where(
            AIPrice.provider == provider_key,
            AIPrice.model == model_key,
            AIPrice.effective_from == start,
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.input_price_per_million = input_price
        existing.output_price_per_million = output_price
        existing.cached_price_per_million = cached_price
        existing.currency = currency_key
        if hasattr(existing, "pricing_unit"):
            existing.pricing_unit = unit_key
            existing.unit_price = unit_amount
        existing.is_active = True
        existing.effective_to = None
        db.flush()
        return existing

    price = AIPrice(
        provider=provider_key,
        model=model_key,
        input_price_per_million=input_price,
        output_price_per_million=output_price,
        cached_price_per_million=cached_price,
        currency=currency_key,
        pricing_unit=unit_key,
        unit_price=unit_amount,
        is_active=True,
        effective_from=start,
        effective_to=None,
    )
    db.add(price)
    db.flush()
    return price


def estimate_cost(
    db: Session,
    *,
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_tokens: int | None = None,
) -> tuple[Decimal | None, str | None]:
    """Renvoie ``(coût estimé, devise)`` d'après le tarif actif le plus récent.

    Les prix sont exprimés pour un million de tokens. Les tokens en cache sont
    facturés au tarif cache dédié (ou au tarif input s'il n'y en a pas), et sont
    soustraits de l'input facturé afin de ne jamais les compter deux fois. Sans
    tarif actif, renvoie ``(None, None)`` : l'appel est tracé sans coût plutôt
    que de bloquer la fonctionnalité.
    """
    db.flush()
    now = utcnow()
    price = db.execute(
        select(AIPrice)
        .where(
            AIPrice.provider == provider,
            AIPrice.model == model,
            AIPrice.is_active.is_(True),
            AIPrice.effective_from <= now,
            or_(AIPrice.effective_to.is_(None), AIPrice.effective_to > now),
        )
        .order_by(AIPrice.effective_from.desc(), AIPrice.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if price is None:
        return None, None

    input_count = max(0, int(input_tokens or 0))
    output_count = max(0, int(output_tokens or 0))
    cached_count = min(max(0, int(cached_tokens or 0)), input_count)
    billable_input = input_count - cached_count

    input_price = _as_decimal(price.input_price_per_million)
    output_price = _as_decimal(price.output_price_per_million)
    cached_price = (
        input_price
        if price.cached_price_per_million is None
        else _as_decimal(price.cached_price_per_million)
    )
    million = Decimal("1000000")
    cost = (
        Decimal(billable_input) * input_price
        + Decimal(cached_count) * cached_price
        + Decimal(output_count) * output_price
    ) / million
    return cost, price.currency


def record_usage(
    db: Session,
    *,
    provider: str,
    model: str,
    access_provider: str | None = None,
    model_provider: str | None = None,
    merchant_id: str | None = None,
    user_id: str | None = None,
    feature: str = "unknown",
    call_type: str = "llm",
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
    cached_tokens: int | None = None,
    estimated_cost=None,
    currency: str | None = None,
    latency_ms: int | None = None,
    status: str = "success",
    measurement: str | None = None,
    token_measurement: str = "unavailable",
    cost_kind: str = "unavailable",
    actual_cost=None,
    billing_reference: str | None = None,
    provider_request_id: str | None = None,
    correlation_id: str | None = None,
) -> AIUsageRecord:
    """Persiste une ligne d'usage dans la transaction de l'appelant.

    Seules des métadonnées sont stockées : aucun prompt, aucune réponse, aucun
    en-tête d'autorisation. ``measurement`` reste un miroir de ``cost_kind`` ;
    l'ancien paramètre ``measurement`` est accepté comme alias pour les appelants
    historiques qui ne connaissent pas encore ``cost_kind``. Le coût transmis
    doit déjà avoir été calculé par :func:`estimate_cost` (ou mesuré côté
    fournisseur).
    """
    if cost_kind == "unavailable" and measurement and measurement != "unavailable":
        cost_kind = measurement

    record = AIUsageRecord(
        provider=provider,
        model=model,
        # Accès (passerelle) et éditeur du modèle : deux axes distincts, tracés
        # séparément de `provider` pour la facturation et le diagnostic.
        access_provider=access_provider or provider,
        model_provider=model_provider,
        merchant_id=merchant_id,
        user_id=user_id,
        feature=feature,
        call_type=call_type,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        cached_tokens=cached_tokens,
        estimated_cost=estimated_cost,
        currency=currency,
        latency_ms=latency_ms,
        status=status,
        measurement=cost_kind,
        token_measurement=token_measurement,
        cost_kind=cost_kind,
        actual_cost=actual_cost,
        billing_reference=billing_reference,
        provider_request_id=provider_request_id,
        correlation_id=correlation_id,
    )
    db.add(record)
    db.flush()
    return record


__all__ = [
    "AIQuotaExceeded",
    "GLOBAL_QUOTA_FEATURE",
    "estimate_cost",
    "list_prices",
    "quota_period",
    "record_usage",
    "release_quota",
    "reserve_quota",
    "set_quota_limit",
    "upsert_price",
]
