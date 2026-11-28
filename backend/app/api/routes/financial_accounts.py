from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import FinancialAccount, User
from app.schemas.financial_account import (
    BalanceDeclarationCreate,
    BalanceDeclarationRead,
    FinancialAccountCreate,
    FinancialAccountRead,
    FinancialAccountUpdate,
    account_read,
)
from app.services.authorization_service import get_user_business_ids, require_business_access
from app.services.financial_account_service import (
    AccountServiceError,
    create_account,
    create_balance_declaration,
    get_account,
    get_account_balances,
    list_declarations,
    update_account,
)

router = APIRouter(prefix="/api/financial-accounts", tags=["financial-accounts"])


def _resolve_business_id(db: Session, current_user: User, business_id: str | None) -> str:
    if business_id:
        require_business_access(db, current_user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]


def _account_or_404(db: Session, current_user: User, account_id: str) -> FinancialAccount:
    account = db.get(FinancialAccount, account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Financial account not found")
    require_business_access(db, current_user, account.business_id)
    return account


@router.get("", response_model=list[FinancialAccountRead])
def list_financial_accounts(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[FinancialAccountRead]:
    resolved = _resolve_business_id(db, current_user, business_id)
    accounts = db.execute(
        select(FinancialAccount)
        .where(FinancialAccount.business_id == resolved)
        .order_by(FinancialAccount.created_at.asc())
    ).scalars().all()
    balances = get_account_balances(db, resolved)
    return [account_read(account, balances) for account in accounts]


@router.post("", response_model=FinancialAccountRead, status_code=status.HTTP_201_CREATED)
def create_financial_account(
    payload: FinancialAccountCreate,
    request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> FinancialAccountRead:
    resolved = _resolve_business_id(db, current_user, business_id)
    try:
        account = create_account(
            db, business_id=resolved, payload=payload, actor=current_user, request=request
        )
    except AccountServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    db.commit()
    db.refresh(account)
    balances = get_account_balances(db, resolved)
    return account_read(account, balances)


@router.get("/{account_id}", response_model=FinancialAccountRead)
def get_financial_account(
    account_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> FinancialAccountRead:
    account = _account_or_404(db, current_user, account_id)
    balances = get_account_balances(db, account.business_id)
    return account_read(account, balances)


@router.patch("/{account_id}", response_model=FinancialAccountRead)
def patch_financial_account(
    account_id: str,
    payload: FinancialAccountUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> FinancialAccountRead:
    account = _account_or_404(db, current_user, account_id)
    update_account(db, account=account, payload=payload, actor=current_user, request=request)
    db.commit()
    db.refresh(account)
    balances = get_account_balances(db, account.business_id)
    return account_read(account, balances)


@router.get("/{account_id}/declarations", response_model=list[BalanceDeclarationRead])
def list_account_declarations(
    account_id: str,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[BalanceDeclarationRead]:
    account = _account_or_404(db, current_user, account_id)
    return [
        BalanceDeclarationRead.model_validate(row)
        for row in list_declarations(db, account=account, limit=min(max(limit, 1), 200))
    ]


@router.post("/{account_id}/declarations", response_model=BalanceDeclarationRead, status_code=status.HTTP_201_CREATED)
def declare_account_balance(
    account_id: str,
    payload: BalanceDeclarationCreate,
    request: Request,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> BalanceDeclarationRead:
    account = _account_or_404(db, current_user, account_id)
    try:
        declaration, created = create_balance_declaration(
            db,
            account=account,
            payload=payload,
            idempotency_key=idempotency_key,
            actor=current_user,
            request=request,
        )
    except AccountServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    db.commit()
    db.refresh(declaration)
    if not created:
        response.status_code = status.HTTP_200_OK
    return BalanceDeclarationRead.model_validate(declaration)
