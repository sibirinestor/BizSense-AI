"""Budgets financiers mensuels complémentaires aux quotas d'appels IA.

Ce module ne lance aucun appel réseau. Il lit et écrit la table ``ai_budgets``
dans la transaction fournie par l'appelant. Les montants restent dans la devise
configurée par l'administrateur ; aucune conversion implicite n'est effectuée.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from typing import Any

from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ai_usage import AIBudget, AIBudgetReservation, quota_period_bounds


class AIBudgetExceeded(RuntimeError):
    code = "budget_exceeded"


class AIBudgetCurrencyMismatch(RuntimeError):
    code = "budget_currency_mismatch"


def utcnow() -> datetime:
    from datetime import timezone

    return datetime.now(timezone.utc)


def _as_decimal(value: Any) -> Decimal:
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _period(now=None, tz_name=None):
    return quota_period_bounds(now, tz_name)


def _carried_budget(db, scope_type, merchant_id, feature, current_start):
    previous = db.execute(
        select(AIBudget)
        .where(
            AIBudget.scope_type == scope_type,
            AIBudget.merchant_id == merchant_id,
            AIBudget.feature == feature,
            AIBudget.period_start < current_start,
        )
        .order_by(AIBudget.period_start.desc())
        .limit(1)
    ).scalar_one_or_none()
    return previous


def _attach_reservation(db, budget, reservation_key, amount, currency, scope, merchant_id, feature, start, end):
    if db is None or budget is None:
        return
    existing = db.execute(
        select(AIBudgetReservation).where(AIBudgetReservation.id == reservation_key)
    ).scalar_one_or_none()
    if existing is not None:
        setattr(budget, "reservation_id", reservation_key)
        return
    reservation = AIBudgetReservation(
        id=reservation_key,
        budget_id=getattr(budget, "id", None),
        scope_type=scope,
        merchant_id=merchant_id,
        feature=feature,
        period_start=start,
        period_end=end,
        amount_reserved=_as_decimal(amount) if amount is not None else Decimal("0"),
        currency=(currency or "USD").strip().upper(),
        status="reserved",
    )
    try:
        with db.begin_nested():
            db.add(reservation)
            db.flush()
    except IntegrityError:
        pass
    setattr(budget, "reservation_id", reservation_key)


def set_budget(
    db: Session,
    *,
    scope_type: str,
    merchant_id: str | None = None,
    feature: str | None = None,
    limit_amount: Any = None,
    currency: str = "USD",
    warning_threshold_percent: int = 70,
    critical_threshold_percent: int = 90,
    block_on_exceed: bool = True,
    now: datetime | None = None,
) -> AIBudget:
    scope = (scope_type or "global").strip().lower()
    if db is None:
        return None
    if scope not in {"global", "merchant", "feature"}:
        raise ValueError("invalid scope_type")
    if scope == "global":
        merchant_id = None
        feature = None
    elif scope == "merchant":
        feature = None
    elif scope == "feature":
        merchant_id = None

    key_merchant = merchant_id or None
    key_feature = feature or None
    currency_key = (currency or "USD").strip().upper()
    if not currency_key or len(currency_key) > 8:
        raise ValueError("invalid currency")
    if limit_amount is not None:
        limit_amount = _as_decimal(limit_amount)
        if limit_amount < 0:
            raise ValueError("limit must be non-negative or None")
    warning_threshold_percent = max(1, min(int(warning_threshold_percent or 70), 100))
    critical_threshold_percent = max(
        warning_threshold_percent, min(int(critical_threshold_percent or 90), 100)
    )

    start, end, name = _period(now=now)
    db.flush()
    conditions = (
        AIBudget.scope_type == scope,
        AIBudget.merchant_id == key_merchant,
        AIBudget.feature == key_feature,
        AIBudget.period_start == start,
    )
    budget = db.execute(select(AIBudget).where(*conditions)).scalar_one_or_none()
    if budget is not None:
        budget.limit_amount = limit_amount
        budget.currency = currency_key
        budget.warning_threshold_percent = warning_threshold_percent
        budget.critical_threshold_percent = critical_threshold_percent
        budget.block_on_exceed = bool(block_on_exceed)
        db.flush()
        return budget

    carried = _carried_budget(db, scope, key_merchant, key_feature, start)
    budget = AIBudget(
        scope_type=scope,
        merchant_id=key_merchant,
        feature=key_feature,
        period_start=start,
        period_end=end,
        period_timezone=name,
        currency=currency_key,
        limit_amount=limit_amount,
        consumed_amount=Decimal("0"),
        reserved_amount=Decimal("0"),
        warning_threshold_percent=warning_threshold_percent,
        critical_threshold_percent=critical_threshold_percent,
        block_on_exceed=bool(block_on_exceed),
    )
    if carried is not None:
        # L'administrateur qui fixe explicitement None désactive le contrôle
        # pour cette période ; on n'hérite pas du plafond précédent.
        budget.currency = currency_key or carried.currency
        budget.warning_threshold_percent = warning_threshold_percent
        budget.critical_threshold_percent = critical_threshold_percent
    try:
        with db.begin_nested():
            db.add(budget)
            db.flush()
    except IntegrityError:
        if budget in db:
            db.expunge(budget)
        budget = db.execute(select(AIBudget).where(*conditions)).scalar_one()
        budget.limit_amount = limit_amount
        budget.currency = currency_key
        budget.warning_threshold_percent = warning_threshold_percent
        budget.critical_threshold_percent = critical_threshold_percent
        budget.block_on_exceed = bool(block_on_exceed)
        db.flush()
    return budget


def reserve_budget(
    db: Session,
    *,
    scope_type: str,
    merchant_id: str | None = None,
    feature: str | None = None,
    amount: Any,
    currency: str,
    now: datetime | None = None,
    reservation_id: str | None = None,
) -> AIBudget | None:
    """Réserve un montant estimé. Renvoie None si aucun budget n'est configuré.

    Un identifiant de réservation unique est généré (ou réutilisé s'il est
    fourni) et rattaché à la ligne ``AIBudget`` renvoyée via l'attribut
    transitoire ``reservation_id``.
    """
    if db is None:
        return None
    reservation_key = (reservation_id or "").strip() or str(uuid4())
    scope = (scope_type or "global").strip().lower()
    key_merchant = merchant_id if scope == "merchant" else None
    key_feature = feature if scope == "feature" else None
    if scope == "global":
        key_merchant = None
        key_feature = None

    amount_decimal = None if amount is None else _as_decimal(amount)
    if amount_decimal is not None and amount_decimal < 0:
        amount_decimal = Decimal("0")

    start, end, name = _period(now=now)
    db.flush()
    conditions = (
        AIBudget.scope_type == scope,
        AIBudget.merchant_id == key_merchant,
        AIBudget.feature == key_feature,
        AIBudget.period_start == start,
    )
    if amount_decimal is None:
        existing = db.execute(select(AIBudget).where(*conditions)).scalar_one_or_none()
        if existing is None:
            carried = _carried_budget(db, scope, key_merchant, key_feature, start)
            if carried is None or carried.limit_amount is None:
                return None
            raise AIBudgetExceeded("budget cost unavailable")
        if existing.limit_amount is None:
            _attach_reservation(db, existing, reservation_key, None, currency, scope, key_merchant, key_feature, start, end)
            return existing
        if existing.currency != (currency or "").strip().upper():
            raise AIBudgetCurrencyMismatch("budget currency mismatch")
        raise AIBudgetExceeded("budget cost unavailable")

    reservation = (
        update(AIBudget)
        .where(
            *conditions,
            AIBudget.limit_amount.is_not(None),
            AIBudget.currency == (currency or "").strip().upper(),
            AIBudget.consumed_amount + AIBudget.reserved_amount + (amount_decimal or Decimal("0"))
            <= AIBudget.limit_amount,
        )
        .values(
            reserved_amount=AIBudget.reserved_amount + (amount_decimal or Decimal("0")),
            updated_at=utcnow(),
        )
    )

    result = db.execute(reservation)
    if result.rowcount:
        db.flush()
        budget = db.execute(
            select(AIBudget).where(*conditions).execution_options(populate_existing=True)
        ).scalar_one()
        _attach_reservation(db, budget, reservation_key, amount_decimal, currency, scope, key_merchant, key_feature, start, end)
        return budget

    existing = db.execute(select(AIBudget).where(*conditions)).scalar_one_or_none()
    if existing is None:
        carried = _carried_budget(db, scope, key_merchant, key_feature, start)
        if carried is None or carried.limit_amount is None:
            return None
        if amount_decimal is None:
            raise AIBudgetExceeded("budget cost unavailable")
        if carried.limit_amount is not None and amount_decimal > carried.limit_amount:
            raise AIBudgetExceeded("budget exceeded")
        budget = AIBudget(
            scope_type=scope,
            merchant_id=key_merchant,
            feature=key_feature,
            period_start=start,
            period_end=end,
            period_timezone=name,
            currency=carried.currency,
            limit_amount=carried.limit_amount,
            consumed_amount=Decimal("0"),
            reserved_amount=amount_decimal,
            warning_threshold_percent=carried.warning_threshold_percent,
            critical_threshold_percent=carried.critical_threshold_percent,
            block_on_exceed=carried.block_on_exceed,
        )
        if budget.currency != (currency or "").strip().upper():
            raise AIBudgetCurrencyMismatch("budget currency mismatch")
        try:
            with db.begin_nested():
                db.add(budget)
                db.flush()
        except IntegrityError:
            if budget in db:
                db.expunge(budget)
            result = db.execute(reservation)
            if not result.rowcount:
                existing = db.execute(select(AIBudget).where(*conditions)).scalar_one_or_none()
                if existing is not None and existing.limit_amount is not None:
                    if existing.currency != (currency or "").strip().upper():
                        raise AIBudgetCurrencyMismatch("budget currency mismatch")
                    raise AIBudgetExceeded("budget exceeded")
                return None
            db.flush()
            _budget = db.execute(
                select(AIBudget).where(*conditions).execution_options(populate_existing=True)
            ).scalar_one()
            _attach_reservation(db, _budget, reservation_key, amount_decimal, currency, scope, key_merchant, key_feature, start, end)
            return _budget
        _attach_reservation(db, budget, reservation_key, amount_decimal, currency, scope, key_merchant, key_feature, start, end)
        return budget

    if existing is None:
        return None
    if existing.limit_amount is None:
        _attach_reservation(db, existing, reservation_key, amount_decimal, currency, scope, key_merchant, key_feature, start, end)
        return existing
    if existing.currency != (currency or "").strip().upper():
        raise AIBudgetCurrencyMismatch("budget currency mismatch")
    if amount_decimal is None:
        raise AIBudgetExceeded("budget cost unavailable")
    raise AIBudgetExceeded("budget exceeded")


def _reservation_id_from(budget, reservation_id=None, **kwargs):
    if reservation_id is not None:
        return reservation_id
    for key in ("reservation", "reservationId", "reservation_key"):
        if key in kwargs and kwargs[key] is not None:
            return kwargs[key]
    rid = getattr(budget, "reservation_id", None)
    if rid is not None:
        return rid
    if isinstance(budget, str):
        return budget
    if isinstance(budget, AIBudgetReservation):
        return getattr(budget, "id", None)
    return None


def _budget_from_reservation(db, reservation):
    if reservation is None:
        return None
    budget_id = getattr(reservation, "budget_id", None)
    if not budget_id:
        return None
    return db.get(AIBudget, budget_id)


def release_budget(
    db: Session,
    budget: Any,
    amount: Any = None,
    reservation_id: Any = None,
    **kwargs,
) -> None:
    if db is None or budget is None and reservation_id is None and not isinstance(budget, str):
        # allow reservation-only calls
        if not (isinstance(budget, str) or isinstance(budget, AIBudgetReservation)):
            return
    if db is None:
        return

    rid = _reservation_id_from(budget, reservation_id, **kwargs)
    reservation = None
    if rid is not None:
        reservation = db.get(AIBudgetReservation, rid)

    if isinstance(budget, str):
        budget = None
    if isinstance(budget, AIBudgetReservation):
        reservation = budget
        budget = _budget_from_reservation(db, reservation)

    budget_id = None
    if budget is not None:
        budget_id = getattr(budget, "id", None)
    if reservation is not None and budget is None:
        budget = _budget_from_reservation(db, reservation)
        if budget is not None:
            budget_id = getattr(budget, "id", None)

    if budget is None and reservation is None:
        return

    amount_decimal = _as_decimal(amount) if amount is not None else None
    if amount_decimal is None and reservation is not None:
        amount_decimal = _as_decimal(reservation.amount_reserved)
    if amount_decimal is None:
        amount_decimal = Decimal("0")
    if amount_decimal <= 0 and (reservation is None or _as_decimal(reservation.amount_reserved) <= 0):
        # still mark reservation released if applicable
        pass

    # Reservation state transition.
    if reservation is not None:
        if reservation.status != "reserved":
            return
        # expired?
        now = utcnow()
        end = reservation.period_end or (budget.period_end if budget is not None else None)
        if end is not None:
            if getattr(end, "tzinfo", None) is None:
                from datetime import timezone

                end = end.replace(tzinfo=timezone.utc)
        if end is not None and now >= end:
            reservation.status = "expired"
            reservation.expired_at = now
            reservation.updated_at = now
            db.flush()
            return
        # atomic transition reserved -> released
        result = db.execute(
            update(AIBudgetReservation)
            .where(
                AIBudgetReservation.id == reservation.id,
                AIBudgetReservation.status == "reserved",
            )
            .values(
                status="released",
                released_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        if result.rowcount == 0:
            return
        db.flush()

    # Legacy / actual budget update.
    if budget is not None and budget_id is not None and amount_decimal > 0:
        db.execute(
            update(AIBudget)
            .where(AIBudget.id == budget_id)
            .values(
                reserved_amount=case(
                    (AIBudget.reserved_amount >= amount_decimal, AIBudget.reserved_amount - amount_decimal),
                    else_=Decimal("0"),
                ),
                updated_at=utcnow(),
            )
        )
        db.flush()


def consume_budget(
    db: Session,
    budget: Any,
    amount: Any = None,
    reservation_id: Any = None,
    **kwargs,
) -> None:
    if db is None:
        return
    rid = _reservation_id_from(budget, reservation_id, **kwargs)
    reservation = None
    if rid is not None:
        reservation = db.get(AIBudgetReservation, rid)
    if isinstance(budget, str):
        budget = None
    if isinstance(budget, AIBudgetReservation):
        reservation = budget
        budget = _budget_from_reservation(db, reservation)
    if budget is None and reservation is not None:
        budget = _budget_from_reservation(db, reservation)

    if budget is None and reservation is None:
        return

    amount_decimal = _as_decimal(amount) if amount is not None else Decimal("0")
    if amount_decimal < 0:
        amount_decimal = Decimal("0")

    if reservation is not None:
        if reservation.status != "reserved":
            return
        now = utcnow()
        end = reservation.period_end or (budget.period_end if budget is not None else None)
        if end is not None:
            if getattr(end, "tzinfo", None) is None:
                from datetime import timezone

                end = end.replace(tzinfo=timezone.utc)
        if end is not None and now >= end:
            reservation.status = "expired"
            reservation.expired_at = now
            reservation.updated_at = now
            db.flush()
            return
        result = db.execute(
            update(AIBudgetReservation)
            .where(
                AIBudgetReservation.id == reservation.id,
                AIBudgetReservation.status == "reserved",
            )
            .values(
                status="regularized",
                consumed_amount=amount_decimal,
                regularized_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        if result.rowcount == 0:
            return
        db.flush()

    if budget is not None:
        budget_id = getattr(budget, "id", None)
        if budget_id is not None:
            db.execute(
                update(AIBudget)
                .where(AIBudget.id == budget_id)
                .values(
                    consumed_amount=AIBudget.consumed_amount + amount_decimal,
                    updated_at=utcnow(),
                )
            )
            db.flush()


def regularize_budget(
    db: Session,
    budget: Any,
    reserved_amount: Any = None,
    consumed_amount: Any = None,
    reservation_id: Any = None,
    **kwargs,
) -> None:
    if db is None:
        return
    rid = _reservation_id_from(budget, reservation_id, **kwargs)
    # Support positional reservation object as first arg.
    reservation = None
    if isinstance(budget, AIBudgetReservation):
        reservation = budget
        budget = _budget_from_reservation(db, reservation)
    elif rid is not None:
        reservation = db.get(AIBudgetReservation, rid)
        if reservation is not None and budget is None:
            budget = _budget_from_reservation(db, reservation)

    if budget is None and reservation is None:
        # legacy budget-only call
        pass

    now = utcnow()
    # If a reservation is tracked, enforce single transition.
    if reservation is not None:
        if reservation.status != "reserved":
            return
        end = reservation.period_end or (budget.period_end if budget is not None else None)
        if end is not None:
            if getattr(end, "tzinfo", None) is None:
                from datetime import timezone

                end = end.replace(tzinfo=timezone.utc)
        if end is not None and now >= end:
            reservation.status = "expired"
            reservation.expired_at = now
            reservation.updated_at = now
            db.flush()
            return
        amount_reserved = _as_decimal(reserved_amount) if reserved_amount is not None else _as_decimal(reservation.amount_reserved)
        if amount_reserved <= 0:
            amount_reserved = _as_decimal(reservation.amount_reserved)
        consumed_decimal = _as_decimal(consumed_amount) if consumed_amount is not None else Decimal("0")
        if consumed_decimal < 0:
            consumed_decimal = Decimal("0")

        # Atomic transition reserved -> regularized.
        result = db.execute(
            update(AIBudgetReservation)
            .where(
                AIBudgetReservation.id == reservation.id,
                AIBudgetReservation.status == "reserved",
            )
            .values(
                status="regularized",
                consumed_amount=consumed_decimal,
                regularized_at=now,
                updated_at=now,
            )
        )
        if result.rowcount == 0:
            return
        db.flush()

        if budget is not None:
            budget_id = getattr(budget, "id", None)
            if budget_id is not None:
                # release reserved amount
                if amount_reserved > 0:
                    db.execute(
                        update(AIBudget)
                        .where(AIBudget.id == budget_id)
                        .values(
                            reserved_amount=case(
                                (AIBudget.reserved_amount >= amount_reserved, AIBudget.reserved_amount - amount_reserved),
                                else_=Decimal("0"),
                            ),
                            updated_at=utcnow(),
                        )
                    )
                # consume
                db.execute(
                    update(AIBudget)
                    .where(AIBudget.id == budget_id)
                    .values(
                        consumed_amount=AIBudget.consumed_amount + consumed_decimal,
                        updated_at=utcnow(),
                    )
                )
                db.flush()
        return

    # Legacy path (no reservation tracked): preserve previous behavior.
    if budget is None:
        return
    release_budget(db, budget, reserved_amount)
    consume_budget(db, budget, consumed_amount)


def expire_stale_budget_reservations(
    db: Session,
    *,
    stale_minutes: int | None = None,
    now: datetime | None = None,
) -> int:
    """Expire les réservations budgétaires restées sans issue (crash).

    Une réservation ``reserved`` plus vieille que le seuil signifie que le
    processus a disparu avant la régularisation : l'appel a pu être payé.
    Traitement prudent aligné sur le timeout passerelle : le montant réservé
    est basculé en ``consumed_amount`` (jamais libéré aveuglément), la
    réservation passe à ``expired`` en une seule transition atomique, et les
    réservations récentes/neures ne sont pas touchées. Renvoie le nombre
    expiré.
    """
    if db is None:
        return 0
    if stale_minutes is None:
        try:
            from app.core.config import get_settings

            stale_minutes = int(getattr(get_settings(), "ai_reservation_stale_minutes", 15) or 15)
        except Exception:  # pragma: no cover - configuration illisible
            stale_minutes = 15
    current = now or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    cutoff = current - timedelta(minutes=max(0, int(stale_minutes)))
    db.flush()
    rows = db.execute(
        select(AIBudgetReservation).where(AIBudgetReservation.status == "reserved")
    ).scalars().all()
    count = 0
    for reservation in rows:
        created = getattr(reservation, "created_at", None)
        if created is None:
            continue
        created_aware = created.replace(tzinfo=timezone.utc) if created.tzinfo is None else created
        if created_aware > cutoff:
            continue
        amount = _as_decimal(reservation.amount_reserved)
        result = db.execute(
            update(AIBudgetReservation)
            .where(
                AIBudgetReservation.id == reservation.id,
                AIBudgetReservation.status == "reserved",
            )
            .values(
                status="expired",
                consumed_amount=amount,
                expired_at=current,
                updated_at=current,
            )
        )
        if result.rowcount == 0:
            continue
        budget_id = getattr(reservation, "budget_id", None)
        if budget_id is not None and amount > 0:
            db.execute(
                update(AIBudget)
                .where(AIBudget.id == budget_id)
                .values(
                    reserved_amount=case(
                        (AIBudget.reserved_amount >= amount, AIBudget.reserved_amount - amount),
                        else_=Decimal("0"),
                    ),
                    consumed_amount=AIBudget.consumed_amount + amount,
                    updated_at=current,
                )
            )
        count += 1
    if count:
        db.flush()
    return count


def list_budgets(db: Session, now: datetime | None = None) -> list[AIBudget]:
    if db is None:
        return []
    start, _, _ = _period(now=now)
    return list(
        db.execute(
            select(AIBudget)
            .where(AIBudget.period_start == start)
            .order_by(AIBudget.scope_type, AIBudget.merchant_id, AIBudget.feature)
        ).scalars()
    )


def budget_status(budget: AIBudget) -> dict[str, Any]:
    limit = budget.limit_amount
    consumed = _as_decimal(budget.consumed_amount)
    reserved = _as_decimal(budget.reserved_amount)
    used = consumed + reserved
    if limit is None:
        percent = None
        status = "unlimited"
    else:
        limit_decimal = _as_decimal(limit)
        if limit_decimal <= 0:
            percent = 100.0 if used > 0 else 0.0
            status = "exceeded" if used > 0 else "ok"
        else:
            percent = float((used / limit_decimal) * Decimal("100"))
            if used >= limit_decimal:
                status = "exceeded"
            elif percent >= float(budget.critical_threshold_percent):
                status = "critical"
            elif percent >= float(budget.warning_threshold_percent):
                status = "warning"
            else:
                status = "ok"
    remaining = None if limit is None else _as_decimal(limit) - used
    if remaining is not None and remaining < 0:
        remaining = Decimal("0")
    return {
        "id": budget.id,
        "scope_type": budget.scope_type,
        "merchant_id": budget.merchant_id,
        "feature": budget.feature,
        "currency": budget.currency,
        "limit_amount": float(limit) if limit is not None else None,
        "consumed_amount": float(consumed),
        "reserved_amount": float(reserved),
        "used_amount": float(used),
        "remaining_amount": float(remaining) if remaining is not None else None,
        "percent": percent,
        "status": status,
        "warning_threshold_percent": int(budget.warning_threshold_percent),
        "critical_threshold_percent": int(budget.critical_threshold_percent),
        "block_on_exceed": bool(budget.block_on_exceed),
        "period_start": budget.period_start.isoformat() if budget.period_start else None,
        "period_end": budget.period_end.isoformat() if budget.period_end else None,
    }


__all__ = [
    "AIBudgetExceeded",
    "AIBudgetCurrencyMismatch",
    "budget_status",
    "consume_budget",
    "list_budgets",
    "regularize_budget",
    "release_budget",
    "reserve_budget",
    "set_budget",
]
