from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time_utils import as_utc
from app.models.accounting import AccountBalanceDeclaration
from app.models.merchant import FinancialAccount, User
from app.schemas.financial_account import BalanceDeclarationCreate, FinancialAccountCreate, FinancialAccountUpdate
from app.services.audit_service import record_audit
from app.services.financial_integrity import compute_account_balances


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AccountServiceError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def default_account_name(account_type: str) -> str:
    return "Caisse cash" if account_type == "cash" else "Mobile Money"


def get_account(db: Session, *, business_id: str, account_id: str) -> FinancialAccount:
    account = db.get(FinancialAccount, account_id)
    if account is None or account.business_id != business_id:
        raise AccountServiceError("Financial account not found", status_code=404)
    return account


def get_account_balances(db: Session, business_id: str, *, as_of: datetime | None = None) -> dict[str, int]:
    balances, _ = compute_account_balances(db, business_id, as_of=as_utc(as_of))
    return balances


def create_account(
    db: Session,
    *,
    business_id: str,
    payload: FinancialAccountCreate,
    actor: User,
    request: Request | None = None,
) -> FinancialAccount:
    existing = db.execute(
        select(FinancialAccount).where(
            FinancialAccount.business_id == business_id,
            FinancialAccount.account_type == payload.account_type,
        )
    ).scalars().first()
    if existing is not None:
        raise AccountServiceError(
            f"Un compte {payload.account_type} existe déjà pour ce commerce.", status_code=409
        )

    account = FinancialAccount(
        business_id=business_id,
        name=(payload.name or default_account_name(payload.account_type)).strip(),
        account_type=payload.account_type,
        provider=payload.provider,
        currency=payload.currency,
        opening_balance=payload.opening_balance,
        # Date d'effet uniquement si elle est fournie explicitement. Sinon NULL
        # conserve le comportement historique : solde initial valable sur tout
        # l'historique, y compris pour les lectures de dates passées.
        opening_balance_effective_at=as_utc(payload.opening_balance_effective_at),
        current_balance=payload.opening_balance,
    )
    try:
        with db.begin_nested():
            db.add(account)
            db.flush()
    except IntegrityError as exc:
        # Deux créations simultanées : la contrainte unique a tranché.
        raise AccountServiceError(
            f"Un compte {payload.account_type} existe déjà pour ce commerce.",
            status_code=409,
        ) from exc

    record_audit(
        db,
        action="financial_account.create",
        resource_type="financial_account",
        resource_id=account.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={
            "account_type": account.account_type,
            "opening_balance": account.opening_balance,
            "opening_balance_effective_at": (
                account.opening_balance_effective_at.isoformat()
                if account.opening_balance_effective_at
                else None
            ),
            "currency": account.currency,
        },
    )
    return account


def update_account(
    db: Session,
    *,
    account: FinancialAccount,
    payload: FinancialAccountUpdate,
    actor: User,
    request: Request | None = None,
) -> FinancialAccount:
    changed: dict[str, object] = {}
    if payload.name is not None and payload.name.strip() != account.name:
        changed["name"] = {"before": account.name, "after": payload.name.strip()}
        account.name = payload.name.strip()
    if "provider" in payload.model_fields_set and payload.provider != account.provider:
        changed["provider"] = {"before": account.provider, "after": payload.provider}
        account.provider = payload.provider
    if not changed:
        return account

    record_audit(
        db,
        action="financial_account.update",
        resource_type="financial_account",
        resource_id=account.id,
        business_id=account.business_id,
        actor=actor,
        request=request,
        metadata={"changes": changed},
    )
    db.flush()
    return account


def create_balance_declaration(
    db: Session,
    *,
    account: FinancialAccount,
    payload: BalanceDeclarationCreate,
    idempotency_key: str,
    actor: User,
    request: Request | None = None,
) -> tuple[AccountBalanceDeclaration, bool]:
    existing = db.execute(
        select(AccountBalanceDeclaration).where(
            AccountBalanceDeclaration.business_id == account.business_id,
            AccountBalanceDeclaration.idempotency_key == idempotency_key,
        )
    ).scalars().first()
    if existing is not None:
        if (
            existing.account_id != account.id
            or existing.declared_balance != payload.declared_balance
        ):
            raise AccountServiceError(
                "Cette clé d'idempotence a déjà été utilisée avec une autre déclaration.",
                status_code=409,
            )
        return existing, False

    declared_at = as_utc(payload.declared_at) or utcnow()
    balances = get_account_balances(db, account.business_id, as_of=declared_at)
    theoretical = balances.get(account.id, account.opening_balance)
    declaration = AccountBalanceDeclaration(
        business_id=account.business_id,
        account_id=account.id,
        declared_balance=payload.declared_balance,
        theoretical_balance=theoretical,
        difference=payload.declared_balance - theoretical,
        currency=account.currency,
        declared_at=declared_at,
        source=payload.source,
        note=payload.note,
        idempotency_key=idempotency_key,
        created_by_user_id=actor.id,
    )
    db.add(declaration)
    db.flush()

    record_audit(
        db,
        action="balance_declaration.create",
        resource_type="balance_declaration",
        resource_id=declaration.id,
        business_id=account.business_id,
        actor=actor,
        request=request,
        metadata={
            "account_id": account.id,
            "declared_balance": declaration.declared_balance,
            "theoretical_balance": declaration.theoretical_balance,
            "difference": declaration.difference,
        },
    )
    return declaration, True


def list_declarations(db: Session, *, account: FinancialAccount, limit: int = 100) -> list[AccountBalanceDeclaration]:
    return list(
        db.execute(
            select(AccountBalanceDeclaration)
            .where(
                AccountBalanceDeclaration.business_id == account.business_id,
                AccountBalanceDeclaration.account_id == account.id,
            )
            .order_by(AccountBalanceDeclaration.declared_at.desc(), AccountBalanceDeclaration.created_at.desc())
            .limit(limit)
        ).scalars().all()
    )
