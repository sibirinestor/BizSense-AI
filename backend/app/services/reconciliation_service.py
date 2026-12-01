from __future__ import annotations

from datetime import date, datetime, time, timezone
from uuid import uuid4

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.accounting import AccountBalanceDeclaration, DailyAccountClose
from app.models.merchant import Business, FinancialAccount, User
from app.schemas.financial_account import BalanceDeclarationCreate
from app.schemas.reconciliation import DailyCloseCreate
from app.services.audit_service import record_audit
from app.services.financial_calendar import business_today, end_of_day
from app.services.financial_account_service import (
    AccountServiceError,
    create_balance_declaration,
    get_account_balances,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReconciliationServiceError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _validate_close_date(close_date: date, business=None) -> None:
    if close_date > business_today(business):
        raise ReconciliationServiceError("La date de clôture ne peut pas être dans le futur.", status_code=400)


def preview_close(
    db: Session, *, account: FinancialAccount, close_date: date
) -> tuple[int, DailyAccountClose | None]:
    business = db.get(Business, account.business_id)
    _validate_close_date(close_date, business)
    balances = get_account_balances(
        db, account.business_id, as_of=end_of_day(close_date, business)
    )
    theoretical = balances.get(account.id, account.opening_balance)
    existing = db.execute(
        select(DailyAccountClose).where(
            DailyAccountClose.business_id == account.business_id,
            DailyAccountClose.account_id == account.id,
            DailyAccountClose.close_date == close_date,
        )
    ).scalars().first()
    return theoretical, existing


def close_account(
    db: Session,
    *,
    account: FinancialAccount,
    payload: DailyCloseCreate,
    idempotency_key: str,
    actor: User,
    request: Request | None = None,
) -> tuple[DailyAccountClose, bool]:
    business = db.get(Business, account.business_id)
    _validate_close_date(payload.close_date, business)

    existing = db.execute(
        select(DailyAccountClose).where(
            DailyAccountClose.business_id == account.business_id,
            DailyAccountClose.idempotency_key == idempotency_key,
        )
    ).scalars().first()
    if existing is not None:
        if (
            existing.account_id != account.id
            or existing.close_date != payload.close_date
            or existing.declared_balance != payload.declared_balance
        ):
            raise ReconciliationServiceError(
                "Cette clé d'idempotence a déjà été utilisée pour une autre clôture.",
                status_code=409,
            )
        return existing, False

    # A daily close is never overwritten. A correction must be an explicit new
    # operation (P1), not a silent replacement of an existing close.
    same_day = db.execute(
        select(DailyAccountClose).where(
            DailyAccountClose.business_id == account.business_id,
            DailyAccountClose.account_id == account.id,
            DailyAccountClose.close_date == payload.close_date,
        )
    ).scalars().first()
    if same_day is not None:
        raise ReconciliationServiceError(
            "Une clôture existe déjà pour ce compte et cette date. Elle ne peut pas être modifiée silencieusement.",
            status_code=409,
        )

    closing_at = end_of_day(payload.close_date, business)
    theoretical = get_account_balances(
        db, account.business_id, as_of=closing_at
    ).get(account.id, account.opening_balance)

    try:
        with db.begin_nested():
            declaration, _ = create_balance_declaration(
                db,
                account=account,
                payload=BalanceDeclarationCreate(
                    declared_balance=payload.declared_balance,
                    declared_at=closing_at,
                    note=payload.note,
                    source="api",
                ),
                idempotency_key=f"close-decl:{uuid4().hex}",
                actor=actor,
                request=request,
            )
            close = DailyAccountClose(
                business_id=account.business_id,
                account_id=account.id,
                declaration_id=declaration.id,
                close_date=payload.close_date,
                theoretical_balance=declaration.theoretical_balance,
                declared_balance=payload.declared_balance,
                difference=declaration.difference,
                currency=account.currency,
                status="closed",
                note=payload.note,
                idempotency_key=idempotency_key,
                closed_by_user_id=actor.id,
                closed_at=utcnow(),
            )
            db.add(close)
            db.flush()

            record_audit(
                db,
                action="reconciliation.close",
                resource_type="daily_account_close",
                resource_id=close.id,
                business_id=account.business_id,
                actor=actor,
                request=request,
                metadata={
                    "account_id": account.id,
                    "close_date": payload.close_date.isoformat(),
                    "theoretical_balance": theoretical,
                    "declared_balance": payload.declared_balance,
                    "difference": close.difference,
                    "declaration_id": declaration.id,
                },
            )
    except IntegrityError as exc:
        raise ReconciliationServiceError(
            "Une clôture existe déjà pour ce compte et cette date.",
            status_code=409,
        ) from exc

    return close, True


def list_closes(
    db: Session,
    *,
    business_id: str,
    account_id: str | None = None,
    limit: int = 200,
) -> list[DailyAccountClose]:
    stmt = (
        select(DailyAccountClose)
        .options(joinedload(DailyAccountClose.account))
        .where(DailyAccountClose.business_id == business_id)
        .order_by(DailyAccountClose.close_date.desc(), DailyAccountClose.closed_at.desc())
        .limit(limit)
    )
    if account_id:
        stmt = stmt.where(DailyAccountClose.account_id == account_id)
    return list(db.execute(stmt).scalars().all())


def get_close(db: Session, *, business_id: str, close_id: str) -> DailyAccountClose:
    close = db.execute(
        select(DailyAccountClose)
        .options(joinedload(DailyAccountClose.account))
        .where(
            DailyAccountClose.id == close_id,
            DailyAccountClose.business_id == business_id,
        )
    ).scalars().first()
    if close is None:
        raise ReconciliationServiceError("Clôture introuvable.", status_code=404)
    return close
